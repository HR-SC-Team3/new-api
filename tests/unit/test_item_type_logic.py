import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from models import Item, ItemType
from routers import item_types
from schema_validations import ItemTypeCreate, ItemTypeInput

MAX_INT32 = 2_147_483_647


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


class FakeSession:
    def __init__(self):
        self.stored = None
        self.records = []
        self.added = []
        self.deleted = []
        self.fail_commit = False
        self.rolled_back = False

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
        if self.fail_commit:
            raise IntegrityError("stmt", {}, Exception())

    def refresh(self, row):
        if row in self.added:
            row.id = 42

    def rollback(self):
        self.rolled_back = True


@pytest.fixture
def client(monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(
        item_types, "get_session_factory", lambda: lambda: session
    )
    app = FastAPI()
    app.include_router(item_types.router)

    test_client = TestClient(app)
    test_client.session = session
    return test_client


def test_item_type_create_ignores_any_id_and_requires_name():
    for bad_id in (7, "not-an-int", None, -1):
        data = ItemTypeCreate(id=bad_id, name="a")
        assert "id" not in data.model_dump()

    with pytest.raises(ValidationError):
        ItemTypeCreate()


def test_item_type_input_id_is_optional_and_bounded():
    assert ItemTypeInput(name="a").id is None
    assert ItemTypeInput(name="a", id=MAX_INT32).id == MAX_INT32

    for bad_id in (0, MAX_INT32 + 1):
        with pytest.raises(ValidationError):
            ItemTypeInput(name="a", id=bad_id)


def test_list_item_types_returns_response_models(client):
    client.session.records = [
        ItemType(id=1, name="Single", description=None),
        ItemType(id=2, name="Bulk", description="Large"),
    ]

    response = client.get("/api/v2/item_types")

    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [1, 2]
    assert response.json()[0]["description"] is None


def test_get_item_type_rejects_malformed_and_unknown_ids(client):
    assert client.get("/api/v2/item_types/nope").status_code == 400

    client.session.stored = None
    assert client.get("/api/v2/item_types/5").status_code == 404


def test_post_item_type_generates_id_and_sets_location(client):
    response = client.post(
        "/api/v2/item_types",
        json={"id": "ignored", "name": "Fresh", "description": None},
    )

    assert response.status_code == 201
    assert response.json()["id"] == 42
    assert response.headers["Location"] == "/api/v2/item_types/42"
    assert len(client.session.added) == 1
    assert client.session.added[0].name == "Fresh"


def test_put_item_type_rejects_a_mismatched_body_id(client):
    client.session.stored = ItemType(id=5, name="Old", description=None)

    response = client.put(
        "/api/v2/item_types/5",
        json={"id": 6, "name": "Updated"},
    )

    assert response.status_code == 400


def test_put_item_type_updates_existing_row(client):
    client.session.stored = ItemType(id=5, name="Old", description="Before")

    response = client.put(
        "/api/v2/item_types/5",
        json={"id": 5, "name": "Updated", "description": "After"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated"
    assert response.json()["description"] == "After"
    assert client.session.stored.name == "Updated"


def test_put_item_type_returns_404_for_unknown_id(client):
    client.session.stored = None

    response = client.put(
        "/api/v2/item_types/5",
        json={"name": "Updated"},
    )

    assert response.status_code == 404


def test_delete_item_type_returns_404_after_first_delete(client):
    item_type = ItemType(id=5, name="Single", description=None)
    client.session.stored = item_type

    first = client.delete("/api/v2/item_types/5")
    client.session.stored = None
    second = client.delete("/api/v2/item_types/5")

    assert first.status_code == 200
    assert first.json() == {"detail": "Item type deleted successfully"}
    assert second.status_code == 404
    assert item_type in client.session.deleted


def test_delete_item_type_rolls_back_integrity_errors(client):
    client.session.stored = ItemType(id=5, name="Used", description=None)
    client.session.fail_commit = True

    response = client.delete("/api/v2/item_types/5")

    assert response.status_code == 409
    assert client.session.rolled_back


def test_item_type_items_returns_full_item_objects(client):
    client.session.stored = ItemType(id=5, name="Single", description=None)
    client.session.records = [
        Item(id=1, code="A", item_type_id=5),
        Item(id=2, code="B", item_type_id=8),
    ]

    response = client.get("/api/v2/item_types/5/items")

    assert response.status_code == 200
    assert [row["code"] for row in response.json()] == ["A"]
    assert response.json()[0]["item_type_id"] == 5


def test_item_type_items_rejects_malformed_and_unknown_parent_ids(client):
    assert client.get("/api/v2/item_types/nope/items").status_code == 400

    client.session.stored = None
    assert client.get("/api/v2/item_types/5/items").status_code == 404
