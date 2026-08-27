#!/bin/bash
set -euo pipefail

echo "Waiting for Postgres..."
python - <<'PY'
import os, time
from sqlalchemy import create_engine, text
uri = os.environ["SUPERSET_DATABASE_URI"]
if uri.startswith("postgresql://"):
    uri = uri.replace("postgresql://", "postgresql+psycopg2://", 1)
engine = None
for _ in range(60):
    try:
        engine = create_engine(uri)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        break
    except Exception:
        time.sleep(2)
else:
    raise SystemExit("Postgres not ready")
PY

superset db upgrade

superset fab create-admin \
  --username "${SUPERSET_ADMIN_USERNAME}" \
  --firstname KhaataPOS \
  --lastname Admin \
  --email "${SUPERSET_ADMIN_EMAIL}" \
  --password "${SUPERSET_ADMIN_PASSWORD}" || true

superset init

echo "Starting Superset..."
exec /usr/bin/run-server.sh
