from fastapi.testclient import TestClient

from auth import API_KEY_HEADER
from main import app


def test_openapi_declares_api_key_scheme():
    response = TestClient(app).get("/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    assert schema["components"]["securitySchemes"]["ApiKeyAuth"] == {
        "type": "apiKey",
        "in": "header",
        "name": API_KEY_HEADER,
    }
    assert schema["security"] == [{"ApiKeyAuth": []}]


def test_openapi_schema_is_cached():
    first = app.openapi()

    assert app.openapi() is first


def test_openapi_public_root_has_no_security():
    schema = app.openapi()

    assert schema["paths"]["/"]["get"]["security"] == []
