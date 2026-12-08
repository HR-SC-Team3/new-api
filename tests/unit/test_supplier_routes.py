"""Supplier routes in-process, on a bare app (no auth), against the real DB.

CI starts PostgreSQL before the unit tests. The integration tests call a
separate server process, so only tests like these count for diff coverage.
Without a database the whole module is skipped.
"""

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from db import get_session_factory
from models import Item, Supplier
from routers import suppliers


@pytest.fixture(scope="module")
def client():
    try:
        with get_session_factory()() as session:
            session.execute(text("SELECT 1"))
    except Exception as error:
        pytest.skip(f"No database: {type(error).__name__}")

    app = FastAPI()
    app.include_router(suppliers.router)

    return TestClient(app)


def _payload(**overrides):
    return {"code": f"SUP-{uuid.uuid4().hex}", "name": "Acme", **overrides}


@pytest.fixture
def created(client):
    response = client.post("/api/v1/suppliers", json=_payload())
    assert response.status_code == 201, response.text
    supplier = response.json()

    yield supplier

    with get_session_factory()() as session:
        session.query(Item).filter(Item.supplier_id == supplier["id"]).delete()
        session.query(Supplier).filter(Supplier.id == supplier["id"]).delete()
        session.commit()


def test_list_includes_created_supplier(client, created):
    response = client.get("/api/v1/suppliers")

    assert response.status_code == 200
    assert created["id"] in [row["id"] for row in response.json()]


def test_get_returns_supplier_and_rejects_bad_ids(client, created):
    ok = client.get(f"/api/v1/suppliers/{created['id']}")

    assert ok.status_code == 200
    assert ok.json() == created
    assert client.get("/api/v1/suppliers/999999999").status_code == 404
    assert client.get("/api/v1/suppliers/abc").status_code == 400


def test_post_ignores_client_id_and_sets_location(client, created):
    response = client.post(
        "/api/v1/suppliers", json=_payload(id=created["id"])
    )
    new = response.json()

    assert response.status_code == 201
    assert new["id"] != created["id"]
    assert response.headers["Location"] == f"/api/v1/suppliers/{new['id']}"
    client.delete(f"/api/v1/suppliers/{new['id']}")


def test_post_duplicate_code_returns_409(client, created):
    response = client.post(
        "/api/v1/suppliers", json=_payload(code=created["code"])
    )

    assert response.status_code == 409


def test_put_replaces_record(client, created):
    response = client.put(
        f"/api/v1/suppliers/{created['id']}",
        json={"code": created["code"], "name": "Renamed", "id": created["id"]},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"
    assert response.json()["city"] is None


def test_put_rejects_mismatched_id_and_unknown_supplier(client, created):
    mismatch = client.put(
        f"/api/v1/suppliers/{created['id']}",
        json=_payload(id=created["id"] + 1),
    )
    unknown = client.put("/api/v1/suppliers/999999999", json=_payload())

    assert mismatch.status_code == 400
    assert unknown.status_code == 404


def test_put_duplicate_code_returns_409(client, created):
    other = client.post("/api/v1/suppliers", json=_payload()).json()

    response = client.put(
        f"/api/v1/suppliers/{other['id']}", json=_payload(code=created["code"])
    )

    assert response.status_code == 409
    client.delete(f"/api/v1/suppliers/{other['id']}")


def test_delete_removes_supplier_once(client, created):
    first = client.delete(f"/api/v1/suppliers/{created['id']}")
    second = client.delete(f"/api/v1/suppliers/{created['id']}")

    assert first.status_code == 200
    assert second.status_code == 404


def test_delete_and_items_with_a_referencing_item(client, created):
    with get_session_factory()() as session:
        session.add(
            Item(code=f"ITM-{uuid.uuid4().hex}", supplier_id=created["id"])
        )
        session.commit()

    items = client.get(f"/api/v1/suppliers/{created['id']}/items")
    blocked = client.delete(f"/api/v1/suppliers/{created['id']}")

    assert [row["supplier_id"] for row in items.json()] == [created["id"]]
    assert blocked.status_code == 409


def test_items_rejects_unknown_and_malformed_supplier(client):
    assert client.get("/api/v1/suppliers/999999999/items").status_code == 404
    assert client.get("/api/v1/suppliers/abc/items").status_code == 400
