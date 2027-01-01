"""Phase 4 customer pricing API integration tests on PostgreSQL."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.pricing.models import (
    PriceQuote,
    PriceQuoteRequest,
    PricingIdempotencyRecord,
    QuoteRequestStatus,
    QuoteStatus,
)
from tests.catalog_helpers import make_product, unique_suffix
from tests.pricing_api_helpers import (
    INTERNAL_LABEL,
    SECRET_MARKER,
    api_client_for,
    make_all_pricing_staff,
    make_pricing_staff,
    make_published_catalog,
    post_quote_issue,
)
from tests.pricing_helpers import (
    make_customer,
    make_quote,
    make_service_code,
)
from tests.utils import authenticate, create_staff

pytestmark = pytest.mark.django_db

CUSTOMER_QUOTES = "/api/v1/pricing/quotes/"
CUSTOMER_REQUESTS = "/api/v1/pricing/quote-requests/"


def _assert_no_internal_disclosure(response):
    text = response.content.decode()
    for forbidden in (
        SECRET_MARKER,
        INTERNAL_LABEL,
        "internal_breakdown",
        "internal_notes",
        '"snapshot"',
    ):
        assert forbidden not in text


def _customer_request(client, payload, *, key=None):
    extra = {"HTTP_IDEMPOTENCY_KEY": key} if key is not None else {}
    return client.post(
        CUSTOMER_REQUESTS, payload, format="json", **extra
    )


def test_customer_quote_list_detail_ownership_and_redaction(api_client):
    product, _rule, _version = make_published_catalog()
    owner = make_customer()
    other = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    issuer_client = api_client_for(issuer)

    own_response = post_quote_issue(
        issuer_client,
        product,
        owner,
        key="customer-issue-key-1",
        request_id="req-owner-quote",
    )
    assert own_response.status_code == 201, own_response.content
    own_quote = own_response.json()
    other_response = post_quote_issue(
        issuer_client,
        product,
        other,
        key="customer-issue-key-2",
        request_id="req-other-quote",
    )
    assert other_response.status_code == 201, other_response.content
    other_quote = other_response.json()

    authenticate(api_client, owner.user)

    listing = api_client.get(CUSTOMER_QUOTES)
    assert listing.status_code == 200
    assert listing.json()["count"] == 1
    assert listing.json()["results"][0]["id"] == own_quote["id"]
    _assert_no_internal_disclosure(listing)

    detail = api_client.get(f"{CUSTOMER_QUOTES}{own_quote['id']}/")
    assert detail.status_code == 200
    body = detail.json()
    assert body["quote_number"] == own_quote["quote_number"]
    assert body["status"] == QuoteStatus.ISSUED
    assert body["subtotal_toman"] == 1300
    assert body["grand_total_toman"] == 1300
    assert body["items"][0]["kind"] == "product"
    assert body["items"][0]["quantity"] == "1.000000"
    assert body["items"][0]["components"] == [
        {"label": "Visible design", "amount_toman": 50}
    ]
    assert body["items"][0]["adjustments"] == []
    assert "customer" not in body
    _assert_no_internal_disclosure(detail)

    # Query-string flags cannot opt into internal fields.
    probed = api_client.get(
        f"{CUSTOMER_QUOTES}{own_quote['id']}/?include_internal=true&debug=1"
    )
    assert probed.status_code == 200
    _assert_no_internal_disclosure(probed)

    cross_customer = api_client.get(f"{CUSTOMER_QUOTES}{other_quote['id']}/")
    assert cross_customer.status_code == 404
    assert cross_customer.json()["error"]["code"] == "not_found"
    assert other_quote["quote_number"] not in cross_customer.content.decode()
    assert "SECRET" not in cross_customer.content.decode()

    missing = api_client.get(f"{CUSTOMER_QUOTES}{uuid4()}/")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    malformed = api_client.get(f"{CUSTOMER_QUOTES}not-a-uuid/")
    assert malformed.status_code == 404
    assert malformed.json()["error"]["code"] == "not_found"

    filtered = api_client.get(f"{CUSTOMER_QUOTES}?status=accepted")
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 0


def test_customer_quote_accept_idempotency_and_tampering_guards(api_client):
    product, _rule, _version = make_published_catalog()
    owner = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    issued = post_quote_issue(
        api_client_for(issuer),
        product,
        owner,
        key="accept-issue-key-01",
        request_id="req-accept-issue",
    )
    assert issued.status_code == 201, issued.content
    quote_id = issued.json()["id"]
    url = f"{CUSTOMER_QUOTES}{quote_id}/accept/"
    authenticate(api_client, owner.user)

    missing_header = api_client.post(url, {}, format="json")
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"

    short_key = api_client.post(
        url, {}, format="json", HTTP_IDEMPOTENCY_KEY="short"
    )
    assert short_key.status_code == 400
    assert short_key.json()["error"]["code"] == "invalid_idempotency_key"

    tampered = api_client.post(
        url,
        {"request_id": "req-accept-1", "grand_total_toman": 1},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-tamper-key-1",
    )
    assert tampered.status_code == 400
    assert tampered.json()["error"]["code"] == "invalid"
    assert "grand_total_toman" in tampered.json()["error"]["details"]
    assert PriceQuote.objects.get(pk=quote_id).status == QuoteStatus.ISSUED

    accepted = api_client.post(
        url,
        {"request_id": "req-accept-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-key-0001",
    )
    assert accepted.status_code == 200, accepted.content
    accepted_body = accepted.json()
    assert accepted_body["id"] == quote_id
    assert accepted_body["status"] == QuoteStatus.ACCEPTED
    assert accepted_body["accepted_at"] is not None
    _assert_no_internal_disclosure(accepted)
    quote = PriceQuote.objects.get(pk=quote_id)
    assert quote.accepted_by_id == owner.user.id
    assert quote.accepted_at is not None
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.accepted", entity_id=str(quote_id)
        ).count()
        == 1
    )

    replay = api_client.post(
        url,
        {"request_id": "req-accept-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-key-0001",
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == quote_id
    assert replay.json()["status"] == QuoteStatus.ACCEPTED
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.accepted", entity_id=str(quote_id)
        ).count()
        == 1
    )
    assert PriceQuote.objects.count() == 1

    conflict = api_client.post(
        url,
        {"request_id": "req-accept-different"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-key-0001",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    different_key = api_client.post(
        url,
        {"request_id": "req-accept-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-key-0002",
    )
    assert different_key.status_code == 409
    assert different_key.json()["error"]["code"] == "quote_not_acceptable"


def test_customer_quote_accept_expired_invalid_and_cross_customer_state(
    api_client,
):
    product, _rule, _version = make_published_catalog()
    owner = make_customer()
    other = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    issued = post_quote_issue(
        api_client_for(issuer),
        product,
        other,
        key="accept-other-issue-1",
        request_id="req-other-accept",
    )
    assert issued.status_code == 201, issued.content
    other_quote_id = issued.json()["id"]

    authenticate(api_client, owner.user)
    cross = api_client.post(
        f"{CUSTOMER_QUOTES}{other_quote_id}/accept/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-cross-key-1",
    )
    assert cross.status_code == 404
    assert cross.json()["error"]["code"] == "not_found"
    assert PriceQuote.objects.get(pk=other_quote_id).status == QuoteStatus.ISSUED

    missing = api_client.post(
        f"{CUSTOMER_QUOTES}{uuid4()}/accept/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-missing-key-1",
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    now = timezone.now()
    expired = make_quote(
        owner,
        actor=issuer,
        status=QuoteStatus.ISSUED,
        valid_from=now - timedelta(days=2),
        valid_until=now - timedelta(days=1),
        subtotal_toman=1300,
        grand_total_toman=1300,
    )
    expired_response = api_client.post(
        f"{CUSTOMER_QUOTES}{expired.id}/accept/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-expired-key-1",
    )
    assert expired_response.status_code == 409
    assert expired_response.json()["error"]["code"] == "quote_expired"
    assert PriceQuote.objects.get(pk=expired.id).status == QuoteStatus.ISSUED

    cancelled = make_quote(
        owner,
        actor=issuer,
        status=QuoteStatus.CANCELLED,
        valid_from=now - timedelta(hours=1),
        valid_until=now + timedelta(hours=23),
        cancelled_at=now - timedelta(minutes=30),
        cancelled_by=issuer,
    )
    cancelled_response = api_client.post(
        f"{CUSTOMER_QUOTES}{cancelled.id}/accept/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-cancelled-key",
    )
    assert cancelled_response.status_code == 409
    assert cancelled_response.json()["error"]["code"] == "quote_not_acceptable"


def test_customer_quote_request_submit_replay_validation_and_isolation(api_client):
    product, _rule, _version = make_published_catalog()
    service_code = make_service_code()
    inactive_service = make_service_code(is_active=False)
    inactive_product = make_product(is_active=False)
    owner = make_customer()
    other = make_customer()
    authenticate(api_client, owner.user)

    missing = _customer_request(api_client, {"product": str(product.id)})
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "invalid_idempotency_key"

    invalid_payloads = [
        (
            {
                "product": str(product.id),
                "customer": str(other.id),
            },
            "unknown-customer-key",
        ),
        (
            {
                "product": str(product.id),
                "service_code": str(service_code.id),
            },
            "both-targets-key-1",
        ),
        ({}, "no-target-key-001"),
        (
            {
                "product": str(product.id),
                "requested_attributes": {"pages": 1.5},
            },
            "float-attribute-key",
        ),
        (
            {
                "product": str(product.id),
                "requested_attributes": ["not", "an", "object"],
            },
            "list-attribute-key",
        ),
        (
            {"product": str(inactive_product.id)},
            "inactive-product-key",
        ),
        (
            {"service_code": str(inactive_service.id)},
            "inactive-service-key",
        ),
    ]
    for payload, key in invalid_payloads:
        response = _customer_request(api_client, payload, key=key)
        assert response.status_code == 400, (payload, key, response.content)
        assert response.json()["error"]["code"] in {
            "invalid",
            "invalid_pricing_target",
        }

    payload = {
        "product": str(product.id),
        "requested_attributes": {},
        "notes": "synthetic request for review",
        "request_id": "req-customer-request-1",
    }
    created = _customer_request(
        api_client, payload, key="customer-request-key-1"
    )
    assert created.status_code == 201, created.content
    body = created.json()
    assert body["id"]
    assert body["status"] == QuoteRequestStatus.SUBMITTED
    assert body["product_id"] == str(product.id)
    assert body["service_code_id"] is None
    assert body["notes"] == "synthetic request for review"
    assert body["resulting_quote_id"] is None
    assert "customer_id" not in body
    assert "attribute_schema_snapshot" not in body
    _assert_no_internal_disclosure(created)
    assert PriceQuoteRequest.objects.count() == 1

    replay = _customer_request(
        api_client, payload, key="customer-request-key-1"
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == body["id"]
    assert PriceQuoteRequest.objects.count() == 1
    assert (
        PricingIdempotencyRecord.objects.filter(
            actor_scope=f"user:{owner.user.id}",
            operation="quote_request.submit",
            idempotency_key="customer-request-key-1",
        ).count()
        == 1
    )

    conflict = _customer_request(
        api_client,
        {**payload, "notes": "changed payload"},
        key="customer-request-key-1",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    service_request = _customer_request(
        api_client,
        {
            "service_code": str(service_code.id),
            "requested_attributes": {},
            "request_id": "req-customer-service",
        },
        key="customer-request-key-2",
    )
    assert service_request.status_code == 201, service_request.content
    service_body = service_request.json()
    assert service_body["service_code_id"] == str(service_code.id)
    assert service_body["product_id"] is None

    service_with_attributes = _customer_request(
        api_client,
        {
            "service_code": str(service_code.id),
            "requested_attributes": {"pages": 5},
        },
        key="service-attributes-key",
    )
    assert service_with_attributes.status_code == 400
    assert (
        service_with_attributes.json()["error"]["code"]
        == "pricing_input_mismatch"
    )

    other_client = api_client_for(other.user)
    other_created = _customer_request(
        other_client,
        {"product": str(product.id), "request_id": "req-other-customer"},
        key="customer-request-key-3",
    )
    assert other_created.status_code == 201, other_created.content
    other_id = other_created.json()["id"]

    listing = api_client.get(CUSTOMER_REQUESTS)
    assert listing.status_code == 200
    ids = {item["id"] for item in listing.json()["results"]}
    assert ids == {body["id"], service_body["id"]}
    assert other_id not in ids
    _assert_no_internal_disclosure(listing)

    own_detail = api_client.get(f"{CUSTOMER_REQUESTS}{body['id']}/")
    assert own_detail.status_code == 200
    assert own_detail.json()["id"] == body["id"]
    assert "customer_id" not in own_detail.json()

    forbidden_detail = api_client.get(f"{CUSTOMER_REQUESTS}{other_id}/")
    assert forbidden_detail.status_code == 404
    assert forbidden_detail.json()["error"]["code"] == "not_found"
    assert other_id not in forbidden_detail.content.decode()

    missing_detail = api_client.get(f"{CUSTOMER_REQUESTS}{uuid4()}/")
    assert missing_detail.status_code == 404
    malformed_detail = api_client.get(f"{CUSTOMER_REQUESTS}not-a-uuid/")
    assert malformed_detail.status_code == 404

    filtered = api_client.get(f"{CUSTOMER_REQUESTS}?status=rejected")
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 0


def test_customer_pricing_endpoints_require_authentication_and_profile(api_client):
    quote_id = uuid4()
    anonymous_requests = [
        api_client.get(CUSTOMER_QUOTES),
        api_client.get(f"{CUSTOMER_QUOTES}{quote_id}/"),
        api_client.post(
            f"{CUSTOMER_QUOTES}{quote_id}/accept/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="anonymous-accept-key",
        ),
        api_client.get(CUSTOMER_REQUESTS),
        api_client.get(f"{CUSTOMER_REQUESTS}{quote_id}/"),
        api_client.post(
            CUSTOMER_REQUESTS,
            {"product": str(uuid4())},
            format="json",
            HTTP_IDEMPOTENCY_KEY="anonymous-request-key",
        ),
    ]
    for response in anonymous_requests:
        assert response.status_code == 401
        assert response.json()["error"]["code"] in {
            "not_authenticated",
            "authentication_failed",
        }

    staff_without_profile = make_all_pricing_staff()
    authenticate(api_client, staff_without_profile)
    for response in (
        api_client.get(CUSTOMER_QUOTES),
        api_client.get(CUSTOMER_REQUESTS),
        api_client.post(
            f"{CUSTOMER_QUOTES}{quote_id}/accept/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="staff-no-profile-key",
        ),
        api_client.post(
            CUSTOMER_REQUESTS,
            {"product": str(uuid4())},
            format="json",
            HTTP_IDEMPOTENCY_KEY="staff-no-profile-req",
        ),
    ):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "permission_denied"

    no_profile_user = create_staff(
        username=f"no-profile-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
        is_staff=False,
    )
    authenticate(api_client, no_profile_user)
    assert api_client.get(CUSTOMER_QUOTES).status_code == 403
    assert api_client.get(CUSTOMER_REQUESTS).status_code == 403
