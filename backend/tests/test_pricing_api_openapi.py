"""OpenAPI coverage for Phase 4 pricing routes, headers and redaction.

The schema stays publicly readable (as in Sprint 1/2) and documents all
permission-gated endpoints without requiring authentication to fetch it.
"""

import pytest
import yaml

pytestmark = pytest.mark.django_db

PRICING_PREFIX = "/api/v1/pricing/"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}

EXPECTED_PATHS = {
    "/api/v1/pricing/quotes/": {"get"},
    "/api/v1/pricing/quotes/{id}/": {"get"},
    "/api/v1/pricing/quotes/{id}/accept/": {"post"},
    "/api/v1/pricing/quote-requests/": {"get", "post"},
    "/api/v1/pricing/quote-requests/{id}/": {"get"},
    "/api/v1/pricing/admin/service-codes/": {"get", "post"},
    "/api/v1/pricing/admin/service-codes/{id}/": {"get", "patch", "delete"},
    "/api/v1/pricing/admin/rules/": {"get", "post"},
    "/api/v1/pricing/admin/rules/{id}/": {"get", "patch", "delete"},
    "/api/v1/pricing/admin/versions/": {"get", "post"},
    "/api/v1/pricing/admin/versions/{id}/": {"get", "patch"},
    "/api/v1/pricing/admin/versions/{id}/publish/": {"post"},
    "/api/v1/pricing/admin/versions/{id}/retire/": {"post"},
    "/api/v1/pricing/admin/formulas/": {"get", "post"},
    "/api/v1/pricing/admin/formulas/{id}/": {"get", "patch", "delete"},
    "/api/v1/pricing/admin/components/": {"get", "post"},
    "/api/v1/pricing/admin/components/{id}/": {"get", "patch", "delete"},
    "/api/v1/pricing/admin/tiers/": {"get", "post"},
    "/api/v1/pricing/admin/tiers/{id}/": {"get", "patch", "delete"},
    "/api/v1/pricing/admin/discounts/": {"get", "post"},
    "/api/v1/pricing/admin/discounts/{id}/": {"get", "patch", "delete"},
    "/api/v1/pricing/admin/surcharges/": {"get", "post"},
    "/api/v1/pricing/admin/surcharges/{id}/": {"get", "patch", "delete"},
    "/api/v1/pricing/admin/conditions/": {"get", "post"},
    "/api/v1/pricing/admin/conditions/{id}/": {"get", "patch", "delete"},
    "/api/v1/pricing/admin/quotes/": {"get", "post"},
    "/api/v1/pricing/admin/quotes/{id}/": {"get"},
    "/api/v1/pricing/admin/quotes/{id}/accept/": {"post"},
    "/api/v1/pricing/admin/quotes/{id}/override/": {"post"},
    "/api/v1/pricing/admin/quote-requests/": {"get", "post"},
    "/api/v1/pricing/admin/quote-requests/{id}/": {"get"},
    "/api/v1/pricing/admin/quote-requests/{id}/reject/": {"post"},
    "/api/v1/pricing/admin/quote-requests/{id}/issue/": {"post"},
}

IDEMPOTENT_POSTS = {
    "/api/v1/pricing/quotes/{id}/accept/",
    "/api/v1/pricing/quote-requests/",
    "/api/v1/pricing/admin/quotes/",
    "/api/v1/pricing/admin/quotes/{id}/accept/",
    "/api/v1/pricing/admin/quotes/{id}/override/",
    "/api/v1/pricing/admin/quote-requests/",
    "/api/v1/pricing/admin/quote-requests/{id}/reject/",
    "/api/v1/pricing/admin/quote-requests/{id}/issue/",
}


