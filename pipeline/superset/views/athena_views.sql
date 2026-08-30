-- Curated Athena views for Superset. Replace database name if needed.
-- Do not SELECT * from raw JSON.

CREATE OR REPLACE VIEW khaatapos_analytics.sales_orders AS
SELECT *
FROM khaatapos_analytics.fact_orders;

CREATE OR REPLACE VIEW khaatapos_analytics.customers AS
SELECT *
FROM khaatapos_analytics.dim_customers;

CREATE OR REPLACE VIEW khaatapos_analytics.sales_payments AS
SELECT *
FROM khaatapos_analytics.fact_payments;
