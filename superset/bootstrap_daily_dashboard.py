"""Create the KhaataPOS Daily dashboard in Superset (idempotent)."""

from __future__ import annotations

import json
import os
import time
from urllib.parse import quote_plus
from uuid import uuid4

from sqlalchemy import create_engine, inspect


DASH_SLUG = "daily"
ANALYTICS_DB_NAME = "KhaataPOS Analytics"
STALE_DB_NAMES = (
    "ClickHouse khaatapos_data",
    "KhaataPOS Warehouse",
    "ClickHouse system",
    "PostgreSQL row_data",
    "postgresql",
    "clickhousedb",
)
VIEWS = (
    "v_daily_kpis",
    "v_open_leads",
    "v_unpaid_signups",
    "v_stuck_orders",
    "v_gmv_by_day",
    "v_recent_payments",
    "v_etl_health",
    "v_order_dropoff",
    "v_saas_funnel",
    "v_register_funnel",
    "v_register_dropoffs",
)


def postgres_uri() -> str:
    user = os.environ.get("POSTGRES_USER", "analytics")
    password = quote_plus(os.environ.get("POSTGRES_PASSWORD", ""))
    return f"postgresql+psycopg2://{user}:{password}@postgres:5432/khaatapos_warehouse"


def clickhouse_uri(database: str = "khaatapos_data") -> str:
    user = os.environ.get("CLICKHOUSE_USER", "analytics")
    password = quote_plus(os.environ.get("CLICKHOUSE_PASSWORD", ""))
    return f"clickhousedb://{user}:{password}@clickhouse:8123/{database}"


def wait_for_clickhouse() -> None:
    import clickhouse_connect

    user = os.environ.get("CLICKHOUSE_USER", "analytics")
    password = os.environ.get("CLICKHOUSE_PASSWORD", "")
    last = None
    for attempt in range(60):
        try:
            client = clickhouse_connect.get_client(
                host="clickhouse",
                port=8123,
                username=user,
                password=password,
                database="khaatapos_data",
            )
            client.query("SELECT 1 FROM v_daily_kpis")
            client.close()
            print("clickhouse daily views ready")
            return
        except Exception as exc:
            last = exc
            print(f"waiting for ClickHouse views ({attempt + 1}/60): {exc}")
            time.sleep(3)
    raise SystemExit(f"v_daily_kpis not ready in ClickHouse: {last}")


def max_metric(column: str, label: str) -> dict:
    return {
        "aggregate": "MAX",
        "column": {"column_name": column, "type": "DOUBLE"},
        "expressionType": "SIMPLE",
        "label": label,
    }


def table_params(dataset_id: int, columns: list[str], row_limit: int = 100) -> dict:
    return {
        "datasource": f"{dataset_id}__table",
        "viz_type": "table",
        "query_mode": "raw",
        "all_columns": columns,
        "percent_metrics": [],
        "adhoc_filters": [],
        "row_limit": row_limit,
        "server_pagination": True,
        "show_cell_bars": False,
        "align_pn": False,
        "color_pn": True,
        "table_timestamp_format": "%Y-%m-%d %H:%M",
    }


def big_number_params(dataset_id: int, column: str, label: str, subheader: str, number_format: str = ",d") -> dict:
    return {
        "datasource": f"{dataset_id}__table",
        "viz_type": "big_number_total",
        "metric": max_metric(column, label),
        "adhoc_filters": [],
        "subheader": subheader,
        "header_font_size": 0.4,
        "subheader_font_size": 0.15,
        "y_axis_format": number_format,
        "time_format": "smart_date",
    }


