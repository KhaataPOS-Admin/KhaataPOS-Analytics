from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from khaata_discovery.descriptions import describe
from khaata_discovery.profiler import CollectionProfile, FieldStat

REGISTRY_VERSION = 1


def field_entry(collection: str, stat: FieldStat, primary: bool, incremental: bool) -> dict[str, Any]:
    return {
        "source_path": stat.source_path,
        "analytics_name": stat.analytics_name,
        "type": stat.analytics_type,
        "nullable_pct": stat.nullable_pct,
        "is_array": stat.is_array,
        "is_object": stat.is_object,
        "array_of": stat.array_of,
        "sensitivity": stat.sensitivity,
        "primary_key": primary,
        "incremental_field": incremental,
        "tenant_field": stat.analytics_name == "tenant_id" or stat.source_path in {"tenantId", "tenant_id"},
        "description": describe(collection, stat.source_path.split(".")[0]),
        "included_in_curated": stat.sensitivity != "never",
    }


def build_registry(profiles: list[CollectionProfile]) -> dict[str, Any]:
    collections = []
    for profile in profiles:
        fields = []
        for stat in sorted(profile.fields.values(), key=lambda item: item.analytics_name):
            fields.append(
                field_entry(
                    profile.name,
                    stat,
                    primary=stat.source_path in {"_id", "id"},
                    incremental=stat.source_path == (profile.incremental_field or ""),
                )
            )
        collections.append(
            {
                "source_collection": profile.name,
                "analytics_table": profile.analytics_table,
                "classification": profile.classification_kind,
                "priority": profile.priority,
                "tenant_scoped": profile.tenant_scoped,
                "incremental_field": profile.incremental_field,
                "primary_key": "_id",
                "display_source": profile.display_source,
                "superset_recommended": profile.superset_recommended,
                "estimated_count": profile.estimated_count,
                "sample_count": profile.sample_count,
                "sample_strategy": profile.sample_strategy,
                "indexes": profile.indexes,
                "collisions": profile.collisions,
                "fields": fields,
            }
        )
    return {
        "version": REGISTRY_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "collections": collections,
    }


def index_recommendations(profiles: list[CollectionProfile]) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []
    for profile in profiles:
        if not profile.incremental_field:
            continue
        keys = []
        for idx in profile.indexes:
            raw = idx.get("key") or {}
            if hasattr(raw, "items"):
                keys.append(list(raw.keys()))
        has_inc = any(profile.incremental_field in key_list for key_list in keys)
        if has_inc:
            continue
        recommended: dict[str, int] = {}
        if profile.tenant_scoped:
            recommended["tenantId"] = 1
        recommended[profile.incremental_field] = 1
        recs.append(
            {
                "collection": profile.name,
                "recommended_index": recommended,
                "reason": "Incremental analytics extraction without a matching source index",
                "action": "Do not create automatically. Review in Atlas before applying.",
            }
        )
    return recs


def schema_drift(current: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    if not previous:
        return {"status": "baseline", "changes": []}
    prev_map = {item["source_collection"]: item for item in previous.get("collections", [])}
    changes: list[dict[str, Any]] = []
    for item in current.get("collections", []):
        name = item["source_collection"]
        old = prev_map.get(name)
        if not old:
            changes.append({"collection": name, "change": "new_collection"})
            continue
        old_fields = {f["source_path"]: f for f in old.get("fields", [])}
        new_fields = {f["source_path"]: f for f in item.get("fields", [])}
        for path, field in new_fields.items():
            if path not in old_fields:
                changes.append({"collection": name, "change": "new_field", "field": path})
            elif old_fields[path]["type"] != field["type"]:
                changes.append(
                    {
                        "collection": name,
                        "change": "type_change",
                        "field": path,
                        "from": old_fields[path]["type"],
                        "to": field["type"],
                    }
                )
        for path in old_fields:
            if path not in new_fields:
                changes.append({"collection": name, "change": "removed_field", "field": path})
    return {"status": "compared", "changes": changes}
