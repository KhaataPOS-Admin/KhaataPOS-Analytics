# Data model preview (not deployed)

Naming freeze from discovery:

* `tenantId` → `tenant_id`
* `_id` → `<entity>_id` (e.g. `customer_id`)
* business codes (`customerCode`, `orderNumber`, `code`) → `<entity>_display_id` or `<entity>_code`
* nested `address.city` → `address_city`
* arrays of objects → child tables later (`fact_order_items`), not giant parent rows
* timestamps stored UTC; IST only as derived reporting columns later

Column order for curated tables:

1. primary id  
2. display id  
3. tenant_id  
4. foreign keys  
5. attributes  
6. status  
7. amounts  
8. timestamps  
9. deleted_at  

Logical Superset domains after ETL (planned):

* Sales: `fact_orders`, `fact_payments`, `fact_refunds`
* Customers: `dim_customers`, memberships, loyalty
* Inventory: `fact_stock_movements`, `stock_balances`
* Finance: invoices, expenses, journal entries
* HR: `dim_employees`, `fact_attendance`

Exact columns must come from `data_dictionary.csv` after a live Atlas discovery run — do not invent them.
