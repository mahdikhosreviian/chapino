"""Sprint 4 order API rate-limit tests on PostgreSQL (locmem test cache).

Uses the real ScopedRateThrottle with lowered rates per scope to prove that
429 responses are structured, per-user, and isolated per scope.
"""

from uuid import uuid4

import pytest
from django.core.cache import cache
from rest_framework.throttling import ScopedRateThrottle

from apps.orders.models import Order, OrderCancellationRequest
from tests.orders_helpers import (
    api_client_for,
    make_order_customer,
    make_order_for_customer,
    make_order_staff,
)

pytestmark = pytest.mark.django_db

CUSTOMER_ORDERS = "/api/v1/orders/"
STAFF_ORDERS = "/api/v1/orders/admin/"

ORDER_SCOPES = (
    "orders_read",
    "orders_convert",
    "orders_mutation",
    "orders_cancel_request",
    "orders_cancel_review",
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


def _assert_throttled(response):
    assert response.status_code == 429, response.content
    body = response.json()
    assert body["error"]["code"] == "throttled"
    assert response.has_header("Retry-After")
    assert int(response["Retry-After"]) > 0
    text = response.content.decode()
    for forbidden in (
        "snapshot_hash",
        '"snapshot"',
        "Traceback",
        "psycopg",
        "duplicate key",
    ):
        assert forbidden not in text, forbidden


def test_orders_throttle_scopes_are_configured(settings):
    rates = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    for scope in ORDER_SCOPES:
        assert scope in rates, scope
        assert rates[scope].endswith("/min")


def test_orders_read_throttle_is_structured_per_user_and_scope_independent(
    settings, monkeypatch
):
    customer = make_order_customer()
    other = make_order_customer()
    client = api_client_for(customer.user)
    other_client = api_client_for(other.user)

    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        _rates(
            settings,
            orders_read="2/min",
            orders_convert="5/min",
            orders_cancel_request="5/min",
        ),
    )
    cache.clear()

    assert client.get(CUSTOMER_ORDERS).status_code == 200
    assert client.get(CUSTOMER_ORDERS).status_code == 200
    _assert_throttled(client.get(CUSTOMER_ORDERS))

    # Every user has an independent throttle bucket.
    assert other_client.get(CUSTOMER_ORDERS).status_code == 200

    # A different order scope remains available for the throttled user.
    created = client.post(
        f"{CUSTOMER_ORDERS}from-quote/",
        {"quote": str(uuid4())},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-scope-convert-key-01",
    )
    assert created.status_code == 404, created.content
    assert created.json()["error"]["code"] == "quote_not_found"

    # The exhausted read scope is still blocked.
    _assert_throttled(client.get(CUSTOMER_ORDERS))

    # Staff reads use the same read scope but a separate staff user bucket.
    viewer = make_order_staff("view_order")
    viewer_client = api_client_for(viewer)
    assert viewer_client.get(STAFF_ORDERS).status_code == 200
    assert viewer_client.get(STAFF_ORDERS).status_code == 200
    _assert_throttled(viewer_client.get(STAFF_ORDERS))
    assert other_client.get(CUSTOMER_ORDERS).status_code == 200


