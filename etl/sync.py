"""Pull KhaataPOS Mongo collections into the Postgres warehouse."""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

import psycopg2
from psycopg2.extras import execute_batch
from pymongo import MongoClient
from pymongo.read_preferences import ReadPreference

CART_STATUSES = {"draft", "held"}
UNPAID_STATUSES = {"unpaid", "partial"}
OVERLAP = timedelta(minutes=5)


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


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


class Warehouse:
    def __init__(self, url: str) -> None:
        self.conn = psycopg2.connect(url)
        self.conn.autocommit = False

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
        with self.conn.cursor() as cur:
            execute_batch(cur, sql, rows, page_size=500)

    def replace_order_lines(self, order_ids: Iterable[str], rows: list[tuple[Any, ...]]) -> None:
        ids = list({oid for oid in order_ids if oid})
        with self.conn.cursor() as cur:
            if ids:
                cur.execute("DELETE FROM fact_order_lines WHERE order_id = ANY(%s)", (ids,))
            if rows:
                execute_batch(
                    cur,
                    """
                    INSERT INTO fact_order_lines (
                      order_id, line_no, tenant_id, product_id, product_name,
                      quantity, unit_price, line_total, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    rows,
                    page_size=500,
                )

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()


TENANT_SQL = """
INSERT INTO dim_tenant (
  tenant_id, slug, name, business_type, status, registration_status,
  city, state, country, trial_mandate_status, self_serve, created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (tenant_id) DO UPDATE SET
  slug = EXCLUDED.slug, name = EXCLUDED.name, business_type = EXCLUDED.business_type,
  status = EXCLUDED.status, registration_status = EXCLUDED.registration_status,
  city = EXCLUDED.city, state = EXCLUDED.state, country = EXCLUDED.country,
  trial_mandate_status = EXCLUDED.trial_mandate_status, self_serve = EXCLUDED.self_serve,
  created_at = EXCLUDED.created_at, updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

CUSTOMER_SQL = """
INSERT INTO dim_customer (
  customer_id, tenant_id, customer_code, name, phone_masked, email_domain,
  city, state, segment, status, total_orders, total_spent,
  first_order_at, last_order_at, last_activity_at, created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (customer_id) DO UPDATE SET
  tenant_id = EXCLUDED.tenant_id, customer_code = EXCLUDED.customer_code, name = EXCLUDED.name,
  phone_masked = EXCLUDED.phone_masked, email_domain = EXCLUDED.email_domain,
  city = EXCLUDED.city, state = EXCLUDED.state, segment = EXCLUDED.segment, status = EXCLUDED.status,
  total_orders = EXCLUDED.total_orders, total_spent = EXCLUDED.total_spent,
  first_order_at = EXCLUDED.first_order_at, last_order_at = EXCLUDED.last_order_at,
  last_activity_at = EXCLUDED.last_activity_at, created_at = EXCLUDED.created_at,
  updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

LEAD_SQL = """
INSERT INTO fact_leads (
  lead_id, name, email_domain, phone_masked, company_name, business_type, plan_slug,
  status, message_present, created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (lead_id) DO UPDATE SET
  name = EXCLUDED.name, email_domain = EXCLUDED.email_domain, phone_masked = EXCLUDED.phone_masked,
  company_name = EXCLUDED.company_name, business_type = EXCLUDED.business_type,
  plan_slug = EXCLUDED.plan_slug, status = EXCLUDED.status, message_present = EXCLUDED.message_present,
  created_at = EXCLUDED.created_at, updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

SUB_SQL = """
INSERT INTO fact_subscriptions (
  subscription_id, tenant_id, plan_slug, plan_name, status, billing_cycle, amount, currency,
  trial_ends_at, current_period_end, cancelled_at, created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (subscription_id) DO UPDATE SET
  tenant_id = EXCLUDED.tenant_id, plan_slug = EXCLUDED.plan_slug, plan_name = EXCLUDED.plan_name,
  status = EXCLUDED.status, billing_cycle = EXCLUDED.billing_cycle, amount = EXCLUDED.amount,
  currency = EXCLUDED.currency, trial_ends_at = EXCLUDED.trial_ends_at,
  current_period_end = EXCLUDED.current_period_end, cancelled_at = EXCLUDED.cancelled_at,
  created_at = EXCLUDED.created_at, updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

ORDER_SQL = """
INSERT INTO fact_orders (
  order_id, tenant_id, branch_id, customer_id, order_number, source, order_type, status,
  payment_status, item_count, subtotal, tax_total, discount_total, grand_total,
  is_cart, is_unpaid, completed_at, created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (order_id) DO UPDATE SET
  tenant_id = EXCLUDED.tenant_id, branch_id = EXCLUDED.branch_id, customer_id = EXCLUDED.customer_id,
  order_number = EXCLUDED.order_number, source = EXCLUDED.source, order_type = EXCLUDED.order_type,
  status = EXCLUDED.status, payment_status = EXCLUDED.payment_status, item_count = EXCLUDED.item_count,
  subtotal = EXCLUDED.subtotal, tax_total = EXCLUDED.tax_total, discount_total = EXCLUDED.discount_total,
  grand_total = EXCLUDED.grand_total, is_cart = EXCLUDED.is_cart, is_unpaid = EXCLUDED.is_unpaid,
  completed_at = EXCLUDED.completed_at, created_at = EXCLUDED.created_at,
  updated_at = EXCLUDED.updated_at, loaded_at = now()
"""

PAYMENT_SQL = """
INSERT INTO fact_payments (
  payment_id, tenant_id, order_id, customer_id, amount, refunded_amount, currency, method,
  provider, status, created_at, updated_at, loaded_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
ON CONFLICT (payment_id) DO UPDATE SET
  tenant_id = EXCLUDED.tenant_id, order_id = EXCLUDED.order_id, customer_id = EXCLUDED.customer_id,
  amount = EXCLUDED.amount, refunded_amount = EXCLUDED.refunded_amount, currency = EXCLUDED.currency,
  method = EXCLUDED.method, provider = EXCLUDED.provider, status = EXCLUDED.status,
  created_at = EXCLUDED.created_at, updated_at = EXCLUDED.updated_at, loaded_at = now()
"""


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


def map_tenant(doc: dict[str, Any]) -> tuple[Any, ...]:
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    addr = doc.get("address") if isinstance(doc.get("address"), dict) else {}
    return (
        oid(doc.get("_id")),
        doc.get("slug"),
        doc.get("name"),
        doc.get("businessType"),
        doc.get("status"),
        doc.get("registrationStatus"),
        address_part(addr, "city"),
        address_part(addr, "state"),
        address_part(addr, "country"),
        meta.get("trialMandateStatus"),
        meta.get("source") == "self_serve_register",
        as_dt(doc.get("createdAt")),
        as_dt(doc.get("updatedAt")),
    )


def map_customer(doc: dict[str, Any]) -> tuple[Any, ...]:
    addr = doc.get("address") if isinstance(doc.get("address"), dict) else {}
    return (
        oid(doc.get("_id")),
        oid(doc.get("tenantId")),
        doc.get("customerCode"),
        doc.get("name"),
        mask_phone(doc.get("phone")),
        email_domain(doc.get("email")),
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


def map_lead(doc: dict[str, Any]) -> tuple[Any, ...]:
    return (
        oid(doc.get("_id")),
        doc.get("name"),
        email_domain(doc.get("email")),
        mask_phone(doc.get("phone")),
        doc.get("companyName"),
        doc.get("customBusinessType") or doc.get("businessType"),
        doc.get("planSlug"),
        doc.get("status") or "open",
        bool(doc.get("message")),
        as_dt(doc.get("createdAt")),
        as_dt(doc.get("updatedAt")),
    )


def map_subscription(doc: dict[str, Any]) -> tuple[Any, ...]:
    return (
        oid(doc.get("_id")),
        oid(doc.get("tenantId")),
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


def map_order(doc: dict[str, Any]) -> tuple[tuple[Any, ...], list[tuple[Any, ...]]]:
    status = str(doc.get("status") or "")
    pay = str(doc.get("paymentStatus") or "")
    items = doc.get("items") if isinstance(doc.get("items"), list) else []
    order_id = oid(doc["_id"]) or ""
    tenant_id = oid(doc.get("tenantId"))
    created = as_dt(doc.get("createdAt"))
    lines: list[tuple[Any, ...]] = []
    for i, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        lines.append(
            (
                order_id,
                i,
                tenant_id,
                oid(item.get("productId")),
                item.get("name"),
                num(item.get("quantity")),
                num(item.get("unitPrice")),
                num(item.get("total")),
                created,
            )
        )
    row = (
        order_id,
        tenant_id,
        oid(doc.get("branchId")),
        oid(doc.get("customerId")),
        doc.get("orderNumber"),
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


def map_payment(doc: dict[str, Any]) -> tuple[Any, ...]:
    return (
        oid(doc.get("_id")),
        oid(doc.get("tenantId")),
        oid(doc.get("orderId")),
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
        print(f"Mongo ping ok · db={db_name}")
        sync_collection(wh, db["tenants"], "tenants", map_tenant, TENANT_SQL)
        sync_collection(wh, db["sales_leads"], "sales_leads", map_lead, LEAD_SQL)
        sync_collection(wh, db["subscriptions"], "subscriptions", map_subscription, SUB_SQL)
        sync_collection(wh, db["customers"], "customers", map_customer, CUSTOMER_SQL)
        sync_collection(wh, db["orders"], "orders", map_order, ORDER_SQL)
        sync_collection(wh, db["payments"], "payments", map_payment, PAYMENT_SQL)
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
            print(f"ETL failed: {exc}")
            if once:
                raise
        if once:
            break
        print(f"sleeping {interval}s")
        time.sleep(interval)


if __name__ == "__main__":
    main()
