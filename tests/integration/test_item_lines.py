import json
import time
import uuid

import pytest
import requests

from schemas import ItemLine


# region Shared helpers


def _url(base_url, path=""):
    return f"{base_url}/api/v1/item_lines{path}"


def _get_headers(user_headers, method="get", allowed=True):
    return user_headers(resource="item_lines", method=method, allowed=allowed)


@pytest.fixture
def cleanup_item_lines(base_url, user_headers):
    item_line_ids = []

    yield item_line_ids

    headers = _get_headers(user_headers, method="delete")

    for item_line_id in item_line_ids:
        requests.delete(_url(base_url, f"/{item_line_id}"), headers=headers)


def _post_item_line(base_url, headers, cleanup_item_lines, **kwargs):
    """POST an item line and register it for cleanup when it was created."""
    response = requests.post(_url(base_url), headers=headers, **kwargs)

    if response.status_code == 201:
        cleanup_item_lines.append(response.json()["id"])

    return response


@pytest.fixture
def created_item_line(base_url, user_headers, cleanup_item_lines):
    response = _post_item_line(
        base_url,
        _get_headers(user_headers, method="post"),
        cleanup_item_lines,
        json={"name": "Temporary Test Line", "description": "Temporary"},
    )

    assert response.status_code == 201, response.text

    return response.json()


@pytest.fixture
def item_line_item(base_url, user_headers, created_item_line):
    """An item that references `created_item_line`. It is deleted first."""
    response = requests.post(
        f"{base_url}/api/v1/items",
        headers=user_headers(resource="items", method="post", allowed=True),
        json={
            "code": f"ITM-{uuid.uuid4().hex}",
            "item_line_id": created_item_line["id"],
        },
    )

    assert response.status_code == 201, response.text

    item = response.json()

    yield item

    requests.delete(
        f"{base_url}/api/v1/items/{item['id']}",
        headers=user_headers(resource="items", method="delete", allowed=True),
    )


# endregion


# region GET /item_lines


def test_get_item_lines_returns_200_with_valid_response(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url), headers=headers)

    assert response.status_code == 200

    body = response.json()

    assert isinstance(body, list)
    assert len(body) > 0
    assert "id" in body[0]


def test_response_body_matches_documented_schema(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url), headers=headers)

    body = response.json()

    for raw in body:
        ItemLine.model_validate(raw)


def test_response_content_type_is_json(base_url, user_headers):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url), headers=headers)

    assert response.headers.get(
        "Content-Type", ""
    ).startswith("application/json")


def test_response_time_is_reasonable(base_url, user_headers):
    headers = _get_headers(user_headers)

    start = time.monotonic()

    response = requests.get(_url(base_url), headers=headers)

    elapsed = time.monotonic() - start

    assert response.status_code == 200
    assert (
        elapsed < 0.5
    ), f"GET /item_lines took {elapsed:.2f}s, which is unreasonably slow"


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"page": 1}, id="pagination-page"),
        pytest.param({"limit": 5}, id="pagination-limit"),
        pytest.param({"name": "Bier en wijn"}, id="filter-name"),
        pytest.param(
            {"description": "Jumbo assortment line: Diepvries"},
            id="filter-description"),
        pytest.param({"sort": "name"}, id="sort-name"),
        pytest.param({"page": -1}, id="invalid-negative-page"),
        pytest.param({"totally_unknown_key": "x"}, id="unknown-key"),
    ],
)
def test_query_params_are_ignored(base_url, user_headers, params):
    headers = _get_headers(user_headers)

    baseline = requests.get(_url(base_url), headers=headers)
    response = requests.get(_url(base_url), headers=headers, params=params)

    assert response.status_code == 200
    assert response.json() == baseline.json()


@pytest.mark.xfail(
    strict=True,
    reason="API does not support pagination, query parameters are ignored",
)
def test_query_param_limit_is_honoured(base_url, user_headers):
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url),
        headers=headers,
        params={"limit": 1})

    assert response.status_code == 200
    assert len(response.json()) <= 1


@pytest.mark.xfail(
    strict=True,
    reason="API does not support name query filtering",
)
def test_filter_name_returns_matching_item_lines(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url),
        headers=headers,
        params={"name": "Bier en wijn"},
    )

    assert response.status_code == 200

    body = response.json()

    for item_line in body:
        assert item_line["name"] == "Bier en wijn"


@pytest.mark.xfail(
    strict=True,
    reason="API does not support description query filtering",
)
def test_filter_description_returns_matching_item_lines(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url),
        headers=headers,
        params={
            "description": "Jumbo assortment line: Diepvries"
        },
    )

    assert response.status_code == 200

    body = response.json()

    for item_line in body:
        assert item_line["description"] == (
            "Jumbo assortment line: Diepvries"
        )


