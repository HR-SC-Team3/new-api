"""
/item_groups endpoint tests: GET (collection), GET /{id}, POST, PUT /{id},
DELETE /{id}, GET /{id}/items.

The file is split into `# region` blocks below, one per endpoint, plus a
shared-helpers region at the top, collapse/expand them in an editor that
supports region folding to jump straight to one endpoint's tests.

Tests create the item groups and items they need through the API and delete
them afterwards. Tests marked `xfail(strict=True)` pin behavior that is not
implemented yet.
"""

import json
import time
import uuid

import pytest
import requests
from schemas import ItemGroup


# region Shared helpers
def _url(base_url, path=""):
    return f"{base_url}/api/v1/item_groups{path}"


def _get_headers(user_headers, method="get", allowed=True):
    return user_headers(resource="item_groups", method=method, allowed=allowed)


@pytest.fixture
def cleanup_item_groups(base_url, user_headers):
    item_group_ids = []

    yield item_group_ids

    headers = _get_headers(user_headers, method="delete")

    for item_group_id in item_group_ids:
        requests.delete(_url(base_url, f"/{item_group_id}"), headers=headers)


def _post_item_group(base_url, headers, cleanup_item_groups, **kwargs):
    """POST an item group and register it for cleanup when it was created."""
    response = requests.post(_url(base_url), headers=headers, **kwargs)

    if response.status_code == 201:
        cleanup_item_groups.append(response.json()["id"])

    return response


@pytest.fixture
def created_item_group(base_url, user_headers, cleanup_item_groups):
    response = _post_item_group(
        base_url,
        _get_headers(user_headers, method="post"),
        cleanup_item_groups,
        json={"name": "Temporary Test Group", "description": "Temporary"},
    )

    assert response.status_code == 201, response.text

    return response.json()


@pytest.fixture
def item_group_item(base_url, user_headers, created_item_group):
    """An item that references `created_item_group`. It is deleted first."""
    response = requests.post(
        f"{base_url}/api/v1/items",
        headers=user_headers(resource="items", method="post", allowed=True),
        json={
            "code": f"ITM-{uuid.uuid4().hex}",
            "item_group_id": created_item_group["id"],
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


# region GET /item_groups (collection)
def test_get_item_groups_returns_200_with_valid_response(
    base_url, user_headers, created_item_group
):
    headers = _get_headers(user_headers)
    response = requests.get(_url(base_url), headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert len(body) > 0
    assert "id" in body[0]


def test_response_body_matches_documented_schema(
    base_url, user_headers, created_item_group
):
    headers = _get_headers(user_headers)
    response = requests.get(_url(base_url), headers=headers)

    body = response.json()
    for raw in body:
        ItemGroup.model_validate(raw)


def test_response_content_type_is_json(base_url, user_headers):
    headers = _get_headers(user_headers)
    response = requests.get(_url(base_url), headers=headers)

    assert response.headers.get("Content-Type", "").startswith(
        "application/json"
    )


def test_response_time_is_reasonable(base_url, user_headers):
    headers = _get_headers(user_headers)

    start = time.monotonic()
    response = requests.get(_url(base_url), headers=headers)
    elapsed = time.monotonic() - start

    assert response.status_code == 200
    assert elapsed < 0.5, (
        f"GET /item_groups took {elapsed:.2f}s, which is unreasonably slow"
    )


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"page": 1}, id="pagination-page"),
        pytest.param({"limit": 5}, id="pagination-limit"),
        pytest.param({"name": "Vers"}, id="filter-name"),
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
    reason="Query parameters are ignored, so pagination is not honoured.",
)
def test_query_param_limit_is_honoured(base_url, user_headers):
    headers = _get_headers(user_headers)
    response = requests.get(
        _url(base_url), headers=headers, params={"limit": 1}
    )

    assert response.status_code == 200
    assert len(response.json()) <= 1


@pytest.mark.xfail(
    strict=True,
    reason="Query parameters are ignored, so filtering is not honoured.",
)
def test_query_param_filter_is_honoured(base_url, user_headers):
    headers = _get_headers(user_headers)
    response = requests.get(
        _url(base_url), headers=headers, params={"name": "Vers"}
    )

    assert response.status_code == 200
    assert all(row["name"] == "Vers" for row in response.json())


