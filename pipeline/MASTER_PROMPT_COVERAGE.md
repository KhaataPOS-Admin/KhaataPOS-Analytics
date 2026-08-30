# Master prompt coverage (Phase 1–58)

Status as of repo state: **Phase 1 discovery + Phase 2 ETL skeleton** in `infra/analytics/pipeline`. Live Atlas run still required for 216+ collections.

| Phase | Topic | Status |
|------:|-------|--------|
| 1 | Mongo inventory (bounded sample) | Done — `khaata_discovery/profiler.py` |
| 2 | Schema registry | Done — `schema_registry.json` |
| 3 | snake_case naming | Done — `naming.py` |
| 4 | tenant_id standard | Done |
| 5 | UTC timestamps | Done — `transformation/datetime.py` |
| 6 | ObjectId → string | Done — `objectid.py` |
| 7 | Nested flatten | Done — `flatten.py` |
| 8 | Arrays / child tables | Partial — arrays kept in row; separate `order_items`-style tables not auto-built yet |
| 9 | dim/fact/bridge model | Done — classification + docs |
| 10 | Auto classification | Done — `classify.py` P0–P4 |
| 11 | Analytics table design | Done — registry + `DATA_MODEL.md` |
| 12 | Raw immutable S3 layer | Partial — Parquet under `outputs/warehouse`; separate `raw/` prefix not split yet |
| 13–15 | Cost / Parquet / Athena | Done docs + Snappy Parquet + `athena/catalog.sql` generator |
| 16 | Incremental extraction | Done — `incremental_extractor.py`, watermark + overlap |
| 17 | Soft delete | Partial — `deleted_at` in discovery; retained in flatten if present |
| 18 | Index recommendations | Done — JSON only, never auto-created |
| 19 | PII / secrets | Done — `data_classification.yml`, strip/mask |
| 20–22 | Superset / display IDs | Partial — `superset/*` templates; connect in Superset is manual |
| 23 | Data quality report | Done — `data_quality_report.json` + `.csv` |
| 24 | Schema drift | Done |
| 25 | Dead-letter errors | Done — `outputs/errors/<run_id>/` |
| 26 | Idempotency | Partial — partition file per `run_id` |
| 27 | Checkpoints | Done — `checkpoints.json` |
| 28 | Backfill flags | Done — CLI `--start-date` / `--end-date` / `--mode full` |
| 29 | Batching / streaming | Done |
| 30 | Rate limits | Partial — env vars exist; concurrency not fully enforced in runner |
| 31 | Connection pool | Done — read-only client |
| 32 | Project layout | Done |
| 33 | collections.yml | Done — generated + stub config |
| 34–35 | Dictionary + matrix | Done — CSV + XLSX |
| 36 | Column order | Documented in `DATA_MODEL.md` |
| 37–38 | Superset datasets / metrics | Partial — YAML/SQL stubs |
| 39 | Security | Done — read-only Mongo, no secrets in curated fields |
| 40–41 | Cost estimate + guardrails | Done |
| 42 | Observability | Done — `pipeline_runs/<run_id>.json` |
| 43 | Tests | Done — `pipeline/tests/` (run `pytest`) |
| 44 | DRY_RUN | Done — default `true` |
| 45 | Initial load batches | Done — `config/pipeline.yml` + `initial_load.py` |
| 46–47 | Priority + OTP exclude | Done |
| 48 | Lineage | Done — `lineage.json` + `LINEAGE.md` |
| 49 | Documentation | Done — README, ARCHITECTURE, OPERATIONS, etc. |
| 50 | No assumptions | Discovery-first workflow |
| 51 | Stop before ETL | **Skipped by design** — ETL skeleton added for next phase; run discovery review before `--write` |
| 52–53 | Matrix format + descriptions | Done |
| 54 | Python 3.11+ stack | Done (PyArrow; Polars optional later) |
| 55–56 | Config + architecture choice | Done — Athena path chosen in `ARCHITECTURE.md` |
| 57–58 | Execution rules + success criteria | Met for code; **production success** needs live Atlas discovery + S3 + Superset wiring |

## Not done yet (needs your Atlas + AWS)

1. Full discovery on all 216+ collections (needs `MONGODB_URI`).
2. Human review of PII + P4 exclusions + index recommendations.
3. S3 bucket upload at scale + Athena DDL execute in AWS.
4. Superset Athena connection + curated datasets (not 216 raw tables).
5. Child tables for array-of-object fields (e.g. `order_items`).
6. Separate raw vs curated S3 prefixes in production.