@pytest.mark.xfail(
    strict=True,
    reason="API does not support sorting item_lines",
)
def test_sort_name_returns_correctly_ordered_results(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url),
        headers=headers,
        params={"sort": "name", "order": "desc"},
    )

    assert response.status_code == 200

    body = response.json()

    names = [
        item_line["name"]
        for item_line in body
        if "name" in item_line
    ]

    assert names == sorted(names, reverse=True)


@pytest.mark.xfail(
    strict=True,
    reason="API does not support filtering item_lines",
)
def test_empty_result_set_returns_200_with_empty_array(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url),
        headers=headers,
        params={"name": "This Item Line Does Not Exist"},
    )

    assert response.status_code == 200
    assert response.json() == []


def test_missing_api_key_is_rejected_with_401(base_url):
    response = requests.get(_url(base_url))

    assert response.status_code == 401


def test_invalid_api_key_is_rejected_with_401(base_url):
    response = requests.get(
        _url(base_url),
        headers={"API_KEY": "not-a-real-key"},
    )

    assert response.status_code == 401


def test_insufficient_permissions_returns_403(base_url, user_headers):
    headers = _get_headers(user_headers, allowed=False)

    response = requests.get(
        _url(base_url),
        headers=headers,
    )

    assert response.status_code == 403


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Error responses should use the same JSON error schema as "
        "successful responses."
    ),
)
def test_error_response_has_consistent_json_schema(base_url):
    response = requests.get(_url(base_url))

    assert response.status_code == 401
    assert response.headers.get(
        "Content-Type", ""
    ).startswith("application/json")

    body = response.json()

    assert "error" in body


def test_error_response_leaks_no_internal_details(base_url):
    response = requests.get(_url(base_url))

    text_lower = response.text.lower()

    for leak_indicator in (
        "traceback",
        "exception",
        "stack",
        "internal",
        "sql",
        'file "',
    ):
        assert leak_indicator not in text_lower


# endregion


# region GET /item_lines/{id}


def test_get_item_line_by_id_returns_200_with_correct_resource(
    base_url, user_headers, created_item_line
):
    existing = created_item_line
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"),
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == existing


def test_get_item_line_by_id_matches_documented_schema(
    base_url, user_headers, created_item_line
):
    existing = created_item_line
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"),
        headers=headers,
    )

    ItemLine.model_validate(response.json())


def test_get_item_line_by_nonexistent_id_returns_404(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, "/999999"),
        headers=headers,
    )

    assert response.status_code == 404

def test_get_item_line_by_malformed_id_returns_400(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, "/not-an-id"),
        headers=headers,
    )

    assert response.status_code == 400


def test_get_item_line_requires_authentication(base_url):
    response = requests.get(_url(base_url, "/1"))

    assert response.status_code == 401


def test_get_item_line_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(
        user_headers,
        allowed=False,
    )

    response = requests.get(
        _url(base_url, "/1"),
        headers=headers,
    )

    assert response.status_code == 403


def test_get_item_line_response_content_type_is_json(
    base_url, user_headers, created_item_line
):
    existing = created_item_line

    response = requests.get(
        _url(base_url, f"/{existing['id']}"),
        headers=_get_headers(user_headers),
    )

    assert response.headers.get(
        "Content-Type", ""
    ).startswith("application/json")


def test_get_item_line_malformed_id_error_leaks_no_internal_details(
    base_url, user_headers
):
    response = requests.get(
        _url(base_url, "/not-an-id"),
        headers=_get_headers(user_headers),
    )

    text_lower = response.text.lower()

    for leak_indicator in (
        "traceback",
        "exception",
        "valueerror",
        'file "',
    ):
        assert leak_indicator not in text_lower


# endregion


# region POST /item_lines


def test_post_item_line_returns_created_resource_with_id(
    base_url, user_headers, cleanup_item_lines
):
    payload = {
        "name": "Test Item Line",
        "description": "Test Item Line Description",
    }

    headers = _get_headers(
        user_headers,
        method="post",
    )

    response = _post_item_line(
        base_url,
        headers,
        cleanup_item_lines,
        json=payload,
    )

    assert response.status_code == 201

    body = response.json()

    assert "id" in body
    for key, value in payload.items():
        assert body[key] == value


def test_post_item_line_response_points_to_new_resource(
    base_url, user_headers, cleanup_item_lines
):
    payload = {
        "name": "Location Test Item Line",
        "description": "Location Test Item Line"
    }

    headers = _get_headers(
        user_headers,
        method="post",
    )

    response = _post_item_line(
        base_url,
        headers,
        cleanup_item_lines,
        json=payload,
    )

    assert response.status_code == 201
    assert "Location" in response.headers


def test_post_item_line_missing_required_fields_returns_400(
    base_url, user_headers
):
    headers = _get_headers(
        user_headers,
        method="post",
    )

    response = requests.post(
        _url(base_url),
        headers=headers,
        json={},
    )

    assert response.status_code in (400, 422)