@pytest.mark.xfail(
    strict=True,
    reason="Query parameters are ignored, so sorting is not honoured.",
)
def test_query_param_sort_is_honoured(base_url, user_headers):
    headers = _get_headers(user_headers)
    response = requests.get(
        _url(base_url), headers=headers, params={"sort": "name"}
    )

    values = [row["name"] for row in response.json()]
    assert values == sorted(values)


@pytest.mark.skip(
    reason=(
        "GET /item_groups has no implemented filtering, so there is no "
        "supported way to induce an empty result set without mutating the "
        "shared data/item_group.json fixture out from under other tests. "
        "Redesign suggestion: support a filter (e.g. ?name=) so this is "
        "testable."
    )
)
def test_empty_result_set_returns_200_with_empty_array(base_url, user_headers):
    pass


def test_insufficient_permissions_returns_403(base_url, user_headers):
    headers = _get_headers(user_headers, allowed=False)
    response = requests.get(_url(base_url), headers=headers)

    assert response.status_code == 403


def test_missing_api_key_is_rejected_with_401(base_url):
    response = requests.get(_url(base_url))

    assert response.status_code == 401


def test_invalid_api_key_is_rejected_with_401(base_url):
    response = requests.get(
        _url(base_url), headers={"API_KEY": "not-a-real-key"}
    )

    assert response.status_code == 401


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Error responses (401 here, 403 for query params above) have an "
        "empty body and no Content-Type header at all, unlike success "
        "responses which are always application/json. There is no "
        "consistent error schema across the API to assert against. "
        "Redesign suggestion: every error response should return a JSON "
        "body with a stable shape, e.g. "
        '{"error": {"code": ..., "message": ...}}.'
    ),
)
def test_error_response_has_consistent_json_schema(base_url):
    response = requests.get(f"{base_url}/api/v1/item_groups")

    assert response.status_code == 401
    assert response.headers.get("Content-Type", "").startswith(
        "application/json"
    )
    body = response.json()
    assert "error" in body


def test_error_response_leaks_no_internal_details(base_url):
    response = requests.get(f"{base_url}/api/v1/item_groups")

    text_lower = response.text.lower()
    for leak_indicator in (
        "traceback",
        "exception",
        "stack",
        "internal",
        "sql",
        'file "',
        "line ",
    ):
        assert leak_indicator not in text_lower


# endregion


# region GET /item_groups/{id}


def test_get_item_group_by_id_returns_200_with_correct_resource(
    base_url, user_headers, created_item_group
):
    existing = created_item_group
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.status_code == 200
    assert response.json() == existing


def test_get_item_group_by_id_matches_documented_schema(
    base_url, user_headers, created_item_group
):
    existing = created_item_group
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    ItemGroup.model_validate(response.json())


def test_get_item_group_by_nonexistent_id_returns_404(base_url, user_headers):
    headers = _get_headers(user_headers)
    response = requests.get(_url(base_url, "/999999"), headers=headers)

    assert response.status_code == 404


def test_get_item_group_by_malformed_id_returns_400(base_url, user_headers):
    headers = _get_headers(user_headers)
    response = requests.get(_url(base_url, "/not-an-id"), headers=headers)

    assert response.status_code == 400


def test_get_item_group_by_id_requires_authentication(base_url):
    response = requests.get(_url(base_url, "/1"))

    assert response.status_code == 401


def test_get_item_group_by_id_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, allowed=False)
    response = requests.get(_url(base_url, "/1"), headers=headers)

    assert response.status_code == 403


def test_get_item_group_by_id_response_content_type_is_json(
    base_url, user_headers, created_item_group
):
    existing = created_item_group
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.headers.get("Content-Type", "").startswith(
        "application/json"
    )


