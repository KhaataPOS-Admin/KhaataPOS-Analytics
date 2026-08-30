from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class CheckpointStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._data: dict[str, Any] = {}
        if self.path.exists():
            self._data = json.loads(self.path.read_text(encoding="utf-8"))

    def get(self, collection: str) -> dict[str, Any] | None:
        value = self._data.get(collection)
        return dict(value) if isinstance(value, dict) else None

    def last_timestamp(self, collection: str) -> datetime | None:
        row = self.get(collection)
        if not row or not row.get("last_successful_timestamp"):
            return None
        raw = row["last_successful_timestamp"]
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))

    def save(
        self,
        collection: str,
        *,
        last_successful_timestamp: datetime | None,
        run_id: str,
        documents_processed: int,
        documents_failed: int,
        status: str,
    ) -> None:
        ts = last_successful_timestamp.astimezone(timezone.utc).isoformat() if last_successful_timestamp else None
        self._data[collection] = {
            "collection": collection,
            "last_successful_timestamp": ts,
            "last_run_id": run_id,
            "documents_processed": documents_processed,
            "documents_failed": documents_failed,
            "status": status,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self.path.write_text(json.dumps(self._data, indent=2) + "\n", encoding="utf-8")
