"""Which Mongo collections sync to ClickHouse (master-prompt aligned)."""

from __future__ import annotations

SKIP_COLLECTIONS = {
    "customer_portal_otps",
    "directory_customer_otps",
    "sessions",
    "table_sessions",
    "idempotency_records",
    "system.indexes",
    "system.profile",
    "system.users",
    "system.version",
}

# Already land in typed dim_/fact_ tables — skip duplicate raw mirrors.
TYPED_SYNC_COLLECTIONS = {
    "tenants",
    "customers",
    "sales_leads",
    "subscriptions",
    "orders",
    "payments",
    "branches",
    "products",
    "users",
    "employees",
    "vendors",
    "invoices",
}

P4_SUFFIXES = ("_otps", "_sessions", "_tokens")
P4_EXACT = {"refresh_tokens", "password_reset_tokens", "api_keys"}


def skip_collection(name: str) -> bool:
    if name in SKIP_COLLECTIONS or name.startswith("system."):
        return True
    if name in P4_EXACT:
        return True
    if any(name.endswith(suffix) for suffix in P4_SUFFIXES):
        return True
    if "_otp" in name and name not in {"kot_tickets"}:
        return True
    return False


def should_sync_collection(name: str) -> bool:
    if skip_collection(name):
        return False
    if name in TYPED_SYNC_COLLECTIONS:
        return False
    return True
