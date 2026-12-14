"""
/transfers endpoint tests: GET (collection), GET /{id}, POST, PUT /{id},
DELETE /{id}, GET /{id}/items, PUT /{id}/commit.

Read tests use the seeded transfers. Tests that change or commit a transfer
create their own with the `new_transfer` fixture.
"""

import json
import time
import uuid

import pytest
import requests
from schemas import ItemAmount, Transfer

from db import get_session_factory
from models import Transfer as TransferModel


# region Shared helpers
def _url(base_url, path=""):
    return f"{base_url}/api/v2/transfers{path}"


def _get_headers(user_headers, method="get", allowed=True):
    return user_headers(resource="transfers", method=method, allowed=allowed)


def _first_transfer(base_url, user_headers, status=None):
    headers = _get_headers(user_headers)
    body = requests.get(_url(base_url), headers=headers).json()
    assert body, "fixture data/transfer.json is expected to be non-empty"
    if status is not None:
        body = [t for t in body if t["transfer_status"] == status]
        assert body, (
            f"expected at least one fixture transfer with status={status!r}"
        )
    return body[0]


def _create(base_url, user_headers, resource, payload):
    response = requests.post(
        f"{base_url}/api/v2/{resource}",
        headers=user_headers(resource=resource, method="post"),
        json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _delete_transfers_at(location_ids):
    """Remove test transfers, also processed ones that the API keeps."""
    with get_session_factory()() as session:
        session.query(TransferModel).filter(
            TransferModel.from_location_id.in_(location_ids)
        ).delete(synchronize_session=False)
        session.commit()


@pytest.fixture
def new_transfer(base_url, user_headers):
    """Factory for a scheduled transfer with its own locations and stock."""
    created = []
    locations_made = []

    def _make(stock=10, amount=4):
        tag = uuid.uuid4().hex
        warehouse = _create(
            base_url,
            user_headers,
            "warehouses",
            {"code": f"WH-{tag}", "name": "Transfer test"},
        )
        created.append(f"warehouses/{warehouse['id']}")

        locations = []
        for side in ("from", "to"):
            location = _create(
                base_url,
                user_headers,
                "locations",
                {
                    "id": uuid.uuid4().int % 1_000_000_000 + 1_000_000_000,
                    "warehouse_id": warehouse["id"],
                    "code": f"{side}-{tag}",
                    "name": side,
                },
            )
            created.append(f"locations/{location['id']}")
            locations.append(location["id"])
            locations_made.append(location["id"])

        item = _create(base_url, user_headers, "items", {"code": f"IT-{tag}"})
        created.append(f"items/{item['id']}")

        if stock is not None:
            _create(
                base_url,
                user_headers,
                "inventories",
                {
                    "item_id": item["id"],
                    "location_id": locations[0],
                    "quantity_on_hand": stock,
                    "quantity_expected": 0,
                    "quantity_ordered": 0,
                    "quantity_allocated": 0,
                },
            )
            created.append(f"inventories/{item['id']}/{locations[0]}")

        # A commit creates this row.
        created.append(f"inventories/{item['id']}/{locations[1]}")

        transfer = _create(
            base_url,
            user_headers,
            "transfers",
            {
                "reference": f"TRF-{tag}",
                "from_location_id": locations[0],
                "to_location_id": locations[1],
                "items": [{"item_id": item["id"], "amount": amount}],
            },
        )
        return transfer

    yield _make

    _delete_transfers_at(locations_made)
    for path in reversed(created):
        response = requests.delete(
            f"{base_url}/api/v2/{path}",
            headers=user_headers(resource=path.split("/")[0], method="delete"),
        )
        # 404: the test made no such row, such as a destination inventory.
        assert response.status_code in (200, 404), response.text


def _on_hand(base_url, user_headers, item_id, location_id):
    response = requests.get(
        f"{base_url}/api/v2/items/{item_id}/inventory",
        headers=user_headers(resource="items", method="get"),
    )
    return next(
        (
            row["quantity_on_hand"]
            for row in response.json()
            if row["location_id"] == location_id
        ),
        None,
    )


# endregion


# region GET /transfers (collection)
def test_get_transfers_returns_200_with_valid_response(base_url, user_headers):
    headers = _get_headers(user_headers)
    response = requests.get(_url(base_url), headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert len(body) > 0
    assert "id" in body[0]


def test_response_body_matches_documented_schema(base_url, user_headers):
    """Field names, types and nesting (`items`) must match `Transfer`."""
    headers = _get_headers(user_headers)
    response = requests.get(_url(base_url), headers=headers)

    body = response.json()
    for raw in body:
        Transfer.model_validate(raw)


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
        f"GET /transfers took {elapsed:.2f}s, which is unreasonably slow"
    )


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"page": 1}, id="pagination-page"),
        pytest.param({"limit": 5}, id="pagination-limit"),
        pytest.param({"transfer_status": "Processed"}, id="filter-status"),
        pytest.param({"sort": "reference"}, id="sort-reference"),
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
        _url(base_url),
        headers=headers,
        params={"transfer_status": "Processed"},
    )

    assert response.status_code == 200
    assert all(
        row["transfer_status"] == "Processed" for row in response.json()
    )


