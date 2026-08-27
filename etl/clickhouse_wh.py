"""ClickHouse cleaned warehouse: typed facts + one formatted table per Mongo collection."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import clickhouse_connect

SAFE = re.compile(r"^[a-z][a-z0-9_]{0,50}$")
CAMEL = re.compile(r"(?<!^)(?=[A-Z])")

IDENTITY = {
    "document_id",
    "display_id",
    "tenant_id",
    "tenant_display_id",
    "created_at",
    "updated_at",
    "loaded_at",
    "ver",
    "doc",
    "_id",
}


def snake(name: str) -> str:
    value = CAMEL.sub("_", name).replace("__", "_").lower()
    value = re.sub(r"[^a-z0-9_]", "_", value).strip("_")
    if not value:
        return "field"
    if value[0].isdigit():
        value = f"f_{value}"
    return value[:60]


def s(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def u8(value: Any) -> int:
    return 1 if value else 0


def ver_of(updated: datetime | None, loaded: datetime) -> int:
    stamp = updated or loaded
    return int(stamp.timestamp() * 1000)


def ch_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    return None


class ClickHouseWarehouse:
    def __init__(self, host: str, user: str, password: str, database: str = "khaatapos_data") -> None:
        self.database = database
        self.client = None
        last_exc: Exception | None = None
        for attempt in range(40):
            try:
                self.client = clickhouse_connect.get_client(
                    host=host,
                    port=8123,
                    username=user,
                    password=password,
                    connect_timeout=5,
                )
                self.client.command("SELECT 1")
                self.client.command(f"CREATE DATABASE IF NOT EXISTS {database}")
                self.client = clickhouse_connect.get_client(
                    host=host,
                    port=8123,
                    username=user,
                    password=password,
                    database=database,
                    connect_timeout=5,
                )
                break
            except Exception as exc:
                last_exc = exc
                print(f"waiting for ClickHouse ({attempt + 1}/40): {exc}")
                time.sleep(2)
        if self.client is None:
            raise SystemExit(f"ClickHouse is not reachable: {last_exc}")

    def ensure_schema(self) -> None:
        self.client.command("CREATE DATABASE IF NOT EXISTS khaatapos_data")
        sql = Path(__file__).with_name("clickhouse.sql").read_text(encoding="utf-8")
        statements = [part.strip() for part in sql.split(";") if part.strip() and not part.strip().startswith("--")]
        for stmt in statements:
            if stmt.upper().startswith("CREATE DATABASE"):
                continue
            self.client.command(stmt)
        try:
            self.client.command("GRANT SELECT ON system.* TO CURRENT_USER")
        except Exception as exc:
            print(f"system grant skipped: {exc}")
        print("clickhouse schema ensured")

    def ensure_collection_table(self, name: str) -> None:
        if not SAFE.match(name):
            return
        self.client.command(
            f"""
            CREATE TABLE IF NOT EXISTS {self.database}.{name}
            (
              document_id String,
              display_id String,
              tenant_id String,
              tenant_display_id String,
              created_at Nullable(DateTime64(3, 'UTC')),
              updated_at Nullable(DateTime64(3, 'UTC')),
              loaded_at DateTime64(3, 'UTC'),
              ver UInt64,
              doc String
            )
            ENGINE = ReplacingMergeTree(ver)
            ORDER BY document_id
            """
        )

    def _ensure_column(self, table: str, column: str, ch_type: str) -> None:
        self.client.command(
            f"ALTER TABLE {self.database}.{table} ADD COLUMN IF NOT EXISTS {column} {ch_type}"
        )

    def insert_typed(self, table: str, column_names: list[str], rows: list[list[Any]]) -> None:
        if not rows:
            return
        self.client.insert(table, rows, column_names=column_names, database=self.database)

    def insert_collection(self, name: str, rows: list[dict[str, Any]]) -> None:
        if not rows or not SAFE.match(name):
            return
        self.ensure_collection_table(name)
        extra_cols: dict[str, str] = {}
        prepared: list[dict[str, Any]] = []
        for row in rows:
            out = {
                "document_id": s(row.get("document_id")),
                "display_id": s(row.get("display_id")),
                "tenant_id": s(row.get("tenant_id")),
                "tenant_display_id": s(row.get("tenant_display_id")),
                "created_at": ch_dt(row.get("created_at")),
                "updated_at": ch_dt(row.get("updated_at")),
                "loaded_at": ch_dt(row.get("loaded_at")) or datetime.now(timezone.utc),
                "ver": int(row.get("ver") or 0),
                "doc": row.get("doc") or "{}",
            }
            payload = row.get("fields") or {}
            if isinstance(payload, dict):
                for key, value in payload.items():
                    col = snake(str(key))
                    if col in IDENTITY or not re.match(r"^[a-z][a-z0-9_]*$", col):
                        continue
                    if isinstance(value, bool):
                        extra_cols.setdefault(col, "Nullable(UInt8)")
                        out[col] = u8(value)
                    elif isinstance(value, datetime):
                        extra_cols.setdefault(col, "Nullable(DateTime64(3, 'UTC'))")
                        out[col] = ch_dt(value)
                    elif isinstance(value, (int, float)) and not isinstance(value, bool):
                        extra_cols.setdefault(col, "Nullable(Float64)")
                        out[col] = float(value)
                    elif isinstance(value, str):
                        extra_cols.setdefault(col, "Nullable(String)")
                        out[col] = value
            prepared.append(out)
        for col, ch_type in extra_cols.items():
            self._ensure_column(name, col, ch_type)
        columns = list(prepared[0].keys())
        for row in prepared[1:]:
            for col in columns:
                row.setdefault(col, None)
            for col in row:
                if col not in columns:
                    columns.append(col)
                    extra_cols.setdefault(col, "Nullable(String)")
                    self._ensure_column(name, col, extra_cols[col])
                    for prev in prepared:
                        prev.setdefault(col, None)
        values = [[row.get(col) for col in columns] for row in prepared]
        self.client.insert(name, values, column_names=columns, database=self.database)

    def close(self) -> None:
        self.client.close()


def flatten_fields(payload: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for key, value in payload.items():
        if key in {"_id", "display_id", "doc"}:
            continue
        if isinstance(value, (str, int, float, bool, datetime)):
            fields[key] = value
        elif value is None:
            continue
        elif isinstance(value, list):
            fields[key] = json.dumps(value, default=str)
        elif isinstance(value, dict):
            fields[key] = json.dumps(value, default=str)
        else:
            fields[key] = str(value)
    return fields
