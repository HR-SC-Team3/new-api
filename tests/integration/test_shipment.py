import json
import time

import pytest
import requests
from schemas import Shipment


def _get_headers(user_headers, method="get", allowed=True):
    return user_headers(resource="shipments", method=method, allowed=allowed)


def _get_shipments(base_url, user_headers, params=None):
    headers = _get_headers(user_headers)
    return requests.get(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        params=params,
    )


def _first_shipment(base_url, user_headers):
    response = _get_shipments(base_url, user_headers)
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert body, "fixture data/shipment.json is expected to be non-empty"
    return body[0]


def _shipment_by_id(base_url, user_headers, shipment_id):
    headers = _get_headers(user_headers)
    return requests.get(
        f"{base_url}/api/v2/shipments/{shipment_id}", headers=headers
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


def _request_shipment(
    base_url,
    user_headers,
    method,
    path,
    allowed=True,
    **kwargs,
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


# region GET shipment


def test_get_shipment_returns_200_with_valid_response(base_url, user_headers):
    response = _get_shipments(base_url, user_headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_get_shipments_response_matches_documented_schema(
    base_url, user_headers
):
    response = _get_shipments(base_url, user_headers)
    assert response.status_code == 200

    body = response.json()

    assert isinstance(body, list)
    assert len(body) > 0

    assert "id" in body[0]
    assert "reference" in body[0]
    assert "order_id" in body[0]


def test_get_shipment_response_matches_documented_schema(
    base_url, user_headers
):
    response = _get_shipments(base_url, user_headers)
    assert response.status_code == 200

    body = response.json()

    assert isinstance(body, list)
    for shipment in body:
        Shipment.model_validate(shipment)


def test_get_shipments_response_time_is_reasonable(base_url, user_headers):
    headers = _get_headers(user_headers)
    start = time.monotonic()
    response = requests.get(f"{base_url}/api/v2/shipments", headers=headers)
    elapsed = time.monotonic() - start
    assert response.status_code != 500
    assert elapsed < 0.5, f"GET /shipments took {elapsed:.2f}s"


def test_get_shipments_requires_authentiction(base_url):
    response = requests.get(f"{base_url}/api/v2/shipments")
    assert response.status_code == 401


def test_get_shipment_insufficient_permissions_returns_403(
    base_url, user_headers
):
    response = _request_shipment(
        base_url,
        user_headers,
        method="get",
        path="/api/v2/shipments",
        allowed=False,
    )
    assert response.status_code == 403


def test_get_shipment_response_content_type_is_json(base_url, user_headers):
    response = _get_shipments(base_url, user_headers)
    assert response.status_code == 200
    assert response.headers.get(
        "Content-type",
        "",
    ).startswith("application/json")


def test_get_shipments_error_does_not_leak_internal_data(
    base_url, user_headers
):
    response = requests.get(f"{base_url}/api/v2/shipments")
    assert response.status_code == 401
    _error_text_does_not_leak(response)


def test_get_shipment_support_pagination(base_url, user_headers):
    headers = _get_headers(user_headers, method="get", allowed=True)

    first_response = requests.get(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        params={"page": 1, "limit": 2},
    )

    assert first_response.status_code == 200
    first_page = first_response.json()
    assert isinstance(first_page, list)
    assert len(first_page) <= 2

    second_response = requests.get(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        params={"page": 2, "limit": 2},
    )

    assert second_response.status_code == 200
    second_page = second_response.json()
    assert isinstance(second_page, list)
    assert len(second_page) <= 2

    first_ids = {shipment["id"] for shipment in first_page}
    second_ids = {shipment["id"] for shipment in second_page}
    assert first_ids.isdisjoint(second_ids)


def test_get_shipment_rejects_negative_page(base_url, user_headers):
    headers = _get_headers(user_headers, method="get", allowed=True)

    response = requests.get(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        params={"page": -1, "limit": 2},
    )

    assert response.status_code == 400


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Query parameters are ignored by GET /shipments, "
        "so this is not honoured"
    ),
)
@pytest.mark.parametrize(
    "filter_type",
    ["order_id", "shipment_status"],
)
def test_get_shipment_support_filtering(
    base_url,
    user_headers,
    filter_type,
):
    existing = _first_shipment(base_url, user_headers)
    response = _get_shipments(
        base_url,
        user_headers,
        params={filter_type: existing[filter_type]},
    )
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    for shipment in body:
        assert shipment[filter_type] == existing[filter_type]


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Query parameters are ignored by GET /shipments, "
        "so this is not honoured"
    ),
)
def test_get_shipments_supports_sorting(base_url, user_headers):
    response = _get_shipments(
        base_url,
        user_headers,
        params={"sort": "id", "order": "desc"},
    )
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    ids = [shipment["id"] for shipment in body]
    assert ids == sorted(ids, reverse=True)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Query parameters are ignored by GET /shipments, "
        "so filtering is not honoured"
    ),
)
def test_get_shipments_empty_result_returns_200_empty_array(
    base_url, user_headers
):
    response = _get_shipments(
        base_url,
        user_headers,
        params={
            "order_id": 99999999,
        },
    )
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "params",
    [
        {"sort": "id"},
        {"order_id": 1},
        {"unknown_parameter": "test"},
    ],
)
def test_get_shipments_query_params_are_ignored(
    base_url, user_headers, params
):
    baseline = _get_shipments(base_url, user_headers)
    response = _get_shipments(base_url, user_headers, params=params)
    assert response.status_code == 200
    assert response.json() == baseline.json()


