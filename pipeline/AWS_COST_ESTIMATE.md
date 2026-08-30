# AWS cost estimate (planning, not a bill)

Assumptions (replace with Atlas metrics after discovery runs in production):

* ~220 collections, many small
* Hot facts (`orders`, `payments`, `stock_movements`) dominate bytes
* Incremental every 6 hours, 5-minute overlap
* Mumbai `ap-south-1`
* Curated Parquet ~15–40% of raw BSON due to column prune + Snappy
* Analysts: a few dozen Athena queries/day, not `SELECT *` on raw

## Drivers

| Driver | What makes it grow | Guardrail |
|--------|--------------------|-----------|
| S3 storage | Full history + raw + curated | Lifecycle raw → IA after 90 days; one curated copy |
| S3 API | Tiny files / many partitions | Month partitions, 128 MB row groups |
| Athena | Bytes scanned | Parquet, partition prune, curated views, no `SELECT *` |
| Compute | Always-on ETL | Scheduled Fargate; do not add EMR |
| Data transfer | Atlas egress | Project only needed fields; secondary reads; same-region AWS |
| Mongo Atlas | Full scans, `$sample` on huge colls | `estimatedDocumentCount` + `_id` head/tail sample; indexed `updatedAt` |

## Idle vs query

ClickHouse/Postgres on a t3.large 24×7 (current `infra/analytics`) is a **fixed** monthly VM + EBS cost even if nobody opens Superset.

Athena is ~\$5/TB scanned (check current Mumbai price). Ten 50 MB curated scans/day ≈ a few cents.

If the team lives in SQL Lab all day on unpartitioned JSON, Athena can exceed the VM. That is why discovery marks P4 collections excluded and why the next phase must forbid raw `SELECT *` datasets.

## Mongo impact

Schema discovery: one bounded sample per collection per run. Default 2000 docs via `_id` index, `maxTimeMS` cap, pool size 2. This is cheaper than `$sample` on multi-million collections.

Index recommendations are **written to JSON only**. Never created automatically.

## Order of magnitude (illustrative)

| Item | Light usage | Heavy SQL Lab on raw |
|------|-------------|----------------------|
| S3 (100 GB curated+raw) | low tens of USD | same + versions |
| Athena | < \$10 | hundreds if scanning JSON |
| Fargate 4×/day 20 min | low tens | same |
| Atlas extra | small if indexed | large if unindexed watermarks |

## Guardrails (cost_controls.yml)

* Parquet + Snappy
* Incremental default
* Curated views for Superset
* Result reuse on Athena workgroup
* Max concurrent collections = 2
* DRY_RUN for discovery
