"""Pull KhaataPOS Mongo collections into the Postgres warehouse."""

from __future__ import annotations

import os
import re
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import psycopg2
from bson import Binary, Decimal128, ObjectId
from bson.int64 import Int64
from psycopg2 import extensions as pg_ext
from psycopg2.extras import Json
from pymongo import MongoClient
from pymongo.read_preferences import ReadPreference

CART_STATUSES = {"draft", "held"}
UNPAID_STATUSES = {"unpaid", "partial"}
OVERLAP = timedelta(minutes=5)

SKIP_COLLECTIONS = {
    "customer_portal_otps",
    "directory_customer_otps",
    "system.indexes",
    "system.profile",
    "system.users",
    "system.version",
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
}

DISPLAY_FIELDS = (
    "orderNumber",
    "invoiceNumber",
    "customerCode",
    "employeeCode",
    "ticketNumber",
    "poNumber",
    "receiptNumber",
    "sku",
    "code",
    "slug",
    "email",
    "name",
    "externalId",
    "memberId",
    "providerTransactionId",
    "planSlug",
    "planName",
)

LOOKUP_PREFIXES = (
    ("tenant", "tenants"),
    ("customer", "customers"),
    ("order", "orders"),
    ("invoice", "invoices"),
    ("product", "products"),
    ("branch", "branches"),
    ("user", "users"),
    ("employee", "employees"),
    ("vendor", "vendors"),
)

SAFE_IDENT = re.compile(r"^[a-z][a-z0-9_]{0,50}$")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def pii_full() -> bool:
    return env("PII_MODE", "full").lower() not in {"masked", "mask", "redacted"}


