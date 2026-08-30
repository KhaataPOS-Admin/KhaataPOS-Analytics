from datetime import datetime, timedelta, timezone
from pathlib import Path

from bson import ObjectId

from extraction.checkpoint_manager import CheckpointStore
from extraction.incremental_extractor import watermark_filter
from quality.data_quality import validate_batch
from transformation.normalize import to_analytics_row
from warehouse.parquet_writer import write_parquet


def test_pii_and_objectid_flatten() -> None:
    doc = {
        "_id": ObjectId("64a000000000000000000001"),
        "tenantId": ObjectId("64a0000000000000000000aa"),
        "email": "asha@example.com",
        "passwordHash": "secret",
        "address": {"city": "Mumbai"},
        "createdAt": datetime(2026, 8, 1, tzinfo=timezone.utc),
    }
    row = to_analytics_row(doc, collection="customers")
    assert "passwordHash" not in row
    assert row["email"].startswith("****")
    assert row["address_city"] == "Mumbai"
    assert row["customer_id"] == "64a000000000000000000001"
    assert "tenant_id" in row


def test_watermark_overlap() -> None:
    last = datetime(2026, 8, 30, 12, 0, tzinfo=timezone.utc)
    filt = watermark_filter(last, timedelta(minutes=5))
    assert filt["updatedAt"]["$gte"] == last - timedelta(minutes=5)


def test_checkpoint_roundtrip(tmp_path: Path) -> None:
    store = CheckpointStore(tmp_path / "cp.json")
    now = datetime.now(timezone.utc)
    store.save("orders", last_successful_timestamp=now, run_id="r1", documents_processed=3, documents_failed=0, status="ok")
    again = CheckpointStore(tmp_path / "cp.json")
    loaded = again.last_timestamp("orders")
    assert loaded is not None
    assert abs((loaded - now).total_seconds()) < 1


def test_quality_and_parquet(tmp_path: Path) -> None:
    rows = [
        {"_id": "a", "created_at": "2026-08-01T00:00:00+00:00", "amount": 10},
        {"_id": "a", "created_at": "2026-08-01T00:00:00+00:00", "amount": 10},
    ]
    result = validate_batch(rows)
    assert result["duplicate_primary_keys"] >= 1
    paths = write_parquet(
        [{"_id": "b", "created_at": "2026-08-02T00:00:00+00:00"}],
        tmp_path,
        collection="orders",
        run_id="test",
    )
    assert paths
    assert paths[0].suffix == ".parquet"
