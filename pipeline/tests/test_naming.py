from khaata_discovery.naming import analytics_id_name, flatten_path, resolve_collision, to_snake


def test_snake_case() -> None:
    assert to_snake("tenantId") == "tenant_id"
    assert to_snake("createdAt") == "created_at"
    assert to_snake("parentAccountId") == "parent_account_id"


def test_entity_ids() -> None:
    assert analytics_id_name("customers", "_id") == "customer_id"
    assert analytics_id_name("orders", "_id") == "order_id"
    assert analytics_id_name("branches", "_id") == "branch_id"
    assert analytics_id_name("customers", "tenantId") == "tenant_id"


def test_flatten_and_collision() -> None:
    assert flatten_path(("address", "city")) == "address_city"
    names = {"name"}
    assert resolve_collision(names, "name") == "name_2"
    assert resolve_collision(names, "email") == "email"
