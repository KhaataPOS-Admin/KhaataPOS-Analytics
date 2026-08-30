#!/usr/bin/env python3
"""Build example reports from fixtures (no MongoDB)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from khaata_discovery.profiler import profile_collection
from khaata_discovery.reports import write_all_reports
from khaata_discovery.settings import Settings
from fakes import FakeCollection, sample_customers, sample_orders


def main() -> None:
    settings = Settings(schema_sample_size=50)
    profiles = [
        profile_collection(FakeCollection("customers", sample_customers()), settings),
        profile_collection(FakeCollection("orders", sample_orders()), settings),
        profile_collection(
            FakeCollection("customer_portal_otps", [{"_id": "x", "otp": "hide"}]),
            settings,
        ),
    ]
    out = ROOT / "examples"
    stats = write_all_reports(out, profiles)
    print("Wrote fixture examples to", out)
    print(stats)


if __name__ == "__main__":
    main()
