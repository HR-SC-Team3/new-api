"""Warehouse routes in-process, on a bare app (no auth), against the real DB.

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
from models import Location, Warehouse
from routers import warehouses


@pytest.fixture(scope="module")
def client():
    try:
        with get_session_factory()() as session:
            session.execute(text("SELECT 1"))
    except Exception as error:
        pytest.skip(f"No database: {type(error).__name__}")

    app = FastAPI()
    app.include_router(warehouses.router)

    return TestClient(app)


def _payload(**overrides):
    return {
        "code": f"WH-{uuid.uuid4().hex}",
        "name": "Test Warehouse",
        "address": "1 Test Street",
        "city": "Testville",
        "zip_code": "0000AA",
        "province": "Test",
        "country": "Netherlands",
        "contact_name": "Test Person",
        "contact_phone": "+31000000000",
        "contact_email": "test@example.com",
        **overrides,
    }


@pytest.fixture
def created(client):
    response = client.post("/api/v1/warehouses", json=_payload())
    assert response.status_code == 201, response.text
    warehouse = response.json()

    yield warehouse

    with get_session_factory()() as session:
        session.query(Location).filter(
            Location.warehouse_id == warehouse["id"]
        ).delete()
        session.query(Warehouse).filter(
            Warehouse.id == warehouse["id"]
        ).delete()
        session.commit()


def test_list_includes_created_warehouse(client, created):
    response = client.get("/api/v1/warehouses")

    assert response.status_code == 200
    assert created["id"] in [row["id"] for row in response.json()]


def test_get_returns_warehouse_and_rejects_bad_ids(client, created):
    ok = client.get(f"/api/v1/warehouses/{created['id']}")

    assert ok.status_code == 200
    assert ok.json() == created

    assert client.get("/api/v1/warehouses/999999999").status_code == 404
    assert client.get("/api/v1/warehouses/abc").status_code == 400


def test_post_ignores_client_id_and_sets_location(client, created):
    response = client.post(
        "/api/v1/warehouses",
        json=_payload(id=created["id"]),
    )
    new = response.json()

    assert response.status_code == 201
    assert new["id"] != created["id"]
    assert response.headers["Location"] == f"/api/v1/warehouses/{new['id']}"

    client.delete(f"/api/v1/warehouses/{new['id']}")


def test_post_duplicate_code_returns_409(client, created):
    response = client.post(
        "/api/v1/warehouses",
        json=_payload(code=created["code"]),
    )

    assert response.status_code == 409


def test_put_replaces_record(client, created):
    response = client.put(
        f"/api/v1/warehouses/{created['id']}",
        json={
            "id": created["id"],
            "code": created["code"],
            "name": "Renamed Warehouse",
        },
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Renamed Warehouse"
    assert response.json()["address"] is None
    assert response.json()["city"] is None


def test_put_rejects_mismatched_id_and_unknown_warehouse(client, created):
    mismatch = client.put(
        f"/api/v1/warehouses/{created['id']}",
        json=_payload(id=created["id"] + 1),
    )
    unknown = client.put(
        "/api/v1/warehouses/999999999",
        json=_payload(),
    )

    assert mismatch.status_code == 400
    assert unknown.status_code == 404


def test_put_duplicate_code_returns_409(client, created):
    other = client.post(
        "/api/v1/warehouses",
        json=_payload(),
    ).json()

    response = client.put(
        f"/api/v1/warehouses/{other['id']}",
        json=_payload(code=created["code"]),
    )

    assert response.status_code == 409

    client.delete(f"/api/v1/warehouses/{other['id']}")


def test_delete_removes_warehouse_once(client, created):
    first = client.delete(f"/api/v1/warehouses/{created['id']}")
    second = client.delete(f"/api/v1/warehouses/{created['id']}")

    assert first.status_code == 200
    assert second.status_code == 404


def test_delete_and_locations_with_a_referencing_location(client, created):
    with get_session_factory()() as session:
        session.add(
            Location(
                warehouse_id=created["id"],
                code=f"LOC-{uuid.uuid4().hex}",
                name="Test Location",
            )
        )
        session.commit()

    locations = client.get(f"/api/v1/warehouses/{created['id']}/locations")
    blocked = client.delete(f"/api/v1/warehouses/{created['id']}")

    assert locations.status_code == 200
    assert len(locations.json()) == 1
    assert locations.json()[0]["warehouse_id"] == created["id"]
    assert blocked.status_code == 409


def test_locations_rejects_unknown_and_malformed_warehouse(client):
    unknown = client.get("/api/v1/warehouses/999999999/locations")
    malformed = client.get("/api/v1/warehouses/abc/locations")

    assert unknown.status_code == 404
    assert malformed.status_code == 400
