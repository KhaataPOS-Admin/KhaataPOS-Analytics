# KhaataPOS analytics

MongoDB Atlas (read-only) → raw Postgres + cleaned ClickHouse → Apache Superset.

```
Atlas MongoDB
      │
      ▼
   ETL (hourly)
      │
      ├── PostgreSQL  db=khaatapos_warehouse  schema=row_data     ← raw JSON tables
      └── ClickHouse  database=khaatapos_data                     ← typed / formatted
                      database=system                             ← system.tables, columns, …
```

SQL Lab:

1. **PostgreSQL row_data** → schema `row_data` → one table per Mongo collection (`orders`, `customers`, `products`, …). Column `doc` is the raw JSONB.
2. **ClickHouse khaatapos_data** → `dim_*`, `fact_*`, plus the same collection names with flattened columns + `display_id`.
3. **ClickHouse system** → `system.tables`, `system.databases`, `system.columns`, `system.parts`.

Daily dashboard: **Dashboards → KhaataPOS Daily**.

ClickHouse + Postgres + Superset on one box needs RAM. Prefer **t3.large (8 GB)** in Mumbai. This process uses about 35% of instance RAM for ClickHouse.

Never commit `.env`. Add `CLICKHOUSE_PASSWORD` to the existing `.env` on EC2, then:

```bash
cd ~/KhaataPOS-Analytics
git pull
echo 'CLICKHOUSE_PASSWORD=change_me_clickhouse' >> .env   # only if the line is missing
docker compose up -d --build --force-recreate
docker compose logs -f etl
```
