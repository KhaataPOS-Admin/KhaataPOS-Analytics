CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS row_data;

CREATE TABLE IF NOT EXISTS ops.etl_watermarks (
  collection_name text PRIMARY KEY,
  last_updated_at timestamptz,
  last_run_at timestamptz NOT NULL DEFAULT now(),
  rows_upserted integer NOT NULL DEFAULT 0
);

DO $$
BEGIN
  IF to_regclass('public.etl_watermarks') IS NOT NULL THEN
    INSERT INTO ops.etl_watermarks (collection_name, last_updated_at, last_run_at, rows_upserted)
    SELECT collection_name, last_updated_at, last_run_at, rows_upserted
    FROM public.etl_watermarks
    ON CONFLICT (collection_name) DO NOTHING;
  END IF;
END $$;

GRANT USAGE ON SCHEMA ops TO PUBLIC;
GRANT USAGE ON SCHEMA row_data TO PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA ops GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA row_data GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO PUBLIC;
