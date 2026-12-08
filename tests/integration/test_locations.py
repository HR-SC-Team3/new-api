import time
import uuid

import pytest
import requests
from schemas import Location

from db import get_session_factory
from models import Location as LocationModel, Warehouse


def _get_headers(user_headers, method="get", allowed=True):
    return user_headers(resource="locations", method=method, allowed=allowed)


def _get_locations(base_url, user_headers, params=None):
    headers = _get_headers(user_headers)
    return requests.get(
        f"{base_url}/api/v1/locations", headers=headers, params=params
    )


def _first_location(base_url, user_headers, location_id):
    response = _location_by_id(base_url, user_headers, location_id)
    assert response.status_code == 200
    return response.json()


def _location_by_id(base_url, user_headers, location_id):
    headers = _get_headers(user_headers)
    return requests.get(
        f"{base_url}/api/v1/locations/{location_id}", headers=headers
    )


def _error_text_does_not_leak(response):
    text_lower = response.text.lower()
    for leak in (
        "traceback",
        "stack trace",
        "exception",
        "internal server",
        "sql",
        "file",
        "line",
    ):
        assert leak not in text_lower


def _request_location(
    base_url, user_headers, method, path, allowed=True, **kwargs
):
    headers = _get_headers(
        user_headers,
        method=method,
        allowed=allowed,
    )
    return requests.request(
        method,
        f"{base_url}{path}",
        headers=headers,
        **kwargs,
    )


@pytest.fixture
def location_records():
    session_factory = get_session_factory()
    token = uuid.uuid4().hex[:8]
    created_location_ids = set()

    with session_factory() as session:
        warehouse = Warehouse(code=f"test-wh-{token}", name=f"Test {token}")
        session.add(warehouse)
        session.flush()

        location = LocationModel(
            warehouse_id=warehouse.id,
            code=f"test-loc-{token}",
            name=f"Test {token}",
        )
        session.add(location)
        session.commit()

        warehouse_id = warehouse.id
        location_id = location.id

    def track_created(location_id):
        created_location_ids.add(int(location_id))

    yield {
        "warehouse_id": warehouse_id,
        "location_id": location_id,
        "track_created": track_created,
    }

    with session_factory() as session:
        for item_id in created_location_ids | {location_id}:
            item = session.get(LocationModel, item_id)
            if item is not None:
                session.delete(item)

        session.flush()
        warehouse = session.get(Warehouse, warehouse_id)
        if warehouse is not None:
            session.delete(warehouse)

        session.commit()


def _valid_location_payload(warehouse_id):
    return {
        "id": 999991,
        "warehouse_id": warehouse_id,
        "code": f"TEST-LOC-{uuid.uuid4().hex[:8]}",
        "name": "Test Location",
    }


