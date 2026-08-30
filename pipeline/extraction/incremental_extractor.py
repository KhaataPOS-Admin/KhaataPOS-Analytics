from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from khaata_discovery.classify import is_secret_key
from khaata_discovery.settings import Settings


def watermark_filter(last: datetime | None, overlap: timedelta) -> dict[str, Any]:
    if last is None:
        return {}
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return {"updatedAt": {"$gte": last - overlap}}


def projection_for(sample_keys: list[str] | None = None) -> dict[str, int] | None:
    if not sample_keys:
        return None
    proj = {key: 0 for key in sample_keys if is_secret_key(key)}
    return proj or None


def iter_batches(coll: Any, query: dict[str, Any], settings: Settings) -> Iterator[list[dict[str, Any]]]:
    cursor = coll.find(query).sort([("_id", 1)]).batch_size(settings.batch_size).max_time_ms(settings.max_query_ms)
    batch: list[dict[str, Any]] = []
    for doc in cursor:
        batch.append(doc)
        if len(batch) >= settings.batch_size:
            yield batch
            batch = []
    if batch:
        yield batch
