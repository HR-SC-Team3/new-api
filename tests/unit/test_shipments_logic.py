from datetime import datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from routers import shipments
from schema_validations import MAX_INT32, ShipmentCreate, ShipmentInput


from sqlalchemy.sql import operators


class FakeQuery:
    def __init__(self, rows=(), session=None):
        self.rows = list(rows)
        self.session = session


    def filter(self, *conditions):
        for condition in conditions:
            column = condition.left.key
            value = condition.right.value
            operation = condition.operator

            if operation == operators.eq:
                filtered_rows = []

                for row in self.rows:
                    row_value = row[0] if isinstance(row, tuple) else getattr(row, column)
                    if row_value == value:
                        filtered_rows.append(row)

                self.rows = filtered_rows

            elif operation == operators.in_op:
                filtered_rows = []

                for row in self.rows:
                    row_value = row[0] if isinstance(row, tuple) else getattr(row, column)
                    if row_value in value:
                        filtered_rows.append(row)

                self.rows = filtered_rows

        return self

    def delete(self, synchronize_session=False):
        deleted_count = len(self.rows)

        for row in self.rows[:]:
            self.session.delete(row)

        self.rows = []
        return deleted_count

    def order_by(self, column):
        self.rows.sort(key=lambda row: getattr(row, column.key))
        return self

    def offset(self, amount):
        self.rows = self.rows[amount:]
        return self

    def limit(self, amount):
        self.rows = self.rows[:amount]
        return self

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None


class FakeTestSession:
    def __init__(self):
        self.shipments = []
        self.shipment_items = []
        self.items = []
        self.orders = []

        self.added = []
        self.deleted = []
        self.next_id = 1
        self.rolled_back = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, model, key):
        collections = {
            "Shipment": self.shipments,
            "Order": self.orders,
            "Item": self.items,
        }

        rows = collections.get(model.__name__, [])

        for row in rows:
            if row.id == key:
                return row

        return None

    def add(self, row):
        self.added.append(row)

        if row.__class__.__name__ == "Shipment":
            self.shipments.append(row)

        elif row.__class__.__name__ == "ShipmentItem":
            self.shipment_items.append(row)

    def flush(self):
        for row in self.added:
            if row.__class__.__name__ == "Shipment":
                if row.id is None:
                    row.id = self.next_id
                    self.next_id += 1

    def commit(self):
        pass

    def refresh(self, row):
        pass

    def delete(self, row):
        self.deleted.append(row)

        if row in self.shipments:
            self.shipments.remove(row)

        if row in self.shipment_items:
            self.shipment_items.remove(row)

    def rollback(self):
        self.rolled_back = True

    def query(self, model):
        if model is __import__("models").Item.id:
            return FakeQuery([
                (row.id,)
                for row in self.items
            ], self)

        if model.__name__ == "Shipment":
            return FakeQuery(self.shipments, self)

        if model.__name__ == "ShipmentItem":
            return FakeQuery(self.shipment_items, self)

        if model.__name__ == "Item":
            return FakeQuery(self.items, self)

        return FakeQuery()


def shipment_row(shipment_id=1):
    return SimpleNamespace(
        id=shipment_id,
        reference="SHIP001",
        order_id=1,
        shipment_date=datetime(2026, 12, 17, 10, 0, 0),
        shipment_type="Standard",
        shipment_status="Pending",
        carrier_name="DHL",
        shipping_method="Road",
        payment_type="Prepaid",
        created_at=None,
        updated_at=None,
    )


@pytest.fixture
def shipment_payload():
    return {
        "reference": "SHIP001",
        "order_id": 1,
        "shipment_date": "2025-03-05T18:51:53Z",
        "shipment_type": "Outgoing",
        "shipment_status": "Scheduled",
        "carrier_name": "DHL",
        "shipping_method": "Road",
        "payment_type": "Prepaid",
        "items": [{"item_id": 1, "amount": 2}],
    }


@pytest.fixture
def client(monkeypatch):
    session = FakeTestSession()
    session.orders.append(SimpleNamespace(id=1))
    session.items.append(SimpleNamespace(id=1))

    monkeypatch.setattr(
        shipments,
        "get_session_factory",
        lambda: lambda: session
    )

    app = FastAPI()
    app.include_router(shipments.router)

    test_client = TestClient(app)
    test_client.session = session

    return test_client

@pytest.mark.parametrize(
    "value", ["1", "42", str(MAX_INT32)]
)
def test_parse_id_accepts_valid_ids(value):
    assert shipments.parse_id(value, "shipment") == int(value)


