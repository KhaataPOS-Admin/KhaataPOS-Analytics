"""Load _id → display_id maps and enrich flat rows with FK display columns."""

from __future__ import annotations

import re
from typing import Any, Callable

from transform import resolve_business_display_id

FK_COLLECTION: dict[str, str] = {
    "tenantId": "tenants",
    "userId": "users",
    "customerId": "customers",
    "employeeId": "employees",
    "branchId": "branches",
    "productId": "products",
    "vendorId": "vendors",
    "orderId": "orders",
    "invoiceId": "invoices",
    "paymentId": "payments",
    "subscriptionId": "subscriptions",
    "groupId": "account_groups",
    "categoryId": "account_categories",
    "parentAccountId": "chart_of_accounts",
    "parentId": "chart_of_accounts",
    "accountId": "chart_of_accounts",
    "departmentId": "departments",
    "designationId": "designations",
    "roleId": "roles",
    "planId": "membership_plans",
    "purchaseOrderId": "purchase_orders",
    "journalEntryId": "journal_entries",
    "shiftId": "shifts",
    "tableId": "restaurant_tables",
    "campaignId": "notification_campaigns",
    "offerId": "offers",
    "recipeId": "recipes",
    "unitId": "units",
    "taxCategoryId": "tax_categories",
    "taxRateId": "tax_rates",
    "hsnCodeId": "hsn_codes",
    "walletAccountId": "wallet_accounts",
    "bankAccountId": "bank_accounts",
    "cashSessionId": "cash_sessions",
    "leaveTypeId": "leave_types",
    "leavePolicyId": "leave_policies",
    "payrollRunId": "payroll_runs",
    "reservationId": "reservations",
    "supportTicketId": "support_tickets",
    "referralProgramId": "referral_programs",
    "loyaltyAccountId": "loyalty_accounts",
    "segmentId": "customer_segments",
    "modifierGroupId": "modifier_groups",
    "stockBatchId": "stock_batches",
    "receivableId": "receivables",
    "payableId": "payables",
    "vendorPaymentId": "vendor_payments",
    "floorPlanId": "floor_plans",
    "stationId": "kitchen_stations",
}

FK_FALLBACK: dict[str, list[str]] = {
    "groupId": ["account_groups", "modifier_groups", "product_categories"],
    "categoryId": ["account_categories", "product_categories", "tax_categories"],
    "parentAccountId": ["chart_of_accounts", "account_categories"],
    "accountId": ["chart_of_accounts", "bank_accounts", "financial_cash_accounts"],
}

FK_DISPLAY_COLUMN: dict[str, str] = {
    "tenantId": "tenant_display_id",
    "userId": "display_user_id",
    "customerId": "customer_display_id",
    "employeeId": "employee_display_id",
    "branchId": "branch_display_id",
    "productId": "product_display_id",
    "vendorId": "vendor_display_id",
    "orderId": "order_display_id",
    "invoiceId": "invoice_display_id",
    "paymentId": "payment_display_id",
    "subscriptionId": "subscription_display_id",
    "groupId": "group_display_id",
    "categoryId": "category_display_id",
    "parentAccountId": "parentAccount_display_id",
    "parentId": "parent_display_id",
    "accountId": "account_display_id",
    "departmentId": "department_display_id",
    "designationId": "designation_display_id",
    "roleId": "role_display_id",
    "planId": "plan_display_id",
    "purchaseOrderId": "purchase_order_display_id",
    "journalEntryId": "journal_entry_display_id",
    "shiftId": "shift_display_id",
    "tableId": "table_display_id",
    "campaignId": "campaign_display_id",
    "offerId": "offer_display_id",
    "recipeId": "recipe_display_id",
    "unitId": "unit_display_id",
    "taxCategoryId": "tax_category_display_id",
    "taxRateId": "tax_rate_display_id",
    "hsnCodeId": "hsn_code_display_id",
    "walletAccountId": "wallet_account_display_id",
    "bankAccountId": "bank_account_display_id",
    "cashSessionId": "cash_session_display_id",
    "leaveTypeId": "leave_type_display_id",
    "leavePolicyId": "leave_policy_display_id",
    "payrollRunId": "payroll_run_display_id",
    "reservationId": "reservation_display_id",
    "supportTicketId": "support_ticket_display_id",
    "referralProgramId": "referral_program_display_id",
    "loyaltyAccountId": "loyalty_account_display_id",
    "segmentId": "segment_display_id",
    "modifierGroupId": "modifier_group_display_id",
    "stockBatchId": "stock_batch_display_id",
    "receivableId": "receivable_display_id",
    "payableId": "payable_display_id",
    "vendorPaymentId": "vendor_payment_display_id",
    "floorPlanId": "floor_plan_display_id",
    "stationId": "station_display_id",
}

