from __future__ import annotations

import re
from functools import lru_cache

CAMEL = re.compile(r"(?<!^)(?=[A-Z])")
NON_IDENT = re.compile(r"[^a-z0-9_]+")

IRREGULAR_SINGULAR = {
    "branches": "branch",
    "categories": "category",
    "companies": "company",
    "histories": "history",
    "statuses": "status",
    "addresses": "address",
    "summaries": "summary",
    "tax_summaries": "tax_summary",
    "entries": "entry",
    "journal_entries": "journal_entry",
    "properties": "property",
    "batches": "batch",
    "stock_batches": "stock_batch",
    "matches": "match",
    "bank_reconciliation_matches": "bank_reconciliation_match",
    "analyses": "analysis",
}

DISPLAY_SOURCE_FIELDS = (
    "display_id",
    "displayId",
    "customerCode",
    "employeeCode",
    "businessCode",
    "orderNumber",
    "invoiceNumber",
    "ticketNumber",
    "poNumber",
    "receiptNumber",
    "bookingCode",
    "code",
    "slug",
)

KNOWN_ENTITY_PREFIX = {
    "customers": "customer",
    "employees": "employee",
    "branches": "branch",
    "products": "product",
    "vendors": "vendor",
    "users": "user",
    "tenants": "tenant",
    "orders": "order",
    "payments": "payment",
    "invoices": "invoice",
    "refunds": "refund",
    "subscriptions": "subscription",
}


def to_snake(name: str) -> str:
    raw = str(name).replace(".", "_").replace("-", "_")
    snake = CAMEL.sub("_", raw).lower()
    snake = NON_IDENT.sub("_", snake)
    snake = re.sub(r"_+", "_", snake).strip("_")
    return snake or "unnamed"


def singularize(collection: str) -> str:
    name = to_snake(collection)
    if name in IRREGULAR_SINGULAR:
        return IRREGULAR_SINGULAR[name]
    if name in KNOWN_ENTITY_PREFIX:
        return KNOWN_ENTITY_PREFIX[name]
    if name.endswith("ies") and len(name) > 4:
        return name[:-3] + "y"
    if name.endswith("ses") and len(name) > 4:
        return name[:-2]
    if name.endswith("s") and not name.endswith("ss") and len(name) > 3:
        return name[:-1]
    return name


@lru_cache(maxsize=512)
def entity_prefix(collection: str) -> str:
    return KNOWN_ENTITY_PREFIX.get(collection, singularize(collection))


def analytics_id_name(collection: str, source_field: str) -> str:
    field = to_snake(source_field)
    prefix = entity_prefix(collection)
    if source_field in {"_id", "id"}:
        return f"{prefix}_id"
    if source_field in DISPLAY_SOURCE_FIELDS or field in {
        "display_id",
        "customer_code",
        "employee_code",
        "business_code",
        "order_number",
        "invoice_number",
        "code",
        "slug",
    }:
        if source_field in {"code", "slug"} or field in {"code", "slug"}:
            return f"{prefix}_{field}"
        if field.endswith("_id"):
            return f"{prefix}_display_id" if "display" in field else f"{prefix}_{field}"
        return f"{prefix}_display_id" if "display" in field or field.endswith("_code") or field.endswith("_number") else f"{prefix}_{field}"
    if field == "tenant_id":
        return "tenant_id"
    if field.endswith("_id") and field != "mongo_id":
        return field
    return field


def flatten_path(path: tuple[str, ...]) -> str:
    return "_".join(to_snake(part) for part in path if part)


def resolve_collision(existing: set[str], candidate: str) -> str:
    if candidate not in existing:
        return candidate
    i = 2
    while f"{candidate}_{i}" in existing:
        i += 1
    return f"{candidate}_{i}"


def semantic_alias(name: str) -> str:
    mapping = {
        "amt": "amount",
        "qty": "quantity",
        "dt": "date",
        "ts": "timestamp",
        "qty_ordered": "quantity_ordered",
    }
    return mapping.get(name, name)
