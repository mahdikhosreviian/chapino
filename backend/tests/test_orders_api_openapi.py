"""OpenAPI coverage for Sprint 4 order routes, headers and redaction."""

import pytest
import yaml

pytestmark = pytest.mark.django_db

ORDERS_PREFIX = "/api/v1/orders/"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}

EXPECTED_PATHS = {
    "/api/v1/orders/": {"get"},
    "/api/v1/orders/from-quote/": {"post"},
    "/api/v1/orders/{id}/": {"get"},
    "/api/v1/orders/{id}/cancellation-requests/": {"post"},
    "/api/v1/orders/{id}/cancellation-requests/{request_id}/withdraw/": {
        "post"
    },
    "/api/v1/orders/admin/": {"get"},
    "/api/v1/orders/admin/from-quote/": {"post"},
    "/api/v1/orders/admin/{id}/": {"get"},
    "/api/v1/orders/admin/{id}/transition/": {"post"},
    "/api/v1/orders/admin/{id}/revisions/": {"post"},
    "/api/v1/orders/admin/{id}/notes/": {"post"},
    "/api/v1/orders/admin/{order_id}/cancellation-requests/": {
        "get",
        "post",
    },
    "/api/v1/orders/admin/{id}/cancellation-requests/{request_id}/approve/": {
        "post"
    },
    "/api/v1/orders/admin/{id}/cancellation-requests/{request_id}/reject/": {
        "post"
    },
    "/api/v1/orders/admin/{id}/cancellation-requests/{request_id}/withdraw/": {
        "post"
    },
}

IDEMPOTENT_POSTS = {
    path
    for path, methods in EXPECTED_PATHS.items()
    if methods == {"post"}
    or (path.endswith("/cancellation-requests/") and "post" in methods)
}

FORBIDDEN_FIELDS = {
    "snapshot",
    "snapshot_hash",
    "internal_breakdown",
    "internal_notes",
    "attribute_schema_snapshot",
    "rate_formula_snapshot",
}


