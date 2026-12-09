import json
import time
import uuid

import pytest
import requests
from schemas import Location, Warehouse

# region Shared helpers


def _url(base_url, path=""):
    return f"{base_url}/api/v1/warehouses{path}"


def _get_headers(user_headers, method="get", allowed=True):
    return user_headers(
        resource="warehouses",
        method=method,
        allowed=allowed,
    )


@pytest.fixture
def cleanup_warehouses(base_url, user_headers):
    created_ids = []

    yield created_ids

    headers = _get_headers(user_headers, method="delete")

    for warehouse_id in created_ids:
        requests.delete(
            _url(base_url, f"/{warehouse_id}"),
            headers=headers,
        )


def _unique_code():
    return f"WH-{uuid.uuid4().hex}"


def _payload(**overrides):
    return {
        "code": _unique_code(),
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


def _post_warehouse(base_url, headers, cleanup_warehouses, **kwargs):
    response = requests.post(
        _url(base_url),
        headers=headers,
        **kwargs,
    )

    if response.status_code == 201:
        cleanup_warehouses.append(response.json()["id"])

    return response


@pytest.fixture
def created_warehouse(base_url, user_headers, cleanup_warehouses):
    headers = _get_headers(user_headers, method="post")

    response = _post_warehouse(
        base_url,
        headers,
        cleanup_warehouses,
        json=_payload(),
    )

    assert response.status_code == 201, response.text

    return response.json()


@pytest.fixture
def warehouse_location(base_url, user_headers, created_warehouse):
    headers = user_headers(
        resource="locations", method="post", allowed=True
    )
    delete_headers = user_headers(
        resource="locations", method="delete", allowed=True
    )

    payload = {
        "id": uuid.uuid4().int % 1_000_000_000 + 1_000_000_000,
        "code": f"LOC-{uuid.uuid4().hex}",
        "warehouse_id": created_warehouse["id"],
        "name": "Test Warehouse Location",
    }

    response = requests.post(
        f"{base_url}/api/v1/locations",
        headers=headers,
        json=payload,
    )

    assert response.status_code == 201, response.text
    location = response.json()

    yield location

    requests.delete(
        f"{base_url}/api/v1/locations/{location['id']}",
        headers=delete_headers,
    )


# endregion


# region GET /warehouses (collection)


def test_get_warehouses_returns_200_with_valid_response(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url), headers=headers)

    assert response.status_code == 200

    body = response.json()

    assert isinstance(body, list)
    assert len(body) > 0
    assert "id" in body[0]


def test_response_body_matches_documented_schema(base_url, user_headers):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url), headers=headers)

    assert response.status_code == 200

    body = response.json()

    for raw in body:
        Warehouse.model_validate(raw)


def test_response_content_type_is_json(base_url, user_headers):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url), headers=headers)

    assert response.headers.get(
        "Content-Type",
        "",
    ).startswith("application/json")


def test_response_time_is_reasonable(base_url, user_headers):
    headers = _get_headers(user_headers)

    start = time.monotonic()

    response = requests.get(_url(base_url), headers=headers)

    elapsed = time.monotonic() - start

    assert response.status_code == 200
    assert elapsed < 0.5, (
        f"GET /warehouses took {elapsed:.2f}s, which is unreasonably slow"
    )


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"page": 1}, id="pagination-page"),
        pytest.param({"limit": 5}, id="pagination-limit"),
        pytest.param({"sort": "name"}, id="sort-name"),
        pytest.param({"page": -1}, id="invalid-negative-page"),
        pytest.param({"totally_unknown_key": "x"}, id="unknown-key"),
    ],
)
def test_query_params_are_ignored(base_url, user_headers, params):
    headers = _get_headers(user_headers)
    url = _url(base_url)

    baseline = requests.get(url, headers=headers)
    response = requests.get(url, headers=headers, params=params)

    assert response.status_code == 200
    assert response.json() == baseline.json()


@pytest.mark.xfail(
    strict=True,
    reason="Query parameters are ignored, so pagination is not honoured.",
)
def test_query_param_limit_is_honoured(base_url, user_headers):
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url),
        headers=headers,
        params={"limit": 1},
    )

    assert response.status_code == 200
    assert len(response.json()) <= 1


@pytest.mark.xfail(
    strict=True,
    reason="Query parameters are ignored, so sorting is not honoured.",
)
def test_query_param_sort_is_honoured(base_url, user_headers):
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url),
        headers=headers,
        params={"sort": "name"},
    )

    names = [w["name"] for w in response.json()]
    assert names == sorted(names)


def test_missing_api_key_is_rejected_with_401(base_url):
    response = requests.get(_url(base_url))

    assert response.status_code == 401


