#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from khaata_discovery.mongo import connect_readonly, ping
from khaata_discovery.runner import run_sync
from khaata_discovery.settings import Settings


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Mongo → Parquet warehouse sync (read-only Mongo)")
    parser.add_argument("--mode", choices=["incremental", "full"], default="")
    parser.add_argument("--collection", action="append", default=[])
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--write", action="store_true", help="Disable DRY_RUN and write Parquet")
    args = parser.parse_args()

    settings = Settings()
    if args.write:
        settings.dry_run = False
    if not settings.has_mongo:
        print("MONGODB_URI is not set", file=sys.stderr)
        return 2
    client, db = connect_readonly(settings)
    try:
        ping(client)
        report = run_sync(
            db,
            settings,
            collections=args.collection or None,
            mode=args.mode or settings.sync_mode,
            start=_dt(args.start_date or None),
            end=_dt(args.end_date or None),
        )
        print(json.dumps(report.as_dict(), indent=2))
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