def test_get_shipment_invalid_query_param_does_not_return_500(
    base_url, user_headers
):
    response = _get_shipments(
        base_url,
        user_headers,
        params={
            "page": -1,
        },
    )
    assert response.status_code != 500


def test_get_shipments_unknown_query_param_is_handled(base_url, user_headers):
    response = _get_shipments(
        base_url,
        user_headers,
        params={"unknown_parameter": "test"},
    )
    assert response.status_code in (200, 400, 422)
    assert response.status_code != 500


# endregion

# region POST shipment


def _valid_shipment_payload(shipment_id):
    return {
        "reference": "TEST-SHP-999991",
        "order_id": 1,
        "id": shipment_id,
        "shipment_date": "2025-03-05T18:51:53Z",
        "shipment_type": "Outgoing",
        "shipment_status": "Scheduled",
        "carrier_name": "Test Carrier",
        "shipping_method": "Standard",
        "payment_type": "Automated",
    }


def _next_shipment_id(base_url, user_headers):
    response = _get_shipments(base_url, user_headers)
    assert response.status_code == 200
    shipments = response.json()
    assert shipments
    return max(shipment["id"] for shipment in shipments) + 1


def test_post_shipment_returns_201(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 201
    assert response.content == b""


def test_post_shipment_without_id_returns_400_or_422(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    shipments_before = _get_shipments(base_url, user_headers).json()
    payload = _valid_shipment_payload(1)
    payload.pop("id")
    response = requests.post(
        f"{base_url}/api/v2/shipments", headers=headers, json=payload
    )
    assert response.status_code in (400, 422)
    assert _get_shipments(base_url, user_headers).json() == shipments_before


def test_post_shipments_requires_authentication(base_url):
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        json=_valid_shipment_payload(1),
    )

    assert response.status_code == 401


def test_post_shipment_insufficient_permission_returns_403(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="post", allowed=False)
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        json=_valid_shipment_payload(1),
    )
    assert response.status_code == 403


def test_post_shipment_requires_application_json(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    headers["Content-Type"] = "text/plain"
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        data="this is not json",
    )
    assert response.status_code == 415


def test_post_shipment_rejects_missing_content_type(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    headers.pop("Content-Type", None)
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        data=json.dumps(payload),
    )
    assert response.status_code == 415


def test_post_shipment_accepts_json_with_charset(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    headers["Content-Type"] = "application/json; charset=utf-8"
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        data=json.dumps(payload),
    )
    assert response.status_code != 415


def test_post_shipment_accepts_application_json(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    headers["Content-Type"] = "application/json"
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        json=payload,
    )
    assert response.status_code != 415


