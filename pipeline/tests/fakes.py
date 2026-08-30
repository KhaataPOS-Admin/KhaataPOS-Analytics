from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId


class _Cursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = list(docs)

    def sort(self, key: str, direction: int = 1) -> _Cursor:
        reverse = direction < 0
        self._docs.sort(key=lambda doc: str(doc.get(key, "")), reverse=reverse)
        return self

    def limit(self, n: int) -> _Cursor:
        self._docs = self._docs[:n]
        return self

    def max_time_ms(self, _n: int) -> _Cursor:
        return self

    def __iter__(self):
        return iter(self._docs)


class FakeCollection:
    def __init__(self, name: str, docs: list[dict[str, Any]], indexes: list[dict[str, Any]] | None = None) -> None:
        self.name = name
        self._docs = docs
        self._indexes = indexes or [{"name": "_id_", "key": {"_id": 1}}]

    def estimated_document_count(self) -> int:
        return len(self._docs)

    def list_indexes(self):
        return iter(self._indexes)

    def find(self, *_args: Any, **_kwargs: Any) -> _Cursor:
        return _Cursor(self._docs)


def sample_customers() -> list[dict[str, Any]]:
    now = datetime(2026, 8, 30, 12, 0, tzinfo=timezone.utc)
    return [
        {
            "_id": ObjectId("64a000000000000000000001"),
            "tenantId": ObjectId("64a0000000000000000000aa"),
            "customerCode": "CUST-0001",
            "name": "Asha",
            "email": "asha@example.com",
            "phone": "9999999999",
            "address": {"city": "Mumbai", "state": "MH", "country": "IN"},
            "tags": ["vip", "regular"],
            "totalSpent": 1200.5,
            "status": "active",
            "createdAt": now,
            "updatedAt": now,
            "deletedAt": None,
            "passwordHash": "should-never-leave",
        }
    ]


def sample_orders() -> list[dict[str, Any]]:
    now = datetime(2026, 8, 30, 13, 0, tzinfo=timezone.utc)
    return [
        {
            "_id": ObjectId("64a000000000000000000002"),
            "tenantId": ObjectId("64a0000000000000000000aa"),
            "customerId": ObjectId("64a000000000000000000001"),
            "orderNumber": "ORD-1",
            "status": "completed",
            "grandTotal": 500,
            "subtotal": 450,
            "items": [{"productId": ObjectId("64a0000000000000000000bb"), "quantity": 2, "price": 250}],
            "createdAt": now,
            "updatedAt": now,
        }
    ]
