from __future__ import annotations

from typing import Any

from khaata_discovery.naming import flatten_path, singularize, to_snake
from transformation.objectid import convert_ids
from transformation.datetime import normalize_datetimes

MAX_DEPTH = 6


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
        out[flatten_path(path) or "value"] = str(value)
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
            out[name] = value
        else:
            out[name] = [str(item) if item is not None else None for item in value]
        return
    name = flatten_path(path) if path else "value"
    if path and len(path) == 1 and path[0] in {"displayId"}:
        out["display_id"] = value
    elif name == "displayId" or name == "display_id":
        out["display_id"] = value
    elif path and path[-1] in {"_id", "id"}:
        out["source_mongo_id"] = value
        out[f"{singularize(collection) if collection else 'source'}_id"] = value
    elif name == "_id":
        out["source_mongo_id"] = value
        out["_id"] = value
    else:
        out[to_snake(name) if "." not in name else name] = value
