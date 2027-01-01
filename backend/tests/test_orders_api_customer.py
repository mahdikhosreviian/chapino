"""Customer order API integration tests on PostgreSQL.

Covers ownership isolation, redaction, filters/search/ordering/pagination,
quote conversion (including strict input and idempotency) and the customer
cancellation request/withdraw flow.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.orders import services as order_services
from apps.orders.constants import (
    CancellationRequestStatus,
    FulfillmentMode,
    NoteVisibility,
    OrderChannel,
    OrderStatus,
)
from apps.orders.models import (
    Order,
    OrderCancellationRequest,
    OrderIdempotencyRecord,
    OrderNote,
    OrderStatusHistory,
)
from tests.orders_helpers import (
    ADDRESS_BASE,
    api_client_for,
    create_order_from_quote,
    issue_test_quote,
    make_accepted_quote,
    make_customer_address,
    make_order_customer,
    make_order_for_customer,
    make_order_staff,
    make_order_via_api,
)
from tests.utils import create_staff

pytestmark = pytest.mark.django_db

CUSTOMER_ORDERS = "/api/v1/orders/"
STAFF_ORDERS = "/api/v1/orders/admin/"

FORBIDDEN_CUSTOMER_TOKENS = (
    "internal_breakdown",
    "internal_notes",
    '"snapshot"',
    '"snapshot_hash"',
    "snapshot_hash",
    "created_by",
    "created_by_id",
    "revisions",
    "source_quote",
    "quote_request",
    "audit",
    "reviewer_id",
    "requester_id",
    "initiated_by_staff",
    "Traceback",
    "psycopg",
    "duplicate key",
)


def _assert_safe(response, *, echoed=()):
    text = response.content.decode()
    for token in echoed:
        text = text.replace(token, "")
    for forbidden in FORBIDDEN_CUSTOMER_TOKENS:
        assert forbidden not in text, forbidden


def _raw_order(customer, staff, **overrides):
    values = {
        "order_number": f"ORD-{uuid4().hex.upper()}",
        "customer": customer,
        "created_by": staff,
        "status": OrderStatus.AWAITING_PAYMENT,
        "currency": "TOM",
        "subtotal_toman": 1000,
        "adjustments_total_toman": 0,
        "grand_total_toman": 1000,
        "current_revision_number": 1,
        "request_id": "",
    }
    values.update(overrides)
    order = Order.objects.create(**values)
    OrderStatusHistory.objects.create(
        order=order,
        sequence=1,
        from_status=None,
        to_status=order.status,
        actor=staff,
        reason="Synthetic list history",
    )
    return order


def _convert_post(client, quote, *, key, **extra):
    headers = {"HTTP_IDEMPOTENCY_KEY": key} if key is not None else {}
    return client.post(
        f"{CUSTOMER_ORDERS}from-quote/",
        {"quote": str(quote.id), **extra},
        format="json",
        **headers,
    )


def test_customer_order_list_detail_ownership_redaction_and_pagination():
    owner = make_order_customer()
    other = make_order_customer()
    owner_client = api_client_for(owner.user)
    other_client = api_client_for(other.user)

    quote, response = make_order_via_api(owner_client, owner)
    assert response.status_code == 201, response.content
    created = response.json()
    order = Order.objects.get(pk=created["id"])
    assert order.order_number == created["order_number"]
    assert created["status"] == OrderStatus.AWAITING_PAYMENT
    assert created["channel"] == OrderChannel.ONLINE
    assert created["fulfillment_mode"] == FulfillmentMode.DELIVERY
    assert created["subtotal_toman"] == 1250
    assert created["adjustments_total_toman"] == 0
    assert created["grand_total_toman"] == 1250
    assert created["currency"] == "TOM"
    assert created["current_revision_number"] == 1
    assert created["contact"]["receiver_name"] == owner.user.username
    assert created["contact"]["phone"] == owner.user.phone_number
    assert created["address"]["receiver_name"] == "Test Receiver"
    assert created["address"]["address_line"] == "Synthetic Street, No. 1"
    assert created["items"][0]["kind"] == "product"
    assert created["items"][0]["target_kind"] == "product"
    assert created["items"][0]["quantity"] == "1.000000"
    assert created["items"][0]["line_total_toman"] == 1250
    assert created["status_history"][0]["to_status"] == OrderStatus.AWAITING_PAYMENT
    assert created["status_history"][0]["from_status"] is None
    assert created["cancellation_requests"] == []
    assert created["confirmed_at"] is not None
    _assert_safe(response)

    # Add one internal and one customer-visible note via the staff service.
    staff = make_order_staff("add_ordernote")
    order_services.add_order_note(
        order_id=order.id,
        actor=staff,
        visibility=NoteVisibility.INTERNAL,
        body="INTERNAL_SECRET_NOTE_BODY",
        idempotency_key="customer-api-internal-note-1",
    )
    order_services.add_order_note(
        order_id=order.id,
        actor=staff,
        visibility=NoteVisibility.CUSTOMER_VISIBLE,
        body="Visible customer update",
        idempotency_key="customer-api-visible-note-1",
    )

    # A second owner order and a foreign order.
    second_quote = make_accepted_quote(owner, base_price_toman=2000)
    second_order = create_order_from_quote(second_quote, address_id=None)
    other_quote, other_response = make_order_via_api(other_client, other)
    assert other_response.status_code == 201
    other_order = Order.objects.get(pk=other_response.json()["id"])

    listing = owner_client.get(CUSTOMER_ORDERS)
    assert listing.status_code == 200, listing.content
    body = listing.json()
    assert body["count"] == 2
    listed_ids = {row["id"] for row in body["results"]}
    assert listed_ids == {str(order.id), str(second_order.id)}
    assert str(other_order.id) not in listed_ids
    summary = body["results"][0]
    assert set(summary) == {
        "id",
        "order_number",
        "status",
        "channel",
        "fulfillment_mode",
        "currency",
        "subtotal_toman",
        "adjustments_total_toman",
        "grand_total_toman",
        "current_revision_number",
        "created_at",
        "updated_at",
    }
    assert "INTERNAL_SECRET_NOTE_BODY" not in listing.content.decode()
    _assert_safe(listing)

    detail = owner_client.get(f"{CUSTOMER_ORDERS}{order.id}/")
    assert detail.status_code == 200, detail.content
    detail_body = detail.json()
    assert detail_body["id"] == str(order.id)
    assert detail_body["order_number"] == order.order_number
    assert [note["body"] for note in detail_body["notes"]] == [
        "Visible customer update"
    ]
    assert "INTERNAL_SECRET_NOTE_BODY" not in detail.content.decode()
    assert "author_id" not in detail_body["notes"][0]
    assert set(detail_body["notes"][0]) == {
        "id",
        "visibility",
        "body",
        "created_at",
    }
    history_entry = detail_body["status_history"][0]
    assert set(history_entry) == {
        "sequence",
        "from_status",
        "to_status",
        "reason",
        "created_at",
    }
    assert detail_body["address"]["city"] == "Tehran"
    _assert_safe(detail)

    # Query-string probes cannot enable internal fields.
    probed = owner_client.get(
        f"{CUSTOMER_ORDERS}{order.id}/?include_internal=true&debug=1"
    )
    assert probed.status_code == 200
    assert "INTERNAL_SECRET_NOTE_BODY" not in probed.content.decode()
    _assert_safe(probed)

    # Cross-owner and missing resources are indistinguishable generic 404s.
    cross = owner_client.get(f"{CUSTOMER_ORDERS}{other_order.id}/")
    assert cross.status_code == 404
    assert cross.json()["error"]["code"] == "not_found"
    assert other_order.order_number not in cross.content.decode()
    missing = owner_client.get(f"{CUSTOMER_ORDERS}{uuid4()}/")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert cross.json()["error"]["message"] == missing.json()["error"]["message"]
    malformed = owner_client.get(f"{CUSTOMER_ORDERS}not-a-uuid/")
    assert malformed.status_code == 404

    # Foreign customer's list never includes owner data.
    other_listing = other_client.get(CUSTOMER_ORDERS)
    assert other_listing.status_code == 200
    assert other_listing.json()["count"] == 1
    assert other_listing.json()["results"][0]["id"] == str(other_order.id)

    # Pagination: add enough synthetic rows to cross the default page size.
    for _ in range(20):
        _raw_order(owner, staff)
    page1 = owner_client.get(f"{CUSTOMER_ORDERS}?page=1")
    assert page1.status_code == 200
    page1_body = page1.json()
    assert page1_body["count"] == 22
    assert len(page1_body["results"]) == 20
    assert page1_body["next"] is not None
    page2 = owner_client.get(f"{CUSTOMER_ORDERS}?page=2")
    assert page2.status_code == 200
    assert len(page2.json()["results"]) == 2
    assert page2.json()["next"] is None
    bad_page = owner_client.get(f"{CUSTOMER_ORDERS}?page=999")
    assert bad_page.status_code == 404
    assert bad_page.json()["error"]["code"] == "not_found"


def test_customer_order_filters_search_and_ordering():
    owner = make_order_customer()
    client = api_client_for(owner.user)
    first_quote = make_accepted_quote(owner, base_price_toman=1000)
    first = create_order_from_quote(first_quote, address_id=None)
    second_quote = make_accepted_quote(owner, base_price_toman=2000)
    second = create_order_from_quote(second_quote, address_id=None)
    assert first.grand_total_toman == 1250
    assert second.grand_total_toman == 2250

    staff = make_order_staff("change_orderstatus")
    order_services.transition_order(
        order_id=first.id,
        actor=staff,
        target_status=OrderStatus.ON_HOLD,
        expected_status=OrderStatus.AWAITING_PAYMENT,
        expected_revision=1,
        reason="Synthetic hold for filter",
        idempotency_key="customer-api-filter-hold-1",
    )

    filtered = client.get(f"{CUSTOMER_ORDERS}?status=on_hold")
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 1
    assert filtered.json()["results"][0]["id"] == str(first.id)

    none_status = client.get(f"{CUSTOMER_ORDERS}?status=cancelled")
    assert none_status.status_code == 200
    assert none_status.json()["count"] == 0

    searched = client.get(
        f"{CUSTOMER_ORDERS}?search={second.order_number[-12:]}"
    )
    assert searched.status_code == 200
    assert searched.json()["count"] == 1
    assert searched.json()["results"][0]["id"] == str(second.id)

    ascending = client.get(f"{CUSTOMER_ORDERS}?ordering=grand_total_toman")
    assert ascending.status_code == 200
    assert [row["id"] for row in ascending.json()["results"]] == [
        str(first.id),
        str(second.id),
    ]
    descending = client.get(f"{CUSTOMER_ORDERS}?ordering=-grand_total_toman")
    assert [row["id"] for row in descending.json()["results"]] == [
        str(second.id),
        str(first.id),
    ]

    # Unsupported ordering/filter fields are ignored or rejected safely.
    now = timezone.now()
    future = (now + timedelta(days=1)).isoformat()
    past = (now - timedelta(days=1)).isoformat()
    in_window = client.get(
        CUSTOMER_ORDERS,
        {"created_after": past, "created_before": future},
    )
    assert in_window.status_code == 200, in_window.content
    assert in_window.json()["count"] == 2
    outside = client.get(CUSTOMER_ORDERS, {"created_before": past})
    assert outside.status_code == 200
    assert outside.json()["count"] == 0
    invalid_date = client.get(CUSTOMER_ORDERS, {"created_after": "not-a-date"})
    assert invalid_date.status_code == 400
    assert invalid_date.json()["error"]["code"] == "invalid"

    # Customer filter cannot select another customer's records.
    other = make_order_customer()
    other_quote = make_accepted_quote(other)
    other_order = create_order_from_quote(other_quote, address_id=None)
    probe = client.get(
        f"{CUSTOMER_ORDERS}?customer={other.id}&channel=online"
    )
    assert probe.status_code == 200
    assert probe.json()["count"] == 2
    assert str(other_order.id) not in {
        row["id"] for row in probe.json()["results"]
    }


def test_customer_convert_api_success_replay_conflict_and_tampering():
    customer = make_order_customer()
    client = api_client_for(customer.user)
    quote = make_accepted_quote(customer)
    address = customer.addresses.get(is_default=True)

    missing_header = _convert_post(
        client, quote, key=None, address_id=str(address.id)
    )
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"

    short_key = _convert_post(
        client, quote, key="short", address_id=str(address.id)
    )
    assert short_key.status_code == 400
    assert short_key.json()["error"]["code"] == "invalid_idempotency_key"

    for tampered in (
        {"grand_total_toman": 1},
        {"subtotal_toman": 0},
        {"status": "cancelled"},
        {"channel": "in_person"},
        {"fulfillment_mode": "pickup"},
        {"customer": str(customer.id)},
        {"currency": "IRR"},
    ):
        response = _convert_post(
            client,
            quote,
            key="customer-tamper-key-01",
            address_id=str(address.id),
            **tampered,
        )
        assert response.status_code == 400, (tampered, response.content)
        assert response.json()["error"]["code"] == "invalid"
        field = next(iter(tampered))
        assert field in response.json()["error"]["details"]
    assert Order.objects.count() == 0

    wrong_address = _convert_post(
        client,
        quote,
        key="customer-wrong-address-key",
        address_id=str(uuid4()),
    )
    assert wrong_address.status_code == 400
    assert wrong_address.json()["error"]["code"] == "invalid_order_input"
    assert "address_id" in wrong_address.content.decode()
    assert Order.objects.count() == 0

    payload = {
        "quote": str(quote.id),
        "address_id": str(address.id),
        "request_id": "req-customer-convert-1",
    }
    created = client.post(
        f"{CUSTOMER_ORDERS}from-quote/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-convert-key-01",
    )
    assert created.status_code == 201, created.content
    body = created.json()
    order_id = body["id"]
    assert body["order_number"].startswith("ORD-")
    assert body["grand_total_toman"] == 1250
    assert body["address"]["receiver_name"] == ADDRESS_BASE["receiver_name"]
    _assert_safe(created)
    assert Order.objects.count() == 1
    assert AuditLog.objects.filter(
        action="orders.order.created", entity_id=order_id
    ).count() == 1

    replay = client.post(
        f"{CUSTOMER_ORDERS}from-quote/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-convert-key-01",
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == order_id
    assert Order.objects.count() == 1
    assert AuditLog.objects.filter(
        action="orders.order.created", entity_id=order_id
    ).count() == 1
    assert OrderIdempotencyRecord.objects.filter(
        operation="order.convert.customer",
        idempotency_key="customer-convert-key-01",
    ).count() == 1

    conflict = client.post(
        f"{CUSTOMER_ORDERS}from-quote/",
        payload | {"request_id": "req-customer-convert-changed"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-convert-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    different_key = client.post(
        f"{CUSTOMER_ORDERS}from-quote/",
        payload | {"request_id": "req-customer-convert-2"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-convert-key-02",
    )
    assert different_key.status_code == 409
    assert different_key.json()["error"]["code"] == "quote_already_converted"
    assert Order.objects.count() == 1

    # Historical order snapshot and totals do not change when catalog or
    # customer address rows change later.
    item = Order.objects.get(pk=order_id).revisions.get(
        revision_number=1
    ).items.get()
    item.product.name = "Renamed after order"
    item.product.save(update_fields=["name", "updated_at"])
    address.city = "Changed City"
    address.save(update_fields=["city", "updated_at"])
    detail = client.get(f"{CUSTOMER_ORDERS}{order_id}/")
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["grand_total_toman"] == 1250
    assert detail_body["items"][0]["target_name"] != "Renamed after order"
    assert detail_body["address"]["city"] == "Tehran"


def test_customer_convert_api_eligibility_ownership_and_guest_access(
    monkeypatch,
):
    owner = make_order_customer()
    other = make_order_customer()
    owner_client = api_client_for(owner.user)
    other_client = api_client_for(other.user)

    # Unissued/unaccepted quotes cannot be converted.
    issued_only = issue_test_quote(owner, accept=False)
    unaccepted = _convert_post(
        owner_client, issued_only, key="customer-unaccepted-key-1"
    )
    assert unaccepted.status_code == 409
    assert unaccepted.json()["error"]["code"] == "quote_not_convertible"

    expired = make_accepted_quote(owner)
    future = timezone.now() + timedelta(days=2)
    monkeypatch.setattr(order_services, "database_now", lambda: future)
    expired_response = _convert_post(
        owner_client, expired, key="customer-expired-key-1"
    )
    assert expired_response.status_code == 409
    assert expired_response.json()["error"]["code"] == "quote_expired"
    monkeypatch.undo()

    # Cross-owner quote conversion returns a generic 404 without quote data.
    foreign_quote = make_accepted_quote(other)
    cross = _convert_post(
        owner_client, foreign_quote, key="customer-cross-key-1"
    )
    assert cross.status_code == 404
    assert cross.json()["error"]["code"] == "quote_not_found"
    assert foreign_quote.quote_number not in cross.content.decode()
    missing = _convert_post(
        owner_client, type("Q", (), {"id": uuid4()})(), key="customer-missing-key"
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "quote_not_found"
    assert cross.json()["error"]["message"] == missing.json()["error"]["message"]

    # Online orders must use a saved address of the owner.
    own_quote = make_accepted_quote(owner)
    other_address = make_customer_address(other)
    address_cross = _convert_post(
        owner_client,
        own_quote,
        key="customer-address-cross-key",
        address_id=str(other_address.id),
    )
    assert address_cross.status_code == 400
    assert address_cross.json()["error"]["code"] == "invalid_order_input"

    # Explicit address payload is not accepted on the online route.
    explicit = _convert_post(
        owner_client,
        own_quote,
        key="customer-explicit-address",
        address={
            key: value
            for key, value in ADDRESS_BASE.items()
            if key != "label"
        },
    )
    assert explicit.status_code == 400
    assert explicit.json()["error"]["code"] == "invalid"
    assert "address" in explicit.json()["error"]["details"]

    # Guest and staff actors cannot use customer routes.
    from rest_framework.test import APIClient

    guest = APIClient()
    anonymous_list = guest.get(CUSTOMER_ORDERS)
    assert anonymous_list.status_code == 401
    anonymous_convert = guest.post(
        f"{CUSTOMER_ORDERS}from-quote/",
        {"quote": str(own_quote.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY="guest-convert-key-1",
    )
    assert anonymous_convert.status_code == 401

    staff = create_staff(username="orders-customer-route-staff")
    staff_client = api_client_for(staff)
    assert staff_client.get(CUSTOMER_ORDERS).status_code == 403
    staff_convert = staff_client.post(
        f"{CUSTOMER_ORDERS}from-quote/",
        {"quote": str(own_quote.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-customer-route-key",
    )
    assert staff_convert.status_code == 403
    assert Order.objects.count() == 0


def test_customer_cancellation_request_withdraw_and_review_flow():
    customer = make_order_customer()
    client = api_client_for(customer.user)
    order, _quote = make_order_for_customer(customer)
    other = make_order_customer()
    other_client = api_client_for(other.user)

    # Cross-owner cancellation request is a generic 404.
    cross = other_client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        {"reason": "Not mine"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-cancel-cross-key-1",
    )
    assert cross.status_code == 404
    assert cross.json()["error"]["code"] == "order_not_found"

    missing_header = client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        {"reason": "Customer changed mind"},
        format="json",
    )
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"

    blank_reason = client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        {"reason": "   "},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-cancel-blank-key-1",
    )
    assert blank_reason.status_code == 400
    assert blank_reason.json()["error"]["code"] == "invalid"

    tampered = client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        {"reason": "Customer changed mind", "status": "approved"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-cancel-tamper-key",
    )
    assert tampered.status_code == 400
    assert tampered.json()["error"]["code"] == "invalid"

    payload = {"reason": "Customer changed mind", "request_id": "req-cancel-1"}
    requested = client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-cancel-key-01",
    )
    assert requested.status_code == 201, requested.content
    cancellation = requested.json()
    cancellation_id = cancellation["id"]
    assert cancellation["status"] == CancellationRequestStatus.PENDING
    assert cancellation["order_id"] == str(order.id)
    assert cancellation["order_status"] == OrderStatus.CANCELLATION_REQUESTED
    assert cancellation["reason"] == "Customer changed mind"
    assert cancellation["previous_order_status"] == OrderStatus.AWAITING_PAYMENT
    assert cancellation["decision_reason"] == ""
    assert cancellation["reviewed_at"] is None
    assert set(cancellation) == {
        "id",
        "order_id",
        "order_status",
        "status",
        "reason",
        "previous_order_status",
        "decision_reason",
        "reviewed_at",
        "created_at",
    }
    _assert_safe(requested)
    assert Order.objects.get(pk=order.id).status == OrderStatus.CANCELLATION_REQUESTED

    replay = client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-cancel-key-01",
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == cancellation_id
    assert OrderCancellationRequest.objects.filter(order=order).count() == 1

    conflict = client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        {"reason": "Different reason", "request_id": "req-cancel-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-cancel-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    second = client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        {"reason": "Second pending request", "request_id": "req-cancel-2"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-cancel-key-02",
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "cancellation_request_exists"

    withdraw_url = (
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/"
        f"{cancellation_id}/withdraw/"
    )
    cross_withdraw = other_client.post(
        withdraw_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-withdraw-cross-key",
    )
    assert cross_withdraw.status_code == 404
    assert cross_withdraw.json()["error"]["code"] == "order_not_found"

    missing_withdraw_header = client.post(withdraw_url, {}, format="json")
    assert missing_withdraw_header.status_code == 400
    assert (
        missing_withdraw_header.json()["error"]["code"]
        == "invalid_idempotency_key"
    )

    withdrawn = client.post(
        withdraw_url,
        {"reason": "Resolved with support", "request_id": "req-withdraw-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-withdraw-key-01",
    )
    assert withdrawn.status_code == 200, withdrawn.content
    withdrawn_body = withdrawn.json()
    assert withdrawn_body["status"] == CancellationRequestStatus.WITHDRAWN
    assert withdrawn_body["order_status"] == OrderStatus.AWAITING_PAYMENT
    assert withdrawn_body["decision_reason"] == "Resolved with support"
    assert withdrawn_body["reviewed_at"] is not None
    assert Order.objects.get(pk=order.id).status == OrderStatus.AWAITING_PAYMENT
    assert AuditLog.objects.filter(
        action="orders.cancellation.withdrawn", entity_id=str(order.id)
    ).count() == 1

    replay_withdraw = client.post(
        withdraw_url,
        {"reason": "Resolved with support", "request_id": "req-withdraw-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-withdraw-key-01",
    )
    assert replay_withdraw.status_code == 200
    assert replay_withdraw.json()["status"] == CancellationRequestStatus.WITHDRAWN

    repeat_withdraw = client.post(
        withdraw_url,
        {"reason": "Again", "request_id": "req-withdraw-2"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-withdraw-key-02",
    )
    assert repeat_withdraw.status_code == 409
    assert repeat_withdraw.json()["error"]["code"] == "order_conflict"

    # Staff approval of a fresh request cancels the order; then no further
    # cancellation requests are accepted.
    second_request = client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        {"reason": "Please cancel", "request_id": "req-cancel-3"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-cancel-key-03",
    )
    assert second_request.status_code == 201
    second_id = second_request.json()["id"]

    viewer = make_order_staff("view_order")
    reviewer = make_order_staff("review_order_cancellation")
    viewer_client = api_client_for(viewer)
    reviewer_client = api_client_for(reviewer)
    approve_url = (
        f"{STAFF_ORDERS}{order.id}/cancellation-requests/{second_id}/approve/"
    )
    denied = viewer_client.post(
        approve_url,
        {"decision_reason": "Approved"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-approve-denied-key-1",
    )
    assert denied.status_code == 403

    approved = reviewer_client.post(
        approve_url,
        {"decision_reason": "Approved by reviewer", "request_id": "req-approve-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-approve-key-01",
    )
    assert approved.status_code == 200, approved.content
    approved_body = approved.json()
    assert approved_body["status"] == CancellationRequestStatus.APPROVED
    assert approved_body["order_status"] == OrderStatus.CANCELLED
    assert approved_body["reviewer_id"] == str(reviewer.id)
    assert approved_body["decision_reason"] == "Approved by reviewer"

    cancelled_order = Order.objects.get(pk=order.id)
    assert cancelled_order.status == OrderStatus.CANCELLED
    assert cancelled_order.cancelled_at is not None
    assert cancelled_order.cancelled_by_id == reviewer.id
    assert cancelled_order.cancellation_reason == "Approved by reviewer"
    assert AuditLog.objects.filter(
        action="orders.cancellation.approved", entity_id=str(order.id)
    ).count() == 1

    after_cancel = client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        {"reason": "Too late", "request_id": "req-cancel-4"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-cancel-key-04",
    )
    assert after_cancel.status_code == 409
    assert after_cancel.json()["error"]["code"] == "cancellation_not_allowed"

    after_approve_withdraw = client.post(
        withdraw_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-withdraw-key-03",
    )
    assert after_approve_withdraw.status_code == 409
    assert after_approve_withdraw.json()["error"]["code"] == "order_conflict"

    detail = client.get(f"{CUSTOMER_ORDERS}{order.id}/")
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["status"] == OrderStatus.CANCELLED
    assert detail_body["cancellation_reason"] == "Approved by reviewer"
    assert detail_body["cancelled_at"] is not None
    assert len(detail_body["cancellation_requests"]) == 2
    _assert_safe(detail)


def test_customer_cancellation_production_guard_and_staff_route_isolation():
    customer = make_order_customer()
    client = api_client_for(customer.user)
    order, _quote = make_order_for_customer(customer)
    history_actor = make_order_staff()
    # Move the order into a reserved production-started status directly to
    # verify the cancellation guard fails closed through the API.
    OrderStatusHistory.objects.create(
        order=order,
        sequence=2,
        from_status=OrderStatus.AWAITING_PAYMENT,
        to_status=OrderStatus.IN_PRODUCTION,
        actor=history_actor,
        reason="Synthetic production-started state",
    )
    Order.objects.filter(pk=order.pk).update(status=OrderStatus.IN_PRODUCTION)

    blocked = client.post(
        f"{CUSTOMER_ORDERS}{order.id}/cancellation-requests/",
        {"reason": "Cancel after production"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="customer-cancel-production-key",
    )
    assert blocked.status_code == 409
    assert (
        blocked.json()["error"]["code"]
        == "production_started_cancellation_forbidden"
    )
    assert OrderCancellationRequest.objects.filter(order=order).count() == 0

    # Customer cannot use staff order routes.
    for method, path in (
        ("get", STAFF_ORDERS),
        ("get", f"{STAFF_ORDERS}{order.id}/"),
        ("post", f"{STAFF_ORDERS}{order.id}/transition/"),
        ("post", f"{STAFF_ORDERS}{order.id}/revisions/"),
        ("post", f"{STAFF_ORDERS}{order.id}/notes/"),
        ("get", f"{STAFF_ORDERS}{order.id}/cancellation-requests/"),
        ("post", f"{STAFF_ORDERS}from-quote/"),
    ):
        response = getattr(client, method)(
            path,
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="customer-staff-route-probe",
        )
        assert response.status_code == 403, (method, path, response.content)

    # Anonymous cannot use staff order routes.
    from rest_framework.test import APIClient

    guest = APIClient()
    assert guest.get(STAFF_ORDERS).status_code == 401

    # Staff without exact order permissions are denied, including read.
    no_perm_staff = make_order_staff()
    staff_client = api_client_for(no_perm_staff)
    assert staff_client.get(STAFF_ORDERS).status_code == 403
    assert staff_client.get(f"{STAFF_ORDERS}{order.id}/").status_code == 403
    denied_convert = staff_client.post(
        f"{STAFF_ORDERS}from-quote/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-no-perm-convert-key",
    )
    assert denied_convert.status_code == 403
    assert denied_convert.json()["error"]["code"] == "permission_denied"

    # Staff with view_order can read but not mutate.
    viewer = make_order_staff("view_order")
    viewer_client = api_client_for(viewer)
    assert viewer_client.get(STAFF_ORDERS).status_code == 200
    assert viewer_client.get(f"{STAFF_ORDERS}{order.id}/").status_code == 200
    denied_note = viewer_client.post(
        f"{STAFF_ORDERS}{order.id}/notes/",
        {"visibility": "internal", "body": "not allowed"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-viewer-note-denied",
    )
    assert denied_note.status_code == 403
    assert OrderNote.objects.filter(order=order).count() == 0
