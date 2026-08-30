from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from khaata_discovery.bson_types import python_bson_type, to_analytics_type
from khaata_discovery.classify import (
    classify_collection,
    incremental_field,
    is_secret_key,
    pick_display_source,
    field_sensitivity,
)
from khaata_discovery.naming import analytics_id_name, flatten_path, resolve_collision, to_snake
from khaata_discovery.settings import Settings


@dataclass
class FieldStat:
    source_path: str
    analytics_name: str
    type_counts: Counter[str] = field(default_factory=Counter)
    present: int = 0
    nulls: int = 0
    is_array: bool = False
    is_object: bool = False
    array_of: str | None = None
    sensitivity: str = "ok"

    @property
    def analytics_type(self) -> str:
        return to_analytics_type(self.type_counts)

    @property
    def nullable_pct(self) -> float:
        if self.present == 0:
            return 100.0
        return round(100.0 * self.nulls / self.present, 2)


@dataclass
class CollectionProfile:
    name: str
    estimated_count: int
    sample_count: int
    sample_strategy: str
    indexes: list[dict[str, Any]]
    fields: dict[str, FieldStat]
    collisions: list[str]
    classification_kind: str
    priority: str
    analytics_table: str
    superset_recommended: bool
    incremental_field: str | None
    display_source: str | None
    tenant_scoped: bool
    has_created_at: bool
    has_updated_at: bool
    has_deleted_at: bool
    nested_object_count: int
    array_count: int
    objectid_count: int
    sensitive_fields: list[str]


def _walk(
    value: Any,
    path: tuple[str, ...],
    stats: dict[str, FieldStat],
    used_names: set[str],
    collisions: list[str],
    collection: str,
    depth: int,
    max_depth: int,
    array_inspect: int,
) -> None:
    if depth > max_depth:
        return
    key = flatten_path(path) if path else "_root"
    source = ".".join(path) if path else "_id"
    if key not in stats:
        analytics = analytics_id_name(collection, path[-1]) if len(path) == 1 else to_snake(key)
        if path and path[-1] in {"_id", "id"} and len(path) == 1:
            analytics = analytics_id_name(collection, "_id")
        resolved = resolve_collision(used_names, analytics)
        if resolved != analytics:
            collisions.append(f"{source}: {analytics} -> {resolved}")
        used_names.add(resolved)
        stats[key] = FieldStat(
            source_path=source,
            analytics_name=resolved,
            sensitivity=field_sensitivity(path[-1] if path else source),
        )
    stat = stats[key]
    stat.present += 1
    type_name = python_bson_type(value)
    stat.type_counts[type_name] += 1
    if value is None:
        stat.nulls += 1
        return
    if isinstance(value, dict):
        stat.is_object = True
        for child_key, child in value.items():
            if is_secret_key(str(child_key)):
                child_path = path + (str(child_key),)
                child_flat = flatten_path(child_path)
                if child_flat not in stats:
                    stats[child_flat] = FieldStat(
                        source_path=".".join(child_path),
                        analytics_name=to_snake(child_flat),
                        sensitivity="never",
                    )
                stats[child_flat].present += 1
                stats[child_flat].type_counts["redacted"] += 1
                continue
            _walk(
                child,
                path + (str(child_key),),
                stats,
                used_names,
                collisions,
                collection,
                depth + 1,
                max_depth,
                array_inspect,
            )
        return
    if isinstance(value, list):
        stat.is_array = True
        inner_types: Counter[str] = Counter()
        for item in value[:array_inspect]:
            inner_types[python_bson_type(item)] += 1
            if isinstance(item, dict):
                for child_key, child in item.items():
                    _walk(
                        child,
                        path + ("[]", str(child_key)),
                        stats,
                        used_names,
                        collisions,
                        collection,
                        depth + 1,
                        max_depth,
                        array_inspect,
                    )
        if inner_types:
            stat.array_of = to_analytics_type(inner_types)


def sample_documents(coll: Any, settings: Settings) -> tuple[list[dict[str, Any]], str, int]:
    estimated = int(coll.estimated_document_count())
    take = min(settings.schema_sample_size, max(estimated, 0))
    max_ms = settings.max_query_ms
    if estimated == 0 or take == 0:
        return [], "empty", 0
    if estimated <= take:
        docs = list(coll.find({}).limit(take).max_time_ms(max_ms))
        return docs, "full_bounded", estimated
    half = max(1, take // 2)
    oldest = list(coll.find({}).sort("_id", 1).limit(half).max_time_ms(max_ms))
    newest = list(coll.find({}).sort("_id", -1).limit(take - half).max_time_ms(max_ms))
    by_id: dict[str, dict[str, Any]] = {}
    for doc in oldest + newest:
        by_id[str(doc.get("_id"))] = doc
    return list(by_id.values()), "index_bounded_head_tail", estimated


def profile_collection(coll: Any, settings: Settings) -> CollectionProfile:
    docs, strategy, estimated = sample_documents(coll, settings)
    indexes = []
    try:
        indexes = [dict(idx) for idx in coll.list_indexes()]
    except Exception:
        indexes = []
    stats: dict[str, FieldStat] = {}
    used_names: set[str] = set()
    collisions: list[str] = []
    for doc in docs:
        if not isinstance(doc, dict):
            continue
        for key, value in doc.items():
            if is_secret_key(str(key)):
                path = (str(key),)
                flat = flatten_path(path)
                stats.setdefault(
                    flat,
                    FieldStat(
                        source_path=str(key),
                        analytics_name=to_snake(str(key)),
                        sensitivity="never",
                    ),
                )
                stats[flat].present += 1
                stats[flat].type_counts["redacted"] += 1
                continue
            _walk(
                value,
                (str(key),),
                stats,
                used_names,
                collisions,
                coll.name,
                1,
                6,
                20,
            )
    field_names = {stat.source_path.split(".")[0] for stat in stats.values()}
    field_names |= set(docs[0].keys()) if docs else set()
    klass = classify_collection(coll.name, field_names)
    nested = sum(1 for stat in stats.values() if stat.is_object)
    arrays = sum(1 for stat in stats.values() if stat.is_array)
    oids = sum(1 for stat in stats.values() if "objectid" in stat.type_counts)
    sensitive = [stat.source_path for stat in stats.values() if stat.sensitivity != "ok"]
    return CollectionProfile(
        name=coll.name,
        estimated_count=estimated,
        sample_count=len(docs),
        sample_strategy=strategy,
        indexes=[{"name": idx.get("name"), "key": idx.get("key")} for idx in indexes],
        fields=stats,
        collisions=collisions,
        classification_kind=klass.kind,
        priority=klass.priority,
        analytics_table=klass.analytics_table,
        superset_recommended=klass.superset_recommended and klass.priority in {"P0", "P1"},
        incremental_field=incremental_field(field_names),
        display_source=pick_display_source(field_names),
        tenant_scoped="tenantId" in field_names or "tenant_id" in field_names,
        has_created_at="createdAt" in field_names or "created_at" in field_names,
        has_updated_at="updatedAt" in field_names or "updated_at" in field_names,
        has_deleted_at="deletedAt" in field_names or "deleted_at" in field_names,
        nested_object_count=nested,
        array_count=arrays,
        objectid_count=oids,
        sensitive_fields=sensitive,
    )


def profile_many(collections: Iterable[Any], settings: Settings) -> list[CollectionProfile]:
    return [profile_collection(coll, settings) for coll in collections]
