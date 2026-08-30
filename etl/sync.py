"""Pull KhaataPOS Mongo collections into the Postgres warehouse."""

from __future__ import annotations

import json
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
from psycopg2 import sql as pgsql
from psycopg2.extras import Json
from pymongo import MongoClient
from pymongo.read_preferences import ReadPreference

from clickhouse_wh import ClickHouseWarehouse, ch_dt, s, u8, ver_of
from curated import should_sync_collection, skip_collection
from transform import (
    entity_display_column,
    entity_id_column,
    resolve_business_display_id,
    singularize,
    to_analytics_row,
)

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


def pick_display_id(doc: dict[str, Any], entity_id: str, collection: str = "") -> str:
    if collection:
        return resolve_business_display_id(doc, entity_id, collection)
    for key in ("display_id", "displayId"):
        value = doc.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    for key in DISPLAY_FIELDS:
        value = doc.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    first = text(doc.get("firstName"))
    last = text(doc.get("lastName"))
    if first:
        return f"{first} {last or ''}".strip()
    return entity_id[:8] if entity_id else ""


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
            cur.execute(
                """
                SELECT EXISTS (
                  SELECT 1 FROM information_schema.tables
                  WHERE table_schema = 'public' AND table_name = 'mongo_docs'
                )
                """
            )
            if cur.fetchone()[0]:
                cur.execute("SELECT DISTINCT collection_name FROM public.mongo_docs")
                names = [row[0] for row in cur.fetchall() if row[0] and SAFE_IDENT.match(row[0])]
                for name in names:
                    self._create_row_table(cur, name)
                    cur.execute(
                        pgsql.SQL(
                            """
                            INSERT INTO {}.{} (
                              document_id, display_id, tenant_id, tenant_display_id,
                              created_at, updated_at, doc, loaded_at
                            )
                            SELECT document_id, display_id, tenant_id, tenant_display_id,
                                   created_at, updated_at, doc, loaded_at
                            FROM public.mongo_docs
                            WHERE collection_name = %s
                            ON CONFLICT (document_id) DO NOTHING
                            """
                        ).format(pgsql.Identifier("row_data"), pgsql.Identifier(name)),
                        (name,),
                    )
                print(f"migrated public.mongo_docs → row_data ({len(names)} tables)")
            cur.execute("SELECT 1 FROM ops.etl_watermarks WHERE collection_name = %s", ("schema:v4",))
            if not cur.fetchone():
                cur.execute(
                    """
                    DELETE FROM ops.etl_watermarks
                    WHERE collection_name LIKE 'mongo:%'
                    """
                )
                cur.execute(
                    """
                    INSERT INTO ops.etl_watermarks (collection_name, last_updated_at, last_run_at, rows_upserted)
                    VALUES ('schema:v4', now(), now(), 0)
                    """
                )
                print("reset mongo:* watermarks for flattened column resync (schema:v4)")
            cur.execute("SELECT 1 FROM ops.etl_watermarks WHERE collection_name = %s", ("schema:v3",))
            if not cur.fetchone():
                cur.execute(
                    """
                    DELETE FROM ops.etl_watermarks
                    WHERE collection_name = ANY(%s)
                    """,
                    (
                        [
                            "tenants",
                            "sales_leads",
                            "subscriptions",
                            "customers",
                            "orders",
                            "payments",
                        ],
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO ops.etl_watermarks (collection_name, last_updated_at, last_run_at, rows_upserted)
                    VALUES ('schema:v3', now(), now(), 0)
                    """
                )
                print("reset watermarks for ClickHouse / row_data backfill")
        self.conn.commit()
        print("postgres row_data schema ensured")

    def _create_row_table(self, cur, name: str) -> None:
        cur.execute(
            pgsql.SQL(
                """
                CREATE TABLE IF NOT EXISTS {}.{} (
                  document_id text PRIMARY KEY,
                  display_id text,
                  tenant_id text,
                  tenant_display_id text,
                  created_at timestamptz,
                  updated_at timestamptz,
                  doc jsonb NOT NULL,
                  loaded_at timestamptz NOT NULL DEFAULT now()
                )
                """
            ).format(pgsql.Identifier("row_data"), pgsql.Identifier(name))
        )
        cur.execute(
            pgsql.SQL("CREATE INDEX IF NOT EXISTS {} ON {}.{} (tenant_display_id)").format(
                pgsql.Identifier(f"{name}_tenant_idx"),
                pgsql.Identifier("row_data"),
                pgsql.Identifier(name),
            )
        )
        cur.execute(
            pgsql.SQL("CREATE INDEX IF NOT EXISTS {} ON {}.{} (updated_at)").format(
                pgsql.Identifier(f"{name}_updated_idx"),
                pgsql.Identifier("row_data"),
                pgsql.Identifier(name),
            )
        )

    def get_watermark(self, name: str) -> datetime | None:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT last_updated_at FROM ops.etl_watermarks WHERE collection_name = %s",
                (name,),
            )
            row = cur.fetchone()
            return row[0] if row else None

    def set_watermark(self, name: str, last: datetime | None, rows: int) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO ops.etl_watermarks (collection_name, last_updated_at, last_run_at, rows_upserted)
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

    def upsert_row_docs(self, collection: str, rows: list[tuple[Any, ...]]) -> None:
        if not rows or not SAFE_IDENT.match(collection):
            return
        with self.conn.cursor() as cur:
            self._create_row_table(cur, collection)
            stmt = pgsql.SQL(
                """
                INSERT INTO {}.{} (
                  document_id, display_id, tenant_id, tenant_display_id,
                  created_at, updated_at, doc, loaded_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (document_id) DO UPDATE SET
                  display_id = EXCLUDED.display_id,
                  tenant_id = EXCLUDED.tenant_id,
                  tenant_display_id = EXCLUDED.tenant_display_id,
                  created_at = EXCLUDED.created_at,
                  updated_at = EXCLUDED.updated_at,
                  doc = EXCLUDED.doc,
                  loaded_at = now()
                """
            ).format(pgsql.Identifier("row_data"), pgsql.Identifier(collection))
            for row in rows:
                cur.execute(stmt, row)

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()


def nstr(value: Any) -> str:
    return "" if value is None else str(value)


def nnum(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def stamp_row(row: list[Any], updated: datetime | None) -> list[Any]:
    loaded = datetime.now(timezone.utc)
    return row + [loaded, ver_of(updated, loaded)]


TENANT_COLS = [
    "tenant_id", "display_id", "slug", "name", "business_type", "status",
    "registration_status", "email", "phone", "city", "state", "country",
    "trial_mandate_status", "self_serve", "created_at", "updated_at", "loaded_at", "ver",
]
CUSTOMER_COLS = [
    "customer_id", "display_id", "tenant_id", "tenant_display_id", "customer_code", "name",
    "phone", "phone_masked", "email", "email_domain", "city", "state", "segment", "status",
    "total_orders", "total_spent", "first_order_at", "last_order_at", "last_activity_at",
    "created_at", "updated_at", "loaded_at", "ver",
]
LEAD_COLS = [
    "lead_id", "display_id", "name", "email", "email_domain", "phone", "phone_masked",
    "company_name", "business_type", "plan_slug", "status", "message", "message_present",
    "source", "last_step", "last_step_label", "converted",
    "created_at", "updated_at", "loaded_at", "ver",
]
SUB_COLS = [
    "subscription_id", "display_id", "tenant_id", "tenant_display_id", "plan_slug", "plan_name",
    "status", "billing_cycle", "amount", "currency", "trial_ends_at", "current_period_end",
    "cancelled_at", "created_at", "updated_at", "loaded_at", "ver",
]
ORDER_COLS = [
    "order_id", "display_id", "tenant_id", "tenant_display_id", "branch_id", "customer_id",
    "customer_display_id", "order_number", "source", "order_type", "status", "payment_status",
    "item_count", "subtotal", "tax_total", "discount_total", "grand_total", "is_cart", "is_unpaid",
    "completed_at", "created_at", "updated_at", "loaded_at", "ver",
]
LINE_COLS = [
    "order_id", "line_no", "display_id", "tenant_id", "tenant_display_id", "product_id",
    "product_display_id", "product_name", "quantity", "unit_price", "line_total",
    "created_at", "loaded_at", "ver",
]
PAYMENT_COLS = [
    "payment_id", "display_id", "tenant_id", "tenant_display_id", "order_id", "order_display_id",
    "customer_id", "amount", "refunded_amount", "currency", "method", "provider", "status",
    "created_at", "updated_at", "loaded_at", "ver",
]
BRANCH_COLS = [
    "branch_id", "display_id", "tenant_id", "tenant_display_id", "code", "name", "type",
    "email", "phone", "city", "state", "is_active", "created_at", "updated_at", "loaded_at", "ver",
]
PRODUCT_COLS = [
    "product_id", "display_id", "tenant_id", "tenant_display_id", "sku", "name", "slug",
    "type", "unit", "price", "currency", "is_active", "created_at", "updated_at", "loaded_at", "ver",
]
USER_COLS = [
    "user_id", "display_id", "tenant_id", "tenant_display_id", "email", "phone",
    "first_name", "last_name", "realm", "status", "created_at", "updated_at", "loaded_at", "ver",
]
EMPLOYEE_COLS = [
    "employee_id", "display_id", "tenant_id", "tenant_display_id", "employee_code",
    "first_name", "last_name", "email", "phone", "status", "created_at", "updated_at", "loaded_at", "ver",
]
VENDOR_COLS = [
    "vendor_id", "display_id", "tenant_id", "tenant_display_id", "name", "email", "phone",
    "gst_number", "is_active", "created_at", "updated_at", "loaded_at", "ver",
]
INVOICE_COLS = [
    "invoice_id", "display_id", "tenant_id", "tenant_display_id", "order_id", "customer_id",
    "customer_display_id", "invoice_number", "type", "status", "currency", "amount_due",
    "amount_paid", "created_at", "updated_at", "loaded_at", "ver",
]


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
            lookups.maps[coll_name][document_id] = pick_display_id(doc, document_id, coll_name)
    print(
        "lookups · "
        + " · ".join(f"{name}={len(items)}" for name, items in lookups.maps.items() if items)
    )
    return lookups


def sync_collection(wh: Warehouse, ch: ClickHouseWarehouse, coll, name: str, mapper) -> None:
    last = wh.get_watermark(name)
    query = watermark_filter(last)
    if name != "sales_leads":
        query = {**not_deleted(), **query}
    cursor = coll.find(query).batch_size(500)
    rows: list[tuple[Any, ...]] = []
    extra_lines: list[tuple[Any, ...]] = []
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
        else:
            rows.append(mapped)
        count += 1
        updated = as_dt(doc.get("updatedAt")) or as_dt(doc.get("createdAt"))
        if updated and (newest is None or updated > newest):
            newest = updated
        if len(rows) >= 500:
            flush_typed(ch, name, rows, extra_lines)
            rows, extra_lines = [], []
    flush_typed(ch, name, rows, extra_lines)
    wh.set_watermark(name, newest, count)
    wh.commit()
    print(f"{name}: upserted {count}")


def flush_typed(
    ch: ClickHouseWarehouse,
    name: str,
    rows: list[tuple[Any, ...]],
    extra_lines: list[tuple[Any, ...]],
) -> None:
    if not rows:
        return
    if name == "tenants":
        ch.insert_typed(
            "dim_tenant",
            TENANT_COLS,
            [
                stamp_row(
                    [
                        nstr(r[0]), nstr(r[1]), nstr(r[2]), nstr(r[3]), nstr(r[4]), nstr(r[5]),
                        nstr(r[6]), nstr(r[7]), nstr(r[8]), nstr(r[9]), nstr(r[10]), nstr(r[11]),
                        nstr(r[12]), u8(r[13]), ch_dt(r[14]), ch_dt(r[15]),
                    ],
                    ch_dt(r[15]),
                )
                for r in rows
            ],
        )
    elif name == "customers":
        ch.insert_typed(
            "dim_customer",
            CUSTOMER_COLS,
            [
                stamp_row(
                    [
                        nstr(r[0]), nstr(r[1]), nstr(r[2]), nstr(r[3]), nstr(r[4]), nstr(r[5]),
                        nstr(r[6]), nstr(r[7]), nstr(r[8]), nstr(r[9]), nstr(r[10]), nstr(r[11]),
                        nstr(r[12]), nstr(r[13]), int(r[14] or 0), nnum(r[15]),
                        ch_dt(r[16]), ch_dt(r[17]), ch_dt(r[18]), ch_dt(r[19]), ch_dt(r[20]),
                    ],
                    ch_dt(r[20]),
                )
                for r in rows
            ],
        )
    elif name == "sales_leads":
        ch.insert_typed(
            "fact_leads",
            LEAD_COLS,
            [
                stamp_row(
                    [
                        nstr(r[0]), nstr(r[1]), nstr(r[2]), nstr(r[3]), nstr(r[4]), nstr(r[5]),
                        nstr(r[6]), nstr(r[7]), nstr(r[8]), nstr(r[9]), nstr(r[10]), nstr(r[11]),
                        u8(r[12]), nstr(r[13]), int(r[14] if r[14] is not None else -1),
                        nstr(r[15]), u8(r[16]), ch_dt(r[17]), ch_dt(r[18]),
                    ],
                    ch_dt(r[18]),
                )
                for r in rows
            ],
        )
    elif name == "subscriptions":
        ch.insert_typed(
            "fact_subscriptions",
            SUB_COLS,
            [
                stamp_row(
                    [
                        nstr(r[0]), nstr(r[1]), nstr(r[2]), nstr(r[3]), nstr(r[4]), nstr(r[5]),
                        nstr(r[6]), nstr(r[7]), nnum(r[8]), nstr(r[9]), ch_dt(r[10]),
                        ch_dt(r[11]), ch_dt(r[12]), ch_dt(r[13]), ch_dt(r[14]),
                    ],
                    ch_dt(r[14]),
                )
                for r in rows
            ],
        )
    elif name == "orders":
        ch.insert_typed(
            "fact_orders",
            ORDER_COLS,
            [
                stamp_row(
                    [
                        nstr(r[0]), nstr(r[1]), nstr(r[2]), nstr(r[3]), nstr(r[4]), nstr(r[5]),
                        nstr(r[6]), nstr(r[7]), nstr(r[8]), nstr(r[9]), nstr(r[10]), nstr(r[11]),
                        int(r[12] or 0), nnum(r[13]), nnum(r[14]), nnum(r[15]), nnum(r[16]),
                        u8(r[17]), u8(r[18]), ch_dt(r[19]), ch_dt(r[20]), ch_dt(r[21]),
                    ],
                    ch_dt(r[21]),
                )
                for r in rows
            ],
        )
        if extra_lines:
            ch.insert_typed(
                "fact_order_lines",
                LINE_COLS,
                [
                    stamp_row(
                        [
                            nstr(r[0]), int(r[1]), nstr(r[2]), nstr(r[3]), nstr(r[4]), nstr(r[5]),
                            nstr(r[6]), nstr(r[7]), nnum(r[8]), nnum(r[9]), nnum(r[10]), ch_dt(r[11]),
                        ],
                        ch_dt(r[11]),
                    )
                    for r in extra_lines
                ],
            )
    elif name == "payments":
        ch.insert_typed(
            "fact_payments",
            PAYMENT_COLS,
            [
                stamp_row(
                    [
                        nstr(r[0]), nstr(r[1]), nstr(r[2]), nstr(r[3]), nstr(r[4]), nstr(r[5]),
                        nstr(r[6]), nnum(r[7]), nnum(r[8]), nstr(r[9]), nstr(r[10]), nstr(r[11]),
                        nstr(r[12]), ch_dt(r[13]), ch_dt(r[14]),
                    ],
                    ch_dt(r[14]),
                )
                for r in rows
            ],
        )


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
        last_step = doc.get("lastStep")
        converted = bool(doc.get("convertedAt"))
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
            text(doc.get("source")) or "contact",
            int(last_step) if last_step is not None else -1,
            text(doc.get("lastStepLabel")),
            converted,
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


def extra_typed(ch: ClickHouseWarehouse, name: str, doc: dict[str, Any], lookups: Lookups) -> None:
    tenant_id = oid(doc.get("tenantId"))
    tenant_display = lookups.tenant(tenant_id)
    updated = as_dt(doc.get("updatedAt"))
    document_id = oid(doc.get("_id")) or ""
    if name == "branches":
        addr = doc.get("address") if isinstance(doc.get("address"), dict) else {}
        code = text(doc.get("code"))
        ch.insert_typed(
            "dim_branch",
            BRANCH_COLS,
            [
                stamp_row(
                    [
                        document_id,
                        code or document_id[:8],
                        nstr(tenant_id),
                        nstr(tenant_display),
                        nstr(code),
                        nstr(doc.get("name")),
                        nstr(doc.get("type")),
                        nstr(doc.get("email")),
                        nstr(doc.get("phone")),
                        nstr(address_part(addr, "city")),
                        nstr(address_part(addr, "state")),
                        u8(doc.get("isActive", True)),
                        as_dt(doc.get("createdAt")),
                        updated,
                    ],
                    updated,
                )
            ],
        )
    elif name == "products":
        price = doc.get("price") if isinstance(doc.get("price"), dict) else {}
        sku = text(doc.get("sku"))
        ch.insert_typed(
            "dim_product",
            PRODUCT_COLS,
            [
                stamp_row(
                    [
                        document_id,
                        sku or text(doc.get("name")) or document_id[:8],
                        nstr(tenant_id),
                        nstr(tenant_display),
                        nstr(sku),
                        nstr(doc.get("name")),
                        nstr(doc.get("slug")),
                        nstr(doc.get("type")),
                        nstr(doc.get("unit")),
                        nnum(price.get("amount") if isinstance(price, dict) else doc.get("price")),
                        nstr((price.get("currency") if isinstance(price, dict) else None) or "INR"),
                        u8(doc.get("isActive", True)),
                        as_dt(doc.get("createdAt")),
                        updated,
                    ],
                    updated,
                )
            ],
        )
    elif name == "users":
        email = text(doc.get("email"))
        ch.insert_typed(
            "dim_user",
            USER_COLS,
            [
                stamp_row(
                    [
                        document_id,
                        email or document_id[:8],
                        nstr(tenant_id),
                        nstr(tenant_display),
                        nstr(email),
                        nstr(doc.get("phone")),
                        nstr(doc.get("firstName")),
                        nstr(doc.get("lastName")),
                        nstr(doc.get("realm")),
                        nstr(doc.get("status")),
                        as_dt(doc.get("createdAt")),
                        updated,
                    ],
                    updated,
                )
            ],
        )
    elif name == "employees":
        contact = doc.get("contact") if isinstance(doc.get("contact"), dict) else {}
        code = text(doc.get("employeeCode"))
        ch.insert_typed(
            "dim_employee",
            EMPLOYEE_COLS,
            [
                stamp_row(
                    [
                        document_id,
                        code or document_id[:8],
                        nstr(tenant_id),
                        nstr(tenant_display),
                        nstr(code),
                        nstr(doc.get("firstName")),
                        nstr(doc.get("lastName")),
                        nstr(contact.get("email")),
                        nstr(contact.get("phone")),
                        nstr(doc.get("status")),
                        as_dt(doc.get("createdAt")),
                        updated,
                    ],
                    updated,
                )
            ],
        )
    elif name == "vendors":
        ch.insert_typed(
            "dim_vendor",
            VENDOR_COLS,
            [
                stamp_row(
                    [
                        document_id,
                        text(doc.get("name")) or document_id[:8],
                        nstr(tenant_id),
                        nstr(tenant_display),
                        nstr(doc.get("name")),
                        nstr(doc.get("email")),
                        nstr(doc.get("phone")),
                        nstr(doc.get("gstNumber")),
                        u8(doc.get("isActive", True)),
                        as_dt(doc.get("createdAt")),
                        updated,
                    ],
                    updated,
                )
            ],
        )
    elif name == "invoices":
        number = text(doc.get("invoiceNumber"))
        customer_id = oid(doc.get("customerId"))
        ch.insert_typed(
            "fact_invoices",
            INVOICE_COLS,
            [
                stamp_row(
                    [
                        document_id,
                        number or document_id[:8],
                        nstr(tenant_id),
                        nstr(tenant_display),
                        nstr(oid(doc.get("orderId"))),
                        nstr(customer_id),
                        nstr(lookups.get("customers", customer_id)),
                        nstr(number),
                        nstr(doc.get("type")),
                        nstr(doc.get("status")),
                        nstr(doc.get("currency") or "INR"),
                        nnum(doc.get("amountDue")),
                        nnum(doc.get("amountPaid")),
                        as_dt(doc.get("createdAt")),
                        updated,
                    ],
                    updated,
                )
            ],
        )


def sync_typed_extras(wh: Warehouse, ch: ClickHouseWarehouse, db, lookups: Lookups) -> None:
    extras = ("branches", "products", "users", "employees", "vendors", "invoices")
    for name in extras:
        if name not in db.list_collection_names():
            continue
        last = wh.get_watermark(name)
        query = {**not_deleted(), **watermark_filter(last)}
        cursor = db[name].find(query).batch_size(500)
        newest: datetime | None = last
        count = 0
        for doc in cursor:
            extra_typed(ch, name, doc, lookups)
            count += 1
            updated = as_dt(doc.get("updatedAt")) or as_dt(doc.get("createdAt"))
            if updated and (newest is None or updated > newest):
                newest = updated
        wh.set_watermark(name, newest, count)
        wh.commit()
        print(f"{name}: typed dim/fact upserted {count}")


def flat_fields(flat: dict[str, Any], collection: str) -> dict[str, Any]:
    id_col = entity_id_column(collection)
    display_col = entity_display_column(collection)
    skip = {
        id_col,
        display_col,
        "source_mongo_id",
        "_id",
        "id",
        "display_id",
        "displayid",
        "document_id",
        "doc",
        "tenant_id",
        "tenant_display_id",
        "created_at",
        "updated_at",
    }
    return {key: value for key, value in flat.items() if key not in skip}


def sync_flat_collections(wh: Warehouse, ch: ClickHouseWarehouse, db, lookups: Lookups) -> None:
    names = sorted(name for name in db.list_collection_names() if should_sync_collection(name))
    print(f"flattened clickhouse collections: {len(names)}")
    for name in names:
        last = wh.get_watermark(f"mongo:{name}")
        query = watermark_filter(last)
        if name != "sales_leads":
            query = {**not_deleted(), **query}
        cursor = db[name].find(query).batch_size(200)
        pg_rows: list[tuple[Any, ...]] = []
        ch_rows: list[dict[str, Any]] = []
        newest: datetime | None = last
        count = 0
        loaded = datetime.now(timezone.utc)
        id_col = entity_id_column(name)
        display_col = entity_display_column(name)
        for doc in cursor:
            flat = to_analytics_row(doc, collection=name, enable_pii_filter=True)
            entity_id = str(flat.get(id_col) or oid(doc.get("_id")) or "")
            display = resolve_business_display_id(doc, entity_id, name)
            tenant_id = str(flat.get("tenant_id") or oid(doc.get("tenantId")) or "")
            tenant_display = lookups.tenant(tenant_id) or ""
            created = ch_dt(flat.get("created_at")) or as_dt(doc.get("createdAt"))
            updated = ch_dt(flat.get("updated_at")) or as_dt(doc.get("updatedAt"))
            payload = flat_fields(flat, name)
            if tenant_display:
                payload["tenant_display_id"] = tenant_display
            pg_rows.append(
                (
                    entity_id,
                    display,
                    tenant_id or None,
                    tenant_display or None,
                    created,
                    updated,
                    Json(payload),
                )
            )
            ch_rows.append(
                {
                    id_col: entity_id,
                    display_col: display,
                    "tenant_id": tenant_id,
                    "tenant_display_id": tenant_display,
                    "created_at": created,
                    "updated_at": updated,
                    "loaded_at": loaded,
                    "ver": ver_of(updated, loaded),
                    "fields": payload,
                }
            )
            count += 1
            watermarked = updated or created
            if watermarked and (newest is None or watermarked > newest):
                newest = watermarked
            if len(pg_rows) >= 200:
                wh.upsert_row_docs(name, pg_rows)
                ch.insert_collection(name, ch_rows)
                pg_rows, ch_rows = [], []
        if pg_rows:
            wh.upsert_row_docs(name, pg_rows)
            ch.insert_collection(name, ch_rows)
        wh.set_watermark(f"mongo:{name}", newest, count)
        wh.commit()
        print(f"flat:{name}: upserted {count}")


def run_once() -> None:
    mongo_uri = env("MONGODB_URI")
    warehouse_url = env("WAREHOUSE_URL")
    db_name = env("MONGODB_DB", "saasaurant")
    if not mongo_uri or not warehouse_url:
        raise SystemExit("MONGODB_URI and WAREHOUSE_URL are required")

    client = MongoClient(mongo_uri, read_preference=ReadPreference.SECONDARY_PREFERRED)
    db = client[db_name]
    wh = Warehouse(warehouse_url)
    ch = ClickHouseWarehouse(
        host=env("CLICKHOUSE_HOST", "clickhouse"),
        user=env("CLICKHOUSE_USER", "analytics"),
        password=env("CLICKHOUSE_PASSWORD") or "change_me_clickhouse",
        database=env("CLICKHOUSE_DB", "khaatapos_data"),
    )
    started = datetime.now(timezone.utc)
    try:
        client.admin.command("ping")
        print(f"Mongo ping ok · db={db_name} · pii={env('PII_MODE', 'full') or 'full'}")
        wh.ensure_schema()
        ch.ensure_schema()
        lookups = load_lookups(db)
        sync_collection(wh, ch, db["tenants"], "tenants", map_tenant(lookups))
        sync_collection(wh, ch, db["sales_leads"], "sales_leads", map_lead(lookups))
        sync_collection(wh, ch, db["subscriptions"], "subscriptions", map_subscription(lookups))
        sync_collection(wh, ch, db["customers"], "customers", map_customer(lookups))
        sync_collection(wh, ch, db["orders"], "orders", map_order(lookups))
        sync_collection(wh, ch, db["payments"], "payments", map_payment(lookups))
        sync_typed_extras(wh, ch, db, lookups)
        sync_flat_collections(wh, ch, db, lookups)
        print(f"done in {(datetime.now(timezone.utc) - started).total_seconds():.1f}s")
    finally:
        wh.close()
        ch.close()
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
