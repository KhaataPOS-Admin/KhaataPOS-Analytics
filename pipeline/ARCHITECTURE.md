# Architecture decision (before ETL)

KhaataPOS already has **216+ Mongoose collections**, shared-database multi-tenancy (`tenantId`), and a live always-on stack in `infra/analytics`:

MongoDB Atlas (read-only) → hourly ETL → Postgres `row_data` JSONB + ClickHouse `dim_*`/`fact_*` → Superset.

This document compares warehouse options and freezes the **target** architecture for the next phase. Discovery in this folder is the gate.

## Options

| | Pattern | Cost at this scale | Mongo load | Nested docs | Incremental | Superset | Ops |
|---|---------|--------------------|------------|-------------|-------------|----------|-----|
| A | Mongo → Superset | Low AWS, high Atlas | High (BI hits primary/secondary) | Poor | N/A | Awkward | Rejected: 216 collections, no semantic layer |
| B | Mongo → PostgreSQL → Superset | Medium (always-on PG) | Medium if incremental | JSONB possible, expensive scans | Yes | Good | Current *raw* half of `infra/analytics`. JSONB `SELECT` is costly |
| C | Mongo → S3 Parquet → Athena → Superset | **Lowest AWS for sporadic BI** | Low if incremental + secondary reads | Flatten/child tables in Parquet | Yes | Good via Athena | Pay per query + S3. Needs partition + curated views |
| D | Mongo → ClickHouse → Superset | Medium-high (RAM/EC2 always on) | Low if incremental | Excellent if modeled | Yes | Excellent | Current *curated* half. Fast, but t3.large 24×7 |
| E | Mongo → Redshift/Glue always-on | Highest | Low | Glue crawlers over-scan | Yes | Good | Rejected without a 24×7 analyst team |

## Decision for the warehouse (next phase)

**Primary: C — S3 Parquet (Snappy) + Athena + curated views + Superset.**

Reasons:

1. Analytics is bursty (owners/admins, not thousands of QPS). Athena idle cost is ~0.
2. Parquet + `year/month` partitions cut scan bytes vs JSONB Postgres.
3. Atlas stays source of truth; pipeline is read-only, secondaryPreferred, overlap watermark.
4. Existing ClickHouse can remain for *low-latency internal dashboards* until Athena views are proven. Do not run both as two full copies of all 216 collections.

**Do not** expose 216 raw collections to Superset. Curated P0/P1 tables only.

## Data layout (planned, not built)

```
s3://$S3_BUCKET/raw/mongodb/<collection>/year=YYYY/month=MM/  # immutable incremental parquet
s3://$S3_BUCKET/analytics/<table>/year=YYYY/month=MM/         # curated
s3://$S3_BUCKET/errors/<collection>/run_id=.../
```

Partition by `year`/`month` of `updated_at`/`created_at`. **Not** `tenant_id` (too many small files).

## Compute

Prefer a **scheduled** container (ECS Fargate / tiny batch) over always-on EC2/EMR/Glue. Lambda only if a collection batch fits memory and 15 minutes; orders/stock likely will not — use batch.

## Tenant safety

Every tenant-scoped curated table keeps `tenant_id`. Superset datasets must filter by tenant for non-platform users (enforced in the ETL/view layer later). Discovery only records `tenant_scoped`.
