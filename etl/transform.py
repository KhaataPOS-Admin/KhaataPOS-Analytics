"""Flatten Mongo documents into typed analytics columns (no raw doc blob)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from bson import Binary, Decimal128, ObjectId
from bson.int64 import Int64

MAX_DEPTH = 6
CAMEL = re.compile(r"(?<!^)(?=[A-Z])")
NON_IDENT = re.compile(r"[^a-z0-9_]+")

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

PII_MASK_KEYS = {"email", "phone", "street", "pincode", "dateofbirth", "lastloginip"}

IRREGULAR_SINGULAR = {
    "branches": "branch",
    "categories": "category",
    "companies": "company",
    "histories": "history",
    "statuses": "status",
    "addresses": "address",
    "entries": "entry",
    "journal_entries": "journal_entry",
    "account_categories": "account_category",
    "account_groups": "account_group",
}


def to_snake(name: str) -> str:
    raw = str(name).replace(".", "_").replace("-", "_")
    snake = CAMEL.sub("_", raw).lower()
    snake = NON_IDENT.sub("_", snake)
    snake = re.sub(r"_+", "_", snake).strip("_")
    return snake or "unnamed"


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


def entity_prefix(collection: str) -> str:
    return KNOWN_ENTITY_PREFIX.get(collection, singularize(collection))


def entity_id_column(collection: str) -> str:
    return f"{entity_prefix(collection)}_id"


def entity_display_column(collection: str) -> str:
    return f"{entity_prefix(collection)}_display_id"


def resolve_business_display_id(doc: dict[str, Any], entity_id: str, collection: str) -> str:
    for key in ("display_id", "displayId"):
        value = doc.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    prefix = entity_prefix(collection)
    for key in DISPLAY_SOURCE_FIELDS:
        if key in {"display_id", "displayId"}:
            continue
        value = doc.get(key)
        if value is not None and str(value).strip():
            text = str(value).strip()
            if key in {"code", "slug"}:
                return text
            if key.endswith("Code") or key.endswith("Number"):
                return text
            if key == "code":
                return text
    first = doc.get("firstName")
    last = doc.get("lastName")
    if first and str(first).strip():
        return f"{str(first).strip()} {str(last or '').strip()}".strip()
    return entity_id[:8] if entity_id else ""


def flatten_path(path: tuple[str, ...]) -> str:
    return "_".join(to_snake(part) for part in path if part)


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


def bson_scalar(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    if isinstance(value, Decimal128):
        return float(value.to_decimal())
    if isinstance(value, Int64):
        return int(value)
    if isinstance(value, Binary):
        return None
    if isinstance(value, bytes):
        return None
    return value


def convert_ids(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: convert_ids(v) for k, v in value.items()}
    if isinstance(value, list):
        return [convert_ids(item) for item in value]
    return bson_scalar(value)


def normalize_datetimes(value: Any) -> Any:
    if isinstance(value, datetime):
        converted = bson_scalar(value)
        return converted
    if isinstance(value, dict):
        return {k: normalize_datetimes(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_datetimes(item) for item in value]
    return value


def strip_secrets(doc: dict, *, enable: bool = True) -> dict:
    if not enable:
        return dict(doc)
    out: dict[str, Any] = {}
    for key, value in doc.items():
        if is_secret_key(str(key)):
            continue
        if isinstance(value, dict):
            out[key] = strip_secrets(value, enable=True)
        else:
            out[key] = value
    return out


def mask_pii(doc: dict, *, enable: bool = True) -> dict:
    if not enable:
        return dict(doc)
    out: dict[str, Any] = {}
    for key, value in doc.items():
        k = str(key).lower().replace("_", "")
        if k in PII_MASK_KEYS and value is not None:
            text = str(value)
            out[key] = f"****{text[-4:]}" if len(text) >= 4 else "****"
        elif isinstance(value, dict):
            out[key] = mask_pii(value, enable=True)
        else:
            out[key] = value
    return out


def flatten_document(doc: dict[str, Any], *, collection: str = "", max_depth: int = MAX_DEPTH) -> dict[str, Any]:
    prepared = normalize_datetimes(convert_ids(doc))
    flat: dict[str, Any] = {}
    _walk(prepared, (), flat, 0, max_depth, collection)
    return flat


def _walk(
    value: Any,
    path: tuple[str, ...],
    out: dict[str, Any],
    depth: int,
    max_depth: int,
    collection: str,
) -> None:
    if depth > max_depth:
        name = flatten_path(path) or "value"
        out[name] = json.dumps(value, default=str) if isinstance(value, (dict, list)) else str(value)
        return
    if isinstance(value, dict):
        if not value:
            if path:
                out[flatten_path(path)] = None
            return
        for key, child in value.items():
            _walk(child, path + (str(key),), out, depth + 1, max_depth, collection)
        return
    if isinstance(value, list):
        name = flatten_path(path) if path else "items"
        if value and isinstance(value[0], dict):
            out[name] = json.dumps(value, default=str)
        else:
            out[name] = json.dumps(
                [str(item) if item is not None else None for item in value],
                default=str,
            )
        return
    name = flatten_path(path) if path else "value"
    prefix = entity_prefix(collection) if collection else "source"
    leaf = to_snake(path[-1]) if path else name
    if path and path[-1] in {"_id", "id"}:
        out[f"{prefix}_id"] = value
    elif leaf in {"display_id", "displayid"}:
        out[f"{prefix}_display_id"] = value
    elif name == "_id":
        out[f"{prefix}_id"] = value
    else:
        out[to_snake(name) if "." not in name else name] = value


def to_analytics_row(
    doc: dict,
    *,
    collection: str,
    enable_pii_filter: bool = True,
) -> dict[str, Any]:
    cleaned = strip_secrets(doc, enable=enable_pii_filter)
    if not enable_pii_filter:
        cleaned = mask_pii(cleaned, enable=False)
    else:
        cleaned = mask_pii(cleaned, enable=env_pii_masked())
    row = flatten_document(cleaned, collection=collection)
    tenant = doc.get("tenantId") or doc.get("tenant_id")
    if tenant is not None and "tenant_id" not in row:
        row["tenant_id"] = str(tenant)
    return row


def env_pii_masked() -> bool:
    import os

    return os.environ.get("PII_MODE", "full").lower() in {"masked", "mask", "redacted"}
