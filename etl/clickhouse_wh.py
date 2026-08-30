"""ClickHouse warehouse: typed facts + flattened collection tables (no raw doc blob)."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import clickhouse_connect

from transform import entity_display_column, entity_id_column

SAFE = re.compile(r"^[a-z][a-z0-9_]{0,50}$")

BASE_IDENTITY = {
    "tenant_id",
    "tenant_display_id",
    "created_at",
    "updated_at",
    "loaded_at",
    "ver",
}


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
        id_col = entity_id_column(name)
        display_col = entity_display_column(name)
        self.client.command(
            f"""
            CREATE TABLE IF NOT EXISTS {self.database}.{name}
            (
              {id_col} String,
              {display_col} String,
              tenant_id String,
              tenant_display_id String,
              created_at Nullable(DateTime64(3, 'UTC')),
              updated_at Nullable(DateTime64(3, 'UTC')),
              loaded_at DateTime64(3, 'UTC'),
              ver UInt64
            )
            ENGINE = ReplacingMergeTree(ver)
            ORDER BY {id_col}
            """
        )
        self._migrate_collection_table(name, id_col, display_col)

    def _migrate_collection_table(self, name: str, id_col: str, display_col: str) -> None:
        try:
            rows = self.client.query(f"DESCRIBE TABLE {self.database}.{name}").result_rows
        except Exception:
            return
        col_names = {str(row[0]) for row in rows}
        if "doc" in col_names:
            self.client.command(f"ALTER TABLE {self.database}.{name} DROP COLUMN IF EXISTS doc")
            print(f"migrated {name}: dropped doc column")
        if "document_id" in col_names and id_col not in col_names:
            self.client.command(
                f"ALTER TABLE {self.database}.{name} RENAME COLUMN document_id TO {id_col}"
            )
            print(f"migrated {name}: document_id → {id_col}")
        if "display_id" in col_names and display_col not in col_names:
            self.client.command(
                f"ALTER TABLE {self.database}.{name} RENAME COLUMN display_id TO {display_col}"
            )
            print(f"migrated {name}: display_id → {display_col}")

    def _identity_cols(self, name: str) -> set[str]:
        return BASE_IDENTITY | {entity_id_column(name), entity_display_column(name)}

    def _ensure_column(self, table: str, column: str, ch_type: str, *, collection: str) -> None:
        identity = self._identity_cols(collection)
        if column in identity or not re.match(r"^[a-z][a-z0-9_]*$", column):
            return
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
        id_col = entity_id_column(name)
        display_col = entity_display_column(name)
        self.ensure_collection_table(name)
        extra_cols: dict[str, str] = {}
        prepared: list[dict[str, Any]] = []
        identity = self._identity_cols(name)
        for row in rows:
            out = {
                id_col: s(row.get(id_col)),
                display_col: s(row.get(display_col)),
                "tenant_id": s(row.get("tenant_id")),
                "tenant_display_id": s(row.get("tenant_display_id")),
                "created_at": ch_dt(row.get("created_at")),
                "updated_at": ch_dt(row.get("updated_at")),
                "loaded_at": ch_dt(row.get("loaded_at")) or datetime.now(timezone.utc),
                "ver": int(row.get("ver") or 0),
            }
            payload = row.get("fields") or {}
            if isinstance(payload, dict):
                for key, value in payload.items():
                    col = str(key)
                    if col in identity or col in {"doc", "document_id", "display_id"}:
                        continue
                    if not re.match(r"^[a-z][a-z0-9_]*$", col):
                        continue
                    ch_type = infer_ch_type(value)
                    extra_cols.setdefault(col, ch_type)
                    out[col] = coerce_value(value, ch_type)
            prepared.append(out)

        for col, ch_type in extra_cols.items():
            self._ensure_column(name, col, ch_type, collection=name)

        columns = list(prepared[0].keys())
        for row in prepared[1:]:
            for col in columns:
                row.setdefault(col, None)
            for col in row:
                if col not in columns:
                    columns.append(col)
                    ch_type = extra_cols.get(col, "Nullable(String)")
                    extra_cols.setdefault(col, ch_type)
                    self._ensure_column(name, col, ch_type, collection=name)
                    for prev in prepared:
                        prev.setdefault(col, None)

        values = [[row.get(col) for col in columns] for row in prepared]
        self.client.insert(name, values, column_names=columns, database=self.database)

    def close(self) -> None:
        self.client.close()