# region GET location
def test_get_location_returns_200_valid_response(base_url, user_headers):
    response = _get_locations(base_url, user_headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_get_locations_response_matches_documented_schema(
    base_url, user_headers, location_records
):
    response = _get_locations(base_url, user_headers)

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert len(body) > 0
    assert "id" in body[0]
    assert "warehouse_id" in body[0]
    assert "code" in body[0]
    assert "name" in body[0]


def test_get_location_response_matches_documented_schema(
    base_url, user_headers
):
    response = _get_locations(base_url, user_headers)
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    for location in body:
        Location.model_validate(location)


def test_get_locations_response_time_is_reasonable(base_url, user_headers):
    headers = _get_headers(user_headers)
    start = time.monotonic()
    response = requests.get(f"{base_url}/api/v1/locations", headers=headers)
    elapsed = time.monotonic() - start
    assert response.status_code != 500
    assert elapsed < 0.5, f"GET /locations took {elapsed:.2f}s"


def test_get_locations_requires_authentication(base_url, user_headers):
    response = requests.get(f"{base_url}/api/v1/locations")
    assert response.status_code == 401


def test_get_locations_insufficient_permissions_returns_403(
    base_url, user_headers
):
    response = _request_location(
        base_url,
        user_headers,
        method="get",
        path="/api/v1/locations",
        allowed=False,
    )
    assert response.status_code == 403


def test_get_locations_response_content_type_is_json(
    base_url,
    user_headers,
):
    response = _get_locations(base_url, user_headers)
    assert response.status_code == 200
    assert response.headers.get(
        "Content-Type",
        "",
    ).startswith("application/json")


def test_get_locations_error_does_not_leak_internal_data(
    base_url,
):
    response = requests.get(f"{base_url}/api/v1/locations")
    assert response.status_code == 401
    _error_text_does_not_leak(response)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Query parameters are ignored by GET /locations, "
        "so this is not honoured"
    ),
)
def test_get_locations_support_pagination(
    base_url,
    user_headers,
):
    response = _get_locations(
        base_url,
        user_headers,
        params={
            "page": 1,
            "limit": 2,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert len(body) <= 2


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Query parameters are ignored by GET /locations, "
        "so this is not honoured"
    ),
)
@pytest.mark.parametrize(
    "filter_type",
    [
        "warehouse_id",
        "code",
    ],
)
def test_get_locations_support_filtering(
    base_url,
    user_headers,
    location_records,
    filter_type,
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    response = _get_locations(
        base_url,
        user_headers,
        params={
            filter_type: existing[filter_type],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    for location in body:
        assert location[filter_type] == existing[filter_type]


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Query parameters are ignored by GET /locations, "
        "so this is not honoured"
    ),
)
def test_get_locations_supports_sorting(
    base_url,
    user_headers,
):
    response = _get_locations(
        base_url,
        user_headers,
        params={
            "sort": "id",
            "order": "desc",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    ids = [location["id"] for location in body]
    assert ids == sorted(ids, reverse=True)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Query parameters are ignored by GET /locations, "
        "so filtering is not honoured"
    ),
)
def test_get_locations_empty_result_returns_200_empty_array(
    base_url, user_headers
):
    response = _get_locations(
        base_url,
        user_headers,
        params={
            "warehouse_id": 999999999,
        },
    )
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "params",
    [
        {"page": 1, "limit": 2},
        {"sort": "id"},
        {"warehouse_id": 1},
        {"unknown_parameter": "test"},
        {"page": -1},
    ],
)
def test_get_locations_query_params_are_ignored(
    base_url,
    user_headers,
    params,
):
    baseline = _get_locations(base_url, user_headers)
    response = _get_locations(
        base_url,
        user_headers,
        params=params,
    )
    assert response.status_code == 200
    assert response.json() == baseline.json()


def test_get_locations_invalid_query_param_does_not_return_500(
    base_url,
    user_headers,
):
    response = _get_locations(
        base_url,
        user_headers,
        params={
            "page": -1,
        },
    )
    assert response.status_code != 500


def test_get_locations_unknown_query_param_is_handled(
    base_url,
    user_headers,
):
    response = _get_locations(
        base_url,
        user_headers,
        params={
            "unknown_parameter": "test",
        },
    )
    assert response.status_code in (200, 400, 422)
    assert response.status_code != 500


# endregion


# region GET location id
def test_get_location_by_id_returns_200(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    response = _location_by_id(base_url, user_headers, existing["id"])
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, dict)
    assert body["id"] == existing["id"]


def test_get_location_by_id_matches_schema(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    response = _location_by_id(base_url, user_headers, existing["id"])
    assert response.status_code == 200
    body = response.json()
    Location.model_validate(body)
    assert body["id"] == existing["id"]


def test_get_location_by_id_nonexistent_returns_404(base_url, user_headers):
    response = _location_by_id(base_url, user_headers, 99999999)
    assert response.status_code == 404


def test_get_location_by_id_malformed_id_does_not_return_500(
    base_url, user_headers
):
    headers = _get_headers(user_headers)
    response = requests.get(
        f"{base_url}/api/v1/locations/not-an-id", headers=headers
    )
    assert response.status_code != 500


def test_get_location_by_id_malformed_id_returns_400(base_url, user_headers):
    response = _location_by_id(base_url, user_headers, "not-an-id")
    assert response.status_code == 400


def test_get_location_by_id_response_contains_documented_fields(
    base_url, user_headers, location_records
):

    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )

    response = _location_by_id(
        base_url,
        user_headers,
        existing["id"],
    )
    assert response.status_code == 200
    body = response.json()
    assert "id" in body
    assert "warehouse_id" in body
    assert "code" in body
    assert "name" in body
    assert "created_at" in body
    assert "updated_at" in body


