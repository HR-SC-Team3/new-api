import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from routers import inventories
from schema_validations import InventoryInput, MAX_INT32

@pytest.mark.parametrize("value", ["1", "42", str(MAX_INT32)])
def test_parse_id_accepts_valid_ids(value):
    assert inventories.parse_id(value, "inventory") == int(value)


@pytest.mark.parametrize("value", ["0", "-1", str(MAX_INT32 + 1), "abc", "", "1.5"])
def test_parse_id_rejects_bad_ids_with_400(value):
    with pytest.raises(HTTPException) as error:
        inventories.parse_id(value, "inventory")
    assert error.value.status_code == 400
    assert error.value.detail == "Invalid inventory ID"

class FakeQuery:
    def filter(self, *args):
        return self

    def first(self):
        return None

class FakeTestSession:

    def __init__(self, stored = None):
        self.stored = stored
        self.added = []
        self.deleted = []
        self.rolled_back = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, model, key):
        if model.__name__ in ("Item", "Location"):
            return object()

        if self.stored is not None and (self.stored.item_id, self.stored.location_id) == key:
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
        return FakeQuery()


def test_check_foreign_key_rejects_invalid_items():
    class InvalidSession:
        def get(self, model, key):
            return None

    data = InventoryInput(item_id=1,
                          location_id=1,
                          quantity_on_hand =10,
                          quantity_expected = 5,
                          quantity_ordered=3,
                          quantity_allocated=2
                          )
    with pytest.raises(HTTPException) as error:
        inventories.check_foreign_key(InvalidSession(), data)
    assert error.value.status_code == 400
    assert error.value.detail == "Invalid item_id"

def test_check_duplicate_inventory_rejects_duplicate():
    class FakeQuery:
        def filter(self, *args):
            return self

        def first(self):
            return object()

    class FakeDuplicateSession:
        def query(self, model):
            return FakeQuery()

    data = InventoryInput(item_id=1,
                          location_id=1,
                          quantity_on_hand =10,
                          quantity_expected = 5,
                          quantity_ordered=3,
                          quantity_allocated=2
                          )
    with pytest.raises(HTTPException) as error:
        inventories.check_duplicate_inventory(FakeDuplicateSession(), data)
    assert error.value.status_code == 409

def test_inventory_input_requires_fields():
    with pytest.raises(ValidationError):
        InventoryInput()


@pytest.fixture
def client(monkeypatch):
    session = FakeTestSession()

    monkeypatch.setattr(
        inventories,
        "get_session_factory",
        lambda: lambda: session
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
        "quantity_allocated": 2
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
        "quantity_allocated": 2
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
    second_response = client.delete("/api/v1/inventories/1/1")
    assert second_response.status_code == 404
