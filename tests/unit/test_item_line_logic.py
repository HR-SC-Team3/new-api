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


@pytest.mark.parametrize("value", ["1", "42", str(MAX_INT32)])
def test_parse_id_accepts_valid_ids(value):
    assert common.parse_id(value, "item") == int(value)


@pytest.mark.parametrize(
    "value", ["0", "-1", str(MAX_INT32 + 1), "abc", "", "1.5"]
)
def test_parse_id_rejects_bad_ids_with_400(value):
    with pytest.raises(HTTPException) as error:
        common.parse_id(value, "item line")

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid item line ID"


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


def test_get_or_404_returns_the_row():
    row = object()

    assert common.get_or_404(FakeSession(row), object, 1, "item") is row


def test_get_or_404_raises_404_for_unknown_id():
    with pytest.raises(HTTPException) as error:
        common.get_or_404(FakeSession(None), object, 1, "item line")

    assert error.value.status_code == 404
    assert error.value.detail == "Item line not found"


def test_conflict_on_integrity_error_rolls_back_and_returns_409():
    session = FakeSession()
    session.rolled_back = False
    session.rollback = lambda: setattr(session, "rolled_back", True)

    with pytest.raises(HTTPException) as error:
        with common.conflict_on_integrity_error(session, "boom"):
            raise IntegrityError("stmt", {}, Exception())

    assert error.value.status_code == 409
    assert error.value.detail == "boom"
    assert session.rolled_back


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
