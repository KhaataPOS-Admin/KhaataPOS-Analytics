#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from khaata_discovery.settings import Settings
from warehouse.athena import write_catalog


def main() -> int:
    settings = Settings()
    registry_path = Path(settings.output_dir) / "schema_registry.json"
    if not registry_path.exists():
        registry_path = ROOT / "examples" / "schema_registry.json"
    if not registry_path.exists():
        print("Run discovery first (scripts/discover.py)", file=sys.stderr)
        return 2
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    dest = Path(settings.output_dir) / "athena" / "catalog.sql"
    write_catalog(registry, dest, bucket=settings.s3_bucket or "YOUR_BUCKET", database=settings.athena_database)
    print(f"Wrote {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
