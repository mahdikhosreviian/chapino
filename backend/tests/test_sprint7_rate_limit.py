"""Sprint 7 Purchasing, Finance and Delivery API rate-limit tests.

Uses the real ScopedRateThrottle / MethodScopedRateThrottle with lowered rates
to prove structured 429 responses, independent buckets and scope isolation
across all twelve Sprint 7 scopes.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from tests.sprint7_helpers import (
    all_delivery_staff,
    all_finance_staff,
    all_purchasing_staff,
    api_client_for,
    key,
)

pytestmark = pytest.mark.django_db

PURCHASING = "/api/v1/purchasing/admin/"
FINANCE = "/api/v1/finance/admin/"
DELIVERY = "/api/v1/delivery/admin/"
CALLBACK = "/api/v1/finance/gateway/callback/"

SCOPES = (
    "purchasing_read",
    "purchasing_mutation",
    "purchasing_receipt",
    "purchasing_payment",
    "finance_read",
    "finance_mutation",
    "finance_payment",
    "finance_refund",
    "finance_gateway_callback",
    "delivery_read",
    "delivery_mutation",
    "delivery_execution",
)


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


def _rates(settings, **overrides):
    rates = dict(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"])
    rates.update(overrides)
    return rates


def _tight_rates(settings):
    return _rates(settings, **{scope: "1/min" for scope in SCOPES})


def _assert_throttled(response):
    assert response.status_code == 429, response.content
    body = response.json()
    assert body["error"]["code"] == "throttled"
    assert response.has_header("Retry-After")
    assert int(response["Retry-After"]) > 0
    text = response.content.decode()
    for forbidden in (
        "storage_key",
        "token_hash",
        "Traceback",
        "psycopg",
        "duplicate key",
    ):
        assert forbidden not in text, forbidden


def _assert_allowed(response):
    assert response.status_code != 429, response.content
    assert response.status_code in (200, 201, 400, 403, 404, 409, 503), (
        response.content
    )


def test_sprint7_throttle_scopes_are_configured(settings):
    rates = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    for scope in SCOPES:
        assert scope in rates, scope
        assert rates[scope].endswith("/min")


def test_purchasing_read_and_mutation_scopes(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    actor = all_purchasing_staff()
    other = all_purchasing_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # purchasing_read is shared across purchasing read endpoints for one user.
    assert client.get(f"{PURCHASING}suppliers/").status_code == 200
    _assert_throttled(client.get(f"{PURCHASING}purchase-orders/"))
    # Another user keeps an independent read bucket.
    assert other_client.get(f"{PURCHASING}suppliers/").status_code == 200

    # purchasing_read does not block purchasing_mutation for the same user.
    first = client.post(
        f"{PURCHASING}suppliers/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-supplier"),
    )
    _assert_allowed(first)
    assert first.status_code == 400
    # purchasing_mutation is shared across setup writes and inquiry transitions.
    _assert_throttled(
        client.post(
            f"{PURCHASING}supplier-contacts/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-contact"),
        )
    )
    _assert_throttled(
        client.post(
            f"{PURCHASING}purchase-orders/{{}}/cancel/".format(uuid4()),
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-po-cancel"),
        )
    )
    # Another user has an independent mutation bucket.
    other_first = other_client.post(
        f"{PURCHASING}suppliers/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-supplier"),
    )
    assert other_first.status_code == 400


def test_purchasing_receipt_and_payment_scopes(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    actor = all_purchasing_staff()
    other = all_purchasing_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # purchasing_receipt is independent from the shared mutation bucket.
    first_receipt = client.post(
        f"{PURCHASING}goods-receipts/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-receipt"),
    )
    assert first_receipt.status_code == 400
    _assert_throttled(
        client.post(
            f"{PURCHASING}goods-receipts/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-receipt-2"),
        )
    )
    assert (
        other_client.post(
            f"{PURCHASING}goods-receipts/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-receipt"),
        ).status_code
        == 400
    )
    # The shared mutation scope remains independently available.
    assert (
        client.post(
            f"{PURCHASING}suppliers/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-supplier"),
        ).status_code
        == 400
    )
    # Read scope remains independently available.
    assert client.get(f"{PURCHASING}suppliers/").status_code == 200

    # Fresh bucket for purchasing_payment.
    cache.clear()
    payer = all_purchasing_staff()
    other_payer = all_purchasing_staff()
    payer_client = api_client_for(payer)
    other_payer_client = api_client_for(other_payer)
    first_payment = payer_client.post(
        f"{PURCHASING}supplier-payments/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-spay"),
    )
    assert first_payment.status_code == 400
    _assert_throttled(
        payer_client.post(
            f"{PURCHASING}supplier-payments/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-spay-2"),
        )
    )
    assert (
        other_payer_client.post(
            f"{PURCHASING}supplier-payments/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-spay"),
        ).status_code
        == 400
    )
    # payment scope does not consume receipt or read scopes.
    assert payer_client.get(f"{PURCHASING}supplier-payments/").status_code == 200
    assert (
        payer_client.post(
            f"{PURCHASING}goods-receipts/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-receipt"),
        ).status_code
        == 400
    )


def test_finance_read_and_mutation_scopes(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    actor = all_finance_staff()
    other = all_finance_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # finance_read is shared across finance read endpoints for one user.
    assert client.get(f"{FINANCE}cash-accounts/").status_code == 200
    _assert_throttled(client.get(f"{FINANCE}financial-transactions/"))
    assert other_client.get(f"{FINANCE}cash-accounts/").status_code == 200

    # finance_read does not block finance_mutation for the same user.
    first = client.post(
        f"{FINANCE}cash-accounts/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-cash"),
    )
    assert first.status_code == 400
    # finance_mutation is shared across setup and invoice/credit writes.
    _assert_throttled(
        client.post(
            f"{FINANCE}invoices/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-invoice"),
        )
    )
    _assert_throttled(
        client.post(
            f"{FINANCE}credit-ledger/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-credit"),
        )
    )
    other_first = other_client.post(
        f"{FINANCE}cash-accounts/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-cash"),
    )
    assert other_first.status_code == 400


def test_finance_payment_and_refund_scopes(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    actor = all_finance_staff()
    other = all_finance_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # finance_payment is shared across payment create, allocation and reconcile.
    first_payment = client.post(
        f"{FINANCE}payments/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-payment"),
    )
    assert first_payment.status_code == 400
    _assert_throttled(
        client.post(
            f"{FINANCE}payments/{uuid4()}/allocations/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-allocation"),
        )
    )
    _assert_throttled(
        client.post(
            f"{FINANCE}payments/{uuid4()}/reconcile/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-reconcile"),
        )
    )
    other_payment = other_client.post(
        f"{FINANCE}payments/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-payment"),
    )
    assert other_payment.status_code == 400
    # Payment scope does not block finance_mutation or finance_read.
    assert (
        client.post(
            f"{FINANCE}cash-accounts/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-cash"),
        ).status_code
        == 400
    )
    assert client.get(f"{FINANCE}payments/").status_code == 200

    # Fresh bucket for finance_refund.
    cache.clear()
    refunder = all_finance_staff()
    other_refunder = all_finance_staff()
    refunder_client = api_client_for(refunder)
    other_refunder_client = api_client_for(other_refunder)
    first_refund = refunder_client.post(
        f"{FINANCE}refunds/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-refund"),
    )
    assert first_refund.status_code == 400
    _assert_throttled(
        refunder_client.post(
            f"{FINANCE}refunds/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-refund-2"),
        )
    )
    assert (
        other_refunder_client.post(
            f"{FINANCE}refunds/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-refund"),
        ).status_code
        == 400
    )
    # Refund scope does not consume payment or mutation scopes.
    assert (
        refunder_client.post(
            f"{FINANCE}payments/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-payment"),
        ).status_code
        == 400
    )
    assert refunder_client.get(f"{FINANCE}refunds/").status_code == 200


def test_finance_gateway_callback_scope(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    callback_client = APIClient()
    other_ip_client = APIClient()

    first = callback_client.post(CALLBACK, {}, format="json", REMOTE_ADDR="10.0.0.1")
    assert first.status_code == 503, first.content
    _assert_throttled(
        callback_client.post(CALLBACK, {}, format="json", REMOTE_ADDR="10.0.0.1")
    )
    # Bucket is per client IP for unauthenticated callbacks.
    allowed = other_ip_client.post(
        CALLBACK, {}, format="json", REMOTE_ADDR="10.0.0.2"
    )
    assert allowed.status_code == 503, allowed.content
    # Authenticated staff endpoints are unaffected by the callback bucket.
    staff_client = api_client_for(all_finance_staff())
    assert staff_client.get(f"{FINANCE}payments/").status_code == 200


def test_delivery_read_mutation_and_execution_scopes(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    actor = all_delivery_staff()
    other = all_delivery_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # delivery_read is shared across delivery read endpoints for one user.
    assert client.get(f"{DELIVERY}shipping-providers/").status_code == 200
    _assert_throttled(client.get(f"{DELIVERY}shipments/"))
    assert other_client.get(f"{DELIVERY}shipping-providers/").status_code == 200

    # delivery_read does not block delivery_mutation for the same user.
    first_mutation = client.post(
        f"{DELIVERY}shipping-providers/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-provider"),
    )
    assert first_mutation.status_code == 400
    # delivery_mutation is shared across setup writes and shipment cancel.
    _assert_throttled(
        client.post(
            f"{DELIVERY}shipping-rates/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-rate"),
        )
    )
    _assert_throttled(
        client.post(
            f"{DELIVERY}shipments/{uuid4()}/cancel/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-cancel"),
        )
    )
    other_mutation = other_client.post(
        f"{DELIVERY}shipping-providers/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-provider"),
    )
    assert other_mutation.status_code == 400

    # delivery_execution has an independent bucket across action endpoints.
    execution_actor = all_delivery_staff()
    other_execution_actor = all_delivery_staff()
    execution_client = api_client_for(execution_actor)
    other_execution_client = api_client_for(other_execution_actor)
    first_execution = execution_client.post(
        f"{DELIVERY}shipments/{uuid4()}/dispatch/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-dispatch"),
    )
    assert first_execution.status_code in (400, 404)
    _assert_throttled(
        execution_client.post(
            f"{DELIVERY}shipments/{uuid4()}/in-transit/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-transit"),
        )
    )
    _assert_throttled(
        execution_client.post(
            f"{DELIVERY}shipments/{uuid4()}/fail/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-fail"),
        )
    )
    _assert_throttled(
        execution_client.post(
            f"{DELIVERY}shipments/{uuid4()}/confirm/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-confirm"),
        )
    )
    other_execution = other_execution_client.post(
        f"{DELIVERY}shipments/{uuid4()}/dispatch/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-dispatch"),
    )
    assert other_execution.status_code in (400, 404)
    # Execution scope does not consume mutation or read scopes for the same user.
    assert execution_client.get(f"{DELIVERY}shipments/").status_code == 200
    assert (
        execution_client.post(
            f"{DELIVERY}shipping-providers/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-provider-2"),
        ).status_code
        == 400
    )