def test_get_item_group_by_malformed_id_error_leaks_no_internal_details(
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


# endregion


# region POST /item_groups


def test_post_item_group_returns_created_resource_with_id(
    base_url, user_headers, cleanup_item_groups
):
    headers = _get_headers(user_headers, method="post")
    payload = {"name": "Test Group", "description": "A group for testing"}

    response = _post_item_group(
        base_url, headers, cleanup_item_groups, json=payload
    )

    assert response.status_code == 201
    body = response.json()
    assert "id" in body
    for key, value in payload.items():
        assert body[key] == value


def test_post_item_group_response_points_to_new_resource(
    base_url, user_headers, cleanup_item_groups
):
    headers = _get_headers(user_headers, method="post")
    response = _post_item_group(
        base_url,
        headers,
        cleanup_item_groups,
        json={"name": "Locate Me Group", "description": "Location test group"},
    )

    assert response.status_code == 201
    assert "Location" in response.headers


def test_post_item_group_missing_required_fields_returns_400(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="post")

    response = requests.post(_url(base_url), headers=headers, json={})

    assert response.status_code in (400, 422)


def test_post_item_group_invalid_field_type_is_rejected(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="post")

    response = requests.post(
        _url(base_url),
        headers=headers,
        json={"name": 12345},
    )

    assert response.status_code in (400, 422)


def test_post_item_group_existing_id_is_ignored(
    base_url, user_headers, cleanup_item_groups, created_item_group
):
    existing = created_item_group
    headers = _get_headers(user_headers, method="post")

    response = _post_item_group(
        base_url,
        headers,
        cleanup_item_groups,
        json={**existing, "name": "Duplicate of " + existing["name"]},
    )

    assert response.status_code == 201
    assert response.json()["id"] != existing["id"]
    original = requests.get(
        _url(base_url, f"/{existing['id']}"),
        headers=_get_headers(user_headers),
    )
    assert original.json() == existing


def test_post_item_group_is_immediately_retrievable(
    base_url, user_headers, cleanup_item_groups
):
    headers = _get_headers(user_headers, method="post")
    payload = {"id": 555555, "name": "Retrievable Group", "description": "x"}

    create_response = _post_item_group(
        base_url, headers, cleanup_item_groups, json=payload
    )
    assert create_response.status_code == 201
    created_id = create_response.json()["id"]
    assert created_id != payload["id"]

    get_headers = _get_headers(user_headers)
    get_response = requests.get(
        _url(base_url, f"/{created_id}"), headers=get_headers
    )

    assert get_response.status_code == 200
    assert get_response.json() is not None
    assert get_response.json()["name"] == "Retrievable Group"


def test_post_item_group_missing_id_gets_generated_id_and_lookups_stay_clean(
    base_url, user_headers, cleanup_item_groups
):
    """
    A payload without an `id` is accepted (201) and the API generates one,
    so the stored row never lacks an id. Lookups for unknown ids still
    return 404 instead of crashing on an id-less row.
    """
    headers = _get_headers(user_headers, method="post")

    payload = {
        "name": "Generated ID Group",
        "description": "Group created without a supplied ID",
    }
    post_response = _post_item_group(
        base_url, headers, cleanup_item_groups, json=payload
    )
    assert post_response.status_code == 201
    created_id = post_response.json()["id"]

    get_headers = _get_headers(user_headers)
    created_response = requests.get(
        _url(base_url, f"/{created_id}"), headers=get_headers
    )
    assert created_response.status_code == 200
    assert created_response.json()["name"] == payload["name"]

    unmatched_id_response = requests.get(
        _url(base_url, "/999999"), headers=get_headers
    )
    assert unmatched_id_response.status_code == 404
    collection_response = requests.get(_url(base_url), headers=get_headers)
    assert collection_response.status_code == 200


@pytest.mark.skip(
    reason=(
        "The ItemGroup schema has no foreign-key fields (id, name, "
        "description, created_at, updated_at) to validate on creation. N/A "
        "for this resource."
    )
)
def test_post_item_group_invalid_foreign_key_is_rejected(
    base_url, user_headers
):
    pass


def test_post_item_group_requires_authentication(base_url):
    response = requests.post(_url(base_url), json={"name": "No Auth Group"})

    assert response.status_code == 401


def test_post_item_group_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="post", allowed=False)
    response = requests.post(
        _url(base_url), headers=headers, json={"name": "Forbidden Group"}
    )

    assert response.status_code == 403


