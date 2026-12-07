import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from routers import common, item_lines
from schema_validations import (
    ItemLineCreate,
    ItemLineInput,
)

MAX_INT32 = 2_147_483_647

class FakeSession:
    """Stands in for a SQLAlchemy session. `stored` is what get() returns."""

    def __init__(self, stored=None):
        self.stored = stored
        self.added = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, model, key):
        return self.stored

    def add(self, row):
        self.added.append(row)

    def commit(self):
        pass

    def refresh(self, row):
        # The database sets the id on insert.
        row.id = 42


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
        "/api/v1/item_lines", json={"id": 999, "name": "Fresh"}
    )

    assert response.status_code == 201
    assert response.json()["id"] == 42
    assert response.headers["Location"] == "/api/v1/item_lines/42"
    assert len(client.session.added) == 1
    assert client.session.added[0].name == "Fresh"


def test_put_with_different_body_id_returns_400(client):
    client.session.stored = object()

    response = client.put("/api/v1/item_lines/5", json={"id": 6, "name": "x"})

    assert response.status_code == 400
