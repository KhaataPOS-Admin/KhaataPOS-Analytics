ALTER TABLE dim_tenant ADD COLUMN IF NOT EXISTS display_id text;
ALTER TABLE dim_tenant ADD COLUMN IF NOT EXISTS email text;
ALTER TABLE dim_tenant ADD COLUMN IF NOT EXISTS phone text;

ALTER TABLE dim_customer ADD COLUMN IF NOT EXISTS display_id text;
ALTER TABLE dim_customer ADD COLUMN IF NOT EXISTS tenant_display_id text;
ALTER TABLE dim_customer ADD COLUMN IF NOT EXISTS email text;
ALTER TABLE dim_customer ADD COLUMN IF NOT EXISTS phone text;

ALTER TABLE fact_leads ADD COLUMN IF NOT EXISTS display_id text;
ALTER TABLE fact_leads ADD COLUMN IF NOT EXISTS email text;
ALTER TABLE fact_leads ADD COLUMN IF NOT EXISTS phone text;
ALTER TABLE fact_leads ADD COLUMN IF NOT EXISTS message text;

ALTER TABLE fact_subscriptions ADD COLUMN IF NOT EXISTS display_id text;
ALTER TABLE fact_subscriptions ADD COLUMN IF NOT EXISTS tenant_display_id text;

ALTER TABLE fact_orders ADD COLUMN IF NOT EXISTS display_id text;
ALTER TABLE fact_orders ADD COLUMN IF NOT EXISTS tenant_display_id text;
ALTER TABLE fact_orders ADD COLUMN IF NOT EXISTS customer_display_id text;

ALTER TABLE fact_order_lines ADD COLUMN IF NOT EXISTS display_id text;
ALTER TABLE fact_order_lines ADD COLUMN IF NOT EXISTS tenant_display_id text;
ALTER TABLE fact_order_lines ADD COLUMN IF NOT EXISTS product_display_id text;

ALTER TABLE fact_payments ADD COLUMN IF NOT EXISTS display_id text;
ALTER TABLE fact_payments ADD COLUMN IF NOT EXISTS tenant_display_id text;
ALTER TABLE fact_payments ADD COLUMN IF NOT EXISTS order_display_id text;

CREATE TABLE IF NOT EXISTS mongo_docs (
  collection_name text NOT NULL,
  document_id text NOT NULL,
  display_id text,
  tenant_id text,
  tenant_display_id text,
  created_at timestamptz,
  updated_at timestamptz,
  doc jsonb NOT NULL,
  loaded_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (collection_name, document_id)
);

CREATE INDEX IF NOT EXISTS mongo_docs_collection_idx ON mongo_docs (collection_name);
CREATE INDEX IF NOT EXISTS mongo_docs_tenant_idx ON mongo_docs (tenant_display_id);
CREATE INDEX IF NOT EXISTS mongo_docs_updated_idx ON mongo_docs (updated_at);

CREATE INDEX IF NOT EXISTS dim_tenant_display_idx ON dim_tenant (display_id);
CREATE INDEX IF NOT EXISTS dim_customer_display_idx ON dim_customer (display_id);
CREATE INDEX IF NOT EXISTS fact_leads_display_idx ON fact_leads (display_id);
CREATE INDEX IF NOT EXISTS fact_orders_display_idx ON fact_orders (display_id);
CREATE INDEX IF NOT EXISTS mongo_docs_display_idx ON mongo_docs (display_id);

CREATE OR REPLACE VIEW v_mongo_collections AS
SELECT
  collection_name,
  count(*) AS documents,
  max(updated_at) AS last_updated_at,
  max(loaded_at) AS last_loaded_at
FROM mongo_docs
GROUP BY collection_name
ORDER BY collection_name;