def test_get_location_by_id_response_content_type_is_json(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    response = _location_by_id(
        base_url,
        user_headers,
        existing["id"],
    )
    assert response.status_code == 200
    assert response.headers.get("Content-Type", "").startswith(
        "application/json"
    )


def test_get_location_by_id_requires_authentication(base_url):
    response = requests.get(f"{base_url}/api/v1/locations/1")
    assert response.status_code == 401


def test_get_location_by_id_insufficient_permissions_returns_403(
    base_url, user_headers
):
    response = _request_location(
        base_url,
        user_headers,
        method="get",
        path="/api/v1/locations/1",
        allowed=False,
    )
    assert response.status_code == 403


def test_get_location_by_id_error_does_not_leak_internal_data(
    base_url, user_headers
):
    response = _location_by_id(base_url, user_headers, 999999999)
    assert response.status_code == 404
    _error_text_does_not_leak(response)


# endregion


# region POST location
def test_post_location_returns_201(base_url, user_headers, location_records):
    headers = _get_headers(user_headers, method="post")
    payload = _valid_location_payload(location_records["warehouse_id"])
    response = requests.post(
        f"{base_url}/api/v1/locations", headers=headers, json=payload
    )
    if response.status_code == 201:
        location_records["track_created"](response.json()["id"])
    assert response.status_code == 201
    assert response.headers.get("Location") or response.content
    if response.content:
        body = response.json()
        assert isinstance(body, dict)
        assert "id" in body


def test_post_location_requires_authentication(base_url, location_records):
    response = requests.post(
        f"{base_url}/api/v1/locations",
        json=_valid_location_payload(location_records["warehouse_id"]),
    )
    assert response.status_code == 401


def test_post_location_insufficient_permission_returns_403(
    base_url,
    user_headers,
    location_records,
):
    response = _request_location(
        base_url,
        user_headers,
        method="post",
        path="/api/v1/locations",
        allowed=False,
        json=_valid_location_payload(location_records["warehouse_id"]),
    )
    assert response.status_code == 403


def test_post_location_requires_application_json(base_url, user_headers):
    headers = _get_headers(user_headers, method="post")
    headers["Content-Type"] = "text/plain"
    response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        data="This is not a json file",
    )
    assert response.status_code == 415


def test_post_location_accepts_application_json(
    base_url, user_headers, location_records
):
    headers = _get_headers(
        user_headers,
        method="post",
    )
    headers["Content-Type"] = "application/json"
    response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=_valid_location_payload(location_records["warehouse_id"]),
    )
    if response.status_code == 201:
        location_records["track_created"](response.json()["id"])
    assert response.status_code != 415


def test_post_location_missing_required_field_is_rejected(
    base_url, user_headers, location_records
):
    headers = _get_headers(
        user_headers,
        method="post",
    )
    payload = _valid_location_payload(location_records["warehouse_id"])
    payload.pop("code")
    response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (
        400,
        422,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", "not-an-int"),
        ("warehouse_id", "not-an-int"),
        ("code", 12345),
        ("name", 12345),
    ],
)
def test_post_location_rejects_invalid_field_type(
    base_url,
    user_headers,
    location_records,
    field,
    value,
):
    headers = _get_headers(
        user_headers,
        method="post",
    )
    payload = _valid_location_payload(location_records["warehouse_id"])
    payload[field] = value
    response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (
        400,
        422,
    )


def test_post_location_duplicate_id_is_handled(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(user_headers, method="post")
    payload = _valid_location_payload(location_records["warehouse_id"])
    payload["id"] = existing["id"]

    response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (400, 409, 422)

    duplicate_code_payload = _valid_location_payload(
        location_records["warehouse_id"]
    )
    duplicate_code_payload["id"] = (
        uuid.uuid4().int % 2_000_000_000 + 1
    )
    first_code_response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=duplicate_code_payload,
    )
    assert first_code_response.status_code == 201
    first_location = first_code_response.json()
    location_records["track_created"](first_location["id"])

    duplicate_code_payload["id"] += 1
    second_code_response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=duplicate_code_payload,
    )
    assert second_code_response.status_code == 201
    second_location = second_code_response.json()
    location_records["track_created"](second_location["id"])

    assert first_location["code"] == second_location["code"]
    assert first_location["id"] != second_location["id"]


def test_post_location_unexpected_field_is_handled_consistently(
    base_url, user_headers, location_records
):
    headers = _get_headers(
        user_headers,
        method="post",
    )
    payload = _valid_location_payload(location_records["warehouse_id"])
    payload["unexpected_field"] = "should-not-be-accepted"
    response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=payload,
    )
    if response.status_code == 201:
        location_records["track_created"](response.json()["id"])
    assert response.status_code in (
        201,
        400,
        422,
    )


def test_post_location_invalid_foreign_key_is_rejected(
    base_url, user_headers, location_records
):
    headers = _get_headers(
        user_headers,
        method="post",
    )
    payload = _valid_location_payload(location_records["warehouse_id"])
    payload["warehouse_id"] = 999999999
    response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (
        400,
        404,
        409,
        422,
    )


