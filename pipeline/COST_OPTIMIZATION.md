# Cost optimization notes

* Do not ETL all 216 collections into Superset. Use P0/P1 from `analytics_classification.json`.
* Exclude OTP/session/idempotency collections (P4).
* Incremental `updatedAt`/`createdAt` with 5-minute overlap; dedupe on `_id`.
* Soft deletes: keep `deleted_at`, do not drop history.
* Never partition by `tenant_id`.
* Secrets: `sensitivity=never` fields stay out of curated Parquet.
* Keep the existing ClickHouse stack only until Athena curated views match the daily dashboard; then stop duplicating facts.