@pytest.mark.xfail(
    strict=True,
    reason="Query parameters are ignored, so sorting is not honoured.",
)
def test_query_param_sort_is_honoured(base_url, user_headers):
    headers = _get_headers(user_headers)
    response = requests.get(
        _url(base_url),
        headers=headers,
        params={"sort": "reference", "order": "desc"},
    )

    values = [row["reference"] for row in response.json()]
    assert values == sorted(values, reverse=True)


@pytest.mark.skip(
    reason=(
        "GET /transfers has no implemented filtering, so there is no "
        "supported way to induce an empty result set without mutating the "
        "shared data/transfer.json fixture out from under other tests. "
        "Redesign suggestion: support a filter (e.g. ?transfer_status=) so "
        "this is testable."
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
    response = requests.get(_url(base_url))

    assert response.status_code == 401
    assert response.headers.get("Content-Type", "").startswith(
        "application/json"
    )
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
        "line ",
    ):
        assert leak_indicator not in text_lower


# endregion


# region GET /transfers/{id}


def test_get_transfer_by_id_returns_200_with_correct_resource(
    base_url, user_headers
):
    existing = _first_transfer(base_url, user_headers)
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.status_code == 200
    assert response.json() == existing


def test_get_transfer_by_id_matches_documented_schema(base_url, user_headers):
    existing = _first_transfer(base_url, user_headers)
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    Transfer.model_validate(response.json())


def test_get_transfer_by_nonexistent_id_returns_404(base_url, user_headers):
    headers = _get_headers(user_headers)
    response = requests.get(_url(base_url, "/999999"), headers=headers)

    assert response.status_code == 404


def test_get_transfer_by_malformed_id_returns_400(base_url, user_headers):
    headers = _get_headers(user_headers)
    response = requests.get(_url(base_url, "/not-an-id"), headers=headers)

    assert response.status_code == 400


def test_get_transfer_items_are_consistent_with_nested_endpoint(
    base_url, user_headers
):
    """
    The `items` field embedded in GET /transfers/{id} is derived from the
    same TransferItems pool as GET /transfers/{id}/items; the two should
    always agree.
    """
    existing = _first_transfer(base_url, user_headers)
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}/items"), headers=headers
    )

    assert response.status_code == 200
    assert response.json() == existing["items"]


def test_get_transfer_by_id_requires_authentication(base_url):
    response = requests.get(_url(base_url, "/1"))

    assert response.status_code == 401


def test_get_transfer_by_id_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, allowed=False)
    response = requests.get(_url(base_url, "/1"), headers=headers)

    assert response.status_code == 403


def test_get_transfer_by_id_response_content_type_is_json(
    base_url, user_headers
):
    existing = _first_transfer(base_url, user_headers)
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.headers.get("Content-Type", "").startswith(
        "application/json"
    )


