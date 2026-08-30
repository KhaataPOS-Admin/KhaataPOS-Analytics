# Superset

## Today (ClickHouse)

From `infra/analytics`: `docker compose up -d`. Open `http://127.0.0.1:8088`. SQL Lab → ClickHouse `khaatapos_data`. Daily dashboard bootstrap: `superset/bootstrap_daily_dashboard.py`.

## Athena (after Parquet is in S3)

1. Run `pipeline/scripts/validate.py` and execute `outputs/athena/catalog.sql` in Athena.
2. `MSCK REPAIR TABLE` or `ALTER TABLE ... ADD PARTITION` for year/month.
3. Add Athena database in Superset (IAM that can only read `s3://bucket/analytics/` + Athena).
4. Import datasets from `pipeline/superset/datasets/datasets.yml`.
5. Optional views: `pipeline/superset/views/athena_views.sql`.
6. Turn off default `SELECT *` on raw prefixes. Use curated `dim_*` / `fact_*` only.
