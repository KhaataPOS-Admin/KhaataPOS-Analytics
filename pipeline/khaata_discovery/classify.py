from __future__ import annotations

from dataclasses import dataclass

from khaata_discovery.naming import to_snake

FACT_NAMES = {
    "orders",
    "payments",
    "payment_transactions",
    "invoices",
    "refunds",
    "expenses",
    "attendance",
    "stock_movements",
    "stock_ledgers",
    "purchase_orders",
    "wallet_transactions",
    "loyalty_transactions",
    "customer_loyalty_transactions",
    "ledger_transactions",
    "journal_entries",
    "cash_movements",
    "financial_cash_movements",
    "bank_transactions",
    "subscription_payments",
    "receivables",
    "payables",
    "reservations",
    "appointments",
}

DIMENSION_NAMES = {
    "customers",
    "employees",
    "branches",
    "products",
    "vendors",
    "users",
    "tenants",
    "product_categories",
    "membership_plans",
    "hsn_codes",
    "sac_codes",
    "units",
    "departments",
    "designations",
    "roles",
    "tax_rates",
    "tax_categories",
}

CHILD_NAMES = {
    "purchase_order_items",
    "employee_branch_assignments",
    "employee_role_assignments",
    "customer_segment_memberships",
    "customer_memberships",
    "customer_tags",
    "customer_addresses",
    "role_permissions",
}

EVENT_SUFFIXES = ("_events", "_history")
EVENT_NAMES = {"webhook_events", "campaign_events", "consent_events", "referral_events"}
AUDIT_NAMES = {"audit_logs", "attendance_audit_events", "activity_logs"}
CONFIG_NAMES = {
    "settings",
    "platform_settings",
    "gst_configurations",
    "privacy_settings",
    "feedback_settings",
    "customer_portal_settings",
    "payment_method_configs",
}
EXCLUDE_NAMES = {
    "customer_portal_otps",
    "directory_customer_otps",
    "sessions",
    "table_sessions",
    "idempotency_records",
}

P0 = {
    "tenants",
    "branches",
    "customers",
    "orders",
    "payments",
    "products",
    "invoices",
    "expenses",
    "stock_movements",
    "stock_balances",
    "employees",
    "attendance",
    "vendors",
    "purchase_orders",
    "subscriptions",
}
P4 = EXCLUDE_NAMES | {
    "customer_portal_sessions",
    "directory_customer_otps",
    "pos_sync_operations",
    "invoice_sequences",
    "stock_sequences",
    "employee_sequences",
    "expense_sequences",
    "platform_sequences",
}

SECRET_EXACT = {
    "password",
    "passwordhash",
    "hashedpassword",
    "pin",
    "otp",
    "otphash",
    "otpcode",
    "hashedotp",
    "secret",
    "clientsecret",
    "twofactorsecret",
    "twofactorbackupcodes",
    "apikey",
    "privatekey",
    "webhooksecret",
    "dedicateddburi",
    "encryptionkey",
    "emailverificationtoken",
    "passwordresettoken",
    "refreshtoken",
    "refreshtokenhash",
    "accesstoken",
    "sessiontoken",
}

PII_FIELDS = {
    "email",
    "phone",
    "address",
    "street",
    "pincode",
    "dateofbirth",
    "dob",
    "ip",
    "lastloginip",
    "gstnumber",
    "pan",
    "aadhaar",
    "accountnumber",
    "ifsc",
    "salary",
    "bankaccount",
}


@dataclass(frozen=True)
class CollectionClass:
    kind: str
    priority: str
    analytics_table: str
    superset_recommended: bool


def is_secret_key(key: str) -> bool:
    k = key.lower().replace("_", "")
    if k in SECRET_EXACT:
        return True
    if "password" in k or "secret" in k:
        return True
    if k.endswith("token") or "tokenhash" in k:
        return True
    if "otp" in k and "kot" in k:
        return False
    if "otp" in k:
        return True
    return False


def is_pii_key(key: str) -> bool:
    k = to_snake(key).replace("_", "")
    if k in PII_FIELDS:
        return True
    if k in {"firstname", "lastname", "fullname"}:
        return True
    return False


def field_sensitivity(key: str) -> str:
    if is_secret_key(key):
        return "never"
    if is_pii_key(key):
        return "pii_candidate"
    return "ok"


def classify_collection(name: str, field_names: set[str]) -> CollectionClass:
    if name in EXCLUDE_NAMES or name.startswith("system.") or "_otp" in name:
        return CollectionClass("operational", "P4", f"excl_{name}", False)
    if name in AUDIT_NAMES or "audit" in name:
        return CollectionClass("audit", "P2", f"audit_{name}", False)
    if name in EVENT_NAMES or name.endswith(EVENT_SUFFIXES):
        return CollectionClass("event", "P2", f"evt_{name}", name in {"campaign_events"})
    if name in CONFIG_NAMES or name.endswith("_settings") or name.endswith("_configs"):
        return CollectionClass("configuration", "P3", f"cfg_{name}", False)
    if name in CHILD_NAMES or name.endswith("_items") or name.endswith("_assignments"):
        table = f"br_{name}" if not name.endswith("_items") else f"fact_{name}"
        kind = "bridge" if "assign" in name or "membership" in name or "tag" in name else "child"
        return CollectionClass(kind, "P1", table, True)
    if name in DIMENSION_NAMES:
        return CollectionClass("dimension", "P0" if name in P0 else "P1", f"dim_{name}", True)
    if name in FACT_NAMES:
        return CollectionClass("fact", "P0" if name in P0 else "P1", f"fact_{name}", True)

    amountish = any(
        to_snake(f) in {"amount", "total", "grand_total", "quantity", "subtotal"} for f in field_names
    )
    snakes = {to_snake(f) for f in field_names}
    if amountish and ("created_at" in snakes):
        prio = "P0" if name in P0 else "P1"
        return CollectionClass("fact", prio, f"fact_{name}", True)
    if "name" in snakes and "tenant_id" in snakes:
        return CollectionClass("dimension", "P1", f"dim_{name}", True)
    if name in P4:
        return CollectionClass("operational", "P4", f"excl_{name}", False)
    return CollectionClass("operational", "P2", f"ops_{name}", False)


def incremental_field(field_names: set[str]) -> str | None:
    for candidate in ("updatedAt", "updated_at", "createdAt", "created_at", "occurredAt", "timestamp"):
        if candidate in field_names:
            return candidate
    return None


def pick_display_source(field_names: set[str]) -> str | None:
    for candidate in (
        "display_id",
        "displayId",
        "customerCode",
        "employeeCode",
        "orderNumber",
        "invoiceNumber",
        "code",
        "slug",
    ):
        if candidate in field_names:
            return candidate
    return None
