from __future__ import annotations

from pathlib import Path
from typing import Any


ATHENA_TYPE = {
    "string": "string",
    "integer": "bigint",
    "decimal": "double",
    "boolean": "boolean",
    "timestamp": "timestamp",
    "date": "date",
    "array": "string",
    "json": "string",
}


def table_ddl(collection: dict[str, Any], *, bucket: str, database: str) -> str:
    table = collection["analytics_table"]
    cols = []
    for field in collection.get("fields", []):
        if field.get("sensitivity") == "never":
            continue
        cols.append(f"  `{field['analytics_name']}` {ATHENA_TYPE.get(field['type'], 'string')}")
    col_sql = ",\n".join(cols) or "  `_id` string"
    location = f"s3://{bucket}/analytics/{collection['source_collection']}/" if bucket else f"s3://BUCKET/analytics/{collection['source_collection']}/"
    return f"""CREATE EXTERNAL TABLE IF NOT EXISTS `{database}`.`{table}` (
{col_sql}
)
PARTITIONED BY (`year` int, `month` int)
STORED AS PARQUET
LOCATION '{location}'
TBLPROPERTIES ('parquet.compression'='SNAPPY');
"""


def write_catalog(registry: dict[str, Any], dest: Path, *, bucket: str, database: str) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    parts = [f"CREATE DATABASE IF NOT EXISTS `{database}`;\n"]
    for collection in registry.get("collections", []):
        if collection.get("priority") == "P4":
            continue
        parts.append(table_ddl(collection, bucket=bucket, database=database))
    dest.write_text("\n".join(parts), encoding="utf-8")
    return dest
