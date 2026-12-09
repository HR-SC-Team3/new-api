import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from routers import item_lines
from schema_validations import (
    ItemLineCreate,
    ItemLineInput,
)

MAX_INT32 = 2_147_483_647


class FakeSession:
    """Stands in for a SQLAlchemy session."""

    def __init__(self, stored=None, records=None):
        self.stored = stored
        self.records = records or []
        self.added = []
        self.deleted = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, model, key):
        return self.stored

    def query(self, model):
        return FakeQuery(self.records)

    def add(self, row):
        self.added.append(row)

    def delete(self, row):
        self.deleted.append(row)

    def commit(self):
        pass

    def refresh(self, row):
        if row in self.added:
            row.id = 42


class FakeQuery:
    def __init__(self, records):
        self.records = records

    def order_by(self, *args):
        return self

    def filter(self, *conditions):
        for condition in conditions:
            field = condition.left.key
            value = condition.right.value

            self.records = [
                record
                for record in self.records
                if getattr(record, field) == value
            ]

        return self

    def all(self):
        return self.records


def test_item_line_create_ignores_any_id():
    for bad_id in (7, "not-an-int", None, -1):
        data = ItemLineCreate(id=bad_id, name="a")

        assert "id" not in data.model_dump()


def test_item_line_create_requires_name():
    with pytest.raises(ValidationError):
        ItemLineCreate()


def test_item_line_input_id_is_optional_and_bounded():
    assert ItemLineInput(name="a").id is None
    assert ItemLineInput(name="a", id=MAX_INT32).id == MAX_INT32

    for bad_id in (0, MAX_INT32 + 1):
        with pytest.raises(ValidationError):
            ItemLineInput(name="a", id=bad_id)


@pytest.fixture
def client(monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(
        item_lines, "get_session_factory", lambda: lambda: session
    )
    app = FastAPI()
    app.include_router(item_lines.router)

    test_client = TestClient(app)
    test_client.session = session

    return test_client


def test_post_stores_a_row_without_the_client_id(client):
    response = client.post(
        "/api/v2/item_lines", json={"id": 999, "name": "Fresh"}
    )

    assert response.status_code == 201
    assert response.json()["id"] == 42
    assert response.headers["Location"] == "/api/v2/item_lines/42"
    assert len(client.session.added) == 1
    assert client.session.added[0].name == "Fresh"


def test_put_with_different_body_id_returns_400(client):
    client.session.stored = object()

    response = client.put("/api/v2/item_lines/5", json={"id": 6, "name": "x"})

    assert response.status_code == 400


def test_get_item_lines_returns_all_records(client):
    client.session.records = [
        type("ItemLine", (), {"id": 1, "name": "First"})(),
        type("ItemLine", (), {"id": 2, "name": "Second"})(),
    ]

    response = client.get("/api/v2/item_lines")

    assert response.status_code == 200
    assert response.json() == [
        {
            "created_at": None,
            "updated_at": None,
            "id": 1,
            "name": "First",
            "description": None,
        },
        {
            "created_at": None,
            "updated_at": None,
            "id": 2,
            "name": "Second",
            "description": None,
        },
    ]


def test_get_item_line_returns_record(client):
    client.session.stored = type("ItemLine", (), {"id": 5, "name": "First"})()

    response = client.get("/api/v2/item_lines/5")

    assert response.status_code == 200
    assert response.json() == {
        "created_at": None,
        "updated_at": None,
        "id": 5,
        "name": "First",
        "description": None,
    }


def test_get_item_line_not_found_returns_404(client):
    client.session.stored = None

    response = client.get("/api/v2/item_lines/5")

    assert response.status_code == 404


def test_get_item_line_invalid_id_returns_400(client):
    response = client.get("/api/v2/item_lines/abc")

    assert response.status_code == 400


def test_put_item_line_updates_record(client):
    client.session.stored = type("ItemLine", (), {"id": 5, "name": "Old"})()

    response = client.put(
        "/api/v2/item_lines/5",
        json={"id": 5, "name": "Updated"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "created_at": None,
        "updated_at": None,
        "id": 5,
        "name": "Updated",
        "description": None,
    }
    assert client.session.stored.id == 5
    assert client.session.stored.name == "Updated"


def test_put_item_line_not_found_returns_404(client):
    client.session.stored = None

    response = client.put(
        "/api/v2/item_lines/5",
        json={"name": "Updated"},
    )

    assert response.status_code == 404


def test_delete_item_line_removes_record(client):
    item_line = type("ItemLine", (), {"id": 5, "name": "First"})()
    client.session.stored = item_line

    response = client.delete("/api/v2/item_lines/5")

    assert response.status_code == 200
    assert response.json() == {"detail": "Item line deleted successfully"}
    assert item_line in client.session.deleted


def test_delete_item_line_not_found_returns_404(client):
    client.session.stored = None

    response = client.delete("/api/v2/item_lines/5")

    assert response.status_code == 404


def test_get_item_line_items_returns_matching_items(client):
    client.session.stored = type("ItemLine", (), {"id": 5, "name": "First"})()

    client.session.records = [
        type(
            "Item",
            (),
            {"id": 1, "code": "ITEM-001", "item_line_id": 5},
        )(),
        type(
            "Item",
            (),
            {"id": 2, "code": "ITEM-002", "item_line_id": 10},
        )(),
        type(
            "Item",
            (),
            {"id": 3, "code": "ITEM-003", "item_line_id": 5},
        )(),
    ]

    response = client.get("/api/v2/item_lines/5/items")

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [1, 3]
    assert [item["code"] for item in response.json()] == [
        "ITEM-001",
        "ITEM-003",
    ]