def test_invalid_api_key_is_rejected_with_401(base_url):
    response = requests.get(
        _url(base_url), headers={"API_KEY": "not-a-real-key"}
    )

    assert response.status_code == 401


# endregion


# region GET /warehouses/{id}


def test_get_warehouse_by_id_returns_200_with_correct_resource(
    base_url, user_headers, created_warehouse
):
    existing = created_warehouse
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.status_code == 200
    assert response.json() == existing


def test_get_warehouse_by_id_matches_documented_schema(
    base_url, user_headers, created_warehouse
):
    existing = created_warehouse
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.status_code == 200

    Warehouse.model_validate(response.json())


def test_get_warehouse_by_nonexistent_id_returns_404(base_url, user_headers):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url, "/999999"), headers=headers)

    assert response.status_code == 404


def test_get_warehouse_by_malformed_id_returns_400(base_url, user_headers):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url, "/not-an-id"), headers=headers)

    assert response.status_code == 400


def test_get_warehouse_by_id_requires_authentication(base_url):
    response = requests.get(f"{base_url}/api/v1/warehouses/1")

    assert response.status_code == 401


def test_get_warehouse_by_id_response_content_type_is_json(
    base_url, user_headers, created_warehouse
):
    existing = created_warehouse
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.headers.get(
        "Content-Type",
        "",
    ).startswith("application/json")


def test_get_warehouse_malformed_id_error_leaks_no_internal_details(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url, "/not-an-id"), headers=headers)

    text_lower = response.text.lower()

    for leak_indicator in (
        "traceback",
        "exception",
        "valueerror",
        'file "',
        "line ",
    ):
        assert leak_indicator not in text_lower


def test_get_warehouse_by_id_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, allowed=False)

    response = requests.get(
        _url(base_url, "/1"),
        headers=headers,
    )

    assert response.status_code == 403


# endregion


# region GET /warehouses/{id}/locations


def test_get_warehouse_locations_returns_200(
    base_url, user_headers, created_warehouse
):
    existing = created_warehouse
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}/locations"),
        headers=headers,
    )

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_get_warehouse_locations_belong_to_requested_warehouse(
    base_url, user_headers, created_warehouse, warehouse_location
):
    existing = created_warehouse
    warehouse_headers = _get_headers(user_headers)
    location_headers = user_headers(
        resource="locations", method="get", allowed=True
    )

    locations_response = requests.get(
        _url(base_url, f"/{existing['id']}/locations"),
        headers=warehouse_headers,
    )

    assert locations_response.status_code == 200
    locations = locations_response.json()
    assert locations

    for location in locations:
        assert location["warehouse_id"] == existing["id"]
        direct = requests.get(
            f"{base_url}/api/v1/locations/{location['id']}",
            headers=location_headers,
        )
        assert direct.status_code == 200
        assert direct.json() == location


def test_get_warehouse_locations_match_documented_schema(
    base_url, user_headers, created_warehouse, warehouse_location
):
    existing = created_warehouse
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}/locations"),
        headers=headers,
    )

    assert response.status_code == 200
    locations = response.json()
    assert locations

    for location in response.json():
        Location.model_validate(location)


def test_get_warehouse_locations_requires_authentication(base_url):
    response = requests.get(_url(base_url, "/1/locations"))

    assert response.status_code == 401


def test_get_warehouse_locations_response_content_type_is_json(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url, "/1/locations"), headers=headers)

    assert response.headers.get(
        "Content-Type",
        "",
    ).startswith("application/json")


def test_get_warehouse_locations_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, allowed=False)
    response = requests.get(_url(base_url, "/1/locations"), headers=headers)

    assert response.status_code == 403


# endregion


# region POST /warehouses


def test_post_warehouse_valid_payload_returns_201(
    base_url, user_headers, cleanup_warehouses
):
    headers = _get_headers(user_headers, method="post")

    response = _post_warehouse(
        base_url, headers, cleanup_warehouses, json=_payload()
    )

    assert response.status_code == 201


def test_post_warehouse_returns_created_resource(
    base_url, user_headers, cleanup_warehouses
):
    headers = _get_headers(user_headers, method="post")

    payload = _payload(name="Test Warehouse 2")

    response = _post_warehouse(
        base_url,
        headers,
        cleanup_warehouses,
        json=payload,
    )

    assert response.status_code == 201

    body = response.json()

    Warehouse.model_validate(body)
    assert "id" in body

    for key, value in payload.items():
        assert body[key] == value

    assert isinstance(body["id"], int)


