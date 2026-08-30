"""ClickHouse flat collection tables — matrix format (_id, display_id, camelCase fields)."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import clickhouse_connect

from transform import resolve_business_display_id

SAFE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")

SYSTEM_COLS = {"loaded_at", "ver"}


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
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def infer_ch_type(value: Any) -> str:
    if isinstance(value, bool):
        return "Nullable(UInt8)"
    if isinstance(value, datetime):
        return "Nullable(DateTime64(3, 'UTC'))"
    if isinstance(value, int) and not isinstance(value, bool):
        return "Nullable(Int64)"
    if isinstance(value, float):
        return "Nullable(Float64)"
    return "Nullable(String)"


def coerce_value(value: Any, ch_type: str) -> Any:
    if value is None:
        return None
    if "DateTime" in ch_type:
        return ch_dt(value)
    if ch_type == "Nullable(UInt8)":
        return u8(value)
    if ch_type == "Nullable(Int64)":
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    if ch_type == "Nullable(Float64)":
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    if isinstance(value, (dict, list)):
        return json.dumps(value, default=str)
    return str(value)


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
        print("clickhouse schema ensured")

    def ensure_collection_table(self, name: str) -> None:
        if not SAFE.match(name):
            return
        self.client.command(
            f"""
            CREATE TABLE IF NOT EXISTS {self.database}.{name}
            (
              _id String,
              display_id String,
              loaded_at DateTime64(3, 'UTC'),
              ver UInt64
            )
            ENGINE = ReplacingMergeTree(ver)
            ORDER BY _id
            """
        )
        self._migrate_collection_table(name)

    def _migrate_collection_table(self, name: str) -> None:
        try:
            rows = self.client.query(f"DESCRIBE TABLE {self.database}.{name}").result_rows
        except Exception:
            return
        col_names = {str(row[0]) for row in rows}
        if "doc" in col_names:
            self.client.command(f"ALTER TABLE {self.database}.{name} DROP COLUMN IF EXISTS doc")
            print(f"migrated {name}: dropped doc")
        renames = (
            ("document_id", "_id"),
            ("account_category_id", "_id"),
            ("account_group_id", "_id"),
        )
        for old, new in renames:
            if old in col_names and new not in col_names:
                self.client.command(f"ALTER TABLE {self.database}.{name} RENAME COLUMN {old} TO {new}")
                print(f"migrated {name}: {old} → {new}")
                col_names.discard(old)
                col_names.add(new)
        if "display_id" not in col_names:
            for col in list(col_names):
                if col.endswith("_display_id") and col.count("_") >= 2:
                    self.client.command(
                        f"ALTER TABLE {self.database}.{name} RENAME COLUMN {col} TO display_id"
                    )
                    print(f"migrated {name}: {col} → display_id")
                    break

    def insert_typed(self, table: str, column_names: list[str], rows: list[list[Any]]) -> None:
        if not rows:
            return
        self.client.insert(table, rows, column_names=column_names, database=self.database)

    def _ensure_column(self, table: str, column: str, ch_type: str) -> None:
        if column in SYSTEM_COLS or not SAFE.match(column):
            return
        self.client.command(
            f"ALTER TABLE {self.database}.{table} ADD COLUMN IF NOT EXISTS {column} {ch_type}"
        )

    def insert_collection(self, name: str, rows: list[dict[str, Any]]) -> None:
        if not rows or not SAFE.match(name):
            return
        self.ensure_collection_table(name)
        extra_cols: dict[str, str] = {}
        prepared: list[dict[str, Any]] = []
        for row in rows:
            out: dict[str, Any] = {
                "_id": s(row.get("_id")),
                "display_id": s(row.get("display_id")),
                "loaded_at": ch_dt(row.get("loaded_at")) or datetime.now(timezone.utc),
                "ver": int(row.get("ver") or 0),
            }
            for key, value in row.items():
                if key in {"fields", "_id", "display_id", "loaded_at", "ver", "doc"}:
                    continue
                col = str(key)
                if not SAFE.match(col):
                    continue
                ch_type = infer_ch_type(value)
                extra_cols.setdefault(col, ch_type)
                out[col] = coerce_value(value, ch_type)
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
                    ch_type = extra_cols.get(col, "Nullable(String)")
                    extra_cols.setdefault(col, ch_type)
                    self._ensure_column(name, col, ch_type)
                    for prev in prepared:
                        prev.setdefault(col, None)

        values = [[row.get(col) for col in columns] for row in prepared]
        self.client.insert(name, values, column_names=columns, database=self.database)

    def close(self) -> None:
        self.client.close()
