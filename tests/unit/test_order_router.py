from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from models import (
    Client,
    Item,
    Order as OrderModel,
    OrderItem,
    Shipment,
    Warehouse,
)
from routers import orders

_NOW = datetime(2026, 9, 21, 10, 42, 25, tzinfo=UTC)


def _order(order_id=1):
    return OrderModel(
        id=order_id,
        client_id=1,
        order_date=_NOW,
        request_date=_NOW,
        reference="ORDER-TEST",
        customer_po_number="PO-TEST",
        order_status="Pending",
        shipping_notes="Test order",
        warehouse_id=1,
        ship_to_client_id=1,
        bill_to_client_id=1,
        items=[OrderItem(item_id=1, amount=2, unit_price=10.4)],
    )


def _payload(**overrides):
    payload = {
        "id": 999,
        "client_id": 1,
        "order_date": "2026-09-21T10:42:25.283Z",
        "request_date": "2026-09-21T10:42:25.283Z",
        "reference": "ORDER-TEST",
        "customer_po_number": "PO-TEST",
        "order_status": "Pending",
        "shipping_notes": "Test order",
        "warehouse_id": 1,
        "ship_to_client_id": 1,
        "bill_to_client_id": 1,
        "items": [{"item_id": 1, "amount": 2, "unit_price": 10.4}],
    }
    payload.update(overrides)
    return payload


class _Query:
    def __init__(self, session, rows):
        self.session = session
        self.rows = rows

    def filter(self, *_):
        return self

    def options(self, *_):
        return self

    def order_by(self, *_):
        return self

    def all(self):
        return self.rows

    def one_or_none(self):
        return self.rows[0] if self.rows else None

    def update(self, values, synchronize_session=False):
        for row in self.rows:
            for column, value in values.items():
                setattr(row, column.key, value)
        return len(self.rows)


class _Session:
    def __init__(self):
        self.orders = []
        self.shipments = []
        self.valid_clients = {1}
        self.valid_warehouses = {1}
        self.valid_items = {1}
        self.item_queries = 0
        self.added = []
        self.deleted = []
        self.get_calls = []
        self.commit_calls = 0
        self.rolled_back = False
        self.fail_commit = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, model, row_id):
        self.get_calls.append((model, row_id))
        if model is Client:
            return object() if row_id in self.valid_clients else None
        if model is Warehouse:
            return object() if row_id in self.valid_warehouses else None
        if model is OrderModel:
            return next(
                (order for order in self.orders if order.id == row_id),
                None,
            )
        return None

    def query(self, model):
        if model is Item.id:
            self.item_queries += 1
            return _Query(self, [(item_id,) for item_id in self.valid_items])
        if model is OrderModel:
            return _Query(self, self.orders)
        if model is Shipment:
            return _Query(self, self.shipments)
        raise AssertionError(f"Unexpected query: {model}")

    def add(self, row):
        self.added.append(row)

    def delete(self, row):
        self.deleted.append(row)

    def commit(self):
        self.commit_calls += 1
        if self.fail_commit:
            raise IntegrityError("statement", {}, Exception("constraint"))

    def rollback(self):
        self.rolled_back = True

    def refresh(self, row, attribute_names=None):
        if row.id is None:
            row.id = 42
        row.created_at = _NOW
        row.updated_at = _NOW


@pytest.fixture
def api_client(monkeypatch):
    session = _Session()
    monkeypatch.setattr(orders, "get_session_factory", lambda: lambda: session)
    app = FastAPI()
    app.include_router(orders.router)
    return TestClient(app), session


def test_list_orders_returns_rows(api_client):
    client, session = api_client
    session.orders = [_order()]

    response = client.get("/api/v2/orders")

    assert response.status_code == 200
    assert response.json()[0]["id"] == 1


