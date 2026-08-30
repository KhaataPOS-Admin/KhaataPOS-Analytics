from pathlib import Path

from khaata_discovery.profiler import profile_collection
from khaata_discovery.reports import write_all_reports
from khaata_discovery.settings import Settings
from tests.fakes import FakeCollection, sample_customers, sample_orders


def test_profile_does_not_leak_secrets() -> None:
    settings = Settings(schema_sample_size=50)
    profile = profile_collection(FakeCollection("customers", sample_customers()), settings)
    assert profile.tenant_scoped
    assert profile.has_updated_at
    names = {stat.source_path for stat in profile.fields.values()}
    assert "passwordHash" in names
    secret = profile.fields["passwordhash"] if "passwordhash" in profile.fields else profile.fields.get("passwordHash")
    if secret is None:
        secret = next(stat for stat in profile.fields.values() if stat.source_path == "passwordHash")
    assert secret.sensitivity == "never"
    assert "address.city" in names or any(stat.source_path == "address.city" for stat in profile.fields.values())


def test_index_bounded_sample_does_not_load_all(monkeypatch) -> None:
    settings = Settings(schema_sample_size=4)
    docs = sample_orders() * 20
    coll = FakeCollection("orders", docs)
    profile = profile_collection(coll, settings)
    assert profile.sample_strategy == "index_bounded_head_tail"
    assert profile.sample_count <= 4
    assert profile.classification_kind == "fact"


def test_reports_write(tmp_path: Path) -> None:
    settings = Settings(schema_sample_size=50)
    profiles = [
        profile_collection(FakeCollection("customers", sample_customers()), settings),
        profile_collection(FakeCollection("orders", sample_orders()), settings),
        profile_collection(FakeCollection("customer_portal_otps", [{"_id": 1, "otp": "1234"}]), settings),
    ]
    stats = write_all_reports(tmp_path, profiles)
    assert stats["total_collections"] == 3
    assert (tmp_path / "schema_registry.json").exists()
    assert (tmp_path / "data_dictionary.xlsx").exists()
    assert (tmp_path / "table_column_matrix.csv").exists()
    assert "customers" in stats["dimension_tables"]
    assert "orders" in stats["fact_tables"]
    assert "customer_portal_otps" in stats["superset_exclude"]
