"""Phase 4 staff pricing operations API tests on PostgreSQL.

Covers staff quote issuing/acceptance, audited manual overrides, and quote
request submission/rejection/issuance including permissions, strict input
validation, redaction, idempotent replay/conflict and service error mapping.
"""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.pricing.models import (
    AdjustmentKind,
    PriceAdjustment,
    PriceQuote,
    PriceQuoteRequest,
    PricingIdempotencyRecord,
    QuoteRequestStatus,
    QuoteStatus,
)
from tests.catalog_helpers import make_product
from tests.pricing_api_helpers import (
    INTERNAL_LABEL,
    SECRET_MARKER,
    api_client_for,
    grant_all_pricing_permissions,
    make_pricing_staff,
    make_published_catalog,
    post_quote_issue,
    quote_issue_body,
)
from tests.pricing_helpers import (
    make_component,
    make_customer,
    make_quote,
    make_rule,
    make_service_code,
    make_version,
)
from tests.pricing_helpers import publish_version as publish_direct
from tests.utils import authenticate

pytestmark = pytest.mark.django_db

ADMIN = "/api/v1/pricing/admin/"
STAFF_QUOTES = f"{ADMIN}quotes/"
STAFF_REQUESTS = f"{ADMIN}quote-requests/"


def _assert_safe(response, *, echoed=()):
    text = response.content.decode()
    for token in echoed:
        text = text.replace(token, "")
    for forbidden in (
        SECRET_MARKER,
        INTERNAL_LABEL,
        "internal_breakdown",
        "internal_notes",
        '"snapshot"',
        "attribute_schema_snapshot",
        "Traceback",
        "duplicate key",
        "psycopg",
    ):
        assert forbidden not in text, forbidden
    assert SECRET_MARKER not in text


def _issue_quote(client, product, customer, *, key, request_id):
    response = post_quote_issue(
        client, product, customer, key=key, request_id=request_id
    )
    assert response.status_code == 201, response.content
    return response.json()


def _staff_request_body(
    customer,
    *,
    product=None,
    service_code=None,
    notes="synthetic staff request",
    request_id="req-staff-request",
):
    body = {
        "customer": str(customer.id),
        "requested_attributes": {},
        "notes": notes,
        "request_id": request_id,
    }
    if product is not None:
        body["product"] = str(product.id)
    if service_code is not None:
        body["service_code"] = str(service_code.id)
    return body


def _post_staff_request(client, body, *, key):
    return client.post(
        STAFF_REQUESTS,
        body,
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )


