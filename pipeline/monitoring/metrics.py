from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class CollectionRun:
    collection: str
    started_at: str
    finished_at: str = ""
    documents_read: int = 0
    documents_written: int = 0
    documents_failed: int = 0
    bytes_written: int = 0
    error_count: int = 0
    last_checkpoint: str | None = None
    dry_run: bool = True

    def finish(self) -> None:
        self.finished_at = datetime.now(timezone.utc).isoformat()

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PipelineReport:
    run_id: str
    collections: list[CollectionRun] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"run_id": self.run_id, "collections": [item.as_dict() for item in self.collections]}
