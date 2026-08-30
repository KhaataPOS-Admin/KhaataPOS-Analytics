# Lineage

Machine-readable edges: `outputs/lineage_preview.json` after discovery.

Pattern:

```
dim_customers.customer_id  ← customers._id
dim_customers.tenant_id    ← customers.tenantId
fact_orders.order_id       ← orders._id
```

The live file is generated; this document is the rule. Secrets (`sensitivity=never`) are omitted from lineage so they never appear as Superset columns.