def test_orders_customer_convert_and_cancel_request_scopes_are_throttled(
    settings, monkeypatch
):
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    client = api_client_for(customer.user)

    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        _rates(
            settings,
            orders_convert="1/min",
            orders_cancel_request="1/min",
        ),
    )
    cache.clear()

    convert_url = f"{CUSTOMER_ORDERS}from-quote/"
    first_convert = client.post(
        convert_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-convert-invalid-key-01",
    )
    assert first_convert.status_code == 400, first_convert.content
    assert first_convert.json()["error"]["code"] == "invalid"
    _assert_throttled(
        client.post(
            convert_url,
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="throttle-convert-invalid-key-02",
        )
    )
    assert Order.objects.count() == 1

    cancel_url = f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/"
    first_cancel = client.post(
        cancel_url,
        {"reason": "   "},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-cancel-invalid-key-01",
    )
    assert first_cancel.status_code == 400, first_cancel.content
    assert first_cancel.json()["error"]["code"] == "invalid"
    _assert_throttled(
        client.post(
            cancel_url,
            {"reason": "Synthetic reason"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="throttle-cancel-invalid-key-02",
        )
    )
    assert OrderCancellationRequest.objects.count() == 0
    assert Order.objects.get(pk=order.pk).status == "awaiting_payment"


def test_orders_staff_mutation_request_and_review_scopes_are_throttled(
    settings, monkeypatch
):
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    operator = make_order_staff(
        "change_orderstatus",
        "revise_order",
        "add_ordernote",
        "request_order_cancellation",
    )
    operator_client = api_client_for(operator)
    requester = make_order_staff("request_order_cancellation")
    requester_client = api_client_for(requester)
    reviewer = make_order_staff("review_order_cancellation")
    reviewer_client = api_client_for(reviewer)
    viewer = make_order_staff("view_order")
    viewer_client = api_client_for(viewer)

    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        _rates(
            settings,
            orders_mutation="1/min",
            orders_cancel_request="1/min",
            orders_cancel_review="1/min",
            orders_read="2/min",
        ),
    )
    cache.clear()

    # The orders_mutation scope is shared across transition/revision/note
    # endpoints for the same user.
    first_transition = operator_client.post(
        f"{STAFF_ORDERS}{order.id}/transition/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-transition-invalid-key-01",
    )
    assert first_transition.status_code == 400, first_transition.content
    assert first_transition.json()["error"]["code"] == "invalid"
    _assert_throttled(
        operator_client.post(
            f"{STAFF_ORDERS}{order.id}/revisions/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="throttle-revision-invalid-key-01",
        )
    )
    _assert_throttled(
        operator_client.post(
            f"{STAFF_ORDERS}{order.id}/notes/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="throttle-note-invalid-key-01",
        )
    )

    # A different user retains an independent mutation bucket.
    other_operator = make_order_staff("change_orderstatus")
    other_response = api_client_for(other_operator).post(
        f"{STAFF_ORDERS}{order.id}/transition/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-other-transition-key-01",
    )
    assert other_response.status_code == 400, other_response.content

    # Staff cancellation request scope.
    staff_cancel_url = (
        f"{STAFF_ORDERS}{order.id}/cancellation-requests/"
    )
    first_request = requester_client.post(
        staff_cancel_url,
        {"reason": "   "},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-staff-cancel-invalid-key-01",
    )
    assert first_request.status_code == 400, first_request.content
    _assert_throttled(
        requester_client.post(
            staff_cancel_url,
            {"reason": "Synthetic staff cancellation reason"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="throttle-staff-cancel-invalid-key-02",
        )
    )
    assert OrderCancellationRequest.objects.count() == 0

    # The staff cancellation list GET uses the read scope, not the request
    # scope, and remains reachable for a different staff user.
    assert viewer_client.get(staff_cancel_url).status_code == 200
    assert viewer_client.get(staff_cancel_url).status_code == 200
    _assert_throttled(viewer_client.get(staff_cancel_url))

    # Cancellation review scope.
    approve_url = (
        f"{STAFF_ORDERS}{order.id}/cancellation-requests/"
        f"{uuid4()}/approve/"
    )
    first_review = reviewer_client.post(
        approve_url,
        {"decision_reason": "   "},
        format="json",
        HTTP_IDEMPOTENCY_KEY="throttle-review-invalid-key-01",
    )
    assert first_review.status_code == 400, first_review.content
    assert first_review.json()["error"]["code"] == "invalid"
    _assert_throttled(
        reviewer_client.post(
            approve_url,
            {"decision_reason": "Synthetic approval reason"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="throttle-review-invalid-key-02",
        )
    )
    reject_url = (
        f"{STAFF_ORDERS}{order.id}/cancellation-requests/"
        f"{uuid4()}/reject/"
    )
    _assert_throttled(
        reviewer_client.post(
            reject_url,
            {"decision_reason": "Synthetic rejection reason"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="throttle-review-invalid-key-03",
        )
    )
    assert Order.objects.get(pk=order.pk).status == "awaiting_payment"