def test_orders_openapi_paths_headers_and_safe_schemas(api_client):
    response = api_client.get("/api/v1/schema/")
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    assert schema["openapi"].startswith("3.0")

    paths = schema["paths"]
    order_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(ORDERS_PREFIX)
    }
    assert set(order_paths) == set(EXPECTED_PATHS)
    assert len(order_paths) == 15
    assert not any(
        "reorder" in path or "guest" in path for path in order_paths
    )

    for path, expected_methods in EXPECTED_PATHS.items():
        operations = order_paths[path]
        actual_methods = {
            method for method in operations if method in HTTP_METHODS
        }
        assert actual_methods == expected_methods, path
        for method in actual_methods:
            assert operations[method].get("tags") == ["Orders"], (path, method)

    for path, operations in order_paths.items():
        for method in HTTP_METHODS & set(operations):
            parameters = operations[method].get("parameters", [])
            idempotency = [
                parameter
                for parameter in parameters
                if parameter.get("in") == "header"
                and parameter.get("name") == "Idempotency-Key"
            ]
            if method == "post" and path in IDEMPOTENT_POSTS:
                assert len(idempotency) == 1, (method, path)
                assert idempotency[0]["required"] is True
                assert idempotency[0]["schema"]["type"] == "string"
            else:
                assert idempotency == [], (method, path)

    assert {
        (path, method)
        for path, operations in order_paths.items()
        for method in HTTP_METHODS & set(operations)
        if any(
            parameter.get("in") == "header"
            and parameter.get("name") == "Idempotency-Key"
            for parameter in operations[method].get("parameters", [])
        )
    } == {(path, "post") for path in IDEMPOTENT_POSTS}

    schemas = schema["components"]["schemas"]

    customer_convert = schemas["CustomerOrderConvertRequest"]
    assert set(customer_convert["properties"]) == {
        "quote",
        "contact",
        "address_id",
        "request_id",
    }
    assert set(customer_convert["required"]) == {"quote"}

    staff_convert = schemas["StaffOrderConvertRequest"]
    assert set(staff_convert["properties"]) == {
        "quote",
        "channel",
        "fulfillment_mode",
        "contact",
        "address_id",
        "address",
        "request_id",
    }
    assert {"quote", "channel", "fulfillment_mode"} <= set(
        staff_convert["required"]
    )

    transition = schemas["OrderTransitionRequest"]
    assert set(transition["properties"]) == {
        "target_status",
        "expected_status",
        "expected_revision",
        "reason",
        "request_id",
    }
    assert set(transition["required"]) == {
        "target_status",
        "expected_status",
        "expected_revision",
        "reason",
    }

    revision = schemas["OrderRevisionCreateRequest"]
    assert set(revision["properties"]) == {
        "expected_revision",
        "change_reason",
        "new_quote",
        "fulfillment_mode",
        "contact",
        "address_id",
        "address",
        "request_id",
    }
    assert {"expected_revision", "change_reason"} <= set(
        revision["required"]
    )

    note = schemas["OrderNoteCreateRequest"]
    assert set(note["properties"]) == {"visibility", "body", "request_id"}
    assert set(note["required"]) == {"visibility", "body"}

    cancel_create = schemas["OrderCancellationRequestCreateRequest"]
    assert set(cancel_create["properties"]) == {"reason", "request_id"}
    assert set(cancel_create["required"]) == {"reason"}

    withdraw = schemas["OrderCancellationWithdrawRequest"]
    assert set(withdraw["properties"]) == {"reason", "request_id"}
    assert not withdraw.get("required")

    decision = schemas["OrderCancellationDecisionRequest"]
    assert set(decision["properties"]) == {"decision_reason", "request_id"}
    assert set(decision["required"]) == {"decision_reason"}

    for request_name in (
        "CustomerOrderConvertRequest",
        "StaffOrderConvertRequest",
        "OrderTransitionRequest",
        "OrderRevisionCreateRequest",
        "OrderNoteCreateRequest",
        "OrderCancellationRequestCreateRequest",
        "OrderCancellationWithdrawRequest",
        "OrderCancellationDecisionRequest",
    ):
        properties = set(schemas[request_name]["properties"])
        assert not (
            properties
            & {
                "status",
                "order_number",
                "subtotal_toman",
                "adjustments_total_toman",
                "grand_total_toman",
                "customer",
                "customer_id",
                "actor",
                "author",
                "reviewer",
                "previous_order_status",
                "revision_type",
                "snapshot",
                "snapshot_hash",
            }
        ), request_name
        assert not (properties & FORBIDDEN_FIELDS), request_name

    customer_detail = schemas["CustomerOrderDetail"]
    assert not (
        set(customer_detail["properties"])
        & {
            "customer_id",
            "customer_group_id",
            "created_by_id",
            "on_hold_at",
            "on_hold_by_id",
            "on_hold_reason",
            "cancelled_by_id",
            "revisions",
        }
    )
    assert "cancellation_requests" in customer_detail["properties"]

    staff_detail = schemas["StaffOrderDetail"]
    assert {"customer_id", "created_by_id", "revisions"} <= set(
        staff_detail["properties"]
    )
    assert not (set(staff_detail["properties"]) & FORBIDDEN_FIELDS)

    staff_revision = schemas["StaffOrderRevision"]
    assert not (set(staff_revision["properties"]) & FORBIDDEN_FIELDS)
    assert "snapshot" not in staff_revision["properties"]
    assert "snapshot_hash" not in staff_revision["properties"]

    customer_item = schemas["CustomerOrderItem"]
    assert not (
        set(customer_item["properties"])
        & {
            "currency",
            "selected_production_method_id",
            "attribute_values",
        }
    )
    staff_item = schemas["StaffOrderItem"]
    assert {
        "currency",
        "selected_production_method_id",
        "attribute_values",
    } <= set(staff_item["properties"])

    customer_note = schemas["CustomerOrderNote"]
    assert set(customer_note["properties"]) == {
        "id",
        "visibility",
        "body",
        "created_at",
    }
    staff_note = schemas["StaffOrderNote"]
    assert {"author_id", "request_id"} <= set(staff_note["properties"])

    customer_history = schemas["CustomerOrderStatusHistory"]
    assert not (
        set(customer_history["properties"])
        & {"actor_id", "system_actor", "request_id"}
    )
    staff_history = schemas["StaffOrderStatusHistory"]
    assert {"actor_id", "system_actor", "request_id"} <= set(
        staff_history["properties"]
    )

    customer_cancellation = schemas["CustomerCancellationRequest"]
    assert not (
        set(customer_cancellation["properties"])
        & {"requester_id", "initiated_by_staff", "request_id", "reviewer_id"}
    )
    staff_cancellation = schemas["StaffCancellationRequest"]
    assert {
        "requester_id",
        "initiated_by_staff",
        "request_id",
        "reviewer_id",
    } <= set(staff_cancellation["properties"])

    for name in (
        "CustomerOrderDetail",
        "StaffOrderDetail",
        "CustomerOrderSummary",
        "StaffOrderSummary",
        "StaffOrderRevision",
    ):
        assert not (set(schemas[name]["properties"]) & FORBIDDEN_FIELDS), name
