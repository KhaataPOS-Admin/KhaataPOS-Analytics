from __future__ import annotations

KNOWN: dict[tuple[str, str], str] = {
    ("*", "_id"): "MongoDB document identifier",
    ("*", "tenantId"): "Owning tenant (shop) identifier",
    ("*", "tenant_id"): "Owning tenant (shop) identifier",
    ("*", "createdAt"): "Record creation timestamp (UTC)",
    ("*", "updatedAt"): "Record last-update timestamp (UTC)",
    ("*", "deletedAt"): "Soft-delete timestamp; null means the row is active",
    ("*", "branchId"): "Branch identifier within the tenant",
    ("*", "customerId"): "Customer identifier",
    ("*", "userId"): "User identifier",
    ("*", "employeeId"): "Employee identifier",
    ("*", "status"): "Business status of the record",
    ("customers", "customerCode"): "Business-facing customer code",
    ("customers", "name"): "Customer display name",
    ("customers", "email"): "Customer email (PII candidate)",
    ("customers", "phone"): "Customer phone (PII candidate)",
    ("orders", "orderNumber"): "Business-facing order number",
    ("orders", "grandTotal"): "Order grand total including tax",
    ("orders", "subtotal"): "Order subtotal before tax and fees",
    ("payments", "amount"): "Payment amount in document currency",
}


def describe(collection: str, source_field: str) -> str:
    if (collection, source_field) in KNOWN:
        return KNOWN[(collection, source_field)]
    if ("*", source_field) in KNOWN:
        return KNOWN[("*", source_field)]
    snake = source_field
    if snake.endswith("Id") or snake.endswith("_id"):
        return "Needs business confirmation"
    if snake in {"name", "email", "phone", "amount", "quantity", "total"}:
        return "Needs business confirmation"
    return "Needs business confirmation"