def test_post_location_is_immediately_retrievable(
    base_url, user_headers, location_records
):
    headers = _get_headers(
        user_headers,
        method="post",
    )
    payload = _valid_location_payload(location_records["warehouse_id"])
    response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 201
    created_id = response.json()["id"]
    location_records["track_created"](created_id)
    if response.content:
        body = response.json()
        if isinstance(body, dict):
            created_id = body.get("id")

    if created_id is None:
        location = response.headers.get("Location")
        assert location, (
            "Created location must expose its id in the response body "
            "or Location header."
        )
        created_id = int(location.rstrip("/").split("/")[-1])

    get_response = _location_by_id(
        base_url,
        user_headers,
        created_id,
    )
    assert get_response.status_code == 200
    created = get_response.json()
    assert created["id"] == created_id
    assert created["warehouse_id"] == payload["warehouse_id"]
    assert created["code"] == payload["code"]
    assert created["name"] == payload["name"]


def test_post_location_response_content_type_is_json(
    base_url, user_headers, location_records
):
    headers = _get_headers(
        user_headers,
        method="post",
    )
    response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=_valid_location_payload(location_records["warehouse_id"]),
    )
    if response.status_code == 201:
        location_records["track_created"](response.json()["id"])
    if response.status_code == 201:
        assert response.headers.get(
            "Content-Type",
            "",
        ).startswith("application/json")


# endregion


# region PUT location id
def test_put_location_requires_authentication(base_url):
    response = requests.put(f"{base_url}/api/v1/locations/1", json={})
    assert response.status_code == 401


