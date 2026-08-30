from __future__ import annotations

from transformation.flatten import flatten_document
from transformation.pii import mask_pii, strip_secrets


def to_analytics_row(
    doc: dict,
    *,
    collection: str,
    enable_pii_filter: bool = True,
) -> dict:
    cleaned = strip_secrets(doc, enable=enable_pii_filter)
    cleaned = mask_pii(cleaned, enable=enable_pii_filter)
    row = flatten_document(cleaned, collection=collection)
    tenant = doc.get("tenantId") or doc.get("tenant_id")
    if tenant is not None and "tenant_id" not in row:
        row["tenant_id"] = str(tenant)
    return row
