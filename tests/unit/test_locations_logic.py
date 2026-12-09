from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from routers import locations
from schema_validations import MAX_INT32, LocationCreate, LocationInput


@pytest.mark.parametrize("value", ["1", "42", str(MAX_INT32)])
def test_parse_id_accepts_valid_ids(value):
    assert locations.parse_id(value, "location") == int(value)


@pytest.mark.parametrize(
    "value", ["0", "-1", str(MAX_INT32 + 1), "abc", "", "1.5"]
)
def test_parse_id_rejects_bad_ids_with_400(value):
    with pytest.raises(HTTPException) as error:
        locations.parse_id(value, "location")

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid location ID"


class FakeQuery:
    def __init__(self, rows=()):
        self.rows = list(rows)

    def filter(self, *args):
        return self

    def order_by(self, column):
        self.rows.sort(key=lambda row: getattr(row, column.key))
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
        self.locations = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, model, key):
        if model.__name__ == "Warehouse":
            return object()

        if self.stored is not None and self.stored.id == key:
            return self.stored

        return None

    def add(self, row):
        self.added.append(row)

    def commit(self):
        pass

    def refresh(self, row):
        if row in self.added:
            row.id = 42

    def delete(self, row):
        self.deleted.append(row)
        self.stored = None

    def rollback(self):
        self.rolled_back = True

    def query(self, model):
        return FakeQuery(self.locations)


def location_row(location_id, code="LOC001", name="Main Storage"):
    return SimpleNamespace(
        id=location_id,
        warehouse_id=1,
        code=code,
        name=name,
        created_at=None,
        updated_at=None,
    )


def test_check_foreign_keys_rejects_invalid_warehouse():
    class InvalidSession:
        def get(self, model, key):
            return None

    data = LocationCreate(warehouse_id=1, code="LOC001", name="Main Storage")

    with pytest.raises(HTTPException) as error:
        locations.check_foreign_keys(InvalidSession(), data)

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid warehouse id"


def test_get_location_returns_location(client):
    class StoredLocation:
        id = 1
        warehouse_id = 1
        code = "LOC001"
        name = "Main Storage"

    client.session.stored = StoredLocation()

    response = client.get("/api/v2/locations/1")

    assert response.status_code == 200
    assert response.json()["id"] == 1
    assert response.json()["warehouse_id"] == 1
    assert response.json()["code"] == "LOC001"
    assert response.json()["name"] == "Main Storage"


def test_location_create_requires_fields():
    with pytest.raises(ValidationError):
        LocationCreate()


def test_location_input_requires_id():
    with pytest.raises(ValidationError):
        LocationInput(warehouse_id=1, code="LOC001", name="Main Storage")


@pytest.fixture
def client(monkeypatch):
    session = FakeTestSession()
    monkeypatch.setattr(
        locations, "get_session_factory", lambda: lambda: session
    )

    app = FastAPI()
    app.include_router(locations.router)
    test_client = TestClient(app)
    test_client.session = session
    return test_client


def test_post_creates_location(client):
    data = {
        "id": 1,
        "warehouse_id": 1,
        "code": "LOC001",
        "name": "Main Storage",
    }

    response = client.post("/api/v2/locations", json=data)

    assert response.status_code == 201
    assert response.json()["warehouse_id"] == 1
    assert response.json()["code"] == "LOC001"
    assert response.json()["name"] == "Main Storage"
    assert response.json()["id"] == 42
    assert response.headers["Location"] == "/api/v2/locations/42"


def test_get_location_returns_404_for_unknown_id(client):
    response = client.get("/api/v2/locations/999")

    assert response.status_code == 404


def test_list_locations_returns_locations_ordered_by_id(client):
    client.session.locations = [
        location_row(2, code="LOC002"),
        location_row(1, code="LOC001"),
    ]

    response = client.get("/api/v2/locations")

    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [1, 2]


def test_put_location_returns_404_for_unknown_id(client):
    data = {
        "id": 999,
        "warehouse_id": 1,
        "code": "LOC001",
        "name": "Main Storage",
    }

    response = client.put("/api/v2/locations/999", json=data)
    assert response.status_code == 404


def test_put_location_rejects_mismatched_ids(client):
    class StoredLocation:
        id = 1
        warehouse_id = 1
        code = "LOC001"
        name = "Main Storage"

    client.session.stored = StoredLocation()

    data = {
        "id": 2,
        "warehouse_id": 1,
        "code": "LOC001",
        "name": "Main Storage",
    }

    response = client.put("/api/v2/locations/1", json=data)

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "The location id in the body must match the URL"
    )


def test_put_location_updates_existing_location(client):
    stored = location_row(1)
    client.session.stored = stored
    data = {
        "id": 1,
        "warehouse_id": 1,
        "code": "LOC002",
        "name": "Updated Storage",
    }

    response = client.put("/api/v2/locations/1", json=data)

    assert response.status_code == 200
    assert response.json()["code"] == "LOC002"
    assert response.json()["name"] == "Updated Storage"
    assert stored.code == "LOC002"
    assert stored.name == "Updated Storage"


def test_delete_location_returns_404_for_unknown_id(client):
    response = client.delete("/api/v2/locations/999")
    assert response.status_code == 404


def test_delete_location_twice_returns_404(client):
    class StoredLocation:
        id = 1
        warehouse_id = 1
        code = "LOC001"
        name = "Main Storage"

    client.session.stored = StoredLocation()
    first_response = client.delete("/api/v2/locations/1")
    assert first_response.status_code == 200
    assert first_response.json()["detail"] == ("Location deleted successfully")

    second_response = client.delete("/api/v2/locations/1")

    assert second_response.status_code == 404