LOOKUP_PREFIXES = (
    ("tenant", "tenants"),
    ("customer", "customers"),
    ("order", "orders"),
    ("invoice", "invoices"),
    ("product", "products"),
    ("branch", "branches"),
    ("user", "users"),
    ("employee", "employees"),
    ("vendor", "vendors"),
    ("group", "account_groups"),
    ("category", "account_categories"),
    ("account", "chart_of_accounts"),
)

DISPLAY_PROJECTION = {
    "display_id": 1,
    "displayId": 1,
    "code": 1,
    "slug": 1,
    "name": 1,
    "orderNumber": 1,
    "invoiceNumber": 1,
    "customerCode": 1,
    "employeeCode": 1,
    "sku": 1,
    "email": 1,
    "firstName": 1,
    "lastName": 1,
    "planSlug": 1,
    "planName": 1,
}


def fk_display_column(field: str) -> str:
    if field in FK_DISPLAY_COLUMN:
        return FK_DISPLAY_COLUMN[field]
    if field.endswith("Id") and field not in {"_id"}:
        if field == "userId":
            return "display_user_id"
        stem = field[:-2]
        stem = stem[0].lower() + stem[1:] if stem else "ref"
        return f"{stem}_display_id"
    return ""


def infer_fk_collections(field: str) -> list[str]:
    if field in FK_FALLBACK:
        return FK_FALLBACK[field]
    if field in FK_COLLECTION:
        return [FK_COLLECTION[field]]
    if field.endswith("Id") and field not in {"_id"}:
        stem = field[:-2]
        guess = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", stem).lower() + "s"
        return [guess]
    return []


class Lookups:
    def __init__(self) -> None:
        self.maps: dict[str, dict[str, str]] = {}

    def register(self, collection: str, document_id: str, display: str) -> None:
        if not document_id or not display:
            return
        self.maps.setdefault(collection, {})[document_id] = display

    def tenant(self, tenant_id: str | None) -> str | None:
        return self.get("tenants", tenant_id)

    def get(self, kind: str, document_id: str | None) -> str | None:
        if not document_id:
            return None
        return self.maps.get(kind, {}).get(str(document_id))

    def resolve_key(self, key: str, value: str) -> str | None:
        kl = key.lower()
        for prefix, kind in LOOKUP_PREFIXES:
            if kl.startswith(prefix):
                label = self.get(kind, value)
                if label:
                    return label
        for coll in infer_fk_collections(key):
            label = self.get(coll, value)
            if label:
                return label
        return None

    def resolve_field(self, field: str, value: Any) -> str | None:
        if value is None:
            return None
        oid = str(value).strip()
        if not oid:
            return None
        for coll in infer_fk_collections(field):
            label = self.get(coll, oid)
            if label:
                return label
        return None

    def enrich_row(self, row: dict[str, Any]) -> dict[str, Any]:
        out = dict(row)
        for field, value in list(row.items()):
            if not field.endswith("Id") or field == "_id":
                continue
            if value is None or str(value).strip() == "":
                continue
            col = fk_display_column(field)
            if not col or col in out:
                continue
            label = self.resolve_field(field, value)
            if label:
                out[col] = label
        tenant = row.get("tenantId") or row.get("tenant_id")
        if tenant and "tenant_display_id" not in out:
            label = self.tenant(str(tenant))
            if label:
                out["tenant_display_id"] = label
        return out


def load_lookups(db, *, skip: Callable[[str], bool]) -> Lookups:
    lookups = Lookups()
    names = [n for n in db.list_collection_names() if not skip(n) and not n.startswith("system.")]
    total = 0
    for coll_name in sorted(names):
        try:
            cursor = db[coll_name].find({}, DISPLAY_PROJECTION).batch_size(1000)
        except Exception:
            continue
        count = 0
        for doc in cursor:
            document_id = str(doc.get("_id", ""))
            if not document_id:
                continue
            display = resolve_business_display_id(doc, document_id, coll_name)
            lookups.register(coll_name, document_id, display)
            count += 1
        if count:
            total += count
            print(f"lookup · {coll_name}={count}")
    print(f"lookups loaded · collections={len(lookups.maps)} · ids={total}")
    return lookups
