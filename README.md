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

## Register drop-offs (leads)

Self-serve `/register` progress is stored in Mongo **`sales_leads`** (`source: register`). Super Admin → **Growth & Directory → Sales contacts**, filter **Register drop-offs**. `lastStepLabel` is the last wizard step: Business, Owner, Verify, Workspace, Password, Plan, Confirm.

| Step | Where it lands | Collection / view |
|------|----------------|-------------------|
| 1–7 wizard, left mid-way | Super Admin Growth → Register drop-offs | Mongo `sales_leads` (`source=register`, `convertedAt` empty) |
| Confirm done, ₹2 unpaid | Super Admin Growth → Unpaid signups | Mongo `tenants` (`trialMandateStatus != succeeded`) |
| Contact page form | Super Admin Growth → Contact form | Mongo `sales_leads` (`source=contact`) |
| Apply (legacy onboarding) | Super Admin Businesses / Analytics onboarding funnel | Mongo `onboarding_applications` |

ClickHouse (after ETL):

- `fact_leads` — all leads, including `source`, `last_step`, `last_step_label`, `converted`
- `v_register_funnel` — counts per register step
- `v_register_dropoffs` — people to call who did not finish signup
- `v_open_leads` — open contacts + drop-offs
- `v_unpaid_signups` — reserved shops waiting on ₹2
- `row_data.sales_leads` (Postgres) — raw Mongo JSON

Browser `localStorage` (`khaata.register.draft.v1`) is only on that device and is **not** a lead.

ClickHouse + Postgres + Superset on one box needs RAM. Prefer **t3.large (8 GB)** in Mumbai. This process uses about 35% of instance RAM for ClickHouse.

Never commit `.env`. Add `CLICKHOUSE_PASSWORD` to the existing `.env` on EC2, then:

```bash
cd ~/KhaataPOS-Analytics
git pull
echo 'CLICKHOUSE_PASSWORD=change_me_clickhouse' >> .env   # only if the line is missing
docker compose up -d --build --force-recreate
docker compose logs -f etl
```