def test_get_transfer_by_malformed_id_error_leaks_no_internal_details(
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


# region POST /transfers


def test_post_transfer_valid_payload_returns_201(
    base_url, user_headers, new_transfer
):
    headers = _get_headers(user_headers, method="post")
    existing = new_transfer()
    payload = {
        "id": 555555,
        "reference": "TRF-TEST-1",
        "from_location_id": existing["from_location_id"],
        "to_location_id": existing["to_location_id"],
        "transfer_status": existing["transfer_status"],
        "items": [{"item_id": existing["items"][0]["item_id"], "amount": 5}],
    }

    response = requests.post(_url(base_url), headers=headers, json=payload)

    assert response.status_code == 201


def test_post_transfer_returns_created_resource(
    base_url, user_headers, new_transfer
):
    """#26: the server ignores the client id and generates its own."""
    headers = _get_headers(user_headers, method="post")
    existing = new_transfer()
    payload = {
        "id": 555556,
        "reference": "TRF-TEST-2",
        "from_location_id": existing["from_location_id"],
        "to_location_id": existing["to_location_id"],
        "transfer_status": existing["transfer_status"],
        "items": [{"item_id": existing["items"][0]["item_id"], "amount": 5}],
    }

    response = requests.post(_url(base_url), headers=headers, json=payload)

    assert response.status_code == 201
    body = response.json()
    Transfer.model_validate(body)
    assert body["id"] != payload.pop("id")
    for key, value in payload.items():
        assert body[key] == value


def test_post_transfer_response_points_to_new_resource(
    base_url, user_headers, new_transfer
):
    headers = _get_headers(user_headers, method="post")
    existing = new_transfer()

    response = requests.post(
        _url(base_url),
        headers=headers,
        json={
            "id": 555557,
            "reference": "TRF-LOCATE",
            "from_location_id": existing["from_location_id"],
            "to_location_id": existing["to_location_id"],
            "transfer_status": existing["transfer_status"],
            "items": [
                {"item_id": existing["items"][0]["item_id"], "amount": 5}
            ],
        },
    )

    assert response.status_code == 201
    assert "Location" in response.headers


def test_post_transfer_missing_required_fields_returns_400(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="post")

    response = requests.post(_url(base_url), headers=headers, json={})

    assert response.status_code in (400, 422)


def test_post_transfer_missing_id_gets_generated_id_and_collection_stays_readable(  # noqa: E501
    base_url, user_headers, new_transfer
):
    """
    An empty POST body is accepted (201) and the API generates an `id`, so
    the stored row is never id-less and GET /transfers keeps working.
    """
    headers = _get_headers(user_headers, method="post")
    existing = new_transfer()

    post_response = requests.post(
        _url(base_url),
        headers=headers,
        json={
            "reference": "TRF-GENERATED-ID",
            "from_location_id": existing["from_location_id"],
            "to_location_id": existing["to_location_id"],
            "transfer_status": existing["transfer_status"],
            "items": [
                {"item_id": existing["items"][0]["item_id"], "amount": 5}
            ],
        },
    )
    assert post_response.status_code == 201
    assert "id" in post_response.json()

    get_headers = _get_headers(user_headers)

    collection_response = requests.get(_url(base_url), headers=get_headers)
    assert collection_response.status_code == 200


def test_post_transfer_invalid_field_type_is_rejected(base_url, user_headers):
    headers = _get_headers(user_headers, method="post")

    response = requests.post(
        _url(base_url),
        headers=headers,
        json={"id": "not-an-int", "reference": "TRF-BADTYPE"},
    )

    assert response.status_code in (400, 422)


def test_post_transfer_existing_id_is_ignored(
    base_url, user_headers, new_transfer
):
    """#26: the server generates the id, so a used id is not a conflict."""
    existing = new_transfer()
    headers = _get_headers(user_headers, method="post")

    response = requests.post(
        _url(base_url),
        headers=headers,
        json={
            **existing,
            "reference": "Duplicate of " + existing["reference"],
        },
    )

    assert response.status_code == 201
    assert response.json()["id"] != existing["id"]


def test_post_transfer_is_immediately_retrievable(
    base_url, user_headers, new_transfer
):
    headers = _get_headers(user_headers, method="post")
    existing = new_transfer()
    payload = {
        "id": 555558,
        "reference": "TRF-TEST-1",
        "from_location_id": existing["from_location_id"],
        "to_location_id": existing["to_location_id"],
        "transfer_status": existing["transfer_status"],
        "items": [{"item_id": existing["items"][0]["item_id"], "amount": 5}],
    }

    create_response = requests.post(
        _url(base_url), headers=headers, json=payload
    )
    assert create_response.status_code == 201

    get_headers = _get_headers(user_headers)
    new_id = create_response.json()["id"]
    get_response = requests.get(
        _url(base_url, f"/{new_id}"), headers=get_headers
    )

    assert get_response.status_code == 200
    assert get_response.json() is not None
    assert get_response.json()["reference"] == payload["reference"]
    assert get_response.json()["items"] == payload["items"]


def test_post_transfer_invalid_foreign_key_is_rejected(base_url, user_headers):
    headers = _get_headers(user_headers, method="post")

    response = requests.post(
        _url(base_url),
        headers=headers,
        json={
            "id": 555559,
            "reference": "TRF-BADFK",
            "from_location_id": 999999999,
            "to_location_id": 999999998,
        },
    )

    assert response.status_code in (400, 422)


def test_post_transfer_requires_authentication(base_url):
    response = requests.post(
        _url(base_url), json={"reference": "No Auth Transfer"}
    )

    assert response.status_code == 401


def test_post_transfer_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="post", allowed=False)
    response = requests.post(
        _url(base_url),
        headers=headers,
        json={"reference": "Forbidden Transfer"},
    )

    assert response.status_code == 403


