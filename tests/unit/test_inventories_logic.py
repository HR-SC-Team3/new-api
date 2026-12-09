from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from routers import inventories
from schema_validations import MAX_INT32, InventoryInput


@pytest.mark.parametrize("value", ["1", "42", str(MAX_INT32)])
def test_parse_id_accepts_valid_ids(value):
    assert inventories.parse_id(value, "inventory") == int(value)


@pytest.mark.parametrize(
    "value", ["0", "-1", str(MAX_INT32 + 1), "abc", "", "1.5"]
)
def test_parse_id_rejects_bad_ids_with_400(value):
    with pytest.raises(HTTPException) as error:
        inventories.parse_id(value, "inventory")
    assert error.value.status_code == 400
    assert error.value.detail == "Invalid inventory ID"


class FakeQuery:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.orderings = []

    def filter(self, *conditions):
        for condition in conditions:
            column = condition.left.key
            value = condition.right.value
            self.rows = [
                row for row in self.rows if getattr(row, column) == value
            ]
        return self

    def order_by(self, ordering):
        self.orderings.append(ordering)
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
        return None


class FakeTestSession:
    def __init__(self, stored=None):
        self.stored = stored
        self.added = []
        self.deleted = []
        self.rolled_back = False
        self.inventories = []
        self.last_query = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, model, key):
        if model.__name__ in ("Item", "Location"):
            return object()

        if (
            self.stored is not None
            and (self.stored.item_id, self.stored.location_id) == key
        ):
            return self.stored

        return None

    def add(self, row):
        self.added.append(row)

    def commit(self):
        pass

    def refresh(self, row):
        row.id = 42

    def delete(self, row):
        self.deleted.append(row)
        self.stored = None

    def rollback(self):
        self.rolled_back = True

    def query(self, model):
        self.last_query = FakeQuery(self.inventories)
        return self.last_query


def inventory_row(item_id, location_id, quantity_on_hand=10):
    return SimpleNamespace(
        item_id=item_id,
        location_id=location_id,
        quantity_on_hand=quantity_on_hand,
        quantity_expected=5,
        quantity_ordered=3,
        quantity_allocated=2,
        created_at=None,
        updated_at=None,
    )


def test_check_foreign_key_rejects_invalid_items():
    class InvalidSession:
        def get(self, model, key):
            return None

    data = InventoryInput(
        item_id=1,
        location_id=1,
        quantity_on_hand=10,
        quantity_expected=5,
        quantity_ordered=3,
        quantity_allocated=2,
    )
    with pytest.raises(HTTPException) as error:
        inventories.check_foreign_key(InvalidSession(), data)
    assert error.value.status_code == 400
    assert error.value.detail == "Invalid item_id"


def test_inventory_input_requires_fields():
    with pytest.raises(ValidationError):
        InventoryInput()


@pytest.fixture
def client(monkeypatch):
    session = FakeTestSession()

    monkeypatch.setattr(
        inventories, "get_session_factory", lambda: lambda: session
    )

    app = FastAPI()
    app.include_router(inventories.router)

    test_client = TestClient(app)
    test_client.session = session

    return test_client


def test_post_creates_inventory(client):
    data = {
        "item_id": 1,
        "location_id": 1,
        "quantity_on_hand": 10,
        "quantity_expected": 5,
        "quantity_ordered": 3,
        "quantity_allocated": 2,
    }

    response = client.post("/api/v1/inventories", json=data)

    assert response.json()["item_id"] == 1
    assert response.json()["location_id"] == 1
    assert "id" not in response.json()
    assert response.headers["Location"] == "/api/v1/inventories/1/1"


def test_get_inventory_returns_404_for_unknown_id(client):
    response = client.get("/api/v1/inventories/999/1")
    assert response.status_code == 404


def test_put_inventory_returns_404_for_unknown_id(client):
    data = {
        "item_id": 1,
        "location_id": 1,
        "quantity_on_hand": 10,
        "quantity_expected": 5,
        "quantity_ordered": 3,
        "quantity_allocated": 2,
    }
    response = client.put("/api/v1/inventories/999/1", json=data)
    assert response.status_code == 404