def test_post_item_group_wrong_content_type_is_rejected(
    base_url, user_headers
):
    headers = {
        **_get_headers(user_headers, method="post"),
        "Content-Type": "text/plain",
    }

    response = requests.post(
        _url(base_url),
        headers=headers,
        data=json.dumps({"name": "Plain Text Group"}),
    )

    assert response.status_code == 415


def test_post_item_group_malformed_json_body_returns_400(
    base_url, user_headers
):
    headers = {
        **_get_headers(user_headers, method="post"),
        "Content-Type": "application/json",
    }

    response = requests.post(
        _url(base_url), headers=headers, data="{not valid json"
    )

    assert response.status_code in (400, 422)


def test_post_item_group_malformed_json_body_leaks_no_internal_details(
    base_url, user_headers
):
    headers = {
        **_get_headers(user_headers, method="post"),
        "Content-Type": "application/json",
    }

    response = requests.post(
        _url(base_url), headers=headers, data="{not valid json"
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


# endregion


# region PUT /item_groups/{id}


def test_put_item_group_valid_payload_returns_200(
    base_url, user_headers, created_item_group
):
    existing = created_item_group
    headers = _get_headers(user_headers, method="put")

    updated = {**existing, "name": "Updated Name Group"}
    response = requests.put(
        _url(base_url, f"/{existing['id']}"), headers=headers, json=updated
    )

    assert response.status_code == 200


def test_put_item_group_update_is_persisted(
    base_url, user_headers, created_item_group
):
    existing = created_item_group
    headers = _get_headers(user_headers, method="put")

    updated = {**existing, "name": "Persisted Name Group"}
    put_response = requests.put(
        _url(base_url, f"/{existing['id']}"), headers=headers, json=updated
    )
    assert put_response.status_code == 200

    get_headers = _get_headers(user_headers)
    get_response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=get_headers
    )
    assert get_response.json()["name"] == "Persisted Name Group"


def test_put_item_group_nonexistent_id_returns_404(base_url, user_headers):
    headers = _get_headers(user_headers, method="put")

    response = requests.put(
        _url(base_url, "/999999"),
        headers=headers,
        json={
            "id": 999999,
            "name": "Ghost Group",
            "description": "A group of ghosts",
        },
    )

    assert response.status_code == 404


def test_put_item_group_malformed_id_returns_400(base_url, user_headers):
    headers = _get_headers(user_headers, method="put")

    response = requests.put(
        _url(base_url, "/not-an-id"), headers=headers, json={"name": "x"}
    )

    assert response.status_code == 400


def test_put_item_group_replaces_the_whole_record_per_source(
    base_url, user_headers, created_item_group
):
    """
    PUT is a full replace, as in v1 (`self.data[i] = item_group`): an optional
    field that the payload omits is cleared, not kept.
    """
    url = _url(base_url, f"/{created_item_group['id']}")
    headers = _get_headers(user_headers, method="put")

    response = requests.put(url, headers=headers, json={"name": "Only A Name"})

    assert response.status_code == 200
    stored = requests.get(url, headers=_get_headers(user_headers)).json()
    assert stored["name"] == "Only A Name"
    assert stored["description"] is None


@pytest.mark.skip(
    reason=(
        "Same as POST: the ItemGroup schema has no foreign-key fields to "
        "validate on update. N/A for this resource."
    )
)
def test_put_item_group_invalid_foreign_key_is_rejected(
    base_url, user_headers
):
    pass


def test_put_item_group_requires_authentication(base_url):
    response = requests.put(
        _url(base_url, "/1"), json={"name": "No Auth Group"}
    )

    assert response.status_code == 401


def test_put_item_group_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="put", allowed=False)
    response = requests.put(
        _url(base_url, "/1"), headers=headers, json={"name": "Forbidden Group"}
    )

    assert response.status_code == 403


# endregion


# region DELETE /item_groups/{id}


def test_delete_item_group_valid_id_returns_200(
    base_url, user_headers, created_item_group
):
    existing = created_item_group
    headers = _get_headers(user_headers, method="delete")

    response = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.status_code in (200, 204)


