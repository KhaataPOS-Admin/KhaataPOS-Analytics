from __future__ import annotations

from typing import Any

from khaata_discovery.naming import entity_prefix


def explode_object_array(
    parent: dict[str, Any],
    array_field: str,
    *,
    collection: str,
) -> list[dict[str, Any]]:
    items = parent.get(array_field)
    if not isinstance(items, list):
        return []
    parent_id = parent.get("_id") or parent.get("source_mongo_id")
    prefix = entity_prefix(collection)
    rows = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            rows.append(
                {
                    f"{prefix}_id": parent_id,
                    "ordinal": index,
                    "value": item,
                }
            )
            continue
        row = {f"{prefix}_id": parent_id, "ordinal": index, **item}
        rows.append(row)
    return rows
