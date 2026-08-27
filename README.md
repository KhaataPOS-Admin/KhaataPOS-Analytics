# KhaataPOS analytics

MongoDB Atlas (read-only) → Postgres warehouse → Apache Superset.

This repo is **only** the analytics stack. It is not the POS/ERP app. Run it on the analytics EC2, not on the API server.

```
Atlas MongoDB  →  ETL (hourly)  →  Postgres  →  Superset
```

Typed tables (`dim_tenant`, `dim_customer`, `fact_leads`, `fact_orders`, …) keep email/phone in full (`PII_MODE=full`) and a `display_id` next to every Mongo id (`slug`, `CUST-00042`, `ORD-…`).

Every other Mongo collection lands in `mongo_docs` (JSONB) plus a view `raw_<collection>` (example: `raw_products`, `raw_users`). OTP collections and password/token fields are skipped. After each ETL run, SQL Lab → `SELECT * FROM v_mongo_collections`.

Daily dashboard is created automatically: **Dashboards → KhaataPOS Daily** (`/superset/dashboard/daily/`). It shows today's leads, unpaid ₹2 signups, trials, paid shops, GMV, carts, payments, and ETL health (IST).

Clone:

```bash
git clone https://github.com/khaatapos/KhaataPOS-Analytics.git
cd KhaataPOS-Analytics
```

Never commit `.env`. Copy from `.env.example`.

See the Ubuntu steps after push: Docker install, `.env`, `docker compose up`, then open Superset on port 8088 (security group: your IP only).
