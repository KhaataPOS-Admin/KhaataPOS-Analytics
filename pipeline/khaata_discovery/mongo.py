from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any, Protocol

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.read_preferences import ReadPreference
from pymongo.database import Database

from khaata_discovery.settings import Settings

READ_PREFS = {
    "secondary": ReadPreference.SECONDARY,
    "secondaryPreferred": ReadPreference.SECONDARY_PREFERRED,
    "primaryPreferred": ReadPreference.PRIMARY_PREFERRED,
    "nearest": ReadPreference.NEAREST,
}


class CollectionView(Protocol):
    name: str

    def estimated_document_count(self) -> int: ...
    def list_indexes(self) -> Iterator[Mapping[str, Any]]: ...
    def find(self, *args: Any, **kwargs: Any) -> Any: ...


def connect_readonly(settings: Settings) -> tuple[MongoClient, Database]:
    if not settings.has_mongo:
        raise RuntimeError("MONGODB_URI is not set")
    pref = READ_PREFS.get(settings.mongo_read_preference, ReadPreference.SECONDARY_PREFERRED)
    client: MongoClient = MongoClient(
        settings.mongodb_uri,
        read_preference=pref,
        maxPoolSize=2,
        minPoolSize=0,
        serverSelectionTimeoutMS=8000,
        socketTimeoutMS=settings.max_query_ms,
        retryWrites=False,
        uuidRepresentation="standard",
    )
    return client, client[settings.mongodb_database]


def ping(client: MongoClient) -> None:
    client.admin.command("ping")


def list_user_collections(db: Database) -> list[str]:
    names = db.list_collection_names()
    return sorted(name for name in names if not name.startswith("system."))


def collection(db: Database, name: str) -> Collection:
    return db[name]
