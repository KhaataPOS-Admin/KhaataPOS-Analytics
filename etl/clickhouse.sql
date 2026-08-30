CREATE DATABASE IF NOT EXISTS khaatapos_data;

CREATE TABLE IF NOT EXISTS khaatapos_data.dim_tenant
(
  tenant_id String,
  display_id String,
  slug String,
  name String,
  business_type String,
  status String,
  registration_status String,
  email String,
  phone String,
  city String,
  state String,
  country String,
  trial_mandate_status String,
  self_serve UInt8,
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY tenant_id;

CREATE TABLE IF NOT EXISTS khaatapos_data.dim_customer
(
  customer_id String,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  customer_code String,
  name String,
  phone String,
  phone_masked String,
  email String,
  email_domain String,
  city String,
  state String,
  segment String,
  status String,
  total_orders Int32,
  total_spent Float64,
  first_order_at Nullable(DateTime64(3, 'UTC')),
  last_order_at Nullable(DateTime64(3, 'UTC')),
  last_activity_at Nullable(DateTime64(3, 'UTC')),
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY customer_id;

CREATE TABLE IF NOT EXISTS khaatapos_data.dim_branch
(
  branch_id String,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  code String,
  name String,
  type String,
  email String,
  phone String,
  city String,
  state String,
  is_active UInt8,
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY branch_id;

CREATE TABLE IF NOT EXISTS khaatapos_data.dim_product
(
  product_id String,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  sku String,
  name String,
  slug String,
  type String,
  unit String,
  price Float64,
  currency String,
  is_active UInt8,
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY product_id;

CREATE TABLE IF NOT EXISTS khaatapos_data.dim_user
(
  user_id String,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  email String,
  phone String,
  first_name String,
  last_name String,
  realm String,
  status String,
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY user_id;

CREATE TABLE IF NOT EXISTS khaatapos_data.dim_employee
(
  employee_id String,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  employee_code String,
  first_name String,
  last_name String,
  email String,
  phone String,
  status String,
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY employee_id;

CREATE TABLE IF NOT EXISTS khaatapos_data.dim_vendor
(
  vendor_id String,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  name String,
  email String,
  phone String,
  gst_number String,
  is_active UInt8,
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY vendor_id;

CREATE TABLE IF NOT EXISTS khaatapos_data.fact_leads
(
  lead_id String,
  display_id String,
  name String,
  email String,
  email_domain String,
  phone String,
  phone_masked String,
  company_name String,
  business_type String,
  plan_slug String,
  status String,
  message String,
  message_present UInt8,
  source String,
  last_step Int8,
  last_step_label String,
  converted UInt8,
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY lead_id;

ALTER TABLE khaatapos_data.fact_leads ADD COLUMN IF NOT EXISTS source String DEFAULT 'contact';
ALTER TABLE khaatapos_data.fact_leads ADD COLUMN IF NOT EXISTS last_step Int8 DEFAULT -1;
ALTER TABLE khaatapos_data.fact_leads ADD COLUMN IF NOT EXISTS last_step_label String DEFAULT '';
ALTER TABLE khaatapos_data.fact_leads ADD COLUMN IF NOT EXISTS converted UInt8 DEFAULT 0;

CREATE TABLE IF NOT EXISTS khaatapos_data.fact_subscriptions
(
  subscription_id String,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  plan_slug String,
  plan_name String,
  status String,
  billing_cycle String,
  amount Float64,
  currency String,
  trial_ends_at Nullable(DateTime64(3, 'UTC')),
  current_period_end Nullable(DateTime64(3, 'UTC')),
  cancelled_at Nullable(DateTime64(3, 'UTC')),
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY subscription_id;

CREATE TABLE IF NOT EXISTS khaatapos_data.fact_orders
(
  order_id String,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  branch_id String,
  customer_id String,
  customer_display_id String,
  order_number String,
  source String,
  order_type String,
  status String,
  payment_status String,
  item_count Int32,
  subtotal Float64,
  tax_total Float64,
  discount_total Float64,
  grand_total Float64,
  is_cart UInt8,
  is_unpaid UInt8,
  completed_at Nullable(DateTime64(3, 'UTC')),
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY order_id;

CREATE TABLE IF NOT EXISTS khaatapos_data.fact_order_lines
(
  order_id String,
  line_no Int32,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  product_id String,
  product_display_id String,
  product_name String,
  quantity Float64,
  unit_price Float64,
  line_total Float64,
  created_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY (order_id, line_no);

CREATE TABLE IF NOT EXISTS khaatapos_data.fact_payments
(
  payment_id String,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  order_id String,
  order_display_id String,
  customer_id String,
  amount Float64,
  refunded_amount Float64,
  currency String,
  method String,
  provider String,
  status String,
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY payment_id;

CREATE TABLE IF NOT EXISTS khaatapos_data.fact_invoices
(
  invoice_id String,
  display_id String,
  tenant_id String,
  tenant_display_id String,
  order_id String,
  customer_id String,
  customer_display_id String,
  invoice_number String,
  type String,
  status String,
  currency String,
  amount_due Float64,
  amount_paid Float64,
  created_at Nullable(DateTime64(3, 'UTC')),
  updated_at Nullable(DateTime64(3, 'UTC')),
  loaded_at DateTime64(3, 'UTC'),
  ver UInt64
)
ENGINE = ReplacingMergeTree(ver)
ORDER BY invoice_id;

CREATE OR REPLACE VIEW khaatapos_data.v_daily_kpis AS
SELECT
  toDate(now('Asia/Kolkata')) AS as_of_date,
  (SELECT count() FROM khaatapos_data.fact_leads FINAL WHERE toDate(created_at, 'Asia/Kolkata') = toDate(now('Asia/Kolkata'))) AS leads_today,
  (SELECT count() FROM khaatapos_data.fact_leads FINAL WHERE toDate(created_at, 'Asia/Kolkata') = toDate(now('Asia/Kolkata')) - 1) AS leads_yesterday,
  (SELECT count() FROM khaatapos_data.fact_leads FINAL WHERE status = 'open') AS open_leads,
  (SELECT count() FROM khaatapos_data.dim_tenant FINAL WHERE self_serve = 1 AND trial_mandate_status != 'succeeded') AS unpaid_rupee2,
  (SELECT count() FROM khaatapos_data.dim_tenant FINAL WHERE toDate(created_at, 'Asia/Kolkata') = toDate(now('Asia/Kolkata'))) AS shops_today,
  (SELECT count() FROM khaatapos_data.fact_subscriptions FINAL WHERE status = 'trial') AS trials,
  (SELECT count() FROM khaatapos_data.fact_subscriptions FINAL WHERE status = 'active') AS paid_shops,
  (SELECT count() FROM khaatapos_data.fact_orders FINAL WHERE toDate(created_at, 'Asia/Kolkata') = toDate(now('Asia/Kolkata')) AND is_cart = 0) AS orders_today,
  (SELECT count() FROM khaatapos_data.fact_orders FINAL WHERE toDate(created_at, 'Asia/Kolkata') = toDate(now('Asia/Kolkata')) - 1 AND is_cart = 0) AS orders_yesterday,
  (SELECT ifNull(sum(grand_total), 0) FROM khaatapos_data.fact_orders FINAL WHERE toDate(created_at, 'Asia/Kolkata') = toDate(now('Asia/Kolkata')) AND is_cart = 0) AS gmv_today,
  (SELECT ifNull(sum(grand_total), 0) FROM khaatapos_data.fact_orders FINAL WHERE toDate(created_at, 'Asia/Kolkata') = toDate(now('Asia/Kolkata')) - 1 AND is_cart = 0) AS gmv_yesterday,
  (SELECT count() FROM khaatapos_data.fact_orders FINAL WHERE is_unpaid = 1) AS unpaid_orders,
  (SELECT count() FROM khaatapos_data.fact_orders FINAL WHERE is_cart = 1) AS open_carts,
  (SELECT count() FROM khaatapos_data.fact_payments FINAL WHERE toDate(created_at, 'Asia/Kolkata') = toDate(now('Asia/Kolkata')) AND status = 'successful') AS payments_ok_today,
  (SELECT count() FROM khaatapos_data.fact_payments FINAL WHERE toDate(created_at, 'Asia/Kolkata') = toDate(now('Asia/Kolkata')) AND status IN ('failed', 'cancelled', 'expired')) AS payments_failed_today;

CREATE OR REPLACE VIEW khaatapos_data.v_open_leads AS
SELECT display_id, name, email, phone, company_name, business_type, plan_slug, status, source, last_step, last_step_label, converted, message, created_at
FROM khaatapos_data.fact_leads FINAL
WHERE status = 'open';

CREATE OR REPLACE VIEW khaatapos_data.v_unpaid_signups AS
SELECT display_id, slug, name, email, phone, business_type, status, trial_mandate_status, created_at
FROM khaatapos_data.dim_tenant FINAL
WHERE self_serve = 1 AND trial_mandate_status != 'succeeded';

CREATE OR REPLACE VIEW khaatapos_data.v_stuck_orders AS
SELECT display_id, tenant_display_id, order_number, source, status, payment_status, grand_total, is_cart, is_unpaid, created_at
FROM khaatapos_data.fact_orders FINAL
WHERE is_cart = 1 OR is_unpaid = 1;

CREATE OR REPLACE VIEW khaatapos_data.v_gmv_by_day AS
SELECT
  toDate(created_at, 'Asia/Kolkata') AS day,
  countIf(is_cart = 0) AS orders,
  ifNull(sumIf(grand_total, is_cart = 0), 0) AS gmv,
  countIf(is_cart = 1) AS carts,
  countIf(is_unpaid = 1) AS unpaid
FROM khaatapos_data.fact_orders FINAL
WHERE created_at >= toDateTime(toDate(now('Asia/Kolkata')) - 29, 'Asia/Kolkata')
GROUP BY day;

CREATE OR REPLACE VIEW khaatapos_data.v_recent_payments AS
SELECT display_id, tenant_display_id, order_display_id, amount, method, provider, status, created_at
FROM khaatapos_data.fact_payments FINAL
WHERE created_at >= now() - INTERVAL 7 DAY;

CREATE OR REPLACE VIEW khaatapos_data.v_order_dropoff AS
SELECT source, status, payment_status, count() AS orders, ifNull(sum(grand_total), 0) AS gmv
FROM khaatapos_data.fact_orders FINAL
GROUP BY source, status, payment_status;

CREATE OR REPLACE VIEW khaatapos_data.v_saas_funnel AS
SELECT
  (SELECT count() FROM khaatapos_data.fact_leads FINAL) AS contact_form_leads,
  (SELECT count() FROM khaatapos_data.fact_leads FINAL WHERE status = 'open') AS open_leads,
  (SELECT count() FROM khaatapos_data.fact_leads FINAL WHERE source = 'register' AND converted = 0) AS register_dropoffs,
  (SELECT count() FROM khaatapos_data.dim_tenant FINAL WHERE self_serve = 1 AND trial_mandate_status != 'succeeded') AS unpaid_rupee2_signups,
  (SELECT count() FROM khaatapos_data.fact_subscriptions FINAL WHERE status = 'trial') AS active_trials,
  (SELECT count() FROM khaatapos_data.fact_subscriptions FINAL WHERE status = 'active') AS paid_subscriptions;

CREATE OR REPLACE VIEW khaatapos_data.v_register_funnel AS
SELECT
  last_step,
  last_step_label,
  count() AS reached,
  countIf(converted = 0 AND status = 'open') AS drop_off,
  countIf(converted = 1) AS converted_count
FROM khaatapos_data.fact_leads FINAL
WHERE source = 'register'
GROUP BY last_step, last_step_label;

CREATE OR REPLACE VIEW khaatapos_data.v_register_dropoffs AS
SELECT
  display_id,
  name,
  email,
  phone,
  company_name,
  business_type,
  plan_slug,
  last_step,
  last_step_label,
  status,
  created_at,
  updated_at
FROM khaatapos_data.fact_leads FINAL
WHERE source = 'register' AND converted = 0;

CREATE OR REPLACE VIEW khaatapos_data.v_etl_health AS
SELECT
  name AS collection_name,
  total_rows AS rows_upserted,
  metadata_modification_time AS last_run_at
FROM system.tables
WHERE database = 'khaatapos_data' AND engine LIKE '%MergeTree%';

CREATE OR REPLACE VIEW khaatapos_data.v_curated_catalog AS
SELECT name AS table_name, engine, total_rows
FROM system.tables
WHERE database = 'khaatapos_data'
  AND (
    name LIKE 'dim_%'
    OR name LIKE 'fact_%'
    OR name LIKE 'v_%'
  )
ORDER BY table_name;
