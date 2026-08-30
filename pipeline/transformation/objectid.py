from __future__ import annotations

from khaata_discovery.bson_types import objectid_to_str

__all__ = ["objectid_to_str", "convert_ids"]


def convert_ids(value):
    if isinstance(value, dict):
        return {k: convert_ids(v) for k, v in value.items()}
    if isinstance(value, list):
        return [convert_ids(item) for item in value]
    return objectid_to_str(value) if type(value).__name__ == "ObjectId" else value
