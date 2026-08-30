from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from extraction.checkpoint_manager import CheckpointStore
from extraction.full_extractor import iter_full
from extraction.incremental_extractor import iter_batches, watermark_filter
from khaata_discovery.classify import classify_collection
from khaata_discovery.settings import Settings
from monitoring.logging import new_run_id, setup_logging
from monitoring.metrics import CollectionRun, PipelineReport
from monitoring.reports import write_run_report
from quality.data_quality import validate_batch
from transformation.normalize import to_analytics_row
from warehouse.parquet_writer import write_parquet
from warehouse.s3_writer import upload_tree


def _newest(docs: list[dict[str, Any]]) -> datetime | None:
    stamps = []
    for doc in docs:
        value = doc.get("updatedAt") or doc.get("createdAt")
        if isinstance(value, datetime):
            stamps.append(value if value.tzinfo else value.replace(tzinfo=timezone.utc))
    return max(stamps) if stamps else None


def sync_collection(
    coll: Any,
    settings: Settings,
    *,
    run_id: str,
    mode: str,
    start: datetime | None = None,
    end: datetime | None = None,
    checkpoints: CheckpointStore,
    warehouse_dir: Path,
    errors_dir: Path,
) -> CollectionRun:
    log = setup_logging()
    started = datetime.now(timezone.utc)
    metrics = CollectionRun(collection=coll.name, started_at=started.isoformat(), dry_run=settings.dry_run)
    klass = classify_collection(coll.name, set())
    if klass.priority == "P4":
        log.info("skip P4 collection %s", coll.name)
        metrics.finish()
        return metrics

    query: dict[str, Any] = {}
    if mode == "incremental":
        last = checkpoints.last_timestamp(coll.name) or start
        query = watermark_filter(last, timedelta(minutes=settings.overlap_minutes))
        if end:
            query.setdefault("updatedAt", {})["$lte"] = end
    elif start or end:
        rng: dict[str, Any] = {}
        if start:
            rng["$gte"] = start
        if end:
            rng["$lte"] = end
        query = {"createdAt": rng}

    failed = 0
    newest: datetime | None = None
    written_rows: list[dict[str, Any]] = []
    batches = iter_full(coll, settings) if mode == "full" and not query else iter_batches(coll, query, settings)

    for batch in batches:
        metrics.documents_read += len(batch)
        newest = _newest(batch) or newest
        for doc in batch:
            try:
                written_rows.append(
                    to_analytics_row(doc, collection=coll.name, enable_pii_filter=settings.enable_pii_filter)
                )
            except Exception as err:
                failed += 1
                metrics.documents_failed += 1
                metrics.error_count += 1
                errors_dir.mkdir(parents=True, exist_ok=True)
                with (errors_dir / f"{coll.name}.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(
                        json.dumps(
                            {
                                "collection": coll.name,
                                "document_id": str(doc.get("_id")),
                                "error_type": type(err).__name__,
                                "error_message": str(err),
                                "pipeline_run_id": run_id,
                            }
                        )
                        + "\n"
                    )
        quality = validate_batch(written_rows[-len(batch) :])
        if not quality["ok"]:
            log.warning("quality %s %s", coll.name, quality)

    if settings.dry_run:
        log.info("DRY_RUN %s read=%s skip write", coll.name, metrics.documents_read)
    else:
        paths = write_parquet(written_rows, warehouse_dir, collection=coll.name, run_id=run_id)
        metrics.documents_written = len(written_rows)
        metrics.bytes_written = sum(path.stat().st_size for path in paths)
        upload_tree(warehouse_dir / coll.name, settings, f"analytics/{coll.name}")

    checkpoints.save(
        coll.name,
        last_successful_timestamp=newest,
        run_id=run_id,
        documents_processed=metrics.documents_read,
        documents_failed=failed,
        status="dry_run" if settings.dry_run else "ok",
    )
    metrics.last_checkpoint = newest.isoformat() if newest else None
    metrics.finish()
    return metrics


def run_sync(
    db: Any,
    settings: Settings,
    *,
    collections: list[str] | None = None,
    mode: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> PipelineReport:
    run_id = new_run_id()
    mode = mode or settings.sync_mode
    output = Path(settings.output_dir)
    checkpoints = CheckpointStore(output / "checkpoints.json")
    report = PipelineReport(run_id=run_id)
    names = collections or [name for name in db.list_collection_names() if not name.startswith("system.")]
    for name in names:
        report.collections.append(
            sync_collection(
                db[name],
                settings,
                run_id=run_id,
                mode=mode,
                start=start,
                end=end,
                checkpoints=checkpoints,
                warehouse_dir=output / "warehouse",
                errors_dir=output / "errors" / run_id,
            )
        )
    write_run_report(report, output / "pipeline_runs" / f"{run_id}.json")
    return report
