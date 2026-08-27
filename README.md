# KhaataPOS analytics

MongoDB Atlas (read-only) → clean tables in Postgres → Apache Superset charts.

This repo is **only** the analytics stack. It is not the POS/ERP app. Run it on the analytics EC2, not on the API server.

```
Atlas MongoDB  →  ETL (hourly)  →  Postgres  →  Superset :8088
```

Clone:

```bash
git clone https://github.com/khaatapos/KhaataPOS-Analytics.git
cd KhaataPOS-Analytics
```

Never commit `.env`. Copy from `.env.example`.

See the Ubuntu steps after push: Docker install, `.env`, `docker compose up`, then open Superset on port 8088 (security group: your IP only).