def test_post_warehouse_missing_required_fields_returns_400(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="post")

    response = requests.post(_url(base_url), headers=headers, json={})

    assert response.status_code in (400, 422)


def test_post_warehouse_invalid_field_type_is_rejected(
    base_url, user_headers, cleanup_warehouses
):
    headers = _get_headers(user_headers, method="post")

    response = _post_warehouse(
        base_url,
        headers,
        cleanup_warehouses,
        json=_payload(name=12345),
    )

    assert response.status_code in (400, 422)


def test_post_warehouse_duplicate_code_returns_conflict(
    base_url, user_headers, created_warehouse, cleanup_warehouses
):
    headers = _get_headers(user_headers, method="post")

    response = _post_warehouse(
        base_url,
        headers,
        cleanup_warehouses,
        json=_payload(code=created_warehouse["code"]),
    )

    assert response.status_code == 409


@pytest.mark.parametrize("provided_id", [999999, 0, -1])
def test_post_warehouse_server_generates_id(
    base_url, user_headers, cleanup_warehouses, provided_id
):
    headers = _get_headers(user_headers, method="post")
    payload = _payload(id=provided_id)

    response = _post_warehouse(
        base_url,
        headers,
        cleanup_warehouses,
        json=payload,
    )

    assert response.status_code == 201

    body = response.json()

    assert body["id"] != provided_id
    assert body["id"] > 0

    for key, value in payload.items():
        if key != "id":
            assert body[key] == value


def test_post_warehouse_is_immediately_retrievable(
    base_url, user_headers, cleanup_warehouses
):
    headers = _get_headers(user_headers, method="post")

    payload = _payload(name="Retrievable Warehouse")

    create_response = _post_warehouse(
        base_url,
        headers,
        cleanup_warehouses,
        json=payload,
    )

    assert create_response.status_code == 201

    warehouse_id = create_response.json()["id"]
    get_headers = _get_headers(user_headers)

    get_response = requests.get(
        _url(base_url, f"/{warehouse_id}"), headers=get_headers
    )

    assert get_response.status_code == 200
    assert get_response.json()["name"] == "Retrievable Warehouse"


def test_post_warehouse_requires_authentication(base_url):
    response = requests.post(
        _url(base_url),
        json={"name": "No Auth Warehouse"},
    )

    assert response.status_code == 401


def test_post_warehouse_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="post", allowed=False)

    response = requests.post(
        _url(base_url),
        headers=headers,
        json={"name": "Forbidden Warehouse"},
    )

    assert response.status_code == 403


def test_post_warehouse_wrong_content_type_is_rejected(base_url, user_headers):
    headers = {
        **_get_headers(
            user_headers,
            method="post",
        ),
        "Content-Type": "text/plain",
    }

    response = requests.post(
        _url(base_url),
        headers=headers,
        data=json.dumps({"name": "Plain Text Warehouse"}),
    )

    assert response.status_code == 415


def test_post_warehouse_malformed_json_body_returns_400(
    base_url, user_headers
):
    headers = {
        **_get_headers(
            user_headers,
            method="post",
        ),
        "Content-Type": "application/json",
    }

    response = requests.post(
        _url(base_url),
        headers=headers,
        data="{not valid json",
    )

    assert response.status_code in (400, 422)


def test_post_warehouse_malformed_json_body_leaks_no_internal_details(
    base_url, user_headers
):
    headers = {
        **_get_headers(
            user_headers,
            method="post",
        ),
        "Content-Type": "application/json",
    }

    response = requests.post(
        _url(base_url),
        headers=headers,
        data="{not valid json",
    )

    text_lower = response.text.lower()

    for leak_indicator in (
        "traceback",
        "exception",
        "jsondecodeerror",
        'file "',
        "line ",
    ):
        assert leak_indicator not in text_lower


def test_post_warehouse_response_points_to_new_resource(
    base_url, user_headers, cleanup_warehouses
):
    headers = _get_headers(user_headers, method="post")

    response = _post_warehouse(
        base_url,
        headers,
        cleanup_warehouses,
        json=_payload(),
    )

    assert response.status_code == 201
    assert response.headers["Location"] == (
        f"/api/v1/warehouses/{response.json()['id']}"
    )


# endregion


# region PUT /warehouses/{id}


def test_put_warehouse_valid_payload_returns_200(
    base_url, user_headers, created_warehouse
):
    existing = created_warehouse
    headers = _get_headers(user_headers, method="put")

    updated = {**existing, "name": "Updated Warehouse Name"}

    response = requests.put(
        _url(base_url, f"/{created_warehouse['id']}"),
        headers=headers,
        json=updated,
    )

    assert response.status_code == 200