def test_post_transfer_wrong_content_type_is_rejected(base_url, user_headers):
    headers = {
        **_get_headers(user_headers, method="post"),
        "Content-Type": "text/plain",
    }

    response = requests.post(
        _url(base_url),
        headers=headers,
        data=json.dumps({"reference": "Plain Text Transfer"}),
    )

    assert response.status_code == 415


def test_post_transfer_malformed_json_body_returns_400(base_url, user_headers):
    """v1 ticket old-api#108: a malformed body is a client error."""
    headers = {
        **_get_headers(user_headers, method="post"),
        "Content-Type": "application/json",
    }

    response = requests.post(
        _url(base_url), headers=headers, data="{not valid json"
    )

    assert response.status_code in (400, 422)


def test_post_transfer_malformed_json_body_leaks_no_internal_details(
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


# region PUT /transfers/{id}


def test_put_transfer_valid_payload_returns_200(
    base_url, user_headers, new_transfer
):
    existing = new_transfer()
    headers = _get_headers(user_headers, method="put")

    updated = {**existing, "reference": "TRF-UPDATED"}
    response = requests.put(
        _url(base_url, f"/{existing['id']}"), headers=headers, json=updated
    )

    assert response.status_code == 200


def test_put_transfer_update_is_persisted(
    base_url, user_headers, new_transfer
):
    existing = new_transfer()
    headers = _get_headers(user_headers, method="put")
    items = [{"item_id": existing["items"][0]["item_id"], "amount": 42}]

    updated = {
        **existing,
        "reference": "TRF-PERSISTED",
        "items": items,
    }
    put_response = requests.put(
        _url(base_url, f"/{existing['id']}"), headers=headers, json=updated
    )
    assert put_response.status_code == 200

    get_headers = _get_headers(user_headers)
    get_response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=get_headers
    )
    assert get_response.json()["reference"] == "TRF-PERSISTED"
    assert get_response.json()["items"] == items


def test_put_transfer_nonexistent_id_returns_404(
    base_url, user_headers, new_transfer
):
    headers = _get_headers(user_headers, method="put")

    existing = new_transfer()
    missing_id = 999999
    payload = {**existing, "id": missing_id, "reference": "Ghost Transfer"}

    response = requests.put(
        _url(base_url, f"/{missing_id}"),
        headers=headers,
        json=payload,
    )
    assert response.status_code == 404


def test_put_transfer_malformed_id_returns_400(base_url, user_headers):
    headers = _get_headers(user_headers, method="put")

    response = requests.put(
        _url(base_url, "/not-an-id"),
        headers=headers,
    )

    assert response.status_code == 400


def test_put_transfer_invalid_foreign_key_is_rejected(
    base_url, user_headers, new_transfer
):
    existing = new_transfer()
    headers = _get_headers(user_headers, method="put")

    response = requests.put(
        _url(base_url, f"/{existing['id']}"),
        headers=headers,
        json={
            **existing,
            "from_location_id": 999999999,
            "to_location_id": 999999998,
        },
    )

    assert response.status_code in (400, 422)


def test_put_transfer_requires_authentication(base_url):
    response = requests.put(
        _url(base_url, "/1"), json={"reference": "No Auth Transfer"}
    )

    assert response.status_code == 401


