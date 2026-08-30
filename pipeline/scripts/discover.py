#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from khaata_discovery.mongo import connect_readonly, list_user_collections, ping
from khaata_discovery.profiler import profile_collection
from khaata_discovery.reports import write_all_reports
from khaata_discovery.settings import Settings


def load_previous_registry(output_dir: Path) -> dict | None:
    path = output_dir / "schema_registry.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def print_summary(stats: dict) -> None:
    print("Total collections:", stats["total_collections"])
    print("Total estimated documents:", stats["total_estimated_documents"])
    print("Collections with updatedAt:", stats["with_updated_at"])
    print("Collections with createdAt:", stats["with_created_at"])
    print("Collections with tenantId:", stats["with_tenant_id"])
    print("Collections with nested objects:", stats["with_nested_objects"])
    print("Collections with arrays:", stats["with_arrays"])
    print("Collections containing sensitive fields:", stats["with_sensitive_fields"])
    print("Potential fact tables:", ", ".join(stats["fact_tables"]) or "(none)")
    print("Potential dimension tables:", ", ".join(stats["dimension_tables"]) or "(none)")
    print("Potential event tables:", ", ".join(stats["event_tables"]) or "(none)")
    print("Potential audit tables:", ", ".join(stats["audit_tables"]) or "(none)")
    print("Collections recommended for Superset:", ", ".join(stats["superset_include"]) or "(none)")
    print("Collections recommended to exclude:", ", ".join(stats["superset_exclude"]) or "(none)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only MongoDB schema discovery")
    parser.add_argument("--output-dir", default="")
    parser.add_argument("--database", default="")
    parser.add_argument("--dry-run", action="store_true", help="Profile schema only; never write to MongoDB (always true)")
    parser.add_argument("--max-collections", type=int, default=0)
    args = parser.parse_args()

    settings = Settings()
    if args.database:
        settings.mongodb_database = args.database
    output_dir = Path(args.output_dir) if args.output_dir else settings.output_dir

    if not settings.has_mongo:
        print(
            "MONGODB_URI is not set. Discovery did not connect to Atlas.\n"
            "Export a read-only URI or place it in infra/analytics/.env then re-run.",
            file=sys.stderr,
        )
        return 2

    client, db = connect_readonly(settings)
    try:
        ping(client)
        names = list_user_collections(db)
        if args.max_collections:
            names = names[: args.max_collections]
        profiles = []
        for name in names:
            print(f"profiling {name} …", flush=True)
            profiles.append(profile_collection(db[name], settings))
        previous = load_previous_registry(output_dir)
        stats = write_all_reports(output_dir, profiles, previous)
        print_summary(stats)
        print(f"Wrote reports to {output_dir}")
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