def test_post_item_line_invalid_field_type_is_rejected(
    base_url, user_headers
):
    headers = _get_headers(
        user_headers,
        method="post",
    )

    response = requests.post(
        _url(base_url),
        headers=headers,
        json={
            "name": 12345,
        },
    )
    assert response.status_code in (400, 422)


def test_post_item_line_existing_id_is_ignored(
    base_url, user_headers, cleanup_item_lines, created_item_line
):
    existing = created_item_line

    headers = _get_headers(
        user_headers,
        method="post",
    )

    response = _post_item_line(
        base_url,
        headers,
        cleanup_item_lines,
        json={
            **existing,
            "name": "Duplicate of " + existing["name"]
        },
    )

    assert response.status_code == 201
    assert response.json()["id"] != existing["id"]
    original = requests.get(
        _url(base_url, f"/{existing['id']}"),
        headers=_get_headers(user_headers),
    )
    assert original.json() == existing


def test_post_item_line_is_immediately_retrievable(
    base_url, user_headers, cleanup_item_lines
):
    headers = _get_headers(user_headers, method="post")
    payload = {
        "id": 555557,
        "name": "Retrievable Item Line",
        "description": "Retrievable Item Line Description",
    }

    create_response = _post_item_line(
        base_url,
        headers,
        cleanup_item_lines,
        json=payload,
    )

    assert create_response.status_code == 201
    created_id = create_response.json()["id"]
    assert created_id != payload["id"]\

    get_headers = _get_headers(user_headers)

    get_response = requests.get(
        _url(base_url, f"/{created_id}"),
        headers=get_headers,
    )

    assert get_response.status_code == 200
    assert get_response.json() is not None
    assert get_response.json()["name"] == "Retrievable Item Line"


def test_post_item_line_requires_authentication(base_url):
    response = requests.post(
        _url(base_url),
        json={"name": "No Auth Item Line"},
    )

    assert response.status_code == 401


def test_post_item_line_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(
        user_headers,
        method="post",
        allowed=False,
    )

    response = requests.post(
        _url(base_url),
        headers=headers,
        json={"name": "Forbidden Item Line"},
    )

    assert response.status_code == 403


def test_post_item_line_wrong_content_type_is_rejected(
    base_url, user_headers
):
    headers = {
        **_get_headers(user_headers, method="post"),
        "Content-Type": "text/plain",
    }

    response = requests.post(
        _url(base_url),
        headers=headers,
        data=json.dumps({"name": "Plain Text Item Line"}),
    )

    assert response.status_code == 415


def test_post_item_line_malformed_json_body_returns_400(
    base_url, user_headers
):
    headers = {
        **_get_headers(user_headers, method="post"),
        "Content-Type": "application/json",
    }

    response = requests.post(
        _url(base_url),
        headers=headers,
        data="{not valid json",
    )

    assert response.status_code in (400, 422)


def test_post_item_line_malformed_json_body_leaks_no_internal_details(
    base_url, user_headers
):
    headers = {
        **_get_headers(user_headers, method="post"),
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
    ):
        assert leak_indicator not in text_lower


# endregion


# region PUT /item_lines/{id}


def test_put_item_line_valid_payload_returns_200(
    base_url, user_headers, created_item_line
):
    existing = created_item_line

    updated = {
        **existing,
        "name": "Updated Item Line",
        "description": "Updated Item Line Description",
    }

    response = requests.put(
        _url(base_url, f"/{existing['id']}"),
        headers=_get_headers(user_headers, method="put"),
        json=updated,
    )

    assert response.status_code == 200


def test_put_item_line_update_is_persisted(
    base_url, user_headers, created_item_line
):
    existing = created_item_line

    updated = {
        **existing,
        "name": "Persisted Item Line",
    }

    put_response = requests.put(
        _url(base_url, f"/{existing['id']}"),
        headers=_get_headers(user_headers, method="put"),
        json=updated,
    )

    assert put_response.status_code == 200

    get_response = requests.get(
        _url(base_url, f"/{existing['id']}"),
        headers=_get_headers(user_headers),
    )

    assert get_response.json()["name"] == "Persisted Item Line"


def test_put_item_line_nonexistent_id_returns_404(
    base_url, user_headers
):
    updated = {
        "id": 999999,
        "name": "Ghost Item Line",
        "description": "Ghost Item Line",
    }

    response = requests.put(
        _url(base_url, "/999999"),
        headers=_get_headers(user_headers, method="put"),
        json=updated,
    )

    assert response.status_code == 404

def test_put_item_line_malformed_id_returns_400(
    base_url, user_headers
):
    response = requests.put(
        _url(base_url, "/not-an-id"),
        headers=_get_headers(user_headers, method="put"),
        json={"name": "x"},
    )

    assert response.status_code == 400


