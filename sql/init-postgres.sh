#!/bin/bash
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
CREATE DATABASE khaatapos_warehouse;
CREATE DATABASE superset;
EOSQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname khaatapos_warehouse -f /sql/warehouse.sql