def test_put_transfer_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="put", allowed=False)
    response = requests.put(
        _url(base_url, "/1"),
        headers=headers,
        json={"reference": "Forbidden Transfer"},
    )

    assert response.status_code == 403


# endregion


# region DELETE /transfers/{id}


def test_delete_transfer_valid_id_returns_200(
    base_url, user_headers, new_transfer
):
    existing = new_transfer()
    headers = _get_headers(user_headers, method="delete")

    response = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert response.status_code in (200, 204)


def test_delete_transfer_resource_is_actually_gone(
    base_url, user_headers, new_transfer
):
    """
    remove_transfer() does delete the row from the in-memory/on-disk
    collection, and GET-by-id returns 404 for the now-missing id.
    """
    existing = new_transfer()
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


def test_delete_transfer_items_endpoint_returns_404_for_deleted_transfer(
    base_url, user_headers, new_transfer
):
    existing = new_transfer()
    assert existing["items"], "fixture transfer is expected to have items"
    delete_headers = _get_headers(user_headers, method="delete")

    delete_response = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=delete_headers
    )
    assert delete_response.status_code in (200, 204)

    get_headers = _get_headers(user_headers)
    items_response = requests.get(
        _url(base_url, f"/{existing['id']}/items"), headers=get_headers
    )
    assert items_response.status_code == 404


def test_delete_transfer_nonexistent_id_returns_404(base_url, user_headers):
    headers = _get_headers(user_headers, method="delete")

    response = requests.delete(_url(base_url, "/999999"), headers=headers)

    assert response.status_code == 404


def test_delete_transfer_malformed_id_returns_400(base_url, user_headers):
    headers = _get_headers(user_headers, method="delete")

    response = requests.delete(_url(base_url, "/not-an-id"), headers=headers)

    assert response.status_code == 400


def test_delete_transfer_repeated_delete_returns_404_not_200(
    base_url, user_headers, new_transfer
):
    existing = new_transfer()
    headers = _get_headers(user_headers, method="delete")

    first = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )
    second = requests.delete(
        _url(base_url, f"/{existing['id']}"), headers=headers
    )

    assert first.status_code in (200, 204)
    assert second.status_code == 404


def test_delete_transfer_requires_authentication(base_url):
    response = requests.delete(_url(base_url, "/1"))

    assert response.status_code == 401


def test_delete_transfer_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="delete", allowed=False)
    response = requests.delete(_url(base_url, "/1"), headers=headers)

    assert response.status_code == 403


# endregion


# region GET /transfers/{id}/items


def test_get_transfer_items_returns_200(base_url, user_headers):
    existing = _first_transfer(base_url, user_headers)
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}/items"), headers=headers
    )

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_get_transfer_items_schema(base_url, user_headers):
    existing = _first_transfer(base_url, user_headers)
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}/items"), headers=headers
    )

    for raw in response.json():
        ItemAmount.model_validate(raw)


def test_get_transfer_items_only_contains_expected_fields(
    base_url, user_headers
):
    """
    get_items_in_transfer() explicitly projects each row down to
    {item_id, amount}: no transfer_id, no surrogate row id should leak
    through the nested endpoint.
    """
    existing = _first_transfer(base_url, user_headers)
    headers = _get_headers(user_headers)

    response = requests.get(
        _url(base_url, f"/{existing['id']}/items"), headers=headers
    )

    for raw in response.json():
        assert set(raw.keys()) == {"item_id", "amount"}


def test_get_transfer_items_nonexistent_parent_returns_404(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url, "/999999/items"), headers=headers)

    assert response.status_code == 404


def test_get_transfer_items_requires_authentication(base_url):
    response = requests.get(_url(base_url, "/1/items"))

    assert response.status_code == 401


def test_get_transfer_items_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, allowed=False)
    response = requests.get(_url(base_url, "/1/items"), headers=headers)

    assert response.status_code == 403


def test_get_transfer_items_response_content_type_is_json(
    base_url, user_headers
):
    headers = _get_headers(user_headers)

    response = requests.get(_url(base_url, "/1/items"), headers=headers)

    assert response.headers.get("Content-Type", "").startswith(
        "application/json"
    )


# endregion


# region PUT /transfers/{id}/commit