def test_put_location_nonexistent_id_returns_404(
    base_url, user_headers, location_records
):
    headers = _get_headers(user_headers, method="put")
    payload = _valid_location_payload(location_records["warehouse_id"])
    payload["id"] = 99999999
    response = requests.put(
        f"{base_url}/api/v1/locations/99999999",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 404


def test_put_location_malformed_id_returns_400(
    base_url, user_headers, location_records
):
    headers = _get_headers(user_headers, method="put")
    payload = _valid_location_payload(location_records["warehouse_id"])
    response = requests.put(
        f"{base_url}/api/v1/locations/not-an-id",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 400


def test_put_locations_malformed_id_does_not_return_500(
    base_url, user_headers, location_records
):
    headers = _get_headers(user_headers, method="put")
    response = requests.put(
        f"{base_url}/api/v1/locations/not-an-id",
        headers=headers,
        json=_valid_location_payload(location_records["warehouse_id"]),
    )
    assert response.status_code != 500


def test_put_location_rejects_invalid_field_value(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(
        user_headers,
        method="put",
    )
    payload = {
        "id": existing["id"],
        "warehouse_id": "not-an-int",
        "code": existing["code"],
        "name": existing["name"],
        "created_at": existing["created_at"],
        "updated_at": existing["updated_at"],
    }
    response = requests.put(
        f"{base_url}/api/v1/locations/{existing['id']}",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (
        400,
        422,
    )


def test_put_location_rejects_invalid_foreign_key(
    base_url, user_headers, location_records
):

    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(
        user_headers,
        method="put",
    )
    payload = {
        "id": existing["id"],
        "warehouse_id": 999999999,
        "code": existing["code"],
        "name": existing["name"],
        "created_at": existing["created_at"],
        "updated_at": existing["updated_at"],
    }
    response = requests.put(
        f"{base_url}/api/v1/locations/{existing['id']}",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (
        400,
        404,
        409,
        422,
    )


def test_put_location_update_is_persisted(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(
        user_headers,
        method="put",
    )
    payload = {
        "id": existing["id"],
        "warehouse_id": existing["warehouse_id"],
        "code": existing["code"],
        "name": "UPDATED-LOCATION-TEST-999",
        "created_at": existing["created_at"],
        "updated_at": existing["updated_at"],
    }
    response = requests.put(
        f"{base_url}/api/v1/locations/{existing['id']}",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 200
    get_response = _location_by_id(
        base_url,
        user_headers,
        existing["id"],
    )
    assert get_response.status_code == 200
    updated = get_response.json()
    assert updated["id"] == existing["id"]
    assert updated["name"] == "UPDATED-LOCATION-TEST-999"


def test_put_location_partial_payload_behavior(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(
        user_headers,
        method="put",
    )
    payload = {
        "name": "PARTIAL-UPDATE-TEST",
    }
    response = requests.put(
        f"{base_url}/api/v1/locations/{existing['id']}",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (
        200,
        400,
        422,
    )


def test_put_location_response_content_type_is_json(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(
        user_headers,
        method="put",
    )
    payload = {
        "id": existing["id"],
        "warehouse_id": existing["warehouse_id"],
        "code": existing["code"],
        "name": "Updated Location",
        "created_at": existing["created_at"],
        "updated_at": existing["updated_at"],
    }
    response = requests.put(
        f"{base_url}/api/v1/locations/{existing['id']}",
        headers=headers,
        json=payload,
    )
    if response.status_code == 200:
        assert response.headers.get(
            "Content-Type",
            "",
        ).startswith("application/json")


def test_put_locations_insufficient_permissions_returns_403(
    base_url, user_headers
):
    response = _request_location(
        base_url,
        user_headers,
        method="put",
        path="/api/v1/locations/1",
        allowed=False,
        json={},
    )
    assert response.status_code == 403


def test_put_location_valid_payload_returns_200(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(
        user_headers,
        method="put",
    )
    payload = {
        "id": existing["id"],
        "warehouse_id": existing["warehouse_id"],
        "code": existing["code"],
        "name": "Updated Location Test",
        "created_at": existing["created_at"],
        "updated_at": existing["updated_at"],
    }
    response = requests.put(
        f"{base_url}/api/v1/locations/{existing['id']}",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 200


# endregion


# region DELETE location id


def test_delete_location_requires_authentication(base_url):
    response = requests.delete(f"{base_url}/api/v1/locations/1")
    assert response.status_code == 401


def test_delete_location_insufficient_returns_403(base_url, user_headers):
    response = _request_location(
        base_url,
        user_headers,
        method="delete",
        path="/api/v1/locations/1",
        allowed=False,
    )
    assert response.status_code == 403


def test_delete_location_valid_id_returns_success(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(user_headers, method="delete")
    response = requests.delete(
        f"{base_url}/api/v1/locations/{existing['id']}", headers=headers
    )
    assert response.status_code in (200, 204)


def test_delete_location_nonexistent_id_returns_404(base_url, user_headers):
    headers = _get_headers(user_headers, method="delete")
    response = requests.delete(
        f"{base_url}/api/v1/locations/999999999", headers=headers
    )
    assert response.status_code == 404


def test_delete_location_removes_resource(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(
        user_headers,
        method="delete",
    )
    response = requests.delete(
        f"{base_url}/api/v1/locations/{existing['id']}",
        headers=headers,
    )
    assert response.status_code in (200, 204)
    get_response = _location_by_id(
        base_url,
        user_headers,
        existing["id"],
    )
    assert get_response.status_code == 404


def test_delete_location_twice_returns_404(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(
        user_headers,
        method="delete",
    )
    first_response = requests.delete(
        f"{base_url}/api/v1/locations/{existing['id']}",
        headers=headers,
    )
    assert first_response.status_code == 200
    second_response = requests.delete(
        f"{base_url}/api/v1/locations/{existing['id']}",
        headers=headers,
    )
    assert second_response.status_code == 404


def test_delete_location_response_content_type(
    base_url, user_headers, location_records
):
    existing = _first_location(
        base_url, user_headers, location_records["location_id"]
    )
    headers = _get_headers(
        user_headers,
        method="delete",
    )
    response = requests.delete(
        f"{base_url}/api/v1/locations/{existing['id']}",
        headers=headers,
    )
    if response.content:
        assert response.headers.get(
            "Content-Type",
            "",
        ).startswith("application/json")


# endregion


# region Cross-cutting check
def test_locations_unauthorized_errors_have_consistent_format(
    base_url,
):
    get_response = requests.get(f"{base_url}/api/v1/locations")
    post_response = requests.post(
        f"{base_url}/api/v1/locations",
        json={},
    )
    put_response = requests.put(
        f"{base_url}/api/v1/locations/1",
        json={},
    )
    delete_response = requests.delete(f"{base_url}/api/v1/locations/1")

    assert get_response.status_code == 401
    assert post_response.status_code == 401
    assert put_response.status_code == 401
    assert delete_response.status_code == 401

    assert get_response.headers.get("Content-Type", "").startswith(
        "application/json"
    )
    assert post_response.headers.get("Content-Type", "").startswith(
        "application/json"
    )
    assert put_response.headers.get("Content-Type", "").startswith(
        "application/json"
    )
    assert delete_response.headers.get("Content-Type", "").startswith(
        "application/json"
    )


def test_locations_404_error_does_not_leak_internal_data(
    base_url, user_headers
):
    response = _location_by_id(
        base_url,
        user_headers,
        999999999,
    )
    assert response.status_code == 404
    _error_text_does_not_leak(response)


def test_locations_malformed_id_error_does_not_leak_internal_data(
    base_url,
    user_headers,
):
    headers = _get_headers(user_headers)
    response = requests.get(
        f"{base_url}/api/v1/locations/not-an-id",
        headers=headers,
    )
    assert response.status_code != 500
    _error_text_does_not_leak(response)


# endregion
