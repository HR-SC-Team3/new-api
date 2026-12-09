from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from models import Client as ClientModel, Order as OrderModel
from routers import clients


def _client_payload():
    return {
        "name": "New client",
        "address": "Test Street 1",
        "city": "Amersfoort",
        "zip_code": "1234AB",
        "province": "Utrecht",
        "country": "Netherlands",
        "contact_name": "Test Person",
        "contact_phone": "0612345678",
        "contact_email": "test@example.com",
    }


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *args):
        return self

    def order_by(self, *args):
        return self

    def all(self):
        return self.rows


class FakeResult:
    def __init__(self, rowcount):
        self.rowcount = rowcount


class FakeSession:
    def __init__(self):
        self.stored = None
        self.rows = {}
        self.added = []
        self.rowcounts = []
        self.execute_error = None
        self.commit_error = None
        self.commits = 0
        self.rolled_back = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, model, key):
        return self.stored

    def query(self, model):
        return FakeQuery(self.rows.get(model, []))

    def add(self, row):
        self.added.append(row)

    def execute(self, statement):
        if self.execute_error is not None:
            raise self.execute_error

        rowcount = self.rowcounts.pop(0) if self.rowcounts else 0
        return FakeResult(rowcount)

    def commit(self):
        self.commits += 1
        if self.commit_error is not None:
            raise self.commit_error

    def refresh(self, row):
        row.id = 42

    def rollback(self):
        self.rolled_back = True


@pytest.fixture
def api(monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(
        clients, "get_session_factory", lambda: lambda: session
    )
    app = FastAPI()
    app.include_router(clients.router)
    return TestClient(app), session


@pytest.mark.parametrize(
    "submitted_id",
    [7, "not-an-integer", None, {"unexpected": "value"}],
)
def test_post_ignores_body_id_and_generates_id(api, submitted_id):
    client, session = api
    session.stored = ClientModel(id=7, name="Existing")

    response = client.post(
        "/api/v1/clients",
        json={"id": submitted_id, **_client_payload()},
    )

    assert response.status_code == 201
    assert response.json()["id"] == 42
    assert response.headers["Location"] == "/api/v1/clients/42"
    assert session.added[0].name == "New client"
    assert session.stored.name == "Existing"


def test_post_client_requires_all_client_fields(api):
    client, _ = api
    payload = _client_payload()
    payload.pop("contact_email")

    response = client.post("/api/v1/clients", json=payload)

    assert response.status_code == 422


def test_post_client_returns_409_when_database_constraint_rejects_it(api):
    client, session = api
    session.commit_error = IntegrityError("insert", {}, Exception())

    response = client.post("/api/v1/clients", json=_client_payload())

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Could not create client because of a database constraint"
    )
    assert session.rolled_back


def test_get_clients_returns_all_clients(api):
    client, session = api
    session.rows[ClientModel] = [
        ClientModel(id=5, **_client_payload()),
        ClientModel(id=6, **{**_client_payload(), "name": "Second client"}),
    ]

    response = client.get("/api/v1/clients")

    assert response.status_code == 200
    assert [row["name"] for row in response.json()] == [
        "New client",
        "Second client",
    ]


def test_get_client_rejects_malformed_id_with_400(api):
    client, _ = api

    response = client.get("/api/v1/clients/not-an-id")

    assert response.status_code == 400


def test_get_client_returns_404_for_unknown_id(api):
    client, _ = api

    response = client.get("/api/v1/clients/42")

    assert response.status_code == 404


def test_put_client_rejects_body_id_that_differs_from_path(api):
    client, session = api
    session.stored = ClientModel(id=5, name="Existing")

    response = client.put(
        "/api/v1/clients/5",
        json={"id": 6, **_client_payload()},
    )

    assert response.status_code == 400
    assert session.stored.name == "Existing"
    assert session.commits == 0


def test_delete_client_returns_404_when_repeated(api):
    client, session = api
    session.rowcounts = [1, 0]

    first_response = client.delete("/api/v1/clients/42")
    repeated_response = client.delete("/api/v1/clients/42")

    assert first_response.status_code == 200
    assert repeated_response.status_code == 404


def test_delete_client_returns_409_when_orders_reference_it(api):
    client, session = api
    session.execute_error = IntegrityError("delete", {}, Exception())

    response = client.delete("/api/v1/clients/42")

    assert response.status_code == 409
    assert session.rolled_back


def test_get_client_orders_returns_complete_order_and_line_item(api):
    client, session = api
    session.stored = ClientModel(id=5, name="Client")
    order_date = datetime(2026, 1, 2, tzinfo=UTC)
    order = SimpleNamespace(
        id=12,
        client_id=5,
        order_date=order_date,
        request_date=order_date,
        reference="ORDER-12",
        customer_po_number="PO-12",
        order_status="Pending",
        shipping_notes=None,
        warehouse_id=3,
        ship_to_client_id=5,
        bill_to_client_id=5,
        created_at=order_date,
        updated_at=order_date,
        items=[
            SimpleNamespace(
                id=1,
                item_id=8,
                amount=2,
                unit_price=12.5,
            )
        ],
    )
    session.rows[OrderModel] = [order]

    response = client.get("/api/v1/clients/5/orders")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": 12,
            "client_id": 5,
            "order_date": "2026-01-02T00:00:00Z",
            "request_date": "2026-01-02T00:00:00Z",
            "reference": "ORDER-12",
            "customer_po_number": "PO-12",
            "order_status": "Pending",
            "shipping_notes": None,
            "warehouse_id": 3,
            "ship_to_client_id": 5,
            "bill_to_client_id": 5,
            "created_at": "2026-01-02T00:00:00Z",
            "updated_at": "2026-01-02T00:00:00Z",
            "items": [{"item_id": 8, "amount": 2, "unit_price": 12.5}],
        }
    ]


def test_get_client_orders_returns_404_for_unknown_client(api):
    client, _ = api

    response = client.get("/api/v1/clients/42/orders")

    assert response.status_code == 404


def test_get_client_orders_returns_empty_list_when_no_orders_exist(api):
    client, session = api
    session.stored = ClientModel(id=5, name="Client")

    response = client.get("/api/v1/clients/5/orders")

    assert response.status_code == 200
    assert response.json() == []
