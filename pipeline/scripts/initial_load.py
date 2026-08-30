#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from khaata_discovery.mongo import connect_readonly, ping
from khaata_discovery.runner import run_sync
from khaata_discovery.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Full initial load (still read-only Mongo)")
    parser.add_argument("--collection", action="append", default=[])
    parser.add_argument("--write", action="store_true")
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
        report = run_sync(db, settings, collections=args.collection or None, mode="full")
        print(json.dumps(report.as_dict(), indent=2))
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
