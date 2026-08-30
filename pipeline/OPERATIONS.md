# Operations — discovery only

## Safety

* Read-only Mongo client: `retryWrites=False`, `secondaryPreferred`, pool size 2.
* No index creation, no updates, no deletes.
* Sampling uses `_id` sort + `limit` + `maxTimeMS`, not unbounded `find()`.

## First production run

1. Create Atlas user `analytics_reader` with `read` on `saasaurant` only.
2. Set `MONGODB_URI` in the environment (not git).
3. `python scripts/discover.py --output-dir outputs`
4. Review `pii_candidates.json` and `index_recommendations.json` with engineering.
5. **Stop.** Do not start extraction until that review.

## Schema drift

Later runs compare the new `schema_registry.json` to the previous file in the output directory. First run is `baseline`. Type changes are warnings, not silent string casts.

## Troubleshooting

| Symptom | Check |
|---------|--------|
| Exit 2, URI missing | Export `MONGODB_URI` or put it in `infra/analytics/.env` |
| Timeouts | Lower `SCHEMA_SAMPLE_SIZE`; confirm `_id` index exists |
| Empty collections | `estimated_count=0` is valid |
| Primary load | URI must not force `primary`; use `secondaryPreferred` |
