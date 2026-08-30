from __future__ import annotations

from collections import Counter
from typing import Any


def validate_batch(rows: list[dict[str, Any]], *, pk: str = "_id") -> dict[str, Any]:
    ids = [row.get(pk) or row.get("source_mongo_id") for row in rows]
    null_pk = sum(1 for item in ids if item in (None, ""))
    dupes = sum(1 for count in Counter(ids).values() if count > 1)
    negative = 0
    for row in rows:
        for key, value in row.items():
            if key in {"quantity", "grand_total", "amount", "total_amount"} and isinstance(value, (int, float)) and value < 0:
                negative += 1
    return {
        "rows": len(rows),
        "null_primary_keys": null_pk,
        "duplicate_primary_keys": dupes,
        "negative_metrics": negative,
        "ok": null_pk == 0 and dupes == 0,
    }