def test_pricing_openapi_paths_headers_and_safe_schemas(api_client):
    response = api_client.get("/api/v1/schema/")
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    assert schema["openapi"].startswith("3.0")

    paths = schema["paths"]
    pricing_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(PRICING_PREFIX)
    }
    assert set(pricing_paths) == set(EXPECTED_PATHS)
    assert len(pricing_paths) == 33

    for path, expected_methods in EXPECTED_PATHS.items():
        operations = pricing_paths[path]
        actual_methods = {method for method in operations if method in HTTP_METHODS}
        assert actual_methods == expected_methods, path

    for path, operations in pricing_paths.items():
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
        for path, operations in pricing_paths.items()
        for method in HTTP_METHODS & set(operations)
        if any(
            parameter.get("in") == "header"
            and parameter.get("name") == "Idempotency-Key"
            for parameter in operations[method].get("parameters", [])
        )
    } == {(path, "post") for path in IDEMPOTENT_POSTS}

    schemas = schema["components"]["schemas"]

    override = schemas["ManualOverrideRequest"]
    assert set(override["properties"]) == {
        "new_grand_total_toman",
        "reason",
        "expected_snapshot_hash",
        "request_id",
    }
    assert set(override["required"]) == set(override["properties"])
    assert override["properties"]["new_grand_total_toman"]["type"] == "integer"
    assert override["properties"]["new_grand_total_toman"]["minimum"] == 0

    issue = schemas["StaffQuoteIssueRequest"]
    assert set(issue["properties"]) == {"customer", "items", "request_id"}
    assert {"customer", "items"} <= set(issue["required"])
    assert not (
        {
            "grand_total_toman",
            "subtotal_toman",
            "snapshot_hash",
            "snapshot",
            "line_total_toman",
            "customer_id",
        }
        & set(issue["properties"])
    )

    customer_request_create = schemas["CustomerQuoteRequestCreateRequest"]
    assert set(customer_request_create["properties"]) == {
        "design_mode",
        "design_brief",
        "design_file",
        "product",
        "service_code",
        "requested_attributes",
        "notes",
        "request_id",
    }
    assert "customer" not in customer_request_create["properties"]
    assert "multipart/form-data" in paths[PRICING_PREFIX + "quote-requests/"]["post"]["requestBody"]["content"]
    assert set(schemas["QuoteArtwork"]["properties"]) == {"mode", "brief", "filename", "size_bytes"}

    staff_request_create = schemas["StaffQuoteRequestCreateRequest"]
    assert set(staff_request_create["properties"]) == {
        "customer",
        "product",
        "service_code",
        "requested_attributes",
        "notes",
        "request_id",
    }
    assert "customer" in staff_request_create["required"]

    assert set(schemas["RequestIdRequest"]["properties"]) == {"request_id"}

    reject = schemas["StaffQuoteRequestRejectRequest"]
    assert set(reject["properties"]) == {"reason", "request_id"}
    assert reject["required"] == ["reason"]
    issue_request = schemas["StaffQuoteRequestIssueRequest"]
    assert set(issue_request["properties"]) == {
        "quantity",
        "decision_reason",
        "request_id",
    }

    customer_quote = schemas["CustomerQuoteDetail"]
    assert set(customer_quote["properties"]) == {
        "order_id",
        "artwork",
        "id",
        "quote_number",
        "status",
        "currency",
        "valid_from",
        "valid_until",
        "subtotal_toman",
        "adjustments_total_toman",
        "grand_total_toman",
        "accepted_at",
        "created_at",
        "items",
    }
    customer_line = schemas["CustomerQuoteLine"]
    assert set(customer_line["properties"]) == {
        "target_name",
        "line_number",
        "kind",
        "quantity",
        "components",
        "adjustments",
        "line_total_toman",
    }
    customer_request = schemas["CustomerQuoteRequest"]
    assert set(customer_request["properties"]) == {
        "artwork",
        "id",
        "status",
        "product_id",
        "service_code_id",
        "requested_attributes",
        "notes",
        "created_at",
        "updated_at",
        "reviewed_at",
        "resulting_quote_id",
    }

    for name in (
        "CustomerQuoteSummary",
        "CustomerQuoteDetail",
        "CustomerQuoteLine",
        "CustomerQuoteRequest",
    ):
        properties = set(schemas[name]["properties"])
        assert not (
            {
                "snapshot",
                "snapshot_hash",
                "internal_breakdown",
                "internal_notes",
                "attribute_schema_snapshot",
                "customer",
                "customer_id",
                "created_by",
                "created_by_id",
            }
            & properties
        ), name

    staff_quote = schemas["StaffQuoteDetail"]
    assert {
        "snapshot_hash",
        "minimum_floor_toman",
        "customer_id",
        "created_by_id",
        "accepted_by_id",
        "items",
        "adjustments",
    } <= set(staff_quote["properties"])
    assert not (
        {"snapshot", "internal_breakdown", "internal_notes"}
        & set(staff_quote["properties"])
    )
    staff_line = schemas["StaffQuoteLine"]
    assert "visible_breakdown" in staff_line["properties"]
    assert "internal_breakdown" not in staff_line["properties"]
    staff_adjustment = schemas["StaffQuoteAdjustment"]
    assert {
        "kind",
        "reason",
        "request_id",
        "expected_snapshot_hash",
        "before_total_toman",
        "after_total_toman",
    } <= set(staff_adjustment["properties"])
    staff_request = schemas["StaffQuoteRequest"]
    assert {
        "customer_id",
        "reviewer_id",
        "decision_reason",
        "resulting_quote_id",
    } <= set(staff_request["properties"])
    assert "attribute_schema_snapshot" not in staff_request["properties"]
