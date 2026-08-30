from bson import ObjectId

from khaata_discovery.bson_types import objectid_to_str, python_bson_type, to_analytics_type, utc_datetime
from collections import Counter
from datetime import datetime, timezone

from khaata_discovery.classify import classify_collection, is_secret_key


def test_objectid_and_dates() -> None:
    oid = ObjectId("64a000000000000000000001")
    assert python_bson_type(oid) == "objectid"
    assert objectid_to_str(oid) == "64a000000000000000000001"
    dt = datetime(2026, 1, 1, 0, 0, 0)
    converted = utc_datetime(dt)
    assert converted is not None
    assert converted.tzinfo == timezone.utc


def test_type_merge() -> None:
    assert to_analytics_type(Counter({"integer": 2, "decimal": 1})) == "decimal"
    assert to_analytics_type(Counter({"objectid": 3})) == "string"


def test_secrets_and_classes() -> None:
    assert is_secret_key("passwordHash")
    assert is_secret_key("refreshToken")
    assert not is_secret_key("kotTicketId")
    customers = classify_collection("customers", {"_id", "tenantId", "name", "createdAt"})
    assert customers.kind == "dimension"
    assert customers.analytics_table == "dim_customers"
    orders = classify_collection("orders", {"_id", "grandTotal", "createdAt"})
    assert orders.kind == "fact"
    otps = classify_collection("customer_portal_otps", {"otp"})
    assert otps.priority == "P4"
    assert otps.superset_recommended is False
