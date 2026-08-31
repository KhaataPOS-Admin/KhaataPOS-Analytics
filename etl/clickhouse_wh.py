"""ClickHouse warehouse — matrix-format flat tables (_id, display_id, camelCase)."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import clickhouse_connect

SAFE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")
SYSTEM_COLS = {"loaded_at", "ver"}
LEGACY_FLAT_MARKERS = frozenset({"doc", "document_id"})
CURATED_PREFIXES = ("dim_", "fact_", "v_")


def is_legacy_flat_table(col_names: set[str]) -> bool:
    if col_names & LEGACY_FLAT_MARKERS:
        return True
    if "document_id" in col_names and "_id" not in col_names:
        return True
    if "tenant_id" in col_names and "tenantId" not in col_names:
        return True
    if "created_at" in col_names and "createdAt" not in col_names:
        return True
    return False


def s(value: Any) -> str:
    return "" if value is None else str(value)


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
    """All dynamic Mongo fields land as Nullable(String) — avoids int/float drift."""
    return "Nullable(String)"


def coerce_value(value: Any, ch_type: str) -> Any:
    if value is None:
        return None
    if ch_type == "Nullable(String)" or "String" in ch_type:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, datetime):
            dt = ch_dt(value)
            return dt.isoformat() if dt else None
        if isinstance(value, str) and value.strip() == "":
            return None
        if isinstance(value, (dict, list)):
            return json.dumps(value, default=str)
        return str(value)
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
        self.client.command(f"CREATE DATABASE IF NOT EXISTS {self.database}")
        sql_path = Path(__file__).with_name("clickhouse.sql")
        statements = [
            part.strip()
            for part in sql_path.read_text(encoding="utf-8").split(";")
            if part.strip() and not part.strip().startswith("--")
        ]
        ok, warn = 0, 0
        for stmt in statements:
            if stmt.upper().startswith("CREATE DATABASE"):
                continue
            try:
                self.client.command(stmt)
                ok += 1
            except Exception as exc:
                warn += 1
                preview = stmt.split("\n", 1)[0][:80]
                print(f"clickhouse schema warn ({preview}): {exc}")
        print(f"clickhouse schema ensured · ok={ok} warn={warn}")

    def is_curated_table(self, name: str) -> bool:
        return any(name.startswith(prefix) for prefix in CURATED_PREFIXES)

    def ensure_collection_table(self, name: str) -> None:
        if not SAFE.match(name) or self.is_curated_table(name):
            return
        try:
            rows = self.client.query(f"DESCRIBE TABLE {self.database}.{name}").result_rows
            col_names = {str(row[0]) for row in rows}
            if is_legacy_flat_table(col_names):
                self.client.command(f"DROP TABLE IF EXISTS {self.database}.{name}")
                print(f"rebuilt {name}: dropped legacy schema")
        except Exception:
            pass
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

    def prepare_flat_collections(self, names: list[str]) -> None:
        rebuilt = 0
        for name in names:
            if not SAFE.match(name):
                continue
            try:
                rows = self.client.query(f"DESCRIBE TABLE {self.database}.{name}").result_rows
                col_names = {str(row[0]) for row in rows}
                if is_legacy_flat_table(col_names):
                    self.client.command(f"DROP TABLE IF EXISTS {self.database}.{name}")
                    rebuilt += 1
            except Exception:
                pass
            self.ensure_collection_table(name)
        print(f"prepared {len(names)} flat tables · rebuilt={rebuilt}")

    def _ensure_column(self, table: str, column: str, ch_type: str) -> None:
        if column in SYSTEM_COLS or column in {"_id", "display_id"} or not SAFE.match(column):
            return
        ch_type = "Nullable(String)"
        try:
            rows = self.client.query(f"DESCRIBE TABLE {self.database}.{table}").result_rows
            existing = {str(r[0]): str(r[1]) for r in rows}
        except Exception:
            existing = {}
        if column not in existing:
            self.client.command(
                f"ALTER TABLE {self.database}.{table} ADD COLUMN IF NOT EXISTS {column} {ch_type}"
            )
        elif "String" not in existing[column]:
            self.client.command(
                f"ALTER TABLE {self.database}.{table} MODIFY COLUMN {column} {ch_type}"
            )

    def insert_typed(self, table: str, column_names: list[str], rows: list[list[Any]]) -> None:
        if rows:
            self.client.insert(table, rows, column_names=column_names, database=self.database)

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
                ch_type = "Nullable(String)"
                extra_cols.setdefault(col, ch_type)
                out[col] = coerce_value(value, ch_type)
            prepared.append(out)

        for col in extra_cols:
            self._ensure_column(name, col, "Nullable(String)")

        columns = list(prepared[0].keys())
        for row in prepared[1:]:
            for col in columns:
                row.setdefault(col, None)
            for col in row:
                if col not in columns:
                    columns.append(col)
                    extra_cols.setdefault(col, "Nullable(String)")
                    self._ensure_column(name, col, "Nullable(String)")
                    for prev in prepared:
                        prev.setdefault(col, None)

        values = [[row.get(col) for col in columns] for row in prepared]
        try:
            self.client.insert(name, values, column_names=columns, database=self.database)
        except Exception as exc:
            print(f"insert retry {name} after type fix: {exc}")
            for col in extra_cols:
                self._ensure_column(name, col, "Nullable(String)")
            self.client.insert(name, values, column_names=columns, database=self.database)

    def close(self) -> None:
        self.client.close()