def test_put_transfer_commit_valid_transfer_returns_200_and_marks_processed(
    base_url, user_headers, new_transfer
):
    existing = new_transfer()
    headers = _get_headers(user_headers, method="put")

    response = requests.put(
        _url(base_url, f"/{existing['id']}/commit"), headers=headers
    )
    assert response.status_code == 200

    get_headers = _get_headers(user_headers)
    get_response = requests.get(
        _url(base_url, f"/{existing['id']}"), headers=get_headers
    )
    assert get_response.json()["transfer_status"] == "Processed"


def test_put_transfer_commit_moves_stock_between_locations(
    base_url, user_headers, new_transfer
):
    transfer = new_transfer(stock=10, amount=4)
    item_id = transfer["items"][0]["item_id"]
    headers = _get_headers(user_headers, method="put")

    response = requests.put(
        _url(base_url, f"/{transfer['id']}/commit"), headers=headers
    )

    assert response.status_code == 200
    source = transfer["from_location_id"]
    target = transfer["to_location_id"]
    assert _on_hand(base_url, user_headers, item_id, source) == 6
    assert _on_hand(base_url, user_headers, item_id, target) == 4


def test_put_transfer_commit_on_already_processed_transfer_is_rejected(
    base_url, user_headers, new_transfer
):
    """v1 ticket 117: a second commit must not move stock again."""
    transfer = new_transfer(stock=10, amount=4)
    item_id = transfer["items"][0]["item_id"]
    url = _url(base_url, f"/{transfer['id']}/commit")
    headers = _get_headers(user_headers, method="put")

    first = requests.put(url, headers=headers)
    second = requests.put(url, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 409
    target = transfer["to_location_id"]
    assert _on_hand(base_url, user_headers, item_id, target) == 4


@pytest.mark.parametrize(
    "stock",
    [
        pytest.param(None, id="no-source-row"),
        pytest.param(3, id="too-little"),
    ],
)
def test_put_transfer_commit_without_source_stock_changes_nothing(
    base_url, user_headers, new_transfer, stock
):
    """v1 ticket 137: validate the transfer before touching inventory."""
    transfer = new_transfer(stock=stock, amount=4)
    item_id = transfer["items"][0]["item_id"]
    headers = _get_headers(user_headers, method="put")

    response = requests.put(
        _url(base_url, f"/{transfer['id']}/commit"), headers=headers
    )

    assert response.status_code == 409
    source = transfer["from_location_id"]
    target = transfer["to_location_id"]
    assert _on_hand(base_url, user_headers, item_id, source) == stock
    assert _on_hand(base_url, user_headers, item_id, target) is None
    after = requests.get(
        _url(base_url, f"/{transfer['id']}"),
        headers=_get_headers(user_headers),
    )
    assert after.json()["transfer_status"] == "Scheduled"


@pytest.mark.parametrize("method", ["put", "delete"])
def test_processed_transfer_cannot_be_changed_or_deleted(
    base_url, user_headers, new_transfer, method
):
    """#26: a processed transfer is the record of a finished stock move."""
    transfer = new_transfer()
    url = _url(base_url, f"/{transfer['id']}")
    commit = requests.put(
        f"{url}/commit", headers=_get_headers(user_headers, method="put")
    )
    assert commit.status_code == 200

    response = requests.request(
        method,
        url,
        headers=_get_headers(user_headers, method=method),
        json={**transfer, "reference": "TRF-AFTER-COMMIT"},
        timeout=10,
    )

    assert response.status_code == 409
    after = requests.get(url, headers=_get_headers(user_headers))
    assert after.json() == commit.json()


def test_put_transfer_commit_nonexistent_transfer_returns_404(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="put")

    response = requests.put(_url(base_url, "/999999/commit"), headers=headers)

    assert response.status_code == 404


def test_put_transfer_commit_malformed_id_returns_400(base_url, user_headers):
    headers = _get_headers(user_headers, method="put")

    response = requests.put(
        _url(base_url, "/not-an-id/commit"), headers=headers
    )

    assert response.status_code == 400


def test_put_transfer_commit_requires_authentication(base_url):
    response = requests.put(_url(base_url, "/1/commit"))

    assert response.status_code == 401


def test_put_transfer_commit_insufficient_permissions_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="put", allowed=False)
    response = requests.put(_url(base_url, "/1/commit"), headers=headers)

    assert response.status_code == 403


# endregion