def test_put_item_line_invalid_field_type_is_rejected(
    base_url, user_headers, created_item_line
):
    existing = created_item_line

    updated = {
        **existing,
        "name": 12345,
    }

    response = requests.put(
        _url(base_url, f"/{existing['id']}"),
        headers=_get_headers(user_headers, method="put"),
        json=updated,
    )

    assert response.status_code in (400, 422)


def test_put_item_line_requires_authentication(base_url):
    response = requests.put(
        _url(base_url, "/1"),
        json={"name": "No Auth Item Line"},
    )

    assert response.status_code == 401


def test_put_item_line_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(
        user_headers,
        method="put",
        allowed=False,
    )

    response = requests.put(
        _url(base_url, "/1"),
        headers=headers,
        json={"name": "Forbidden Item Line"},
    )

    assert response.status_code == 403


# endregion


# region DELETE /item_lines/{id}


def test_delete_item_line_valid_id_returns_200(
    base_url, user_headers, created_item_line
):
    existing = created_item_line

    response = requests.delete(
        _url(base_url, f"/{existing['id']}"),
        headers=_get_headers(user_headers, method="delete"),
    )

    assert response.status_code in (200, 204)


def test_delete_item_line_resource_is_actually_gone(
    base_url, user_headers, created_item_line
):
    existing = created_item_line

    delete_response = requests.delete(
        _url(base_url, f"/{existing['id']}"),
        headers=_get_headers(user_headers, method="delete"),
    )

    assert delete_response.status_code in (200, 204)

    get_response = requests.get(
        _url(base_url, f"/{existing['id']}"),
        headers=_get_headers(user_headers),
    )

    assert get_response.status_code == 404


def test_delete_item_line_nonexistent_id_returns_404(
    base_url, user_headers
):
    response = requests.delete(
        _url(base_url, "/999999"),
        headers=_get_headers(user_headers, method="delete"),
    )

    assert response.status_code == 404


def test_delete_item_line_malformed_id_returns_400(
    base_url, user_headers
):
    response = requests.delete(
        _url(base_url, "/not-an-id"),
        headers=_get_headers(user_headers, method="delete"),
    )

    assert response.status_code == 400


def test_delete_item_line_repeated_delete_returns_404(
    base_url, user_headers, created_item_line
):
    existing = created_item_line

    headers = _get_headers(
        user_headers,
        method="delete",
    )

    first = requests.delete(
        _url(base_url, f"/{existing['id']}"),
        headers=headers,
    )

    second = requests.delete(
        _url(base_url, f"/{existing['id']}"),
        headers=headers,
    )

    assert first.status_code in (200, 204)
    assert second.status_code == 404


def test_delete_item_line_requires_authentication(base_url):
    response = requests.delete(
        _url(base_url, "/1"),
    )

    assert response.status_code == 401


def test_delete_item_line_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(
        user_headers,
        method="delete",
        allowed=False,
    )

    response = requests.delete(
        _url(base_url, "/1"),
        headers=headers,
    )

    assert response.status_code == 403


# endregion


# region GET /item_lines/{id}/items


def test_get_item_line_items_returns_200(
    base_url, user_headers, created_item_line
):
    existing = created_item_line

    response = requests.get(
        _url(base_url, f"/{existing['id']}/items"),
        headers=_get_headers(user_headers),
    )

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_get_item_line_items_only_returns_correct_items(
    base_url, user_headers, created_item_line
):
    existing = created_item_line

    response = requests.get(
        _url(base_url, f"/{existing['id']}/items"),
        headers=_get_headers(user_headers),
    )

    assert response.status_code == 200

    body = response.json()

    for item in body:
        if isinstance(item, dict):
            if "item_line_id" in item:
                assert item["item_line_id"] == existing["id"]


def test_get_item_line_items_nonexistent_item_line_returns_404(
    base_url, user_headers
):
    response = requests.get(
        _url(base_url, "/999999/items"),
        headers=_get_headers(user_headers),
    )

    assert response.status_code == 404


def test_get_item_line_items_requires_authentication(base_url):
    response = requests.get(
        _url(base_url, "/1/items"),
    )

    assert response.status_code == 401


def test_get_item_line_items_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(
        user_headers,
        allowed=False,
    )

    response = requests.get(
        _url(base_url, "/1/items"),
        headers=headers,
    )

    assert response.status_code == 403


def test_get_item_line_items_response_content_type_is_json(
    base_url, user_headers, created_item_line
):
    existing = created_item_line

    response = requests.get(
        _url(base_url, f"/{existing['id']}/items"),
        headers=_get_headers(user_headers),
    )

    assert response.headers.get(
        "Content-Type", ""
    ).startswith("application/json")


# endregion
