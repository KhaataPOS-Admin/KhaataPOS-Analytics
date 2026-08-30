# KhaataPOS analytics (single folder)

Sab analytics yahin hai: `infra/analytics`.

Pehle do folders isliye alag the kyunki **ClickHouse + Superset live stack** pehle se EC2 pe chal raha tha, aur naya **governed warehouse** (discovery → Parquet → Athena) alag package me likha gaya tha taaki production compose toot na jaye. Ab dono **ek hi folder** me hain:

| Path | Role |
|------|------|
| `etl/` + `docker-compose.yml` + `superset/` | **Live aaj:** Mongo (read-only) → Postgres JSON + ClickHouse → Superset |
| `pipeline/` | **Master prompt warehouse:** schema discovery, incremental extract, Parquet, Athena DDL, quality, checkpoints |

Mongo source of truth rehta hai. Pipeline Mongo ko **kabhi write nahi** karti.

Target architecture (cost): Mongo → incremental extract → S3 Parquet → Athena → Superset curated views. ClickHouse tab tak daily dashboard ke liye chal sakta hai.

---

# Step-by-step (naya warehouse)

Laptop pe Python 3.12+. Atlas pe **read-only** user banao (`read` on `saasaurant` only).

## 1. Environment

```bash
cd infra/analytics
cp pipeline/.env.example .env
# .env me MONGODB_URI bharo. URI git me mat daalna.
```

Zaroori keys:

```
MONGODB_URI=mongodb+srv://analytics_reader:...@cluster/saasaurant
MONGODB_DATABASE=saasaurant
DRY_RUN=true
AWS_REGION=ap-south-1
S3_BUCKET=                     # pehle khali; Parquet local outputs me likhega
ATHENA_DATABASE=khaatapos_analytics
```

## 2. Python venv

```bash
cd infra/analytics/pipeline
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

## 3. Tests

```bash
python -m pytest
```

## 4. Schema discovery (Atlas pe load kam: sample + indexes, full scan nahi)

```bash
python scripts/discover.py --output-dir outputs
```

Isse milta hai: `collection_inventory`, `schema_registry.json`, `data_dictionary.xlsx`, `table_column_matrix.xlsx`, `pii_candidates.json`, `index_recommendations.json`, `lineage_preview.json`, `analytics_classification.json`.

**Pehle ye files review karo** — P4 (OTP/sessions) Superset me nahi jaani chahiye. `index_recommendations.json` Atlas pe khud apply karo; pipeline index create nahi karti.

## 5. Dry-run extract (Mongo read, Parquet write nahi)

```bash
python scripts/incremental_sync.py --collection customers --collection orders
```

`DRY_RUN=true` default. Checkpoint + run report `outputs/pipeline_runs/` me aata hai.

## 6. Local Parquet write (phir bhi Mongo read-only)

```bash
python scripts/incremental_sync.py --write --collection customers
python scripts/initial_load.py --write --collection tenants --collection branches
```

Files: `outputs/warehouse/<collection>/year=YYYY/month=MM/*.parquet` (Snappy).

Backfill:

```bash
python scripts/incremental_sync.py --write --mode full --collection orders --start-date 2026-01-01 --end-date 2026-01-31
```

## 7. Athena catalog SQL

```bash
python scripts/validate.py
```

`outputs/athena/catalog.sql` — AWS console / Athena query editor me chalao **baad** S3 upload ke.

S3 enable: `.env` me `S3_BUCKET=...` set karo. Sync `--write` ke baad objects `s3://$S3_BUCKET/analytics/<collection>/` pe jayenge.

## 8. Superset

**Aaj (live):** `docker compose up -d` isi folder se — ClickHouse datasets.  
**Baad me (Athena):** `pipeline/SUPERSET_SETUP.md` + `pipeline/superset/views/athena_views.sql`. `SELECT *` raw JSON pe mat chalao.

---

# Live ClickHouse stack (existing)

Purana ETL **raw JSON `doc` column** me dump karta tha — ab har field alag typed column me aati hai (`code`, `name`, `tenant_id`, …). Superset me sirf **ek** database dikhega: **KhaataPOS Analytics**.

```bash
cd infra/analytics
# .env: MONGODB_URI, POSTGRES_PASSWORD, CLICKHOUSE_PASSWORD
docker compose up -d --build
docker compose logs -f etl
```

**EC2 pe upgrade (analytics.khaatapos.com):**

```bash
cd infra/analytics
git pull
docker compose up -d --build etl superset
docker compose exec superset python /app/pythonpath/bootstrap_daily_dashboard.py
```

Pehli sync ke baad `account_categories` jaisi tables me `doc` column hata diya jayega; data ab `account_category_id`, `code`, `name`, `tenant_id` columns me dikhega.

Purane rows ko dubara likhne ke liye (optional, ek baar):

```bash
docker compose exec postgres psql -U analytics -d khaatapos_warehouse -c \
  "DELETE FROM ops.etl_watermarks WHERE collection_name LIKE 'mongo:%';"
docker compose restart etl
```

SQL Lab me **sirf `KhaataPOS Analytics`** use karo. Dashboards ke liye `dim_*`, `fact_*`, `v_*` views best hain. Raw collection tables (`account_groups`, …) ab flattened columns ke saath hain — `doc` nahi.

Superset: `http://127.0.0.1:8088`. Details: pehle wala EC2 flow same hai.

---

# Safety

- Mongo: `secondaryPreferred`, `retryWrites=false`, pool 2, `maxTimeMS` on samples
- Secrets/OTP curated layer me nahi
- Soft delete: `deleted_at` retain
- Failed document: `outputs/errors/<run_id>/` — baaki collections chalti rehti hain
- Idempotent-ish: same run_id parquet overwrite; checkpoint watermark + 5 min overlap

Docs: `pipeline/ARCHITECTURE.md`, `pipeline/AWS_COST_ESTIMATE.md`, `pipeline/OPERATIONS.md`, `pipeline/DATA_MODEL.md`.