def test_delete_inventory_returns_404_for_unknown_id(client):
    response = client.delete("/api/v1/inventories/999/1")

    assert response.status_code == 404


def test_delete_inventory_twice_returns_404(client):
    class StoredInventory:
        item_id = 1
        location_id = 1

    client.session.stored = StoredInventory()
    first_response = client.delete("/api/v1/inventories/1/1")
    assert first_response.status_code == 200
    assert first_response.json() == {
        "detail": "Inventory has been deleted successfully"
    }
    second_response = client.delete("/api/v1/inventories/1/1")
    assert second_response.status_code == 404


def test_get_inventory_returns_existing_row(client):
    client.session.stored = inventory_row(1, 1)
    response = client.get("/api/v1/inventories/1/1")
    assert response.status_code == 200
    assert response.json()["item_id"] == 1
    assert response.json()["location_id"] == 1


def test_list_inventories_rejects_invalid_sort_field(client):
    response = client.get("/api/v1/inventories", params={"sort_by": "invalid"})

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid sorting field"}


@pytest.mark.parametrize("filter_name", ["item_id", "location_id"])
def test_list_inventories_filters_by_id(client, filter_name):
    client.session.inventories = [
        inventory_row(1, 1),
        inventory_row(1, 2),
        inventory_row(2, 1),
    ]

    response = client.get("/api/v1/inventories", params={filter_name: 1})

    assert response.status_code == 200
    assert response.json()
    assert all(row[filter_name] == 1 for row in response.json())


def test_list_inventories_returns_404_with_empty_list(client):
    client.session.inventories = [inventory_row(1, 1)]

    response = client.get("/api/v1/inventories", params={"item_id": 2})

    assert response.status_code == 404
    assert response.json() == []


def test_list_inventories_applies_pagination_and_descending_sort(client):
    client.session.inventories = [
        inventory_row(1, 1),
        inventory_row(2, 2),
    ]

    response = client.get(
        "/api/v1/inventories",
        params={
            "skip": 1,
            "limit": 1,
            "sort_by": "location_id",
            "sort_order": "desc",
        },
    )

    assert response.status_code == 200
    assert [row["item_id"] for row in response.json()] == [2]
    assert len(client.session.last_query.orderings) == 1


def test_post_existing_inventory_returns_409_without_changing_row(client):
    client.session.stored = inventory_row(1, 1)
    data = {
        "item_id": 1,
        "location_id": 1,
        "quantity_on_hand": 20,
        "quantity_expected": 15,
        "quantity_ordered": 8,
        "quantity_allocated": 4,
    }

    response = client.post("/api/v1/inventories", json=data)

    assert response.status_code == 409
    assert client.session.stored.quantity_on_hand == 10
    assert client.session.stored.quantity_expected == 5
    assert client.session.stored.quantity_ordered == 3
    assert client.session.stored.quantity_allocated == 2
    assert client.session.added == []


def test_put_inventory_updates_existing_row(client):
    client.session.stored = inventory_row(1, 1)
    data = {
        "item_id": 1,
        "location_id": 1,
        "quantity_on_hand": 20,
        "quantity_expected": 15,
        "quantity_ordered": 8,
        "quantity_allocated": 4,
    }

    response = client.put("/api/v1/inventories/1/1", json=data)
    assert response.status_code == 200
    assert response.json()["quantity_on_hand"] == 20
    assert client.session.stored.quantity_on_hand == 20


def test_put_inventory_rejects_mismatched_composite_key(client):
    client.session.stored = inventory_row(1, 1)
    data = {
        "item_id": 2,
        "location_id": 1,
        "quantity_on_hand": 10,
        "quantity_expected": 5,
        "quantity_ordered": 3,
        "quantity_allocated": 2,
    }

    response = client.put("/api/v1/inventories/1/1", json=data)
    assert response.status_code == 400
    assert response.json() == {
        "detail": "The inventory key in the body must match the URL"
    }
