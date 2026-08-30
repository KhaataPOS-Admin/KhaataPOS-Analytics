from __future__ import annotations

from typing import Any, Iterator

from extraction.incremental_extractor import iter_batches
from khaata_discovery.settings import Settings


def iter_full(coll: Any, settings: Settings) -> Iterator[list[dict[str, Any]]]:
    yield from iter_batches(coll, {}, settings)