def test_get_order_not_found_uses_one_lookup(api_client):
    client, session = api_client

    response = client.get("/api/v2/orders/999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Order not found"
    assert session.get_calls == []


def test_create_order_returns_location_and_generated_id(api_client):
    client, session = api_client

    response = client.post("/api/v2/orders", json=_payload())

    assert response.status_code == 201
    assert response.headers["Location"] == "/api/v2/orders/42"
    assert response.json()["id"] == 42
    assert session.item_queries == 1


def test_create_order_rejects_minimal_body(api_client):
    client, session = api_client

    response = client.post("/api/v2/orders", json={"client_id": 1})

    assert response.status_code == 422
    assert session.added == []
    assert session.commit_calls == 0


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("client_id", "Invalid client_id"),
        ("warehouse_id", "Invalid warehouse_id"),
        ("ship_to_client_id", "Invalid ship_to_client_id"),
        ("bill_to_client_id", "Invalid bill_to_client_id"),
    ],
)
def test_create_order_rejects_missing_foreign_keys(api_client, field, message):
    client, _ = api_client

    response = client.post(
        "/api/v2/orders",
        json=_payload(**{field: 999}),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == message


def test_create_order_rejects_missing_item(api_client):
    client, session = api_client

    response = client.post(
        "/api/v2/orders",
        json=_payload(items=[{"item_id": 999, "amount": 2}]),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid item_id"
    assert session.item_queries == 1


@pytest.mark.parametrize("method", ["post", "put"])
def test_order_rejects_duplicate_item_ids(api_client, method):
    client, session = api_client
    session.orders = [_order()]
    items = [
        {"item_id": 1, "amount": 2},
        {"item_id": 1, "amount": 3},
    ]

    if method == "post":
        response = client.post("/api/v2/orders", json=_payload(items=items))
    else:
        response = client.put("/api/v2/orders/1/items", json=items)

    assert response.status_code == 400
    assert response.json()["detail"] == "Duplicate item_id"
    assert session.item_queries == 0


def test_create_order_returns_409_on_integrity_error(api_client):
    client, session = api_client
    session.fail_commit = True

    response = client.post("/api/v2/orders", json=_payload())

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Could not create order because of a database constraint"
    )
    assert session.rolled_back


def test_update_order_returns_409_on_integrity_error(api_client):
    client, session = api_client
    session.orders = [_order()]
    session.fail_commit = True

    response = client.put(
        "/api/v2/orders/1",
        json=_payload(id=1),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Could not update order because of a database constraint"
    )
    assert session.rolled_back


def test_update_order_rejects_body_id_mismatch(api_client):
    client, session = api_client
    session.orders = [_order()]

    response = client.put(
        "/api/v2/orders/1",
        json=_payload(id=2),
    )

    assert response.status_code == 422
    assert "id" in response.json()["detail"][0]["loc"]
    assert session.commit_calls == 0


def test_update_missing_order_uses_one_lookup(api_client):
    client, session = api_client

    response = client.put(
        "/api/v2/orders/999",
        json=_payload(id=999),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Order not found"
    assert session.get_calls == []


def test_delete_order_clears_shipment_order_id(api_client):
    client, session = api_client
    session.orders = [_order()]
    shipment = Shipment(reference="SHIP-TEST", order_id=1)
    session.shipments = [shipment]

    response = client.delete("/api/v2/orders/1")

    assert response.status_code == 200
    assert response.json() == {"detail": "Order deleted successfully"}
    assert shipment.order_id is None


def test_delete_order_returns_409_on_integrity_error(api_client):
    client, session = api_client
    session.orders = [_order()]
    session.fail_commit = True

    response = client.delete("/api/v2/orders/1")

    assert response.status_code == 409
    assert session.rolled_back


def test_list_order_items_returns_expected_fields(api_client):
    client, session = api_client
    session.orders = [_order()]

    response = client.get("/api/v2/orders/1/items")

    assert response.status_code == 200
    assert response.json() == [{"item_id": 1, "amount": 2}]


def test_replace_order_items_replaces_the_full_list(api_client):
    client, session = api_client
    session.orders = [_order()]

    response = client.put(
        "/api/v2/orders/1/items",
        json=[{"item_id": 1, "amount": 4}],
    )

    assert response.status_code == 200
    assert response.json() == [{"item_id": 1, "amount": 4}]


def test_replace_order_items_returns_409_on_integrity_error(api_client):
    client, session = api_client
    session.orders = [_order()]
    session.fail_commit = True

    response = client.put(
        "/api/v2/orders/1/items",
        json=[{"item_id": 1, "amount": 4}],
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Could not replace order items because of a database constraint"
    )
    assert session.rolled_back
