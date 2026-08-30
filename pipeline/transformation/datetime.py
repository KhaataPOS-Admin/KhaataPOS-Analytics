from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from khaata_discovery.bson_types import utc_datetime

__all__ = ["utc_datetime", "normalize_datetimes"]


def normalize_datetimes(value: Any) -> Any:
    if isinstance(value, datetime):
        converted = utc_datetime(value)
        return converted.isoformat() if converted else None
    if isinstance(value, dict):
        return {k: normalize_datetimes(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_datetimes(item) for item in value]
    return value