@pytest.mark.parametrize(
    "value", ["0", "-1", str(MAX_INT32 + 1), "abc", "", "1.5"]
)
def test_parse_id_rejects_invalid_ids(value):
    with pytest.raises(HTTPException) as error:
        shipments.parse_id(value, "shipment")

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid shipment ID"


def test_shipment_create_requires_fields():
    with pytest.raises(ValidationError):
        ShipmentCreate()


def test_shipment_input_requires_id():
    with pytest.raises(ValidationError):
        ShipmentInput()


def test_check_foreign_keys_rejects_invalid_order():
    class InvalidSession:
        def get(self, model, key):
            return None

    data = SimpleNamespace(order_id = 999)

    with pytest.raises(HTTPException) as error:
        shipments.check_foreign_keys(InvalidSession(), data)

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid order_id"


def test_check_foreign_keys_accepts_valid_order():
    class ValidSession:
        def get(self, model, key):
            return object()

    data = SimpleNamespace(order_id = 1)

    shipments.check_foreign_keys(ValidSession(), data)


def test_shipment_response_includes_items():
    shipment = shipment_row(1)
    shipment.order_id = 2

    items = [
        SimpleNamespace(item_id=10, amount=5),
        SimpleNamespace(item_id=20, amount=3),
    ]

    result = shipments.shipment_response(shipment, items)

    assert result["id"] == 1
    assert result["reference"] == "SHIP001"
    assert result["items"] == [
        {"item_id": 10, "amount": 5},
        {"item_id": 20, "amount": 3},
    ]


def test_put_shipment_returns_404_for_unknown_id(client, shipment_payload):
    payload = {**shipment_payload, "id": 999,}
    response = client.put("/api/v2/shipments/999", json=payload,)
    assert response.status_code == 404


def test_get_shipment_returns_existing_shipment(client):
    client.session.shipments.append(shipment_row(1))

    response = client.get("/api/v2/shipments/1")

    assert response.status_code == 200
    assert response.json()["id"] == 1
    assert response.json()["reference"] == "SHIP001"


def test_list_shipments_returns_empty_list(client):
    response = client.get("/api/v2/shipments")

    assert response.status_code == 200
    assert response.json() == []


def test_list_shipments_rejects_page_zero(client):
    response = client.get("/api/v2/shipments?page=0&limit=10")
    assert response.status_code == 400


def test_list_shipments_rejects_negative_page(client):
    response = client.get("/api/v2/shipments?page=-1&limit=10")
    assert response.status_code == 400


def test_list_shipments_rejects_zero_limit(client):
    response = client.get("/api/v2/shipments?page=1&limit=0")
    assert response.status_code == 400


def test_post_shipment_generates_id(client, shipment_payload):
    shipment_payload.pop("id", None)

    response = client.post("/api/v2/shipments", json=shipment_payload)
    assert response.status_code == 201
    assert response.json()["id"] is not None


def test_post_shipment_ignores_client_id(client, shipment_payload):
    shipment_payload["id"] = 999

    response = client.post("/api/v2/shipments", json=shipment_payload)
    assert response.status_code == 201
    assert response.json()["id"] != 999


def test_post_shipment_rejects_invalid_item_id(client, shipment_payload):
    shipment_payload["items"][0]["item_id"] = 999999

    response = client.post("/api/v2/shipments", json=shipment_payload)
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid item_id"


def test_post_shipment_rejects_duplicate_item_ids(client, shipment_payload):
    shipment_payload["items"] = [
        {"item_id": 1, "amount": 2},
        {"item_id": 1, "amount": 3},
    ]

    response = client.post("/api/v2/shipments", json=shipment_payload)
    assert response.status_code == 400
    assert response.json()["detail"] == "Duplicate item_id"


def test_post_shipment_creates_shipment_with_items(client, shipment_payload):
    response = client.post("/api/v2/shipments", json=shipment_payload)

    assert response.status_code == 201
    assert response.json()["id"] is not None
    assert len(response.json()["items"]) == len(shipment_payload["items"])


def test_delete_shipment_returns_404_for_unknown_id(client):
    response = client.delete("/api/v2/shipments/999")
    assert response.status_code == 404


def test_put_shipment_returns_shipment_item_rows(client, shipment_payload):
    response = client.post(
        "/api/v2/shipments",
        json=shipment_payload
    )

    assert response.status_code == 201

    shipment_id = response.json()["id"]

    updated_payload = {
        **shipment_payload,
        "id": shipment_id,
        "items": [
            {"item_id": 1, "amount": 5}
        ]
    }

    response = client.put(
        f"/api/v2/shipments/{shipment_id}",
        json=updated_payload
    )

    assert response.status_code == 200
    assert response.json()["items"] == [
        {"item_id": 1, "amount": 5}
    ]
