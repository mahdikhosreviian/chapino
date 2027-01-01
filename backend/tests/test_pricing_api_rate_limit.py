"""Phase 4 pricing API rate-limit tests on PostgreSQL (locmem test cache).

Uses the real ScopedRateThrottle with lowered rates per scope to prove that
429 responses are structured, per-user, and isolated per scope.
"""

from uuid import uuid4

import pytest
from django.core.cache import cache
from rest_framework.throttling import ScopedRateThrottle

from apps.audit.models import AuditLog
from apps.pricing.models import (
    PriceQuote,
    PriceQuoteRequest,
    QuoteRequestStatus,
    QuoteStatus,
)
from tests.catalog_helpers import make_product
from tests.pricing_api_helpers import (
    INTERNAL_LABEL,
    SECRET_MARKER,
    api_client_for,
    make_pricing_staff,
    make_published_catalog,
    post_quote_issue,
)
from tests.pricing_helpers import make_customer

pytestmark = pytest.mark.django_db

CUSTOMER_QUOTES = "/api/v1/pricing/quotes/"
CUSTOMER_REQUESTS = "/api/v1/pricing/quote-requests/"
STAFF_QUOTES = "/api/v1/pricing/admin/quotes/"
STAFF_REQUESTS = "/api/v1/pricing/admin/quote-requests/"
STAFF_SERVICE_CODES = "/api/v1/pricing/admin/service-codes/"
STAFF_VERSIONS = "/api/v1/pricing/admin/versions/"

PRICING_SCOPES = (
    "pricing_read",
    "pricing_request",
    "pricing_accept",
    "pricing_config",
    "pricing_config_write",
    "pricing_override",
    "pricing_request_review",
)