def build_positions(rows: list[list[tuple[object, int, int]]]) -> str:
    positions: dict = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
        "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": "KhaataPOS Daily"}},
    }
    grid_children: list[str] = []
    for row_i, charts in enumerate(rows, start=1):
        row_id = f"ROW-{row_i}"
        chart_ids: list[str] = []
        for chart_i, (slc, width, height) in enumerate(charts, start=1):
            chart_id = f"CHART-{row_i}-{chart_i}"
            chart_ids.append(chart_id)
            positions[chart_id] = {
                "type": "CHART",
                "id": chart_id,
                "children": [],
                "parents": ["ROOT_ID", "GRID_ID", row_id],
                "meta": {
                    "chartId": slc.id,
                    "uuid": str(slc.uuid),
                    "width": width,
                    "height": height,
                    "sliceName": slc.slice_name,
                },
            }
        positions[row_id] = {
            "type": "ROW",
            "id": row_id,
            "children": chart_ids,
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        grid_children.append(row_id)
    positions["GRID_ID"]["children"] = grid_children
    return json.dumps(positions)


def main() -> None:
    wait_for_clickhouse()
    ch_uri = clickhouse_uri("khaatapos_data")

    from superset.app import create_app

    app = create_app()
    with app.app_context():
        from flask_appbuilder.security.sqla.models import User
        from superset.connectors.sqla.models import SqlaTable, TableColumn
        from superset.extensions import db
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice

        admin_name = os.environ.get("SUPERSET_ADMIN_USERNAME", "admin")
        admin = db.session.query(User).filter_by(username=admin_name).one()

        def upsert_db(name: str, uri: str) -> Database:
            obj = db.session.query(Database).filter_by(database_name=name).one_or_none()
            if obj is None:
                obj = Database(database_name=name)
                db.session.add(obj)
            obj.set_sqlalchemy_uri(uri)
            obj.expose_in_sqllab = True
            obj.allow_run_async = False
            db.session.flush()
            return obj

        database = upsert_db(ANALYTICS_DB_NAME, ch_uri)

        for stale_name in STALE_DB_NAMES:
            stale = db.session.query(Database).filter_by(database_name=stale_name).one_or_none()
            if stale is None:
                continue
            stale.expose_in_sqllab = False
            stale.allow_run_async = False
            if stale.database_name != ANALYTICS_DB_NAME:
                print(f"disabled stale Superset database: {stale_name}")

        engine = create_engine(ch_uri)
        inspector = inspect(engine)

        def dataset(table_name: str) -> SqlaTable:
            table = (
                db.session.query(SqlaTable)
                .filter_by(table_name=table_name, database_id=database.id)
                .one_or_none()
            )
            if table is None:
                table = SqlaTable(table_name=table_name, schema="khaatapos_data", database=database)
                db.session.add(table)
                db.session.flush()
            existing = {col.column_name for col in table.columns}
            columns = []
            try:
                columns = inspector.get_columns(table_name, schema="khaatapos_data")
            except Exception:
                try:
                    columns = inspector.get_columns(table_name)
                except Exception as exc:
                    print(f"could not inspect {table_name}: {exc}")
            for col in columns:
                name = col["name"]
                col_type = str(col["type"])
                is_dttm = "DATE" in col_type.upper() or "TIME" in col_type.upper()
                if name in existing:
                    continue
                table.columns.append(
                    TableColumn(
                        column_name=name,
                        type=col_type,
                        is_dttm=is_dttm,
                        filterable=True,
                        groupby=True,
                    )
                )
                existing.add(name)
            db.session.flush()
            return table

        datasets = {name: dataset(name) for name in VIEWS}

        def upsert_slice(name: str, viz: str, table: SqlaTable, params: dict) -> Slice:
            slc = db.session.query(Slice).filter_by(slice_name=name).one_or_none()
            if slc is None:
                slc = Slice(uuid=uuid4())
                db.session.add(slc)
            slc.slice_name = name
            slc.viz_type = viz
            slc.datasource_type = "table"
            slc.datasource_id = table.id
            slc.params = json.dumps(params)
            slc.owners = [admin]
            db.session.flush()
            return slc

        kpi = datasets["v_daily_kpis"]
        kpi_id = kpi.id
        leads_today = upsert_slice(
            "Daily · Leads today",
            "big_number_total",
            kpi,
            big_number_params(kpi_id, "leads_today", "Leads today", "IST today"),
        )
        open_leads_n = upsert_slice(
            "Daily · Open leads",
            "big_number_total",
            kpi,
            big_number_params(kpi_id, "open_leads", "Open leads", "Call these"),
        )
        unpaid2 = upsert_slice(
            "Daily · Unpaid ₹2",
            "big_number_total",
            kpi,
            big_number_params(kpi_id, "unpaid_rupee2", "Unpaid ₹2", "Signup drop-off"),
        )
        trials = upsert_slice(
            "Daily · Trials",
            "big_number_total",
            kpi,
            big_number_params(kpi_id, "trials", "Trials", "Active trial shops"),
        )
        paid = upsert_slice(
            "Daily · Paid shops",
            "big_number_total",
            kpi,
            big_number_params(kpi_id, "paid_shops", "Paid shops", "Active subscriptions"),
        )
        gmv = upsert_slice(
            "Daily · GMV today",
            "big_number_total",
            kpi,
            big_number_params(kpi_id, "gmv_today", "GMV today", "IST today", "SMART_NUMBER"),
        )

        glance = upsert_slice(
            "Daily · Today vs yesterday",
            "table",
            kpi,
            table_params(
                kpi_id,
                [
                    "as_of_date",
                    "leads_today",
                    "leads_yesterday",
                    "shops_today",
                    "orders_today",
                    "orders_yesterday",
                    "gmv_today",
                    "gmv_yesterday",
                    "unpaid_orders",
                    "open_carts",
                    "payments_ok_today",
                    "payments_failed_today",
                    "etl_last_run",
                ],
                1,
            ),
        )
        gmv_days = upsert_slice(
            "Daily · GMV last 30 days",
            "table",
            datasets["v_gmv_by_day"],
            table_params(datasets["v_gmv_by_day"].id, ["day", "orders", "gmv", "carts", "unpaid"], 31),
        )
        dropoff = upsert_slice(
            "Daily · Order drop-off",
            "table",
            datasets["v_order_dropoff"],
            table_params(
                datasets["v_order_dropoff"].id,
                ["source", "status", "payment_status", "orders", "gmv"],
                50,
            ),
        )
        lead_table = upsert_slice(
            "Daily · Open leads to call",
            "table",
            datasets["v_open_leads"],
            table_params(
                datasets["v_open_leads"].id,
                [
                    "display_id",
                    "name",
                    "email",
                    "phone",
                    "company_name",
                    "business_type",
                    "plan_slug",
                    "status",
                    "source",
                    "last_step_label",
                    "message",
                    "created_at",
                ],
            ),
        )
        register_funnel = upsert_slice(
            "Daily · Register funnel",
            "table",
            datasets["v_register_funnel"],
            table_params(
                datasets["v_register_funnel"].id,
                ["last_step", "last_step_label", "reached", "drop_off", "converted"],
                10,
            ),
        )
        register_dropoffs = upsert_slice(
            "Daily · Register drop-offs",
            "table",
            datasets["v_register_dropoffs"],
            table_params(
                datasets["v_register_dropoffs"].id,
                [
                    "name",
                    "email",
                    "phone",
                    "company_name",
                    "last_step_label",
                    "plan_slug",
                    "status",
                    "updated_at",
                ],
            ),
        )
        unpaid_table = upsert_slice(
            "Daily · Unpaid ₹2 signups",
            "table",
            datasets["v_unpaid_signups"],
            table_params(
                datasets["v_unpaid_signups"].id,
                [
                    "display_id",
                    "slug",
                    "name",
                    "email",
                    "phone",
                    "business_type",
                    "trial_mandate_status",
                    "created_at",
                ],
            ),
        )
        stuck = upsert_slice(
            "Daily · Carts & unpaid orders",
            "table",
            datasets["v_stuck_orders"],
            table_params(
                datasets["v_stuck_orders"].id,
                [
                    "display_id",
                    "tenant_display_id",
                    "order_number",
                    "source",
                    "status",
                    "payment_status",
                    "grand_total",
                    "is_cart",
                    "is_unpaid",
                    "created_at",
                ],
            ),
        )
        pays = upsert_slice(
            "Daily · Payments 7 days",
            "table",
            datasets["v_recent_payments"],
            table_params(
                datasets["v_recent_payments"].id,
                [
                    "display_id",
                    "tenant_display_id",
                    "order_display_id",
                    "amount",
                    "method",
                    "provider",
                    "status",
                    "created_at",
                ],
            ),
        )
        etl = upsert_slice(
            "Daily · ETL health",
            "table",
            datasets["v_etl_health"],
            table_params(
                datasets["v_etl_health"].id,
                ["collection_name", "last_updated_at", "last_run_at", "rows_upserted"],
                200,
            ),
        )

        slices = [
            leads_today,
            open_leads_n,
            unpaid2,
            trials,
            paid,
            gmv,
            glance,
            gmv_days,
            dropoff,
            lead_table,
            register_funnel,
            register_dropoffs,
            unpaid_table,
            stuck,
            pays,
            etl,
        ]
        dash = db.session.query(Dashboard).filter_by(slug=DASH_SLUG).one_or_none()
        if dash is None:
            dash = Dashboard(slug=DASH_SLUG)
            db.session.add(dash)
        dash.dashboard_title = "KhaataPOS Daily"
        dash.published = True
        dash.owners = [admin]
        dash.slices = slices
        dash.position_json = build_positions(
            [
                [(leads_today, 2, 12), (open_leads_n, 2, 12), (unpaid2, 2, 12), (trials, 2, 12), (paid, 2, 12), (gmv, 2, 12)],
                [(glance, 12, 14)],
                [(gmv_days, 6, 18), (dropoff, 6, 18)],
                [(register_funnel, 5, 16), (register_dropoffs, 7, 22)],
                [(lead_table, 12, 22)],
                [(unpaid_table, 6, 20), (stuck, 6, 20)],
                [(pays, 6, 18), (etl, 6, 18)],
            ]
        )
        dash.json_metadata = json.dumps(
            {
                "refresh_frequency": 300,
                "timed_refresh_immune_slices": [],
                "expanded_slices": {},
                "label_colors": {},
                "shared_label_colors": {},
                "color_scheme_domain": [],
                "cross_filters_enabled": True,
            }
        )
        db.session.commit()
        print(f"dashboard ready: /superset/dashboard/{DASH_SLUG}/")


if __name__ == "__main__":
    main()
