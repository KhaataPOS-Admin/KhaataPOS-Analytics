#!/bin/bash
set -euo pipefail

echo "Waiting for Postgres..."
python - <<'PY'
import os
import socket
import time

from sqlalchemy import create_engine, text

uri = os.environ["SUPERSET_DATABASE_URI"]
if uri.startswith("postgresql://"):
    uri = uri.replace("postgresql://", "postgresql+psycopg2://", 1)

for _ in range(60):
    try:
        sock = socket.create_connection(("postgres", 5432), 3)
        sock.close()
        break
    except OSError:
        time.sleep(2)
else:
    raise SystemExit("Postgres port not open")

admin_uri = uri.rsplit("/", 1)[0] + "/postgres"
engine = create_engine(admin_uri, isolation_level="AUTOCOMMIT")
with engine.connect() as conn:
    exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = 'superset'")).scalar()
    if not exists:
        conn.execute(text("CREATE DATABASE superset"))

for _ in range(30):
    try:
        engine = create_engine(uri)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        break
    except Exception as exc:
        print(exc)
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

python /app/pythonpath/bootstrap_daily_dashboard.py || echo "WARN: daily dashboard bootstrap skipped"

echo "Starting Superset..."
exec /usr/bin/run-server.sh