def test_post_shipment_missing_required_field_is_rejected(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    shipment_id = payload["id"]
    payload.pop("reference")
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (400, 422)
    assert (
        _shipment_by_id(base_url, user_headers, shipment_id).status_code == 404
    )


def test_post_shipment_rejects_invalid_field_type(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    shipment_id = payload["id"]
    payload["order_id"] = "not-an-int"
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (400, 422)
    assert (
        _shipment_by_id(base_url, user_headers, shipment_id).status_code == 404
    )


def test_post_shipment_rejects_duplicate_id_without_overwriting_existing(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    existing = _first_shipment(base_url, user_headers)
    headers = _get_headers(user_headers, method="post")
    response = requests.post(
        f"{base_url}/api/v2/shipments", headers=headers, json=existing
    )
    assert response.status_code in (409, 422)
    assert (
        _shipment_by_id(base_url, user_headers, existing["id"]).json()
        == existing
    )


def test_post_shipment_duplicate_reference_is_handled(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    existing = _first_shipment(base_url, user_headers)
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    payload["reference"] = existing["reference"]
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (400, 409, 422)


def test_post_shipment_unexpected_field_is_handled_consistently(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    shipment_id = payload["id"]
    payload["unexpected_field"] = "should-not-be-accepted"
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (400, 422)
    assert (
        _shipment_by_id(base_url, user_headers, shipment_id).status_code == 404
    )


def test_post_shipment_rejects_invalid_foreign_key(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    shipment_id = payload["id"]
    payload["order_id"] = 99999999999
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (400, 404, 409, 422)
    assert (
        _shipment_by_id(base_url, user_headers, shipment_id).status_code == 404
    )


def test_post_shipment_is_immendiately_retrieveable(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 201
    assert response.content == b""
    created_id = payload["id"]
    get_response = _shipment_by_id(base_url, user_headers, created_id)
    assert get_response.status_code == 200
    created = get_response.json()
    assert created["id"] == created_id
    assert created["reference"] == payload["reference"]
    assert created["order_id"] == payload["order_id"]


def test_post_shipment_response_has_no_content_type(
    base_url,
    user_headers,
    preserve_data_files,
):
    preserve_data_files("shipment.json")
    headers = _get_headers(user_headers, method="post")
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=headers,
        json=payload,
    )

    assert response.status_code == 201
    assert response.content == b""
    assert response.headers.get("Content-Type") is None


def test_post_shipment_with_items_returns_201(
    base_url,
    user_headers,
    preserve_data_files,
):
    preserve_data_files("shipment.json", "shipment_item.json")
    payload = _valid_shipment_payload(
        _next_shipment_id(base_url, user_headers)
    )
    item_response = requests.get(
        f"{base_url}/api/v2/items",
        headers=user_headers(resource="items", method="get"),
    )
    assert item_response.status_code == 200
    payload["items"] = [
        {"item_id": item_response.json()[0]["id"], "amount": 3}
    ]
    response = requests.post(
        f"{base_url}/api/v2/shipments",
        headers=_get_headers(user_headers, method="post"),
        json=payload,
    )
    assert response.status_code == 201
    created = _shipment_by_id(base_url, user_headers, payload["id"])
    assert created.status_code == 200
    assert created.json()["items"] == payload["items"]


# endregion

# region GET shipment id


def test_get_shipment_by_id_returns_200(base_url, user_headers):
    existing = _first_shipment(base_url, user_headers)
    response = _shipment_by_id(base_url, user_headers, existing["id"])
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, dict)
    assert body["id"] == existing["id"]


def test_get_shipment_by_id_matches_schema(base_url, user_headers):
    existing = _first_shipment(base_url, user_headers)
    response = _shipment_by_id(base_url, user_headers, existing["id"])
    assert response.status_code == 200
    body = response.json()
    Shipment.model_validate(body)
    assert body["id"] == existing["id"]


def test_get_shipment_by_id_nonexistent_returns_404(
    base_url,
    user_headers,
):
    response = _shipment_by_id(
        base_url,
        user_headers,
        999999999,
    )
    assert response.status_code == 404


def test_get_shipment_by_id_malformed_id_does_not_return_500(
    base_url, user_headers
):
    headers = _get_headers(user_headers)
    response = requests.get(
        f"{base_url}/api/v2/shipments/not-an-id", headers=headers
    )
    assert response.status_code != 500


def test_get_shipment_by_id_response_content_type_is_json(
    base_url, user_headers
):
    existing = _first_shipment(base_url, user_headers)
    response = _shipment_by_id(base_url, user_headers, existing["id"])
    assert response.status_code == 200
    assert response.headers.get(
        "Content-Type",
        "",
    ).startswith("application/json")


def test_get_shipment_by_id_requires_authentication(base_url):
    response = requests.get(f"{base_url}/api/v2/shipments/1")
    assert response.status_code == 401


def test_get_shipment_by_id_insufficient_permissions_return_403(
    base_url, user_headers
):
    response = _request_shipment(
        base_url,
        user_headers,
        method="get",
        path="/api/v2/shipments/1",
        allowed=False,
    )
    assert response.status_code == 403


def test_get_shipment_by_id_error_does_not_leak_internal_data(
    base_url,
    user_headers,
):
    headers = _get_headers(user_headers)
    response = requests.get(
        f"{base_url}/api/v2/shipments/999999999",
        headers=headers,
    )
    assert response.status_code == 404
    _error_text_does_not_leak(response)


# endregion


# region PUT shipment id
def test_put_shipment_requires_authentication(base_url):
    response = requests.put(
        f"{base_url}/api/v2/shipments/1",
        json={},
    )
    assert response.status_code == 401


def test_put_shipment_insufficient_permissions_returns_403(
    base_url, user_headers
):
    response = _request_shipment(
        base_url,
        user_headers,
        method="put",
        path="/api/v2/shipments/1",
        allowed=False,
        json={},
    )
    assert response.status_code == 403


def test_put_shipment_valid_payload_returns_200(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    existing = _first_shipment(base_url, user_headers)
    headers = _get_headers(user_headers, method="put")
    payload = {
        "id": existing["id"],
        "reference": existing["reference"],
        "order_id": existing["order_id"],
        "shipment_date": existing["shipment_date"],
        "shipment_type": existing["shipment_type"],
        "shipment_status": existing["shipment_status"],
        "carrier_name": existing["carrier_name"],
        "shipping_method": existing["shipping_method"],
        "payment_type": existing["payment_type"],
    }
    response = requests.put(
        f"{base_url}/api/v2/shipments/{existing['id']}",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 200


def test_put_shipment_nonexistent_id_returns_404(base_url, user_headers):
    headers = _get_headers(
        user_headers,
        method="put",
    )
    existing = _first_shipment(base_url, user_headers)
    missing_id = 999999999
    payload = {
        "id": missing_id,
        "reference": existing["reference"],
        "order_id": existing["order_id"],
        "shipment_date": existing["shipment_date"],
        "shipment_type": existing["shipment_type"],
        "shipment_status": existing["shipment_status"],
        "carrier_name": existing["carrier_name"],
        "shipping_method": existing["shipping_method"],
        "payment_type": existing["payment_type"],
    }

    response = requests.put(
        f"{base_url}/api/v2/shipments/{missing_id}",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 404


def test_put_shipment_invalid_id_does_not_return_500(base_url, user_headers):
    headers = _get_headers(
        user_headers,
        method="put",
    )
    response = requests.put(
        f"{base_url}/api/v2/shipments/not-an-id",
        headers=headers,
        json={},
    )
    assert response.status_code != 500


def test_put_shipment_rejects_invalid_field_value(
    base_url,
    user_headers,
    preserve_data_files,
):
    preserve_data_files("shipment.json")
    existing = _first_shipment(
        base_url,
        user_headers,
    )
    headers = _get_headers(
        user_headers,
        method="put",
    )
    payload = {
        "id": existing["id"],
        "reference": existing["reference"],
        "order_id": "not-an-int",
        "shipment_date": existing["shipment_date"],
        "shipment_type": existing["shipment_type"],
        "shipment_status": existing["shipment_status"],
        "carrier_name": existing["carrier_name"],
        "shipping_method": existing["shipping_method"],
        "payment_type": existing["payment_type"],
    }
    response = requests.put(
        f"{base_url}/api/v2/shipments/{existing['id']}",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (400, 422)


def test_put_shipment_rejects_invalid_foreign_key(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files("shipment.json")
    existing = _first_shipment(
        base_url,
        user_headers,
    )
    headers = _get_headers(
        user_headers,
        method="put",
    )
    payload = {
        "id": existing["id"],
        "reference": existing["reference"],
        "order_id": 9999999999,
        "shipment_date": existing["shipment_date"],
        "shipment_type": existing["shipment_type"],
        "shipment_status": existing["shipment_status"],
        "carrier_name": existing["carrier_name"],
        "shipping_method": existing["shipping_method"],
        "payment_type": existing["payment_type"],
    }
    response = requests.put(
        f"{base_url}/api/v2/shipments/{existing['id']}",
        headers=headers,
        json=payload,
    )
    assert response.status_code in (400, 404, 409, 422)


def test_put_shipment_with_items_returns_200(
    base_url, user_headers, preserve_data_files
):
    preserve_data_files(
        "shipment.json", "shipment_item.json", "inventory.json"
    )
    existing = _first_shipment(
        base_url,
        user_headers,
    )
    item_response = requests.get(
        f"{base_url}/api/v2/items",
        headers=user_headers(resource="items", method="get"),
    )
    assert item_response.status_code == 200
    payload = {
        "id": existing["id"],
        "reference": existing["reference"],
        "order_id": existing["order_id"],
        "shipment_date": existing["shipment_date"],
        "shipment_type": existing["shipment_type"],
        "shipment_status": existing["shipment_status"],
        "carrier_name": existing["carrier_name"],
        "shipping_method": existing["shipping_method"],
        "payment_type": existing["payment_type"],
        "items": [{"item_id": item_response.json()[0]["id"], "amount": 4}],
    }
    response = requests.put(
        f"{base_url}/api/v2/shipments/{existing['id']}",
        headers=_get_headers(user_headers, method="put"),
        json=payload,
    )
    assert response.status_code == 200
    updated = _shipment_by_id(base_url, user_headers, existing["id"])
    assert updated.status_code == 200
    assert updated.json()["items"] == payload["items"]


# endregion


# region DELETE shipment id
def test_delete_shipment_requires_authentication(base_url):
    response = requests.delete(
        f"{base_url}/api/v2/shipments/1",
        json={},
    )
    assert response.status_code == 401


def test_delete_shipment_insufficient_returns_403(base_url, user_headers):
    response = _request_shipment(
        base_url,
        user_headers,
        method="delete",
        path="/api/v2/shipments/1",
        allowed=False,
        json={},
    )
    assert response.status_code == 403


def test_delete_shipment_nonexistent_id_returns_404(
    base_url,
    user_headers,
):
    headers = _get_headers(user_headers, method="delete")
    response = requests.delete(
        f"{base_url}/api/v2/shipments/999999999",
        headers=headers,
    )
    assert response.status_code == 404


def test_delete_shipment_removes_resource(
    base_url,
    user_headers,
    preserve_data_files,
):
    preserve_data_files("shipment.json")
    existing = _first_shipment(
        base_url,
        user_headers,
    )
    headers = _get_headers(
        user_headers,
        method="delete",
    )
    response = requests.delete(
        f"{base_url}/api/v2/shipments/{existing['id']}", headers=headers
    )
    assert response.status_code in (200, 204)
    get_response = _shipment_by_id(
        base_url,
        user_headers,
        existing["id"],
    )
    assert get_response.status_code == 404


def test_delete_shipment_twice_returns_404(
    base_url,
    user_headers,
    preserve_data_files,
):
    preserve_data_files("shipment.json")
    existing = _first_shipment(
        base_url,
        user_headers,
    )
    headers = _get_headers(
        user_headers,
        method="delete",
    )
    first_response = requests.delete(
        f"{base_url}/api/v2/shipments/{existing['id']}",
        headers=headers,
    )
    assert first_response.status_code in (200, 204)
    second_response = requests.delete(
        f"{base_url}/api/v2/shipments/{existing['id']}",
        headers=headers,
    )
    assert second_response.status_code == 404


# endregion


# region GET shipment id orders
def test_get_shipment_orders_requires_authentication(base_url):
    response = requests.get(f"{base_url}/api/v2/shipments/1/orders")
    assert response.status_code == 401


def test_get_shipment_orders_insufficient_returns_403(base_url, user_headers):
    response = _request_shipment(
        base_url,
        user_headers,
        method="get",
        path="/api/v2/shipments/1/orders",
        allowed=False,
        json={},
    )
    assert response.status_code == 403


def test_get_shipment_order_nonexistent_parent_return_404(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="get", allowed=True)
    response = requests.get(
        f"{base_url}/api/v2/shipments/99999999/orders", headers=headers
    )
    assert response.status_code == 404


def test_get_shipment_orders_returns_json(
    base_url,
    user_headers,
):
    existing = _first_shipment(
        base_url,
        user_headers,
    )
    headers = _get_headers(user_headers)
    response = requests.get(
        f"{base_url}/api/v2/shipments/{existing['id']}/orders",
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert response.headers.get("Content-Type", "").startswith(
        "application/json"
    )


def test_get_shipment_orders_belongs_to_correct_parent(
    base_url,
    user_headers,
):
    existing = _first_shipment(
        base_url,
        user_headers,
    )
    headers = _get_headers(user_headers)
    response = requests.get(
        f"{base_url}/api/v2/shipments/{existing['id']}/orders",
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    for order in body:
        assert order["id"] == existing["order_id"]


# endregion


# region PUT shipment id orders
def test_put_shipment_orders_requires_authentication(base_url):
    response = requests.put(f"{base_url}/api/v2/shipments/1/orders")
    assert response.status_code == 401


def test_put_shipment_orders_insufficient_returns_403(base_url, user_headers):
    response = _request_shipment(
        base_url,
        user_headers,
        method="put",
        path="/api/v2/shipments/1/orders",
        allowed=False,
        json={},
    )
    assert response.status_code == 403


def test_put_shipment_order_nonexistent_parent_return_404(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="put", allowed=True)
    response = requests.put(
        f"{base_url}/api/v2/shipments/99999999/orders",
        headers=headers,
        json=[],
    )
    assert response.status_code == 404


# endregion


# region GET shipment id items
def test_get_shipment_items_requires_authentication(base_url):
    response = requests.get(f"{base_url}/api/v2/shipments/1/items")
    assert response.status_code == 401


def test_get_shipment_items_insufficient_returns_403(base_url, user_headers):
    response = _request_shipment(
        base_url,
        user_headers,
        method="get",
        path="/api/v2/shipments/1/items",
        allowed=False,
        json={},
    )
    assert response.status_code == 403


def test_get_shipment_items_nonexistent_parent_return_404(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="get", allowed=True)
    response = requests.get(
        f"{base_url}/api/v2/shipments/99999999/items", headers=headers
    )
    assert response.status_code == 404


def test_get_shipment_items_returns_json(
    base_url,
    user_headers,
):
    existing = _first_shipment(
        base_url,
        user_headers,
    )
    headers = _get_headers(user_headers)
    response = requests.get(
        f"{base_url}/api/v2/shipments/{existing['id']}/items",
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert response.headers.get(
        "Content-Type",
        "",
    ).startswith("application/json")


# endregion


# PUT shipment id items
def test_put_shipment_items_requires_authentication(base_url):
    response = requests.put(f"{base_url}/api/v2/shipments/1/items")
    assert response.status_code == 401


def test_put_shipment_items_insufficient_returns_403(base_url, user_headers):
    headers = _get_headers(
        user_headers,
        method="put",
        allowed=False,
    )
    response = requests.put(
        f"{base_url}/api/v2/shipments/1/items",
        headers=headers,
        json={},
    )
    assert response.status_code == 403


def test_put_shipment_items_nonexistent_parent_return_404(
    base_url, user_headers
):
    headers = _get_headers(user_headers, method="put", allowed=True)
    response = requests.put(
        f"{base_url}/api/v2/shipments/99999999/items",
        headers=headers,
        json=[],
    )
    assert response.status_code == 404


# endregion


# region Cross-cutting checks
def test_shipments_unauthorized_errors_have_consistent_format(
    base_url,
):
    get_response = requests.get(f"{base_url}/api/v2/shipments")
    post_response = requests.post(
        f"{base_url}/api/v2/shipments",
        json={},
    )
    put_response = requests.put(
        f"{base_url}/api/v2/shipments/1",
        json={},
    )
    delete_response = requests.delete(f"{base_url}/api/v2/shipments/1")

    assert get_response.status_code == 401
    assert post_response.status_code == 401
    assert put_response.status_code == 401
    assert delete_response.status_code == 401

    assert get_response.headers.get("Content-Type") is None
    assert post_response.headers.get("Content-Type") is None
    assert put_response.headers.get("Content-Type") is None
    assert delete_response.headers.get("Content-Type") is None


def test_shipments_404_error_does_not_leak_internal_data(
    base_url,
    user_headers,
):
    headers = _get_headers(user_headers)
    response = requests.get(
        f"{base_url}/api/v2/shipments/999999999",
        headers=headers,
    )
    assert response.status_code == 404
    _error_text_does_not_leak(response)


def test_shipments_malformed_id_error_does_not_leak_internal_data(
    base_url,
    user_headers,
):
    headers = _get_headers(user_headers)
    response = requests.get(
        f"{base_url}/api/v2/shipments/not-an-id",
        headers=headers,
    )
    assert response.status_code != 500
    _error_text_does_not_leak(response)


# endregion
