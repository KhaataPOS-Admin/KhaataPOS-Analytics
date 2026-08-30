from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq


def _partition_parts(row: dict[str, Any]) -> tuple[int, int]:
    raw = row.get("updated_at") or row.get("created_at") or row.get("updatedAt") or row.get("createdAt")
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, str) and len(raw) >= 7:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            dt = datetime.now(timezone.utc)
    else:
        dt = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.year, dt.month


def write_parquet(rows: list[dict[str, Any]], dest_dir: Path, *, collection: str, run_id: str) -> list[Path]:
    if not rows:
        return []
    dest_dir.mkdir(parents=True, exist_ok=True)
    grouped: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(_partition_parts(row), []).append(row)
    written = []
    for (year, month), group in grouped.items():
        folder = dest_dir / collection / f"year={year}" / f"month={month:02d}"
        folder.mkdir(parents=True, exist_ok=True)
        table = pa.Table.from_pylist(group)
        path = folder / f"{run_id}.parquet"
        pq.write_table(table, path, compression="snappy")
        written.append(path)
    return written