def test_delete_item_group_resource_is_actually_gone(
    base_url, user_headers, created_item_group
):
    existing = created_item_group
    delete_headers = _get_headers(user_headers, method="delete")

    delete_response = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=delete_headers
    )
    assert delete_response.status_code in (200, 204)

    get_headers = _get_headers(user_headers)
    get_response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=get_headers
    )
    assert get_response.status_code == 404


def test_delete_item_group_nonexistent_id_returns_404(base_url, user_headers):
    headers = _get_headers(user_headers, method="delete")

    response = requests.delete(_url(base_url, "/999999"), headers=headers)

    assert response.status_code == 404


def test_delete_item_group_malformed_id_returns_400(base_url, user_headers):
    headers = _get_headers(user_headers, method="delete")

    response = requests.delete(_url(base_url, "/not-an-id"), headers=headers)

    assert response.status_code == 400


def test_delete_item_group_repeated_delete_returns_404_not_200(
    base_url, user_headers, created_item_group
):
    existing = created_item_group
    headers = _get_headers(user_headers, method="delete")

    first = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )
    second = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert first.status_code in (200, 204)
    assert second.status_code == 404


def test_delete_item_group_referenced_by_items_is_handled_deliberately(
    base_url, user_headers, created_item_group, item_group_item
):
    existing = created_item_group
    headers = _get_headers(user_headers, method="delete")

    items_before = requests.get(
        _url(base_url, f"/{existing['id']}/items"),
        headers=_get_headers(user_headers),
    ).json()
    assert items_before, "fixture item group is expected to have items"

    response = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.status_code in (400, 409)
    items_after = requests.get(
        _url(base_url, f"/{existing['id']}/items"),
        headers=_get_headers(user_headers),
    ).json()
    assert items_after == items_before


def test_delete_item_group_requires_authentication(base_url):
    response = requests.delete(_url(base_url, "/1"))

    assert response.status_code == 401


def test_delete_item_group_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="delete", allowed=False)
    response = requests.delete(_url(base_url, "/1"), headers=headers)

    assert response.status_code == 403


# endregion


# region GET /item_groups/{id}/items


def test_get_item_group_items_returns_200(
    base_url, user_headers, created_item_group, item_group_item
):
    existing = created_item_group
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}/items"), headers=headers
    )

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_get_item_group_items_returns_item_objects_not_bare_ids(
    base_url, user_headers, created_item_group, item_group_item
):
    existing = created_item_group
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}/items"), headers=headers
    )
    items = response.json()
    assert items, "fixture item group is expected to have items"

    assert all(isinstance(item, dict) for item in items)


def test_get_item_group_items_ids_are_consistent_with_items_endpoint(
    base_url, user_headers, created_item_group, item_group_item
):
    """
    Every returned item really does belong to this item group when looked up
    individually via /items/{id}, and matches that response (v1 ticket 115).
    """
    item_group_headers = _get_headers(user_headers)
    item_headers = user_headers(resource="items", method="get", allowed=True)

    items_response = requests.get(
        _url(base_url, f"/{created_item_group['id']}/items"),
        headers=item_group_headers,
    )
    assert items_response.status_code == 200
    items = items_response.json()
    assert [item["id"] for item in items] == [item_group_item["id"]]

    for item in items:
        direct = requests.get(
            f"{base_url}/api/v1/items/{item['id']}", headers=item_headers
        )
        assert direct.status_code == 200
        assert direct.json()["item_group_id"] == created_item_group["id"]
        assert direct.json() == item


def test_get_item_group_items_nonexistent_parent_returns_404(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url, "/999999/items"), headers=headers)

    assert response.status_code == 404


def test_get_item_group_items_requires_authentication(base_url):
    response = requests.get(_url(base_url, "/1/items"))

    assert response.status_code == 401


def test_get_item_group_items_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, allowed=False)
    response = requests.get(_url(base_url, "/1/items"), headers=headers)

    assert response.status_code == 403


def test_get_item_group_items_response_content_type_is_json(
    base_url, user_headers, created_item_group, item_group_item
):
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{created_item_group['id']}/items"), headers=headers
    )

    assert response.headers.get("Content-Type", "").startswith(
        "application/json"
    )


# endregion
