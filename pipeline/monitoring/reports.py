from __future__ import annotations

import json
from pathlib import Path

from monitoring.metrics import PipelineReport


def write_run_report(report: PipelineReport, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report.as_dict(), indent=2) + "\n", encoding="utf-8")
    return dest
