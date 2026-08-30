from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from openpyxl import Workbook

from khaata_discovery.profiler import CollectionProfile
from khaata_discovery.registry import build_registry, index_recommendations, schema_drift


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_xlsx(path: Path, sheet: str, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    book = Workbook()
    active = book.active
    active.title = sheet[:31]
    active.append(fieldnames)
    for row in rows:
        active.append([row.get(col, "") for col in fieldnames])
    book.save(path)


def inventory_rows(profiles: list[CollectionProfile]) -> list[dict[str, Any]]:
    rows = []
    for profile in profiles:
        rows.append(
            {
                "collection": profile.name,
                "estimated_documents": profile.estimated_count,
                "sample_count": profile.sample_count,
                "sample_strategy": profile.sample_strategy,
                "classification": profile.classification_kind,
                "priority": profile.priority,
                "analytics_table": profile.analytics_table,
                "tenant_scoped": profile.tenant_scoped,
                "incremental_field": profile.incremental_field or "",
                "display_source": profile.display_source or "",
                "has_created_at": profile.has_created_at,
                "has_updated_at": profile.has_updated_at,
                "has_deleted_at": profile.has_deleted_at,
                "nested_objects": profile.nested_object_count,
                "arrays": profile.array_count,
                "objectid_fields": profile.objectid_count,
                "sensitive_fields": ";".join(profile.sensitive_fields),
                "superset_recommended": profile.superset_recommended,
                "index_count": len(profile.indexes),
            }
        )
    return rows


def dictionary_rows(registry: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for collection in registry["collections"]:
        for field in collection["fields"]:
            rows.append(
                {
                    "source_collection": collection["source_collection"],
                    "analytics_table": collection["analytics_table"],
                    "source_field": field["source_path"],
                    "analytics_column": field["analytics_name"],
                    "data_type": field["type"],
                    "nullable": field["nullable_pct"],
                    "nested_path": field["source_path"] if "." in field["source_path"] else "",
                    "description": field["description"],
                    "classification": collection["classification"],
                    "sensitive": field["sensitivity"],
                    "primary_key": field["primary_key"],
                    "foreign_key": field["analytics_name"].endswith("_id")
                    and not field["primary_key"]
                    and field["analytics_name"] != "tenant_id",
                    "tenant_field": field["tenant_field"],
                    "incremental_field": field["incremental_field"],
                    "transformation_rule": (
                        "objectid_to_string"
                        if field["source_path"] == "_id" or field["source_path"].endswith("Id")
                        else "snake_case+type_normalize"
                    ),
                }
            )
    return rows


def matrix_from_registry(registry: dict[str, Any]) -> tuple[list[str], list[list[str]]]:
    tables = [item["analytics_table"] for item in registry["collections"]]
    columns: dict[str, dict[str, str]] = defaultdict(dict)
    for item in registry["collections"]:
        table = item["analytics_table"]
        for field in item["fields"]:
            if field["sensitivity"] == "never":
                continue
            columns[field["analytics_name"]][table] = field["type"]
    header = ["column", *tables]
    rows = []
    for column in sorted(columns):
        row = [column]
        for table in tables:
            row.append(columns[column].get(table, ""))
        rows.append(row)
    return header, rows


def write_matrix_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def write_matrix_xlsx(path: Path, header: list[str], rows: list[list[str]]) -> None:
    book = Workbook()
    active = book.active
    active.title = "matrix"
    active.append(header)
    for row in rows:
        active.append(row)
    book.save(path)


def pii_report(profiles: list[CollectionProfile]) -> dict[str, Any]:
    items = []
    for profile in profiles:
        for stat in profile.fields.values():
            if stat.sensitivity == "ok":
                continue
            items.append(
                {
                    "collection": profile.name,
                    "field": stat.source_path,
                    "analytics_name": stat.analytics_name,
                    "sensitivity": stat.sensitivity,
                    "action": "exclude" if stat.sensitivity == "never" else "mask_or_review",
                }
            )
    return {"items": items}


def classification_report(profiles: list[CollectionProfile]) -> dict[str, Any]:
    return {
        "collections": [
            {
                "source_collection": profile.name,
                "analytics_table": profile.analytics_table,
                "classification": profile.classification_kind,
                "priority": profile.priority,
                "superset_recommended": profile.superset_recommended,
            }
            for profile in profiles
        ]
    }


def lineage_preview(registry: dict[str, Any]) -> dict[str, Any]:
    edges = []
    for collection in registry["collections"]:
        for field in collection["fields"]:
            if field["sensitivity"] == "never":
                continue
            edges.append(
                {
                    "from": f"{collection['source_collection']}.{field['source_path']}",
                    "to": f"{collection['analytics_table']}.{field['analytics_name']}",
                }
            )
    return {"edges": edges}


def data_quality_report(profiles: list[CollectionProfile]) -> dict[str, Any]:
    checks = []
    for profile in profiles:
        issues = []
        if profile.sample_count == 0 and profile.estimated_count > 0:
            issues.append("empty_sample")
        pk_fields = [f for f in profile.fields.values() if f.source_path == "_id"]
        if profile.estimated_count and not pk_fields:
            issues.append("missing_primary_key_in_sample")
        if profile.incremental_field is None and profile.priority in {"P0", "P1"}:
            issues.append("no_incremental_field")
        if profile.tenant_scoped and profile.priority in {"P0", "P1"}:
            tenant_paths = {f.source_path for f in profile.fields.values()}
            if "tenantId" not in tenant_paths and "tenant_id" not in tenant_paths:
                issues.append("tenant_id_missing_in_sample")
        checks.append(
            {
                "collection": profile.name,
                "estimated_count": profile.estimated_count,
                "sample_count": profile.sample_count,
                "issues": issues,
                "ok": len(issues) == 0,
            }
        )
    return {
        "collections_checked": len(checks),
        "collections_with_issues": sum(1 for item in checks if item["issues"]),
        "checks": checks,
    }


def collections_yaml(profiles: list[CollectionProfile]) -> str:
    lines = ["collections:"]
    for profile in sorted(profiles, key=lambda item: item.name):
        lines.append(f"  {profile.name}:")
        lines.append(f"    enabled: {str(profile.superset_recommended).lower()}")
        lines.append(f"    type: {profile.classification_kind}")
        if profile.incremental_field:
            lines.append(f"    incremental_field: {profile.incremental_field}")
        lines.append("    primary_key: _id")
        lines.append(f"    analytics_table: {profile.analytics_table}")
        lines.append(f"    priority: {profile.priority}")
    return "\n".join(lines) + "\n"


def summary(profiles: list[CollectionProfile]) -> dict[str, Any]:
    return {
        "total_collections": len(profiles),
        "total_estimated_documents": sum(p.estimated_count for p in profiles),
        "with_updated_at": sum(1 for p in profiles if p.has_updated_at),
        "with_created_at": sum(1 for p in profiles if p.has_created_at),
        "with_tenant_id": sum(1 for p in profiles if p.tenant_scoped),
        "with_nested_objects": sum(1 for p in profiles if p.nested_object_count),
        "with_arrays": sum(1 for p in profiles if p.array_count),
        "with_sensitive_fields": sum(1 for p in profiles if p.sensitive_fields),
        "fact_tables": [p.name for p in profiles if p.classification_kind == "fact"],
        "dimension_tables": [p.name for p in profiles if p.classification_kind == "dimension"],
        "event_tables": [p.name for p in profiles if p.classification_kind == "event"],
        "audit_tables": [p.name for p in profiles if p.classification_kind == "audit"],
        "superset_include": [p.name for p in profiles if p.superset_recommended],
        "superset_exclude": [p.name for p in profiles if not p.superset_recommended],
    }


def write_all_reports(
    output_dir: Path,
    profiles: list[CollectionProfile],
    previous_registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    registry = build_registry(profiles)
    inv = inventory_rows(profiles)
    inv_fields = list(inv[0].keys()) if inv else ["collection"]
    _write_csv(output_dir / "collection_inventory.csv", inv, inv_fields)
    _write_json(output_dir / "collection_inventory.json", inv)
    _write_json(output_dir / "schema_registry.json", registry)
    dictionary = dictionary_rows(registry)
    dict_fields = list(dictionary[0].keys()) if dictionary else ["source_collection"]
    _write_csv(output_dir / "data_dictionary.csv", dictionary, dict_fields)
    _write_xlsx(output_dir / "data_dictionary.xlsx", "dictionary", dictionary, dict_fields)
    header, matrix_rows = matrix_from_registry(registry)
    write_matrix_csv(output_dir / "table_column_matrix.csv", header, matrix_rows)
    write_matrix_xlsx(output_dir / "table_column_matrix.xlsx", header, matrix_rows)
    _write_json(output_dir / "schema_drift_report.json", schema_drift(registry, previous_registry))
    _write_json(output_dir / "index_recommendations.json", index_recommendations(profiles))
    _write_json(output_dir / "pii_candidates.json", pii_report(profiles))
    _write_json(output_dir / "analytics_classification.json", classification_report(profiles))
    _write_json(output_dir / "lineage_preview.json", lineage_preview(registry))
    _write_json(output_dir / "lineage.json", lineage_preview(registry))
    (output_dir / "collections.generated.yml").write_text(collections_yaml(profiles), encoding="utf-8")
    stats = summary(profiles)
    _write_json(output_dir / "discovery_summary.json", stats)
    _write_json(output_dir / "data_quality_report.json", data_quality_report(profiles))
    dq = data_quality_report(profiles)["checks"]
    if dq:
        dq_fields = list(dq[0].keys())
        _write_csv(output_dir / "data_quality_report.csv", dq, dq_fields)
    return stats
