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

CREATE OR REPLACE VIEW v_daily_kpis AS
SELECT
  (now() AT TIME ZONE 'Asia/Kolkata')::date AS as_of_date,
  (SELECT count(*) FROM fact_leads WHERE (created_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date) AS leads_today,
  (SELECT count(*) FROM fact_leads WHERE (created_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date - 1) AS leads_yesterday,
  (SELECT count(*) FROM fact_leads WHERE status = 'open') AS open_leads,
  (SELECT count(*) FROM dim_tenant WHERE self_serve AND coalesce(trial_mandate_status, '') <> 'succeeded') AS unpaid_rupee2,
  (SELECT count(*) FROM dim_tenant WHERE (created_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date) AS shops_today,
  (SELECT count(*) FROM fact_subscriptions WHERE status = 'trial') AS trials,
  (SELECT count(*) FROM fact_subscriptions WHERE status = 'active') AS paid_shops,
  (SELECT count(*) FROM fact_orders WHERE (created_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date AND NOT coalesce(is_cart, false)) AS orders_today,
  (SELECT count(*) FROM fact_orders WHERE (created_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date - 1 AND NOT coalesce(is_cart, false)) AS orders_yesterday,
  (SELECT coalesce(sum(grand_total), 0) FROM fact_orders WHERE (created_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date AND NOT coalesce(is_cart, false)) AS gmv_today,
  (SELECT coalesce(sum(grand_total), 0) FROM fact_orders WHERE (created_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date - 1 AND NOT coalesce(is_cart, false)) AS gmv_yesterday,
  (SELECT count(*) FROM fact_orders WHERE coalesce(is_unpaid, false)) AS unpaid_orders,
  (SELECT count(*) FROM fact_orders WHERE coalesce(is_cart, false)) AS open_carts,
  (SELECT count(*) FROM fact_payments WHERE (created_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date AND status = 'successful') AS payments_ok_today,
  (SELECT count(*) FROM fact_payments WHERE (created_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date AND status IN ('failed', 'cancelled', 'expired')) AS payments_failed_today,
  (SELECT max(last_run_at) FROM etl_watermarks) AS etl_last_run;

CREATE OR REPLACE VIEW v_open_leads AS
SELECT display_id, name, email, phone, company_name, business_type, plan_slug, status, message, created_at
FROM fact_leads
WHERE status = 'open'
ORDER BY created_at DESC;

CREATE OR REPLACE VIEW v_unpaid_signups AS
SELECT display_id, slug, name, email, phone, business_type, status, trial_mandate_status, created_at
FROM dim_tenant
WHERE self_serve AND coalesce(trial_mandate_status, '') <> 'succeeded'
ORDER BY created_at DESC;

CREATE OR REPLACE VIEW v_stuck_orders AS
SELECT display_id, tenant_display_id, order_number, source, status, payment_status, grand_total, is_cart, is_unpaid, created_at
FROM fact_orders
WHERE coalesce(is_cart, false) OR coalesce(is_unpaid, false)
ORDER BY created_at DESC;

CREATE OR REPLACE VIEW v_gmv_by_day AS
SELECT
  (created_at AT TIME ZONE 'Asia/Kolkata')::date AS day,
  count(*) FILTER (WHERE NOT coalesce(is_cart, false)) AS orders,
  coalesce(sum(grand_total) FILTER (WHERE NOT coalesce(is_cart, false)), 0) AS gmv,
  count(*) FILTER (WHERE coalesce(is_cart, false)) AS carts,
  count(*) FILTER (WHERE coalesce(is_unpaid, false)) AS unpaid
FROM fact_orders
WHERE created_at >= ((now() AT TIME ZONE 'Asia/Kolkata')::date - 29)
GROUP BY 1
ORDER BY 1;

CREATE OR REPLACE VIEW v_recent_payments AS
SELECT display_id, tenant_display_id, order_display_id, amount, method, provider, status, created_at
FROM fact_payments
WHERE created_at >= now() - interval '7 days'
ORDER BY created_at DESC;

CREATE OR REPLACE VIEW v_etl_health AS
SELECT collection_name, last_updated_at, last_run_at, rows_upserted
FROM etl_watermarks
ORDER BY last_run_at DESC NULLS LAST;

CREATE OR REPLACE VIEW v_saas_funnel AS
SELECT
  (SELECT count(*) FROM fact_leads) AS contact_form_leads,
  (SELECT count(*) FROM fact_leads WHERE status = 'open') AS open_leads,
  (SELECT count(*) FROM dim_tenant WHERE self_serve AND coalesce(trial_mandate_status, '') <> 'succeeded') AS unpaid_rupee2_signups,
  (SELECT count(*) FROM fact_subscriptions WHERE status = 'trial') AS active_trials,
  (SELECT count(*) FROM fact_subscriptions WHERE status = 'active') AS paid_subscriptions;

CREATE OR REPLACE VIEW v_order_dropoff AS
SELECT
  source,
  status,
  payment_status,
  count(*) AS orders,
  coalesce(sum(grand_total), 0) AS gmv
FROM fact_orders
GROUP BY 1, 2, 3;
