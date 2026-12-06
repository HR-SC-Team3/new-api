import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from content_type import content_type_middleware


@pytest.fixture
def client():
    app = FastAPI()
    app.middleware("http")(content_type_middleware)

    @app.post("/echo")
    def post_echo(data: dict):
        return data

    @app.put("/commit")
    def put_without_body():
        return {"ok": True}

    @app.get("/read")
    def read():
        return {"ok": True}

    return TestClient(app)


@pytest.mark.parametrize("method", ["post", "put"])
def test_non_json_body_returns_415(client, method):
    response = getattr(client, method)(
        "/echo", content="x", headers={"Content-Type": "text/plain"}
    )

    assert response.status_code == 415
    assert response.json() == {
        "detail": "Content-Type must be application/json"
    }


def test_body_without_content_type_returns_415(client):
    response = client.post("/echo", content="{}", headers={"Content-Type": ""})

    assert response.status_code == 415


@pytest.mark.parametrize(
    "content_type",
    [
        "application/json",
        "APPLICATION/JSON",
        "application/json; charset=utf-8",
    ],
)
def test_json_body_passes(client, content_type):
    response = client.post(
        "/echo", content='{"a": 1}', headers={"Content-Type": content_type}
    )

    assert response.status_code == 200
    assert response.json() == {"a": 1}


@pytest.mark.parametrize(
    "body", [b"{not valid json", bytes([0xFF, 0xFE]), b"{"]
)
@pytest.mark.parametrize("method", ["post", "put"])
def test_broken_json_returns_422_without_parser_details(client, method, body):
    response = getattr(client, method)(
        "/echo", content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["error"] == "JSON decode error"
    assert response.json()["detail"][0]["loc"] == ["body"]
    assert "line" not in response.text.lower()


def test_valid_json_body_still_reaches_the_route(client):
    response = client.post("/echo", json={"nested": {"list": [1, 2, 3]}})

    assert response.json() == {"nested": {"list": [1, 2, 3]}}


def test_put_without_body_passes(client):
    assert client.put("/commit").status_code == 200


def test_empty_chunked_put_without_content_type_passes(client):
    # An iterator makes httpx send "Transfer-Encoding: chunked".
    response = client.put("/commit", content=iter([]))

    assert response.status_code == 200


def test_nonempty_chunked_non_json_body_returns_415(client):
    response = client.post(
        "/echo",
        content=iter([b"ab", b"cd"]),
        headers={"Content-Type": "text/plain"},
    )

    assert response.status_code == 415


def test_chunked_json_body_still_reaches_the_route(client):
    response = client.post(
        "/echo",
        content=iter([b'{"a"', b": 1}"]),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 200
    assert response.json() == {"a": 1}


def test_get_is_not_checked(client):
    response = client.get("/read", headers={"Content-Type": "text/plain"})

    assert response.status_code == 200


def test_auth_runs_before_the_content_type_check():
    from main import app

    response = TestClient(app).post(
        "/api/v1/item_groups",
        content="x",
        headers={"Content-Type": "text/plain"},
    )

    assert response.status_code == 401