def _rates(settings, **overrides):
    rates = dict(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"])
    rates.update(overrides)
    return rates


def _assert_throttled(response):
    assert response.status_code == 429, response.content
    body = response.json()
    assert body["error"]["code"] == "throttled"
    assert response.has_header("Retry-After")
    assert int(response["Retry-After"]) > 0
    text = response.content.decode()
    for forbidden in (
        SECRET_MARKER,
        INTERNAL_LABEL,
        "internal_breakdown",
        "internal_notes",
        '"snapshot"',
        "Traceback",
        "psycopg",
    ):
        assert forbidden not in text, forbidden


def test_pricing_throttle_scopes_are_configured(settings):
    rates = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    for scope in PRICING_SCOPES:
        assert scope in rates, scope
        assert rates[scope].endswith("/min")


def test_pricing_read_throttle_is_structured_per_user_and_scope_independent(
    settings, monkeypatch
):
    customer = make_customer()
    other = make_customer()
    product = make_product()
    client = api_client_for(customer.user)
    other_client = api_client_for(other.user)

    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        _rates(settings, pricing_read="2/min", pricing_request="5/min"),
    )
    cache.clear()

    assert client.get(CUSTOMER_QUOTES).status_code == 200
    assert client.get(CUSTOMER_QUOTES).status_code == 200
    _assert_throttled(client.get(CUSTOMER_QUOTES))

    # Every user has an independent throttle bucket.
    assert other_client.get(CUSTOMER_QUOTES).status_code == 200

    # A different pricing scope remains available for the throttled user.
    created = client.post(
        CUSTOMER_REQUESTS,
        {
            "product": str(product.id),
            "requested_attributes": {},
            "notes": "synthetic scope isolation check",
            "request_id": "req-throttle-scope",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-scope-request-key",
    )
    assert created.status_code == 201, created.content
    assert PriceQuoteRequest.objects.count() == 1

    # The exhausted read scope is still blocked.
    _assert_throttled(client.get(CUSTOMER_QUOTES))


def test_pricing_request_and_accept_scopes_are_throttled(settings, monkeypatch):
    product, _rule, _version = make_published_catalog()
    owner = make_customer()
    requester = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    issued = post_quote_issue(
        api_client_for(issuer),
        product,
        owner,
        key="throttle-accept-issue-key",
        request_id="req-throttle-accept-issue",
    )
    assert issued.status_code == 201, issued.content
    quote_id = issued.json()["id"]

    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        _rates(settings, pricing_request="1/min", pricing_accept="1/min"),
    )
    cache.clear()

    owner_client = api_client_for(owner.user)
    accept_url = f"{CUSTOMER_QUOTES}{quote_id}/accept/"
    accepted = owner_client.post(
        accept_url,
        {"request_id": "req-throttle-accept"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-accept-key-01",
    )
    assert accepted.status_code == 200, accepted.content
    assert accepted.json()["status"] == QuoteStatus.ACCEPTED
    blocked_accept = owner_client.post(
        accept_url,
        {"request_id": "req-throttle-accept-2"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-accept-key-02",
    )
    _assert_throttled(blocked_accept)
    assert (
        AuditLog.objects.filter(
            action="pricing.quote.accepted", entity_id=quote_id
        ).count()
        == 1
    )

    requester_client = api_client_for(requester.user)
    payload = {
        "product": str(product.id),
        "requested_attributes": {},
        "request_id": "req-throttle-submit",
    }
    created = requester_client.post(
        CUSTOMER_REQUESTS,
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-submit-key-01",
    )
    assert created.status_code == 201, created.content
    blocked_submit = requester_client.post(
        CUSTOMER_REQUESTS,
        payload | {"notes": "changed synthetic throttle payload"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-submit-key-02",
    )
    _assert_throttled(blocked_submit)
    assert PriceQuoteRequest.objects.count() == 1


def test_pricing_staff_operation_scopes_are_throttled(settings, monkeypatch):
    product, _rule, _version = make_published_catalog()
    customer = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    issued = post_quote_issue(
        api_client_for(issuer),
        product,
        customer,
        key="throttle-override-issue-key",
        request_id="req-throttle-override-issue",
    )
    assert issued.status_code == 201, issued.content
    quote_id = issued.json()["id"]
    quote_request = PriceQuoteRequest.objects.create(
        customer=customer, product=product
    )

    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        _rates(
            settings,
            pricing_config="1/min",
            pricing_config_write="1/min",
            pricing_override="1/min",
            pricing_request_review="1/min",
        ),
    )
    cache.clear()

    # Manual override endpoint.
    overrider_client = api_client_for(
        make_pricing_staff("manual_override_pricequote")
    )
    override_url = f"{STAFF_QUOTES}{quote_id}/override/"
    first_override = overrider_client.post(
        override_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-override-key-01",
    )
    assert first_override.status_code == 400, first_override.content
    _assert_throttled(
        overrider_client.post(
            override_url,
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="throttle-override-key-02",
        )
    )
    assert PriceQuote.objects.get(pk=quote_id).status == QuoteStatus.ISSUED

    # Quote-request review endpoint.
    reviewer_client = api_client_for(
        make_pricing_staff("change_pricequoterequest")
    )
    reject_url = f"{STAFF_REQUESTS}{quote_request.id}/reject/"
    first_reject = reviewer_client.post(
        reject_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-reject-key-01",
    )
    assert first_reject.status_code == 400, first_reject.content
    _assert_throttled(
        reviewer_client.post(
            reject_url,
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="throttle-reject-key-02",
        )
    )
    quote_request.refresh_from_db()
    assert quote_request.status == QuoteRequestStatus.SUBMITTED

    # Staff configuration read endpoint.
    config_client = api_client_for(
        make_pricing_staff("view_pricingservicecode")
    )
    assert config_client.get(STAFF_SERVICE_CODES).status_code == 200
    _assert_throttled(config_client.get(STAFF_SERVICE_CODES))

    # Staff configuration writes (publish/retire scope).
    publisher_client = api_client_for(
        make_pricing_staff("publish_pricingruleversion")
    )
    missing_publish = publisher_client.post(
        f"{STAFF_VERSIONS}{uuid4()}/publish/", {}, format="json"
    )
    assert missing_publish.status_code == 404
    _assert_throttled(
        publisher_client.post(
            f"{STAFF_VERSIONS}{uuid4()}/publish/", {}, format="json"
        )
    )
