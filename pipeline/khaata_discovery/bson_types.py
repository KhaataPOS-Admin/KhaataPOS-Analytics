from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any

from bson import Decimal128, ObjectId
from bson.int64 import Int64
from bson.binary import Binary

AnalyticsType = str


def python_bson_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, ObjectId):
        return "objectid"
    if isinstance(value, datetime):
        return "timestamp"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, Int64):
        return "integer"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "decimal"
    if isinstance(value, Decimal128):
        return "decimal"
    if isinstance(value, (bytes, Binary)):
        return "binary"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, str):
        return "string"
    return "json"


def to_analytics_type(type_counts: Counter[str]) -> AnalyticsType:
    present = {k: v for k, v in type_counts.items() if k != "null" and v > 0}
    if not present:
        return "string"
    if len(present) == 1:
        only = next(iter(present))
        return {
            "objectid": "string",
            "timestamp": "timestamp",
            "boolean": "boolean",
            "integer": "integer",
            "decimal": "decimal",
            "binary": "string",
            "array": "array",
            "object": "json",
            "string": "string",
            "json": "json",
            "redacted": "string",
            "null": "string",
        }.get(only, "string")
    names = set(present)
    if names <= {"integer", "decimal"}:
        return "decimal"
    if names <= {"objectid", "string"}:
        return "string"
    if names <= {"timestamp", "string"}:
        return "timestamp"
    if "array" in names:
        return "array"
    if "object" in names:
        return "json"
    return "string"


def objectid_to_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, ObjectId):
        return str(value)
    return str(value)


def utc_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=__import__("datetime").timezone.utc)
        return value.astimezone(__import__("datetime").timezone.utc)
    return None