def test_put_warehouse_update_is_persisted(
    base_url, user_headers, created_warehouse
):
    existing = created_warehouse
    headers = _get_headers(user_headers, method="put")

    updated = {**existing, "name": "Persisted Warehouse Name"}

    put_response = requests.put(
        _url(base_url, f"/{created_warehouse['id']}"),
        headers=headers,
        json=updated,
    )

    assert put_response.status_code == 200

    get_headers = _get_headers(user_headers)

    get_response = requests.get(
        _url(base_url, f"/{created_warehouse['id']}"), headers=get_headers
    )

    assert get_response.status_code == 200
    assert get_response.json()["name"] == "Persisted Warehouse Name"


def test_put_warehouse_duplicate_id_is_rejected(
    base_url, user_headers, created_warehouse
):
    response = requests.put(
        _url(base_url, f"/{created_warehouse['id']}"),
        headers=_get_headers(user_headers, method="put"),
        json=_payload(id=created_warehouse["id"] + 1),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "The warehouse ID in the body must match the URL"
    )


def test_put_warehouse_nonexistent_id_returns_404(
    base_url, user_headers, created_warehouse
):
    headers = _get_headers(user_headers, method="put")

    existing = created_warehouse
    missing_id = 999999
    payload = {
        **existing,
        "id": missing_id,
        "code": _unique_code(),
        "name": "Ghost Warehouse",
    }

    response = requests.put(
        _url(base_url, f"/{missing_id}"),
        headers=headers,
        json=payload,
    )

    assert response.status_code == 404


def test_put_warehouse_malformed_id_returns_400(base_url, user_headers):
    headers = _get_headers(user_headers, method="put")

    response = requests.put(
        _url(base_url, "/not-an-id"),
        headers=headers,
        json=_payload(),
    )

    assert response.status_code == 400


def test_put_warehouse_requires_authentication(base_url):
    response = requests.put(
        f"{base_url}/api/v1/warehouses/1", json={"name": "No Auth Warehouse"}
    )

    assert response.status_code == 401


def test_put_warehouse_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="put", allowed=False)

    response = requests.put(
        f"{base_url}/api/v1/warehouses/1",
        headers=headers,
        json={"name": "Forbidden Warehouse"},
    )

    assert response.status_code == 403


def test_put_warehouse_replaces_the_whole_record(
    base_url, user_headers, created_warehouse
):
    response = requests.put(
        _url(base_url, f"/{created_warehouse['id']}"),
        headers=_get_headers(user_headers, method="put"),
        json={
            "id": created_warehouse["id"],
            "code": created_warehouse["code"],
            "name": "Only Name Warehouse",
        },
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Only Name Warehouse"
    assert response.json()["city"] is None


# endregion


# region DELETE /warehouses/{id}


def test_delete_warehouse_valid_id_returns_200(
    base_url, user_headers, created_warehouse
):
    existing = created_warehouse

    headers = _get_headers(user_headers, method="delete")

    response = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.status_code in (200, 204)


def test_delete_warehouse_resource_is_actually_gone(
    base_url, user_headers, created_warehouse
):
    warehouse_id = created_warehouse["id"]
    delete_headers = _get_headers(user_headers, method="delete")

    delete_response = requests.delete(
        _url(base_url, f"/{warehouse_id}"),
        headers=delete_headers,
    )

    assert delete_response.status_code in (200, 204)

    get_headers = _get_headers(user_headers)

    get_response = requests.get(
        _url(base_url, f"/{warehouse_id}"), headers=get_headers
    )

    assert get_response.status_code == 404


def test_delete_warehouse_nonexistent_id_returns_404(base_url, user_headers):
    headers = _get_headers(user_headers, method="delete")

    response = requests.delete(_url(base_url, "/999999"), headers=headers)

    assert response.status_code == 404


def test_delete_warehouse_malformed_id_returns_400(base_url, user_headers):
    headers = _get_headers(user_headers, method="delete")

    response = requests.delete(_url(base_url, "/not-an-id"), headers=headers)

    assert response.status_code == 400


def test_delete_warehouse_repeated_delete_returns_404_not_200(
    base_url, user_headers, created_warehouse
):
    existing = created_warehouse

    headers = _get_headers(user_headers, method="delete")

    first = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    second = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert first.status_code in (200, 204)
    assert second.status_code == 404


def test_delete_warehouse_requires_authentication(base_url):
    response = requests.delete(_url(base_url, "/1"))

    assert response.status_code == 401


def test_delete_warehouse_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="delete", allowed=False)

    response = requests.delete(_url(base_url, "/1"), headers=headers)

    assert response.status_code == 403


# endregion