def oid(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def num(value: Any, default: float = 0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def as_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    return None


def mask_phone(raw: Any) -> str | None:
    if not raw:
        return None
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if len(digits) < 4:
        return "****"
    return f"****{digits[-4:]}"


def email_domain(raw: Any) -> str | None:
    if not raw or "@" not in str(raw):
        return None
    return str(raw).rsplit("@", 1)[-1].lower()


def text(raw: Any) -> str | None:
    if raw is None:
        return None
    value = str(raw).strip()
    return value or None


def address_part(doc: dict[str, Any] | None, key: str) -> str | None:
    if not isinstance(doc, dict):
        return None
    value = doc.get(key)
    return str(value).strip() if value else None


def watermark_filter(last: datetime | None) -> dict[str, Any]:
    if last is None:
        return {}
    return {"updatedAt": {"$gte": last - OVERLAP}}


def not_deleted() -> dict[str, Any]:
    return {"$or": [{"deletedAt": None}, {"deletedAt": {"$exists": False}}]}


def is_secret_key(key: str) -> bool:
    k = key.lower().replace("_", "")
    if k in SECRET_EXACT:
        return True
    if "password" in k or "secret" in k:
        return True
    if "tokenhash" in k or k.endswith("token"):
        return True
    if "otp" in k and "kot" not in k:
        return True
    if "dedicateddb" in k or "encryptionkey" in k:
        return True
    return False


def skip_collection(name: str) -> bool:
    if name in SKIP_COLLECTIONS or name.startswith("system."):
        return True
    if "_otp" in name and name not in {"kot_tickets"}:
        return True
    return False


def pick_display_id(doc: dict[str, Any], document_id: str) -> str:
    for key in DISPLAY_FIELDS:
        value = doc.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    first = text(doc.get("firstName"))
    last = text(doc.get("lastName"))
    if first:
        return f"{first} {last or ''}".strip()
    return document_id[:8] if document_id else ""


class Lookups:
    def __init__(self) -> None:
        self.maps: dict[str, dict[str, str]] = {
            "tenants": {},
            "customers": {},
            "orders": {},
            "invoices": {},
            "products": {},
            "branches": {},
            "users": {},
            "employees": {},
            "vendors": {},
        }

    def tenant(self, tenant_id: str | None) -> str | None:
        if not tenant_id:
            return None
        return self.maps["tenants"].get(tenant_id)

    def get(self, kind: str, document_id: str | None) -> str | None:
        if not document_id:
            return None
        return self.maps.get(kind, {}).get(document_id)

    def resolve_key(self, key: str, value: str) -> str | None:
        kl = key.lower()
        for prefix, kind in LOOKUP_PREFIXES:
            if kl.startswith(prefix):
                return self.get(kind, value)
        return None


def bson_to_json(value: Any, lookups: Lookups | None = None) -> Any:
    if value is None:
        return None
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    if isinstance(value, Decimal128):
        return str(value)
    if isinstance(value, Int64):
        return int(value)
    if isinstance(value, Binary):
        return None
    if isinstance(value, bytes):
        return None
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, inner in value.items():
            name = str(key)
            if is_secret_key(name):
                continue
            converted = bson_to_json(inner, lookups)
            out[name] = converted
            if lookups and converted:
                if name.endswith("Id") and isinstance(converted, str):
                    label = lookups.resolve_key(name, converted)
                    if label:
                        out[f"{name}_display"] = label
                elif name.endswith("Ids") and isinstance(converted, list):
                    labels = [
                        lookups.resolve_key(name[:-1], item) or item
                        for item in converted
                        if isinstance(item, str)
                    ]
                    if any(isinstance(item, str) and lookups.resolve_key(name[:-1], item) for item in converted):
                        out[f"{name}_display"] = labels
        return out
    if isinstance(value, list):
        return [bson_to_json(item, lookups) for item in value]
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


class Warehouse:
    def __init__(self, url: str) -> None:
        self.conn = psycopg2.connect(url)
        self.conn.autocommit = False

    def ensure_schema(self) -> None:
        path = Path(__file__).with_name("schema.sql")
        sql = path.read_text(encoding="utf-8")
        with self.conn.cursor() as cur:
            cur.execute(sql)
            cur.execute("SELECT 1 FROM etl_watermarks WHERE collection_name = %s", ("schema:v2",))
            if not cur.fetchone():
                cur.execute(
                    """
                    DELETE FROM etl_watermarks
                    WHERE collection_name = ANY(%s)
                    """,
                    (["tenants", "sales_leads", "subscriptions", "customers", "orders", "payments"],),
                )
                cur.execute(
                    """
                    INSERT INTO etl_watermarks (collection_name, last_updated_at, last_run_at, rows_upserted)
                    VALUES ('schema:v2', now(), now(), 0)
                    """
                )
                print("reset typed watermarks for display_id / full PII backfill")
        self.conn.commit()
        print("warehouse schema ensured")

    def get_watermark(self, name: str) -> datetime | None:
        with self.conn.cursor() as cur:
            cur.execute("SELECT last_updated_at FROM etl_watermarks WHERE collection_name = %s", (name,))
            row = cur.fetchone()
            return row[0] if row else None

    def set_watermark(self, name: str, last: datetime | None, rows: int) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO etl_watermarks (collection_name, last_updated_at, last_run_at, rows_upserted)
                VALUES (%s, %s, now(), %s)
                ON CONFLICT (collection_name) DO UPDATE SET
                  last_updated_at = EXCLUDED.last_updated_at,
                  last_run_at = EXCLUDED.last_run_at,
                  rows_upserted = EXCLUDED.rows_upserted
                """,
                (name, last, rows),
            )

    def upsert(self, sql: str, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        placeholders = sql.count("%s")
        if len(rows[0]) != placeholders:
            raise ValueError(
                f"SQL has {placeholders} placeholders but row has {len(rows[0])} values"
            )
        with self.conn.cursor() as cur:
            for row in rows:
                cur.execute(sql, row)

    def replace_order_lines(self, order_ids: Iterable[str], rows: list[tuple[Any, ...]]) -> None:
        ids = list({item for item in order_ids if item})
        line_sql = """
            INSERT INTO fact_order_lines (
              order_id, line_no, display_id, tenant_id, tenant_display_id,
              product_id, product_display_id, product_name,
              quantity, unit_price, line_total, created_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        with self.conn.cursor() as cur:
            if ids:
                cur.execute("DELETE FROM fact_order_lines WHERE order_id = ANY(%s)", (ids,))
            for row in rows:
                cur.execute(line_sql, row)

    def ensure_raw_view(self, collection_name: str) -> None:
        if not SAFE_IDENT.match(collection_name):
            return
        quoted = pg_ext.adapt(collection_name).getquoted().decode("utf-8")
        with self.conn.cursor() as cur:
            cur.execute(
                f"""
                CREATE OR REPLACE VIEW raw_{collection_name} AS
                SELECT document_id, display_id, tenant_id, tenant_display_id,
                       created_at, updated_at, doc, loaded_at
                FROM mongo_docs
                WHERE collection_name = {quoted}
                """
            )

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()


TENANT_SQL = """
INSERT INTO dim_tenant (
  tenant_id, display_id, slug, name, business_type, status, registration_status,
  email, phone, city, state, country, trial_mandate_status, self_serve,
  created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (tenant_id) DO UPDATE SET
  display_id = EXCLUDED.display_id, slug = EXCLUDED.slug, name = EXCLUDED.name,
  business_type = EXCLUDED.business_type, status = EXCLUDED.status,
  registration_status = EXCLUDED.registration_status, email = EXCLUDED.email,
  phone = EXCLUDED.phone, city = EXCLUDED.city, state = EXCLUDED.state,
  country = EXCLUDED.country, trial_mandate_status = EXCLUDED.trial_mandate_status,
  self_serve = EXCLUDED.self_serve, created_at = EXCLUDED.created_at,
  updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

CUSTOMER_SQL = """
INSERT INTO dim_customer (
  customer_id, display_id, tenant_id, tenant_display_id, customer_code, name,
  phone, phone_masked, email, email_domain, city, state, segment, status,
  total_orders, total_spent, first_order_at, last_order_at, last_activity_at,
  created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (customer_id) DO UPDATE SET
  display_id = EXCLUDED.display_id, tenant_id = EXCLUDED.tenant_id,
  tenant_display_id = EXCLUDED.tenant_display_id, customer_code = EXCLUDED.customer_code,
  name = EXCLUDED.name, phone = EXCLUDED.phone, phone_masked = EXCLUDED.phone_masked,
  email = EXCLUDED.email, email_domain = EXCLUDED.email_domain, city = EXCLUDED.city,
  state = EXCLUDED.state, segment = EXCLUDED.segment, status = EXCLUDED.status,
  total_orders = EXCLUDED.total_orders, total_spent = EXCLUDED.total_spent,
  first_order_at = EXCLUDED.first_order_at, last_order_at = EXCLUDED.last_order_at,
  last_activity_at = EXCLUDED.last_activity_at, created_at = EXCLUDED.created_at,
  updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

LEAD_SQL = """
INSERT INTO fact_leads (
  lead_id, display_id, name, email, email_domain, phone, phone_masked,
  company_name, business_type, plan_slug, status, message, message_present,
  created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (lead_id) DO UPDATE SET
  display_id = EXCLUDED.display_id, name = EXCLUDED.name, email = EXCLUDED.email,
  email_domain = EXCLUDED.email_domain, phone = EXCLUDED.phone,
  phone_masked = EXCLUDED.phone_masked, company_name = EXCLUDED.company_name,
  business_type = EXCLUDED.business_type, plan_slug = EXCLUDED.plan_slug,
  status = EXCLUDED.status, message = EXCLUDED.message,
  message_present = EXCLUDED.message_present, created_at = EXCLUDED.created_at,
  updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

SUB_SQL = """
INSERT INTO fact_subscriptions (
  subscription_id, display_id, tenant_id, tenant_display_id, plan_slug, plan_name,
  status, billing_cycle, amount, currency, trial_ends_at, current_period_end,
  cancelled_at, created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (subscription_id) DO UPDATE SET
  display_id = EXCLUDED.display_id, tenant_id = EXCLUDED.tenant_id,
  tenant_display_id = EXCLUDED.tenant_display_id, plan_slug = EXCLUDED.plan_slug,
  plan_name = EXCLUDED.plan_name, status = EXCLUDED.status,
  billing_cycle = EXCLUDED.billing_cycle, amount = EXCLUDED.amount,
  currency = EXCLUDED.currency, trial_ends_at = EXCLUDED.trial_ends_at,
  current_period_end = EXCLUDED.current_period_end, cancelled_at = EXCLUDED.cancelled_at,
  created_at = EXCLUDED.created_at, updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

ORDER_SQL = """
INSERT INTO fact_orders (
  order_id, display_id, tenant_id, tenant_display_id, branch_id, customer_id,
  customer_display_id, order_number, source, order_type, status, payment_status,
  item_count, subtotal, tax_total, discount_total, grand_total, is_cart, is_unpaid,
  completed_at, created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (order_id) DO UPDATE SET
  display_id = EXCLUDED.display_id, tenant_id = EXCLUDED.tenant_id,
  tenant_display_id = EXCLUDED.tenant_display_id, branch_id = EXCLUDED.branch_id,
  customer_id = EXCLUDED.customer_id, customer_display_id = EXCLUDED.customer_display_id,
  order_number = EXCLUDED.order_number, source = EXCLUDED.source,
  order_type = EXCLUDED.order_type, status = EXCLUDED.status,
  payment_status = EXCLUDED.payment_status, item_count = EXCLUDED.item_count,
  subtotal = EXCLUDED.subtotal, tax_total = EXCLUDED.tax_total,
  discount_total = EXCLUDED.discount_total, grand_total = EXCLUDED.grand_total,
  is_cart = EXCLUDED.is_cart, is_unpaid = EXCLUDED.is_unpaid,
  completed_at = EXCLUDED.completed_at, created_at = EXCLUDED.created_at,
  updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

PAYMENT_SQL = """
INSERT INTO fact_payments (
  payment_id, display_id, tenant_id, tenant_display_id, order_id, order_display_id,
  customer_id, amount, refunded_amount, currency, method, provider, status,
  created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (payment_id) DO UPDATE SET
  display_id = EXCLUDED.display_id, tenant_id = EXCLUDED.tenant_id,
  tenant_display_id = EXCLUDED.tenant_display_id, order_id = EXCLUDED.order_id,
  order_display_id = EXCLUDED.order_display_id, customer_id = EXCLUDED.customer_id,
  amount = EXCLUDED.amount, refunded_amount = EXCLUDED.refunded_amount,
  currency = EXCLUDED.currency, method = EXCLUDED.method, provider = EXCLUDED.provider,
  status = EXCLUDED.status, created_at = EXCLUDED.created_at,
  updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

MONGO_DOC_SQL = """
INSERT INTO mongo_docs (
  collection_name, document_id, display_id, tenant_id, tenant_display_id,
  created_at, updated_at, doc, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (collection_name, document_id) DO UPDATE SET
  display_id = EXCLUDED.display_id, tenant_id = EXCLUDED.tenant_id,
  tenant_display_id = EXCLUDED.tenant_display_id, created_at = EXCLUDED.created_at,
  updated_at = EXCLUDED.updated_at, doc = EXCLUDED.doc, loaded_at = now()
"""


def load_lookups(db) -> Lookups:
    lookups = Lookups()
    specs = {
        "tenants": ("slug", "name"),
        "customers": ("customerCode", "name"),
        "orders": ("orderNumber",),
        "invoices": ("invoiceNumber", "number"),
        "products": ("sku", "name"),
        "branches": ("code", "name"),
        "users": ("email", "firstName"),
        "employees": ("employeeCode", "code", "name"),
        "vendors": ("code", "name"),
    }
    for coll_name, fields in specs.items():
        if coll_name not in db.list_collection_names():
            continue
        projection = {field: 1 for field in fields}
        for doc in db[coll_name].find({}, projection).batch_size(1000):
            document_id = str(doc["_id"])
            lookups.maps[coll_name][document_id] = pick_display_id(doc, document_id)
    print(
        "lookups · "
        + " · ".join(f"{name}={len(items)}" for name, items in lookups.maps.items() if items)
    )
    return lookups


def sync_collection(wh: Warehouse, coll, name: str, mapper, sql: str) -> datetime | None:
    last = wh.get_watermark(name)
    query = {**not_deleted(), **watermark_filter(last)} if name != "sales_leads" else watermark_filter(last)
    if name == "sales_leads":
        query = watermark_filter(last)
    cursor = coll.find(query).batch_size(500)
    rows: list[tuple[Any, ...]] = []
    extra_lines: list[tuple[Any, ...]] = []
    order_ids: list[str] = []
    newest: datetime | None = last
    count = 0
    for doc in cursor:
        mapped = mapper(doc)
        if mapped is None:
            continue
        if name == "orders":
            row, lines = mapped
            rows.append(row)
            extra_lines.extend(lines)
            order_ids.append(row[0])
        else:
            rows.append(mapped)
        count += 1
        updated = as_dt(doc.get("updatedAt")) or as_dt(doc.get("createdAt"))
        if updated and (newest is None or updated > newest):
            newest = updated
        if len(rows) >= 500:
            flush(wh, name, sql, rows, extra_lines, order_ids)
            rows, extra_lines, order_ids = [], [], []
    flush(wh, name, sql, rows, extra_lines, order_ids)
    wh.set_watermark(name, newest, count)
    wh.commit()
    print(f"{name}: upserted {count}")
    return newest


def flush(
    wh: Warehouse,
    name: str,
    sql: str,
    rows: list[tuple[Any, ...]],
    extra_lines: list[tuple[Any, ...]],
    order_ids: list[str],
) -> None:
    if name == "orders":
        wh.upsert(sql, rows)
        wh.replace_order_lines(order_ids, extra_lines)
    else:
        wh.upsert(sql, rows)


def map_tenant(lookups: Lookups):
    def mapper(doc: dict[str, Any]) -> tuple[Any, ...]:
        meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
        addr = doc.get("address") if isinstance(doc.get("address"), dict) else {}
        tenant_id = oid(doc.get("_id")) or ""
        slug = text(doc.get("slug"))
        email = text(doc.get("email"))
        phone = text(doc.get("phone"))
        if not pii_full():
            email = email_domain(email)
            phone = mask_phone(phone)
        return (
            tenant_id,
            slug or tenant_id[:8],
            slug,
            doc.get("name"),
            doc.get("businessType"),
            doc.get("status"),
            doc.get("registrationStatus"),
            email,
            phone,
            address_part(addr, "city"),
            address_part(addr, "state"),
            address_part(addr, "country"),
            meta.get("trialMandateStatus"),
            meta.get("source") == "self_serve_register",
            as_dt(doc.get("createdAt")),
            as_dt(doc.get("updatedAt")),
        )

    return mapper


def map_customer(lookups: Lookups):
    def mapper(doc: dict[str, Any]) -> tuple[Any, ...]:
        addr = doc.get("address") if isinstance(doc.get("address"), dict) else {}
        customer_id = oid(doc.get("_id")) or ""
        tenant_id = oid(doc.get("tenantId"))
        code = text(doc.get("customerCode"))
        email = text(doc.get("email"))
        phone = text(doc.get("phone"))
        return (
            customer_id,
            code or customer_id[:8],
            tenant_id,
            lookups.tenant(tenant_id),
            code,
            doc.get("name"),
            phone if pii_full() else mask_phone(phone),
            mask_phone(phone),
            email if pii_full() else email_domain(email),
            email_domain(email),
            address_part(addr, "city"),
            address_part(addr, "state"),
            doc.get("computedSegment") or doc.get("manualSegment"),
            doc.get("status"),
            int(num(doc.get("totalOrders"))),
            num(doc.get("totalSpent")),
            as_dt(doc.get("firstOrderAt")),
            as_dt(doc.get("lastOrderAt")),
            as_dt(doc.get("lastActivityAt")),
            as_dt(doc.get("createdAt")),
            as_dt(doc.get("updatedAt")),
        )

    return mapper


def map_lead(_lookups: Lookups):
    def mapper(doc: dict[str, Any]) -> tuple[Any, ...]:
        lead_id = oid(doc.get("_id")) or ""
        email = text(doc.get("email"))
        phone = text(doc.get("phone"))
        message = text(doc.get("message"))
        return (
            lead_id,
            email or text(doc.get("name")) or lead_id[:8],
            doc.get("name"),
            email if pii_full() else email_domain(email),
            email_domain(email),
            phone if pii_full() else mask_phone(phone),
            mask_phone(phone),
            doc.get("companyName"),
            doc.get("customBusinessType") or doc.get("businessType"),
            doc.get("planSlug"),
            doc.get("status") or "open",
            message if pii_full() else None,
            bool(message),
            as_dt(doc.get("createdAt")),
            as_dt(doc.get("updatedAt")),
        )

    return mapper


def map_subscription(lookups: Lookups):
    def mapper(doc: dict[str, Any]) -> tuple[Any, ...]:
        sub_id = oid(doc.get("_id")) or ""
        tenant_id = oid(doc.get("tenantId"))
        tenant_display = lookups.tenant(tenant_id)
        plan = text(doc.get("planSlug")) or text(doc.get("planName"))
        display = " · ".join(part for part in (tenant_display, plan) if part) or sub_id[:8]
        return (
            sub_id,
            display,
            tenant_id,
            tenant_display,
            doc.get("planSlug"),
            doc.get("planName"),
            doc.get("status"),
            doc.get("billingCycle"),
            num(doc.get("amount")),
            doc.get("currency") or "INR",
            as_dt(doc.get("trialEndsAt")),
            as_dt(doc.get("currentPeriodEnd")),
            as_dt(doc.get("cancelledAt")),
            as_dt(doc.get("createdAt")),
            as_dt(doc.get("updatedAt")),
        )

    return mapper


def map_order(lookups: Lookups):
    def mapper(doc: dict[str, Any]) -> tuple[tuple[Any, ...], list[tuple[Any, ...]]]:
        status = str(doc.get("status") or "")
        pay = str(doc.get("paymentStatus") or "")
        items = doc.get("items") if isinstance(doc.get("items"), list) else []
        order_id = oid(doc.get("_id")) or ""
        tenant_id = oid(doc.get("tenantId"))
        tenant_display = lookups.tenant(tenant_id)
        customer_id = oid(doc.get("customerId"))
        order_number = text(doc.get("orderNumber"))
        created = as_dt(doc.get("createdAt"))
        lines: list[tuple[Any, ...]] = []
        for i, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            product_id = oid(item.get("productId"))
            product_name = text(item.get("name"))
            product_display = lookups.get("products", product_id) or product_name or (product_id[:8] if product_id else None)
            lines.append(
                (
                    order_id,
                    i,
                    f"{order_number or order_id[:8]}-{i}",
                    tenant_id,
                    tenant_display,
                    product_id,
                    product_display,
                    product_name,
                    num(item.get("quantity")),
                    num(item.get("unitPrice")),
                    num(item.get("total")),
                    created,
                )
            )
        row = (
            order_id,
            order_number or order_id[:8],
            tenant_id,
            tenant_display,
            oid(doc.get("branchId")),
            customer_id,
            lookups.get("customers", customer_id),
            order_number,
            doc.get("source"),
            doc.get("orderType"),
            status,
            pay,
            len(items),
            num(doc.get("subtotal")),
            num(doc.get("taxTotal")),
            num(doc.get("discountTotal")),
            num(doc.get("grandTotal")),
            status in CART_STATUSES,
            pay in UNPAID_STATUSES or status == "pending_payment",
            as_dt(doc.get("completedAt")),
            created,
            as_dt(doc.get("updatedAt")),
        )
        return row, lines

    return mapper


def map_payment(lookups: Lookups):
    def mapper(doc: dict[str, Any]) -> tuple[Any, ...]:
        payment_id = oid(doc.get("_id")) or ""
        tenant_id = oid(doc.get("tenantId"))
        order_id = oid(doc.get("orderId"))
        display = (
            text(doc.get("providerTransactionId"))
            or text(doc.get("method"))
            or payment_id[:8]
        )
        return (
            payment_id,
            display,
            tenant_id,
            lookups.tenant(tenant_id),
            order_id,
            lookups.get("orders", order_id),
            oid(doc.get("customerId")),
            num(doc.get("amount")),
            num(doc.get("refundedAmount")),
            doc.get("currency") or "INR",
            doc.get("method"),
            doc.get("provider"),
            doc.get("status"),
            as_dt(doc.get("createdAt")),
            as_dt(doc.get("updatedAt")),
        )

    return mapper


def sync_mongo_docs(wh: Warehouse, db, lookups: Lookups) -> None:
    names = sorted(name for name in db.list_collection_names() if not skip_collection(name))
    print(f"mongo_docs: {len(names)} collections")
    for name in names:
        last = wh.get_watermark(f"mongo:{name}")
        query = watermark_filter(last)
        cursor = db[name].find(query).batch_size(200)
        rows: list[tuple[Any, ...]] = []
        newest: datetime | None = last
        count = 0
        for doc in cursor:
            document_id = oid(doc.get("_id")) or ""
            payload = bson_to_json(doc, lookups)
            if not isinstance(payload, dict):
                payload = {"value": payload}
            payload["display_id"] = pick_display_id(doc, document_id)
            tenant_id = oid(doc.get("tenantId"))
            tenant_display = lookups.tenant(tenant_id)
            if tenant_display:
                payload["tenantId_display"] = tenant_display
            rows.append(
                (
                    name,
                    document_id,
                    payload.get("display_id"),
                    tenant_id,
                    tenant_display,
                    as_dt(doc.get("createdAt")),
                    as_dt(doc.get("updatedAt")),
                    Json(payload),
                )
            )
            count += 1
            updated = as_dt(doc.get("updatedAt")) or as_dt(doc.get("createdAt"))
            if updated and (newest is None or updated > newest):
                newest = updated
            if len(rows) >= 200:
                wh.upsert(MONGO_DOC_SQL, rows)
                rows = []
        if rows:
            wh.upsert(MONGO_DOC_SQL, rows)
        wh.ensure_raw_view(name)
        wh.set_watermark(f"mongo:{name}", newest, count)
        wh.commit()
        print(f"mongo:{name}: upserted {count}")


def run_once() -> None:
    mongo_uri = env("MONGODB_URI")
    warehouse_url = env("WAREHOUSE_URL")
    db_name = env("MONGODB_DB", "saasaurant")
    if not mongo_uri or not warehouse_url:
        raise SystemExit("MONGODB_URI and WAREHOUSE_URL are required")

    client = MongoClient(mongo_uri, read_preference=ReadPreference.SECONDARY_PREFERRED)
    db = client[db_name]
    wh = Warehouse(warehouse_url)
    started = datetime.now(timezone.utc)
    try:
        client.admin.command("ping")
        print(f"Mongo ping ok · db={db_name} · pii={env('PII_MODE', 'full') or 'full'}")
        wh.ensure_schema()
        lookups = load_lookups(db)
        sync_collection(wh, db["tenants"], "tenants", map_tenant(lookups), TENANT_SQL)
        sync_collection(wh, db["sales_leads"], "sales_leads", map_lead(lookups), LEAD_SQL)
        sync_collection(wh, db["subscriptions"], "subscriptions", map_subscription(lookups), SUB_SQL)
        sync_collection(wh, db["customers"], "customers", map_customer(lookups), CUSTOMER_SQL)
        sync_collection(wh, db["orders"], "orders", map_order(lookups), ORDER_SQL)
        sync_collection(wh, db["payments"], "payments", map_payment(lookups), PAYMENT_SQL)
        sync_mongo_docs(wh, db, lookups)
        print(f"done in {(datetime.now(timezone.utc) - started).total_seconds():.1f}s")
    finally:
        wh.close()
        client.close()


def main() -> None:
    once = env("ETL_ONCE", "0") in {"1", "true", "yes"}
    interval = int(env("ETL_INTERVAL_SECONDS", "3600") or "3600")
    while True:
        try:
            run_once()
        except Exception as exc:
            traceback.print_exc()
            print(f"ETL failed: {exc}")
            if once:
                raise
        if once:
            break
        print(f"sleeping {interval}s")
        time.sleep(interval)


if __name__ == "__main__":
    main()