def test_staff_quote_issue_permissions_strict_validation_replay_and_redaction():
    product, rule, version = make_published_catalog()
    customer = make_customer()

    none_client = api_client_for(make_pricing_staff())
    viewer_client = api_client_for(make_pricing_staff("view_pricequote"))
    issuer = make_pricing_staff("add_pricequote")
    issuer_client = api_client_for(issuer)

    # Exact model permissions split reads from creates.
    for response in (
        none_client.get(STAFF_QUOTES),
        none_client.post(
            STAFF_QUOTES,
            quote_issue_body(product, customer),
            format="json",
            HTTP_IDEMPOTENCY_KEY="none-issue-key-1",
        ),
        post_quote_issue(
            viewer_client,
            product,
            customer,
            key="viewer-issue-key-1",
            request_id="req-viewer-denied",
        ),
        issuer_client.get(STAFF_QUOTES),
    ):
        assert response.status_code == 403, response.content
        assert response.json()["error"]["code"] == "permission_denied"
        _assert_safe(response)

    assert viewer_client.get(STAFF_QUOTES).status_code == 200

    body = quote_issue_body(product, customer, request_id="req-staff-issue-1")
    missing_key = issuer_client.post(STAFF_QUOTES, body, format="json")
    assert missing_key.status_code == 400
    assert missing_key.json()["error"]["code"] == "invalid_idempotency_key"
    short_key = issuer_client.post(
        STAFF_QUOTES,
        body,
        format="json",
        HTTP_IDEMPOTENCY_KEY="short",
    )
    assert short_key.status_code == 400
    assert short_key.json()["error"]["code"] == "invalid_idempotency_key"

    service_code = make_service_code()
    inactive_product = make_product(is_active=False)
    invalid_bodies = [
        (body | {"grand_total_toman": 1}, "tamper-total-key"),
        (body | {"snapshot_hash": "a" * 64}, "tamper-hash-key"),
        (body | {"internal_notes": "x"}, "tamper-note-key"),
        (
            body
            | {
                "items": [
                    body["items"][0] | {"line_total_toman": 1}
                ]
            },
            "tamper-line-key",
        ),
        (
            body
            | {
                "items": [
                    body["items"][0] | {"quantity": 1.5}
                ]
            },
            "float-qty-key",
        ),
        (
            body
            | {
                "items": [
                    body["items"][0] | {"quantity": True}
                ]
            },
            "bool-qty-key",
        ),
        (
            body
            | {
                "items": [
                    body["items"][0] | {"quantity": "0"}
                ]
            },
            "zero-qty-key",
        ),
        (
            body
            | {
                "items": [
                    body["items"][0]
                    | {"service_code": str(service_code.id)}
                ]
            },
            "both-targets-key",
        ),
        (
            body
            | {
                "items": [
                    {
                        "quantity": "1",
                        "attributes": {},
                    }
                ]
            },
            "no-target-key",
        ),
        (
            body
            | {
                "items": [
                    body["items"][0] | {"attributes": {"pages": 1.5}}
                ]
            },
            "float-attr-key",
        ),
        (body | {"items": []}, "empty-items-key"),
        ({k: v for k, v in body.items() if k != "items"}, "no-items-key"),
        ({k: v for k, v in body.items() if k != "customer"}, "no-customer-key"),
        (body | {"customer": "not-a-uuid"}, "bad-customer-key"),
        (body | {"customer": str(uuid4())}, "missing-customer-key"),
    ]
    for invalid, key in invalid_bodies:
        rejected = issuer_client.post(
            STAFF_QUOTES,
            invalid,
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )
        assert rejected.status_code == 400, (key, rejected.content)
        assert rejected.json()["error"]["code"] == "invalid", (
            key,
            rejected.content,
        )
        _assert_safe(rejected, echoed=("internal_notes",))

    inactive_body = quote_issue_body(
        inactive_product, customer, request_id="req-inactive-product"
    )
    inactive = issuer_client.post(
        STAFF_QUOTES,
        inactive_body,
        format="json",
        HTTP_IDEMPOTENCY_KEY="inactive-product-key",
    )
    assert inactive.status_code == 400
    assert inactive.json()["error"]["code"] == "invalid_pricing_target"

    no_rule_product = make_product()
    no_rule = post_quote_issue(
        issuer_client,
        no_rule_product,
        customer,
        key="no-rule-quote-key",
        request_id="req-no-rule",
    )
    assert no_rule.status_code == 409
    assert no_rule.json()["error"]["code"] == "pricing_rule_not_found"
    _assert_safe(no_rule)
    assert PriceQuote.objects.count() == 0

    created = post_quote_issue(
        issuer_client,
        product,
        customer,
        key="staff-issue-key-1",
        request_id="req-staff-issue-1",
    )
    assert created.status_code == 201, created.content
    created_body = created.json()
    quote_id = created_body["id"]
    assert created_body["customer_id"] == str(customer.id)
    assert created_body["status"] == QuoteStatus.ISSUED
    assert created_body["subtotal_toman"] == 1300
    assert created_body["adjustments_total_toman"] == 0
    assert created_body["grand_total_toman"] == 1300
    assert created_body["minimum_floor_toman"] == 800
    assert created_body["created_by_id"] == str(issuer.id)
    assert created_body["accepted_by_id"] is None
    assert created_body["supersedes_id"] is None
    assert len(created_body["snapshot_hash"]) == 64
    item = created_body["items"][0]
    assert item["item_kind"] == "product"
    assert item["product_id"] == str(product.id)
    assert item["service_code_id"] is None
    assert item["line_total_toman"] == 1300
    assert item["visible_breakdown"] == {
        "components": [
            {"label": "Visible design", "amount_toman": 50},
        ],
        "adjustments": [],
    }
    assert item["applied_rule_versions"] == [
        {
            "version_id": str(version.id),
            "version_number": 1,
            "rule_code": rule.code,
        }
    ]
    _assert_safe(created)
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.issued",
            entity_type="PriceQuote",
            entity_id=quote_id,
            actor_id=issuer.id,
            request_id="req-staff-issue-1",
        ).count()
        == 1
    )

    replay = post_quote_issue(
        issuer_client,
        product,
        customer,
        key="staff-issue-key-1",
        request_id="req-staff-issue-1",
    )
    assert replay.status_code == 201, replay.content
    assert replay.json()["id"] == quote_id
    assert PriceQuote.objects.count() == 1
    assert (
        PricingIdempotencyRecord.objects.filter(
            actor_scope=f"user:{issuer.id}",
            operation="quote.create",
            idempotency_key="staff-issue-key-1",
            result_id=quote_id,
        ).count()
        == 1
    )
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.issued", entity_id=quote_id
        ).count()
        == 1
    )

    conflict = post_quote_issue(
        issuer_client,
        product,
        customer,
        key="staff-issue-key-1",
        request_id="req-staff-issue-1",
        quantity="2",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    assert PriceQuote.objects.count() == 1
    _assert_safe(conflict)

    # The same key is scoped per actor; another issuer gets a separate quote.
    second_issuer = make_pricing_staff("add_pricequote")
    second = post_quote_issue(
        api_client_for(second_issuer),
        product,
        customer,
        key="staff-issue-key-1",
        request_id="req-staff-issue-1",
    )
    assert second.status_code == 201, second.content
    assert second.json()["id"] != quote_id
    assert PriceQuote.objects.count() == 2
    assert (
        AuditLog.objects.filter(action="pricing.quote.issued").count() == 2
    )

    listing = viewer_client.get(STAFF_QUOTES)
    assert listing.status_code == 200
    listing_body = listing.json()
    assert listing_body["count"] == 2
    assert {row["id"] for row in listing_body["results"]} == {
        quote_id,
        second.json()["id"],
    }
    assert all(
        "snapshot_hash" not in row for row in listing_body["results"]
    )
    _assert_safe(listing)

    detail = viewer_client.get(
        f"{STAFF_QUOTES}{quote_id}/?include_internal=true&debug=1"
    )
    assert detail.status_code == 200
    assert detail.json()["id"] == quote_id
    _assert_safe(detail)

    filtered = viewer_client.get(
        f"{STAFF_QUOTES}?customer={customer.id}&status=issued"
    )
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 2
    assert (
        viewer_client.get(f"{STAFF_QUOTES}?status=accepted")
        .json()["count"]
        == 0
    )

    missing = viewer_client.get(f"{STAFF_QUOTES}{uuid4()}/")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert (
        viewer_client.get(f"{STAFF_QUOTES}not-a-uuid/").status_code == 404
    )
    _assert_safe(missing)


def test_staff_quote_accept_permissions_replay_conflicts_and_lifecycle_errors():
    product, _rule, _version = make_published_catalog()
    customer = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    issuer_client = api_client_for(issuer)
    issued = _issue_quote(
        issuer_client,
        product,
        customer,
        key="staff-accept-issue-key-1",
        request_id="req-staff-accept-issue",
    )
    quote_id = issued["id"]
    accept_url = f"{STAFF_QUOTES}{quote_id}/accept/"

    denied_staff = make_pricing_staff(
        "manual_override_pricequote", "view_pricequote"
    )
    denied = api_client_for(denied_staff).post(
        accept_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-accept-denied-key",
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"

    acceptor = make_pricing_staff("change_pricequote")
    acceptor_client = api_client_for(acceptor)

    missing_header = acceptor_client.post(accept_url, {}, format="json")
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"
    short_key = acceptor_client.post(
        accept_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="short",
    )
    assert short_key.status_code == 400
    assert short_key.json()["error"]["code"] == "invalid_idempotency_key"

    tampered = acceptor_client.post(
        accept_url,
        {"request_id": "req-accept-tamper", "grand_total_toman": 1},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-accept-tamper-key",
    )
    assert tampered.status_code == 400
    assert tampered.json()["error"]["code"] == "invalid"
    assert "grand_total_toman" in tampered.json()["error"]["details"]
    assert PriceQuote.objects.get(pk=quote_id).status == QuoteStatus.ISSUED

    for payload, key in (
        ({"request_id": "x" * 65}, "long-accept-request-key"),
        ({"unknown": "x"}, "unknown-accept-field-key"),
    ):
        rejected = acceptor_client.post(
            accept_url,
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )
        assert rejected.status_code == 400
        assert rejected.json()["error"]["code"] == "invalid"

    missing_quote = acceptor_client.post(
        f"{STAFF_QUOTES}{uuid4()}/accept/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="missing-accept-quote-key",
    )
    assert missing_quote.status_code == 404
    assert missing_quote.json()["error"]["code"] == "not_found"
    assert (
        acceptor_client.post(
            f"{STAFF_QUOTES}not-a-uuid/accept/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="malformed-accept-key",
        ).status_code
        == 404
    )

    accepted = acceptor_client.post(
        accept_url,
        {"request_id": "req-staff-accept-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-accept-key-01",
    )
    assert accepted.status_code == 200, accepted.content
    accepted_body = accepted.json()
    assert accepted_body["id"] == quote_id
    assert accepted_body["status"] == QuoteStatus.ACCEPTED
    assert accepted_body["accepted_by_id"] == str(acceptor.id)
    assert accepted_body["accepted_at"] is not None
    _assert_safe(accepted)

    quote = PriceQuote.objects.get(pk=quote_id)
    assert quote.status == QuoteStatus.ACCEPTED
    assert quote.accepted_by_id == acceptor.id
    assert quote.accepted_at is not None
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.accepted",
            entity_id=quote_id,
            actor_id=acceptor.id,
            request_id="req-staff-accept-1",
        ).count()
        == 1
    )

    replay = acceptor_client.post(
        accept_url,
        {"request_id": "req-staff-accept-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-accept-key-01",
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == quote_id
    assert replay.json()["status"] == QuoteStatus.ACCEPTED
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.accepted", entity_id=quote_id
        ).count()
        == 1
    )
    assert (
        PricingIdempotencyRecord.objects.filter(
            operation="quote.accept",
            idempotency_key="staff-accept-key-01",
        ).count()
        == 1
    )

    conflict = acceptor_client.post(
        accept_url,
        {"request_id": "req-staff-accept-different"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-accept-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    already = acceptor_client.post(
        accept_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-accept-key-02",
    )
    assert already.status_code == 409
    assert already.json()["error"]["code"] == "quote_not_acceptable"

    expired_issue = _issue_quote(
        issuer_client,
        product,
        customer,
        key="staff-accept-expired-issue-key",
        request_id="req-staff-accept-expired",
    )
    with patch(
        "apps.pricing.services.database_now",
        return_value=timezone.now() + timedelta(days=2),
    ):
        expired = acceptor_client.post(
            f"{STAFF_QUOTES}{expired_issue['id']}/accept/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="staff-accept-expired-key",
        )
    assert expired.status_code == 409
    assert expired.json()["error"]["code"] == "quote_expired"
    assert (
        PriceQuote.objects.get(pk=expired_issue["id"]).status
        == QuoteStatus.ISSUED
    )

    now = timezone.now()
    cancelled_quote = make_quote(
        customer,
        actor=issuer,
        status=QuoteStatus.CANCELLED,
        valid_from=now - timedelta(hours=1),
        valid_until=now + timedelta(hours=23),
        cancelled_at=now - timedelta(minutes=30),
        cancelled_by=issuer,
    )
    cancelled = acceptor_client.post(
        f"{STAFF_QUOTES}{cancelled_quote.id}/accept/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-accept-cancelled-key",
    )
    assert cancelled.status_code == 409
    assert cancelled.json()["error"]["code"] == "quote_not_acceptable"


def test_staff_manual_override_validation_floor_replay_supersession_and_audit():
    product, _rule, _version = make_published_catalog()
    customer = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    issuer_client = api_client_for(issuer)
    issued = _issue_quote(
        issuer_client,
        product,
        customer,
        key="staff-override-issue-key-1",
        request_id="req-staff-override-issue",
    )
    quote_id = issued["id"]
    source_hash = issued["snapshot_hash"]
    assert issued["minimum_floor_toman"] == 800
    override_url = f"{STAFF_QUOTES}{quote_id}/override/"

    base_payload = {
        "new_grand_total_toman": 1500,
        "reason": "owner-approved synthetic adjustment",
        "expected_snapshot_hash": source_hash,
        "request_id": "req-staff-override-1",
    }

    # change_pricequote alone cannot override; the override permission is exact.
    change_only = api_client_for(make_pricing_staff("change_pricequote"))
    denied = change_only.post(
        override_url,
        base_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-override-denied-key",
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"

    overrider = make_pricing_staff("manual_override_pricequote")
    overrider_client = api_client_for(overrider)

    missing_header = overrider_client.post(
        override_url, base_payload, format="json"
    )
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"
    short_key = overrider_client.post(
        override_url,
        base_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="short",
    )
    assert short_key.status_code == 400
    assert short_key.json()["error"]["code"] == "invalid_idempotency_key"

    invalid_payloads = [
        {k: v for k, v in base_payload.items() if k != "request_id"},
        base_payload | {"request_id": ""},
        base_payload | {"request_id": "   "},
        base_payload | {"reason": ""},
        base_payload | {"reason": "   "},
        {k: v for k, v in base_payload.items() if k != "reason"},
        base_payload | {"expected_snapshot_hash": "abc"},
        base_payload | {"new_grand_total_toman": 1500.5},
        base_payload | {"new_grand_total_toman": True},
        base_payload | {"new_grand_total_toman": -1},
        base_payload | {"unknown": "x"},
        base_payload | {"snapshot_hash": source_hash},
        base_payload | {"minimum_floor_toman": 0},
    ]
    for index, invalid in enumerate(invalid_payloads):
        rejected = overrider_client.post(
            override_url,
            invalid,
            format="json",
            HTTP_IDEMPOTENCY_KEY=f"staff-override-invalid-{index}",
        )
        assert rejected.status_code == 400, (index, rejected.content)
        assert rejected.json()["error"]["code"] == "invalid", (
            index,
            rejected.content,
        )
        _assert_safe(rejected)
    assert PriceQuote.objects.count() == 1
    assert not PriceAdjustment.objects.filter(
        quote_id=quote_id, kind=AdjustmentKind.MANUAL_OVERRIDE
    ).exists()

    mismatch = overrider_client.post(
        override_url,
        base_payload | {"expected_snapshot_hash": "b" * 64},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-override-mismatch-key",
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "override_snapshot_mismatch"
    assert PriceQuote.objects.get(pk=quote_id).status == QuoteStatus.ISSUED

    below_floor = overrider_client.post(
        override_url,
        base_payload
        | {
            "new_grand_total_toman": 799,
            "request_id": "req-staff-override-below",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-override-below-key",
    )
    assert below_floor.status_code == 409
    assert below_floor.json()["error"]["code"] == "override_below_minimum"
    assert PriceQuote.objects.count() == 1
    assert PriceQuote.objects.get(pk=quote_id).status == QuoteStatus.ISSUED

    unchanged = overrider_client.post(
        override_url,
        base_payload
        | {
            "new_grand_total_toman": 1300,
            "request_id": "req-staff-override-same",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-override-same-key",
    )
    assert unchanged.status_code == 400
    assert unchanged.json()["error"]["code"] == "invalid_pricing_input"

    missing_quote = overrider_client.post(
        f"{STAFF_QUOTES}{uuid4()}/override/",
        base_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-override-missing-key",
    )
    assert missing_quote.status_code == 404
    assert missing_quote.json()["error"]["code"] == "not_found"
    assert (
        overrider_client.post(
            f"{STAFF_QUOTES}not-a-uuid/override/",
            base_payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="staff-override-malformed-key",
        ).status_code
        == 404
    )

    # Expired quotes cannot be overridden even with a valid snapshot hash.
    with patch(
        "apps.pricing.services.database_now",
        return_value=timezone.now() + timedelta(days=2),
    ):
        expired = overrider_client.post(
            override_url,
            base_payload
            | {
                "reason": "expired synthetic override",
                "request_id": "req-staff-override-expired",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="staff-override-expired-key",
        )
    assert expired.status_code == 409
    assert expired.json()["error"]["code"] == "quote_expired"
    assert PriceQuote.objects.get(pk=quote_id).status == QuoteStatus.ISSUED
    assert PriceQuote.objects.count() == 1

    success = overrider_client.post(
        override_url,
        base_payload | {"reason": "  owner-approved synthetic adjustment  "},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-override-success-key-01",
    )
    assert success.status_code == 200, success.content
    success_body = success.json()
    new_quote_id = success_body["id"]
    assert new_quote_id != quote_id
    assert success_body["supersedes_id"] == quote_id
    assert success_body["status"] == QuoteStatus.ISSUED
    assert success_body["subtotal_toman"] == 1300
    assert success_body["adjustments_total_toman"] == 200
    assert success_body["grand_total_toman"] == 1500
    assert success_body["minimum_floor_toman"] == 800
    assert success_body["customer_id"] == str(customer.id)
    assert success_body["created_by_id"] == str(overrider.id)
    assert success_body["snapshot_hash"] != source_hash
    assert success_body["items"][0]["visible_breakdown"] == {
        "components": [
            {"label": "Visible design", "amount_toman": 50},
        ],
        "adjustments": [],
    }
    manual = [
        entry
        for entry in success_body["adjustments"]
        if entry["kind"] == AdjustmentKind.MANUAL_OVERRIDE
    ]
    assert len(manual) == 1
    adjustment = manual[0]
    assert adjustment["item_line_number"] is None
    assert adjustment["actor_id"] == str(overrider.id)
    assert adjustment["request_id"] == "req-staff-override-1"
    assert adjustment["reason"] == "owner-approved synthetic adjustment"
    assert adjustment["amount_toman"] == 200
    assert adjustment["before_total_toman"] == 1300
    assert adjustment["after_total_toman"] == 1500
    assert adjustment["expected_snapshot_hash"] == source_hash
    _assert_safe(success)

    source = PriceQuote.objects.get(pk=quote_id)
    assert source.status == QuoteStatus.SUPERSEDED
    new_quote = PriceQuote.objects.get(pk=new_quote_id)
    assert new_quote.supersedes_id == source.id
    assert new_quote.grand_total_toman == 1500
    assert new_quote.adjustments_total_toman == 200
    assert PriceQuote.objects.count() == 2
    assert (
        PriceAdjustment.objects.filter(
            quote=new_quote, kind=AdjustmentKind.MANUAL_OVERRIDE
        ).count()
        == 1
    )
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.overridden",
            entity_type="PriceQuote",
            entity_id=new_quote_id,
            actor_id=overrider.id,
            reason="owner-approved synthetic adjustment",
            request_id="req-staff-override-1",
        ).count()
        == 1
    )
    assert (
        PricingIdempotencyRecord.objects.filter(
            operation="quote.override",
            idempotency_key="staff-override-success-key-01",
            result_id=new_quote_id,
        ).count()
        == 1
    )

    replay = overrider_client.post(
        override_url,
        base_payload | {"reason": "  owner-approved synthetic adjustment  "},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-override-success-key-01",
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == new_quote_id
    assert PriceQuote.objects.count() == 2
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.overridden", entity_id=new_quote_id
        ).count()
        == 1
    )
    assert (
        PriceAdjustment.objects.filter(
            kind=AdjustmentKind.MANUAL_OVERRIDE
        ).count()
        == 1
    )

    conflict = overrider_client.post(
        override_url,
        base_payload | {"reason": "different synthetic reason"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-override-success-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    assert PriceQuote.objects.count() == 2

    superseded = overrider_client.post(
        override_url,
        base_payload | {"request_id": "req-staff-override-old"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-override-old-key-02",
    )
    assert superseded.status_code == 409
    assert superseded.json()["error"]["code"] == "quote_not_acceptable"

    # Repeating the override on the new revision creates another audited revision.
    chained = overrider_client.post(
        f"{STAFF_QUOTES}{new_quote_id}/override/",
        {
            "new_grand_total_toman": 1600,
            "reason": "second synthetic revision",
            "expected_snapshot_hash": success_body["snapshot_hash"],
            "request_id": "req-staff-override-2",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-override-success-key-02",
    )
    assert chained.status_code == 200, chained.content
    chained_body = chained.json()
    assert chained_body["id"] != new_quote_id
    assert chained_body["supersedes_id"] == new_quote_id
    assert chained_body["subtotal_toman"] == 1300
    assert chained_body["adjustments_total_toman"] == 300
    assert chained_body["grand_total_toman"] == 1600
    assert len(chained_body["adjustments"]) == 2
    assert PriceQuote.objects.count() == 3
    assert (
        AuditLog.objects.filter(action="pricing.quote.overridden").count()
        == 2
    )
    _assert_safe(chained)


def test_staff_quote_request_submission_permissions_validation_replay_and_redaction():
    product, _rule, _version = make_published_catalog()
    service_code = make_service_code()
    inactive_service = make_service_code(is_active=False)
    inactive_product = make_product(is_active=False)
    customer = make_customer()

    none_client = api_client_for(make_pricing_staff())
    viewer_client = api_client_for(
        make_pricing_staff("view_pricequoterequest")
    )
    request_changer_client = api_client_for(
        make_pricing_staff(
            "change_pricequoterequest", "view_pricequoterequest"
        )
    )
    submitter = make_pricing_staff("change_pricequote")
    submitter_client = api_client_for(submitter)

    # Submission requires pricing.change_pricequote, not the model change/
    # view permissions of the quote-request row itself.
    assert none_client.get(STAFF_REQUESTS).status_code == 403
    assert viewer_client.get(STAFF_REQUESTS).status_code == 200
    assert request_changer_client.get(STAFF_REQUESTS).status_code == 200
    assert submitter_client.get(STAFF_REQUESTS).status_code == 403

    body = _staff_request_body(
        customer,
        product=product,
        request_id="req-staff-request-1",
    )
    for client in (none_client, viewer_client, request_changer_client):
        denied = _post_staff_request(client, body, key="staff-request-denied-1")
        assert denied.status_code == 403, denied.content
        assert denied.json()["error"]["code"] == "permission_denied"

    missing_header = submitter_client.post(
        STAFF_REQUESTS, body, format="json"
    )
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"
    short_key = submitter_client.post(
        STAFF_REQUESTS,
        body,
        format="json",
        HTTP_IDEMPOTENCY_KEY="short",
    )
    assert short_key.status_code == 400
    assert short_key.json()["error"]["code"] == "invalid_idempotency_key"

    invalid_cases = [
        (body | {"status": "submitted"}, "invalid"),
        (body | {"reviewer": str(submitter.id)}, "invalid"),
        (body | {"decision_reason": "x"}, "invalid"),
        (body | {"resulting_quote": str(uuid4())}, "invalid"),
        ({k: v for k, v in body.items() if k != "customer"}, "invalid"),
        (body | {"customer": "not-a-uuid"}, "invalid"),
        (body | {"customer": str(uuid4())}, "invalid"),
        (
            {k: v for k, v in body.items() if k != "product"},
            "invalid",
        ),
        (
            body | {"service_code": str(service_code.id)},
            "invalid",
        ),
        (body | {"product": str(inactive_product.id)}, "invalid_pricing_target"),
        (
            _staff_request_body(
                customer,
                service_code=inactive_service,
                request_id="req-inactive-service",
            ),
            "invalid",
        ),
        (body | {"requested_attributes": {"pages": 1.5}}, "invalid"),
        (body | {"requested_attributes": ["x"]}, "invalid"),
        (
            body | {"requested_attributes": {"unknown": 1}},
            "pricing_input_mismatch",
        ),
        (body | {"notes": "x" * 2001}, "invalid"),
        (body | {"request_id": "r" * 65}, "invalid"),
        (
            _staff_request_body(
                customer,
                service_code=service_code,
                request_id="req-service-attributes",
            )
            | {"requested_attributes": {"pages": 5}},
            "pricing_input_mismatch",
        ),
    ]
    for index, (payload, code) in enumerate(invalid_cases):
        rejected = _post_staff_request(
            submitter_client, payload, key=f"staff-request-invalid-{index}"
        )
        assert rejected.status_code == 400, (index, rejected.content)
        assert rejected.json()["error"]["code"] == code, (
            index,
            rejected.content,
        )
        _assert_safe(rejected)
    assert PriceQuoteRequest.objects.count() == 0

    created = _post_staff_request(
        submitter_client, body, key="staff-request-key-1"
    )
    assert created.status_code == 201, created.content
    created_body = created.json()
    request_id = created_body["id"]
    assert created_body["customer_id"] == str(customer.id)
    assert created_body["status"] == QuoteRequestStatus.SUBMITTED
    assert created_body["product_id"] == str(product.id)
    assert created_body["service_code_id"] is None
    assert created_body["requested_attributes"] == {}
    assert created_body["notes"] == "synthetic staff request"
    assert created_body["reviewer_id"] is None
    assert created_body["reviewed_at"] is None
    assert created_body["decision_reason"] == ""
    assert created_body["resulting_quote_id"] is None
    assert "attribute_schema_snapshot" not in created_body
    _assert_safe(created)

    stored = PriceQuoteRequest.objects.get(pk=request_id)
    assert stored.customer_id == customer.id
    assert stored.product_id == product.id
    assert stored.status == QuoteRequestStatus.SUBMITTED
    assert (
        AuditLog.objects.filter(
            action="pricing.quote_request.submitted",
            entity_type="PriceQuoteRequest",
            entity_id=request_id,
            actor_id=submitter.id,
            request_id="req-staff-request-1",
        ).count()
        == 1
    )

    replay = _post_staff_request(
        submitter_client, body, key="staff-request-key-1"
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == request_id
    assert PriceQuoteRequest.objects.count() == 1
    assert (
        AuditLog.objects.filter(
            action="pricing.quote_request.submitted",
            entity_id=request_id,
        ).count()
        == 1
    )
    assert (
        PricingIdempotencyRecord.objects.filter(
            actor_scope=f"user:{submitter.id}",
            operation="quote_request.submit",
            idempotency_key="staff-request-key-1",
            result_id=request_id,
        ).count()
        == 1
    )

    conflict = _post_staff_request(
        submitter_client,
        body | {"notes": "changed synthetic request"},
        key="staff-request-key-1",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    assert PriceQuoteRequest.objects.count() == 1

    service_created = _post_staff_request(
        submitter_client,
        _staff_request_body(
            customer,
            service_code=service_code,
            request_id="req-staff-service-request",
        ),
        key="staff-request-key-2",
    )
    assert service_created.status_code == 201, service_created.content
    service_body = service_created.json()
    assert service_body["service_code_id"] == str(service_code.id)
    assert service_body["product_id"] is None
    assert PriceQuoteRequest.objects.count() == 2
    _assert_safe(service_created)

    listing = viewer_client.get(STAFF_REQUESTS)
    assert listing.status_code == 200
    listing_body = listing.json()
    assert listing_body["count"] == 2
    assert {row["id"] for row in listing_body["results"]} == {
        request_id,
        service_body["id"],
    }
    assert all("customer_id" in row for row in listing_body["results"])
    _assert_safe(listing)

    filtered = viewer_client.get(
        f"{STAFF_REQUESTS}?customer={customer.id}&status=submitted"
    )
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 2
    assert viewer_client.get(f"{STAFF_REQUESTS}?status=rejected").json()[
        "count"
    ] == 0

    detail = viewer_client.get(
        f"{STAFF_REQUESTS}{request_id}/?include_internal=true"
    )
    assert detail.status_code == 200
    assert detail.json()["id"] == request_id
    assert "attribute_schema_snapshot" not in detail.json()
    _assert_safe(detail)

    missing = viewer_client.get(f"{STAFF_REQUESTS}{uuid4()}/")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert (
        viewer_client.get(f"{STAFF_REQUESTS}not-a-uuid/").status_code == 404
    )
    _assert_safe(missing)


def test_staff_quote_request_reject_and_issue_permissions_idempotency_and_redaction():
    product, _rule, _version = make_published_catalog()
    service_code = make_service_code()
    service_rule = make_rule(service_code=service_code)
    service_version = make_version(
        service_rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=400,
    )
    make_component(
        service_version,
        "service-fee",
        pricing_basis="fixed",
        rate_amount=Decimal("100"),
    )
    publish_direct(service_version)
    customer = make_customer()

    submitter_client = api_client_for(
        make_pricing_staff("change_pricequote")
    )

    def submit_request(*, key, request_id, product_id=None, service_code_id=None):
        payload = {
            "customer": str(customer.id),
            "requested_attributes": {},
            "request_id": request_id,
        }
        if product_id is not None:
            payload["product"] = str(product_id)
        if service_code_id is not None:
            payload["service_code"] = str(service_code_id)
        response = _post_staff_request(
            submitter_client, payload, key=key
        )
        assert response.status_code == 201, response.content
        return response.json()

    reject_request = submit_request(
        key="submit-for-reject-key",
        request_id="req-reject-submit",
        product_id=product.id,
    )
    issue_request = submit_request(
        key="submit-for-issue-key",
        request_id="req-issue-submit",
        product_id=product.id,
    )
    service_request = submit_request(
        key="submit-for-service-key",
        request_id="req-service-issue-submit",
        service_code_id=service_code.id,
    )

    change_quote_client = api_client_for(
        make_pricing_staff("change_pricequote")
    )
    viewer_client = api_client_for(
        make_pricing_staff("view_pricequoterequest")
    )
    none_client = api_client_for(make_pricing_staff())
    reviewer = make_pricing_staff("change_pricequoterequest")
    reviewer_client = api_client_for(reviewer)

    reject_url = f"{STAFF_REQUESTS}{reject_request['id']}/reject/"
    issue_url = f"{STAFF_REQUESTS}{issue_request['id']}/issue/"

    for client in (change_quote_client, viewer_client, none_client):
        denied_reject = client.post(
            reject_url,
            {"reason": "synthetic rejection"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="denied-reject-key",
        )
        assert denied_reject.status_code == 403, denied_reject.content
        assert denied_reject.json()["error"]["code"] == "permission_denied"
        denied_issue = client.post(
            issue_url,
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="denied-issue-key",
        )
        assert denied_issue.status_code == 403, denied_issue.content
        assert denied_issue.json()["error"]["code"] == "permission_denied"

    for url, payload in (
        (reject_url, {"reason": "synthetic rejection"}),
        (issue_url, {}),
    ):
        missing_header = reviewer_client.post(url, payload, format="json")
        assert missing_header.status_code == 400
        assert (
            missing_header.json()["error"]["code"]
            == "invalid_idempotency_key"
        )
        short_key = reviewer_client.post(
            url,
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="short",
        )
        assert short_key.status_code == 400
        assert short_key.json()["error"]["code"] == "invalid_idempotency_key"

    for index, payload in enumerate(
        (
            {},
            {"reason": ""},
            {"reason": "   "},
            {"reason": "x" * 2001},
            {"reason": "synthetic", "unknown": "x"},
        )
    ):
        rejected = reviewer_client.post(
            reject_url,
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY=f"staff-reject-invalid-{index}",
        )
        assert rejected.status_code == 400, (index, rejected.content)
        assert rejected.json()["error"]["code"] == "invalid"
        _assert_safe(rejected)

    missing_reject = reviewer_client.post(
        f"{STAFF_REQUESTS}{uuid4()}/reject/",
        {"reason": "synthetic rejection"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-reject-missing-key",
    )
    assert missing_reject.status_code == 404
    assert missing_reject.json()["error"]["code"] == "not_found"

    rejected = reviewer_client.post(
        reject_url,
        {
            "reason": "  synthetic rejection reason  ",
            "request_id": "req-reject-decision",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-reject-key-01",
    )
    assert rejected.status_code == 200, rejected.content
    rejected_body = rejected.json()
    assert rejected_body["id"] == reject_request["id"]
    assert rejected_body["status"] == QuoteRequestStatus.REJECTED
    assert rejected_body["reviewer_id"] == str(reviewer.id)
    assert rejected_body["reviewed_at"] is not None
    assert rejected_body["decision_reason"] == "synthetic rejection reason"
    assert rejected_body["resulting_quote_id"] is None
    _assert_safe(rejected)

    stored_reject = PriceQuoteRequest.objects.get(pk=reject_request["id"])
    assert stored_reject.status == QuoteRequestStatus.REJECTED
    assert stored_reject.reviewer_id == reviewer.id
    assert stored_reject.reviewed_at is not None
    assert stored_reject.decision_reason == "synthetic rejection reason"
    assert (
        AuditLog.objects.filter(
            action="pricing.quote_request.rejected",
            entity_type="PriceQuoteRequest",
            entity_id=reject_request["id"],
            actor_id=reviewer.id,
            reason="synthetic rejection reason",
            request_id="req-reject-decision",
        ).count()
        == 1
    )
    assert (
        PricingIdempotencyRecord.objects.filter(
            operation="quote_request.reject",
            idempotency_key="staff-reject-key-01",
            result_id=reject_request["id"],
        ).count()
        == 1
    )

    replay = reviewer_client.post(
        reject_url,
        {
            "reason": "  synthetic rejection reason  ",
            "request_id": "req-reject-decision",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-reject-key-01",
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == reject_request["id"]
    assert replay.json()["status"] == QuoteRequestStatus.REJECTED
    assert (
        AuditLog.objects.filter(
            action="pricing.quote_request.rejected",
            entity_id=reject_request["id"],
        ).count()
        == 1
    )

    conflict = reviewer_client.post(
        reject_url,
        {"reason": "changed synthetic reason"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-reject-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    already = reviewer_client.post(
        reject_url,
        {"reason": "synthetic duplicate rejection"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-reject-key-02",
    )
    assert already.status_code == 409
    assert already.json()["error"]["code"] == "quote_not_acceptable"

    for index, payload in enumerate(
        (
            {"quantity": 1.5},
            {"quantity": True},
            {"quantity": "0"},
            {"quantity": "-1"},
            {"grand_total_toman": 1},
            {"unknown": "x"},
        )
    ):
        rejected_issue = reviewer_client.post(
            issue_url,
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY=f"staff-issue-invalid-{index}",
        )
        assert rejected_issue.status_code == 400, (index, rejected_issue.content)
        assert rejected_issue.json()["error"]["code"] == "invalid"
        _assert_safe(rejected_issue)

    missing_issue = reviewer_client.post(
        f"{STAFF_REQUESTS}{uuid4()}/issue/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-issue-missing-key",
    )
    assert missing_issue.status_code == 404
    assert missing_issue.json()["error"]["code"] == "not_found"

    rejected_issue = reviewer_client.post(
        f"{STAFF_REQUESTS}{reject_request['id']}/issue/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-issue-rejected-key",
    )
    assert rejected_issue.status_code == 409
    assert rejected_issue.json()["error"]["code"] == "quote_not_acceptable"

    issue_payload = {
        "quantity": "2",
        "decision_reason": "synthetic issue approval",
        "request_id": "req-issue-decision",
    }
    issued = reviewer_client.post(
        issue_url,
        issue_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-issue-request-key-01",
    )
    assert issued.status_code == 200, issued.content
    issue_body = issued.json()
    quote_id = issue_body["id"]
    assert issue_body["status"] == QuoteStatus.ISSUED
    assert issue_body["customer_id"] == str(customer.id)
    assert issue_body["grand_total_toman"] == (
        issue_body["subtotal_toman"] + issue_body["adjustments_total_toman"]
    )
    assert issue_body["items"][0]["item_kind"] == "product"
    assert issue_body["items"][0]["quantity"] == "2.000000"
    assert issue_body["created_by_id"] == str(reviewer.id)
    _assert_safe(issued)

    stored_issue = PriceQuoteRequest.objects.get(pk=issue_request["id"])
    assert stored_issue.status == QuoteRequestStatus.ISSUED
    assert stored_issue.reviewer_id == reviewer.id
    assert stored_issue.reviewed_at is not None
    assert stored_issue.decision_reason == "synthetic issue approval"
    assert stored_issue.resulting_quote_id == UUID(quote_id)
    assert PriceQuote.objects.count() == 1
    assert (
        AuditLog.objects.filter(
            action="pricing.quote_request.issued",
            entity_type="PriceQuoteRequest",
            entity_id=issue_request["id"],
            actor_id=reviewer.id,
            reason="synthetic issue approval",
            request_id="req-issue-decision",
        ).count()
        == 1
    )
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.issued",
            entity_type="PriceQuote",
            entity_id=quote_id,
            actor_id=reviewer.id,
        ).count()
        == 1
    )
    assert (
        PricingIdempotencyRecord.objects.filter(
            operation="quote_request.issue",
            idempotency_key="staff-issue-request-key-01",
            result_id=quote_id,
        ).count()
        == 1
    )

    replay = reviewer_client.post(
        issue_url,
        issue_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-issue-request-key-01",
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == quote_id
    assert PriceQuote.objects.count() == 1
    assert (
        AuditLog.objects.filter(
            action="pricing.quote_request.issued",
            entity_id=issue_request["id"],
        ).count()
        == 1
    )
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.issued", entity_id=quote_id
        ).count()
        == 1
    )

    conflict = reviewer_client.post(
        issue_url,
        issue_payload | {"quantity": "3"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-issue-request-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    assert PriceQuote.objects.count() == 1

    already_issued = reviewer_client.post(
        issue_url,
        {"quantity": "1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-issue-request-key-02",
    )
    assert already_issued.status_code == 409
    assert already_issued.json()["error"]["code"] == "quote_not_acceptable"

    service_issued = reviewer_client.post(
        f"{STAFF_REQUESTS}{service_request['id']}/issue/",
        {
            "decision_reason": "synthetic service issue",
            "request_id": "req-service-issue-decision",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-service-issue-key-01",
    )
    assert service_issued.status_code == 200, service_issued.content
    service_issue_body = service_issued.json()
    assert service_issue_body["items"][0]["item_kind"] == "service"
    assert service_issue_body["items"][0]["service_code_id"] == str(
        service_code.id
    )
    assert service_issue_body["items"][0]["product_id"] is None
    stored_service = PriceQuoteRequest.objects.get(pk=service_request["id"])
    assert stored_service.status == QuoteRequestStatus.ISSUED
    assert stored_service.resulting_quote_id == UUID(service_issue_body["id"])
    assert PriceQuote.objects.count() == 2
    _assert_safe(service_issued)


def test_staff_pricing_operations_are_staff_and_permission_gated(api_client):
    product, _rule, _version = make_published_catalog()
    customer = make_customer()
    quote = make_quote(customer)
    quote_request = PriceQuoteRequest.objects.create(
        customer=customer, product=product
    )

    endpoints = [
        ("get", STAFF_QUOTES, None),
        ("post", STAFF_QUOTES, {}),
        ("get", f"{STAFF_QUOTES}{quote.id}/", None),
        ("post", f"{STAFF_QUOTES}{quote.id}/accept/", {}),
        ("post", f"{STAFF_QUOTES}{quote.id}/override/", {}),
        ("get", STAFF_REQUESTS, None),
        ("post", STAFF_REQUESTS, {}),
        ("get", f"{STAFF_REQUESTS}{quote_request.id}/", None),
        ("post", f"{STAFF_REQUESTS}{quote_request.id}/reject/", {}),
        ("post", f"{STAFF_REQUESTS}{quote_request.id}/issue/", {}),
    ]

    for method, url, payload in endpoints:
        if method == "get":
            response = api_client.get(url)
        else:
            response = api_client.post(
                url,
                payload,
                format="json",
                HTTP_IDEMPOTENCY_KEY="anonymous-staff-op-key",
            )
        assert response.status_code == 401, (method, url)
        assert response.json()["error"]["code"] in {
            "not_authenticated",
            "authentication_failed",
        }
        _assert_safe(response)

    non_staff = make_customer()
    grant_all_pricing_permissions(non_staff.user)
    authenticate(api_client, non_staff.user)
    for method, url, payload in endpoints:
        if method == "get":
            response = api_client.get(url)
        else:
            response = api_client.post(
                url,
                payload,
                format="json",
                HTTP_IDEMPOTENCY_KEY="nonstaff-all-perms-key",
            )
        assert response.status_code == 403, (method, url)
        assert response.json()["error"]["code"] == "permission_denied"
        _assert_safe(response)

    staff_none = make_pricing_staff()
    authenticate(api_client, staff_none)
    for method, url, payload in endpoints:
        if method == "get":
            response = api_client.get(url)
        else:
            response = api_client.post(
                url,
                payload,
                format="json",
                HTTP_IDEMPOTENCY_KEY="staff-none-op-key",
            )
        assert response.status_code == 403, (method, url)
        assert response.json()["error"]["code"] == "permission_denied"
        _assert_safe(response)
