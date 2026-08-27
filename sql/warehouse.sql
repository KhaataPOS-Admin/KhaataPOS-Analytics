CREATE TABLE IF NOT EXISTS etl_watermarks (
  collection_name text PRIMARY KEY,
  last_updated_at timestamptz,
  last_run_at timestamptz NOT NULL DEFAULT now(),
  rows_upserted integer NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS dim_tenant (
  tenant_id text PRIMARY KEY,
  slug text,
  name text,
  business_type text,
  status text,
  registration_status text,
  city text,
  state text,
  country text,
  trial_mandate_status text,
  self_serve boolean,
  created_at timestamptz,
  updated_at timestamptz,
  loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS dim_tenant_status_idx ON dim_tenant (status);
CREATE INDEX IF NOT EXISTS dim_tenant_type_idx ON dim_tenant (business_type);

CREATE TABLE IF NOT EXISTS dim_customer (
  customer_id text PRIMARY KEY,
  tenant_id text NOT NULL,
  customer_code text,
  name text,
  phone_masked text,
  email_domain text,
  city text,
  state text,
  segment text,
  status text,
  total_orders integer,
  total_spent numeric(14, 2),
  first_order_at timestamptz,
  last_order_at timestamptz,
  last_activity_at timestamptz,
  created_at timestamptz,
  updated_at timestamptz,
  loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS dim_customer_tenant_idx ON dim_customer (tenant_id);
CREATE INDEX IF NOT EXISTS dim_customer_last_order_idx ON dim_customer (last_order_at);

CREATE TABLE IF NOT EXISTS fact_leads (
  lead_id text PRIMARY KEY,
  name text,
  email_domain text,
  phone_masked text,
  company_name text,
  business_type text,
  plan_slug text,
  status text,
  message_present boolean,
  created_at timestamptz,
  updated_at timestamptz,
  loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS fact_leads_created_idx ON fact_leads (created_at);
CREATE INDEX IF NOT EXISTS fact_leads_status_idx ON fact_leads (status);

CREATE TABLE IF NOT EXISTS fact_subscriptions (
  subscription_id text PRIMARY KEY,
  tenant_id text NOT NULL,
  plan_slug text,
  plan_name text,
  status text,
  billing_cycle text,
  amount numeric(14, 2),
  currency text,
  trial_ends_at timestamptz,
  current_period_end timestamptz,
  cancelled_at timestamptz,
  created_at timestamptz,
  updated_at timestamptz,
  loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS fact_subscriptions_tenant_idx ON fact_subscriptions (tenant_id);
CREATE INDEX IF NOT EXISTS fact_subscriptions_status_idx ON fact_subscriptions (status);

CREATE TABLE IF NOT EXISTS fact_orders (
  order_id text PRIMARY KEY,
  tenant_id text NOT NULL,
  branch_id text,
  customer_id text,
  order_number text,
  source text,
  order_type text,
  status text,
  payment_status text,
  item_count integer,
  subtotal numeric(14, 2),
  tax_total numeric(14, 2),
  discount_total numeric(14, 2),
  grand_total numeric(14, 2),
  is_cart boolean,
  is_unpaid boolean,
  completed_at timestamptz,
  created_at timestamptz,
  updated_at timestamptz,
  loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS fact_orders_tenant_created_idx ON fact_orders (tenant_id, created_at);
CREATE INDEX IF NOT EXISTS fact_orders_status_idx ON fact_orders (status);
CREATE INDEX IF NOT EXISTS fact_orders_source_idx ON fact_orders (source);
CREATE INDEX IF NOT EXISTS fact_orders_unpaid_idx ON fact_orders (is_unpaid) WHERE is_unpaid;

CREATE TABLE IF NOT EXISTS fact_order_lines (
  order_id text NOT NULL,
  line_no integer NOT NULL,
  tenant_id text NOT NULL,
  product_id text,
  product_name text,
  quantity numeric(14, 3),
  unit_price numeric(14, 2),
  line_total numeric(14, 2),
  created_at timestamptz,
  PRIMARY KEY (order_id, line_no)
);

CREATE INDEX IF NOT EXISTS fact_order_lines_tenant_idx ON fact_order_lines (tenant_id, created_at);

CREATE TABLE IF NOT EXISTS fact_payments (
  payment_id text PRIMARY KEY,
  tenant_id text NOT NULL,
  order_id text,
  customer_id text,
  amount numeric(14, 2),
  refunded_amount numeric(14, 2),
  currency text,
  method text,
  provider text,
  status text,
  created_at timestamptz,
  updated_at timestamptz,
  loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS fact_payments_tenant_created_idx ON fact_payments (tenant_id, created_at);
CREATE INDEX IF NOT EXISTS fact_payments_status_idx ON fact_payments (status);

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
