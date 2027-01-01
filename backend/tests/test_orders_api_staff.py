"""Staff order API integration tests on PostgreSQL.

Covers exact permission gating, conversion channels/fulfillment, active status
transitions, immutable revisions (metadata and priced), notes and the
cancellation request/withdraw/review workflow including self-approval and
production-started guards.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.orders import services as order_services
from apps.orders.constants import (
    CancellationRequestStatus,
    FulfillmentMode,
    NoteVisibility,
    OrderChannel,
    OrderStatus,
    RevisionType,
)
from apps.orders.models import (
    Order,
    OrderAddressSnapshot,
    OrderCancellationRequest,
    OrderContactSnapshot,
    OrderIdempotencyRecord,
    OrderNote,
    OrderRevision,
    OrderStatusHistory,
)
from apps.orders.snapshots import verify_order_integrity
from tests.orders_helpers import (
    ADDRESS_BASE,
    ADDRESS_INPUT,
    api_client_for,
    create_order_from_quote,
    issue_test_quote,
    make_accepted_quote,
    make_customer_address,
    make_order_customer,
    make_order_for_customer,
    make_order_staff,
)
from tests.pricing_helpers import grant_pricing_permissions, make_actor

pytestmark = pytest.mark.django_db

CUSTOMER_ORDERS = "/api/v1/orders/"
STAFF_ORDERS = "/api/v1/orders/admin/"

FORBIDDEN_STAFF_TOKENS = (
    "snapshot_hash",
    '"snapshot"',
    "internal_breakdown",
    "internal_notes",
    "attribute_schema_snapshot",
    "rate_formula_snapshot",
    "Traceback",
    "psycopg",
    "duplicate key",
)


def _assert_safe(response):
    text = response.content.decode()
    for forbidden in FORBIDDEN_STAFF_TOKENS:
        assert forbidden not in text, forbidden


def _post(client, url, payload, key=None):
    headers = {"HTTP_IDEMPOTENCY_KEY": key} if key is not None else {}
    return client.post(url, payload, format="json", **headers)


def _move_status_raw(order, staff, target):
    current = Order.objects.get(pk=order.pk).status
    sequence = OrderStatusHistory.objects.filter(order=order).count() + 1
    OrderStatusHistory.objects.create(
        order=order,
        sequence=sequence,
        from_status=current,
        to_status=target,
        actor=staff,
        reason="Synthetic direct status move",
    )
    Order.objects.filter(pk=order.pk).update(status=target)


def _convert_url():
    return f"{STAFF_ORDERS}from-quote/"


def _staff_convert(client, quote, *, key, **extra):
    payload = {"quote": str(quote.id), **extra}
    return _post(client, _convert_url(), payload, key)


def test_staff_order_list_detail_filters_ordering_redaction_and_immutability():
    customer = make_order_customer()
    other = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    other_order, _other_quote = make_order_for_customer(other)

    converter = make_order_staff("convert_pricequote", "add_ordernote")
    staff_quote = make_accepted_quote(other, base_price_toman=2000)
    pickup_order = create_order_from_quote(
        staff_quote,
        actor=converter,
        channel=OrderChannel.IN_PERSON,
        fulfillment_mode=FulfillmentMode.PICKUP,
        key="staff-list-pickup-convert-key",
    )
    note = order_services.add_order_note(
        order_id=order.id,
        actor=converter,
        visibility=NoteVisibility.INTERNAL,
        body="INTERNAL_STAFF_NOTE_BODY",
        idempotency_key="staff-list-note-key-1",
    )
    assert pickup_order.pk is not None
    assert note.pk is not None

    viewer = make_order_staff("view_order")
    viewer_client = api_client_for(viewer)
    no_perm_client = api_client_for(make_order_staff())

    # Exact read permission gating.
    assert APIClient().get(STAFF_ORDERS).status_code == 401
    assert no_perm_client.get(STAFF_ORDERS).status_code == 403
    assert no_perm_client.get(f"{STAFF_ORDERS}{order.id}/").status_code == 403
    assert viewer_client.get(f"{STAFF_ORDERS}{order.id}/").status_code == 200

    listing = viewer_client.get(STAFF_ORDERS)
    assert listing.status_code == 200, listing.content
    body = listing.json()
    assert body["count"] == 3
    summary = body["results"][0]
    assert set(summary) == {
        "id",
        "order_number",
        "status",
        "channel",
        "fulfillment_mode",
        "customer_id",
        "customer_group_id",
        "currency",
        "subtotal_toman",
        "adjustments_total_toman",
        "grand_total_toman",
        "current_revision_number",
        "created_by_id",
        "confirmed_at",
        "on_hold_at",
        "cancelled_at",
        "created_at",
        "updated_at",
    }
    _assert_safe(listing)

    detail = viewer_client.get(f"{STAFF_ORDERS}{order.id}/")
    assert detail.status_code == 200, detail.content
    detail_body = detail.json()
    assert set(detail_body) == set(summary) | {
        "artwork",
        "contact",
        "address",
        "items",
        "notes",
        "status_history",
        "cancellation_requests",
        "revisions",
        "on_hold_by_id",
        "on_hold_reason",
        "cancelled_by_id",
        "cancellation_reason",
    }
    assert detail_body["customer_id"] == str(customer.id)
    assert detail_body["created_by_id"] == str(customer.user_id)
    assert detail_body["channel"] == OrderChannel.ONLINE
    assert detail_body["fulfillment_mode"] == FulfillmentMode.DELIVERY
    assert detail_body["items"][0]["line_total_toman"] == 1250
    assert detail_body["items"][0]["currency"] == "TOM"
    assert detail_body["items"][0]["selected_production_method_id"] is None
    assert detail_body["items"][0]["attribute_values"] == {}
    assert set(detail_body["items"][0]) == {
        "line_number",
        "kind",
        "target_kind",
        "target_name",
        "target_reference",
        "quantity",
        "selected_production_method_id",
        "attribute_values",
        "components",
        "adjustments",
        "line_total_toman",
        "currency",
    }
    assert detail_body["notes"][0]["body"] == "INTERNAL_STAFF_NOTE_BODY"
    assert detail_body["notes"][0]["author_id"] == str(converter.id)
    assert set(detail_body["notes"][0]) == {
        "id",
        "visibility",
        "body",
        "author_id",
        "request_id",
        "created_at",
    }
    assert detail_body["status_history"][0]["actor_id"] == str(customer.user_id)
    assert detail_body["status_history"][0]["system_actor"] == ""
    assert set(detail_body["status_history"][0]) == {
        "sequence",
        "from_status",
        "to_status",
        "actor_id",
        "system_actor",
        "reason",
        "request_id",
        "created_at",
    }
    revision = detail_body["revisions"][0]
    assert revision["revision_number"] == 1
    assert revision["revision_type"] == RevisionType.INITIAL
    assert revision["source_quote_id"] == str(_quote.id)
    assert revision["previous_revision_number"] is None
    assert revision["actor_id"] == str(customer.user_id)
    assert revision["diff"] == {}
    assert set(revision) == {
        "revision_number",
        "revision_type",
        "fulfillment_mode",
        "source_quote_id",
        "previous_revision_number",
        "change_reason",
        "actor_id",
        "diff",
        "request_id",
        "created_at",
    }
    assert "INTERNAL_STAFF_NOTE_BODY" in detail.content.decode()
    _assert_safe(detail)

    # Filters: status, customer, channel, date range.
    by_customer = viewer_client.get(STAFF_ORDERS, {"customer": str(other.id)})
    assert by_customer.status_code == 200
    assert by_customer.json()["count"] == 2
    assert str(order.id) not in {
        row["id"] for row in by_customer.json()["results"]
    }
    by_channel = viewer_client.get(STAFF_ORDERS, {"channel": "in_person"})
    assert by_channel.status_code == 200
    assert by_channel.json()["count"] == 1
    assert by_channel.json()["results"][0]["id"] == str(pickup_order.id)
    by_status = viewer_client.get(STAFF_ORDERS, {"status": "on_hold"})
    assert by_status.status_code == 200
    assert by_status.json()["count"] == 0

    now = timezone.now()
    in_window = viewer_client.get(
        STAFF_ORDERS,
        {
            "created_after": (now - timedelta(days=1)).isoformat(),
            "created_before": (now + timedelta(days=1)).isoformat(),
        },
    )
    assert in_window.status_code == 200
    assert in_window.json()["count"] == 3
    outside = viewer_client.get(
        STAFF_ORDERS,
        {"created_before": (now - timedelta(days=1)).isoformat()},
    )
    assert outside.status_code == 200
    assert outside.json()["count"] == 0
    assert (
        viewer_client.get(STAFF_ORDERS, {"created_after": "bad"}).status_code
        == 400
    )

    # Search by order number and customer phone.
    searched_number = viewer_client.get(
        STAFF_ORDERS, {"search": order.order_number}
    )
    assert searched_number.status_code == 200
    assert searched_number.json()["count"] == 1
    assert searched_number.json()["results"][0]["id"] == str(order.id)
    searched_phone = viewer_client.get(
        STAFF_ORDERS, {"search": customer.user.phone_number}
    )
    assert searched_phone.status_code == 200
    assert searched_phone.json()["count"] == 1
    assert searched_phone.json()["results"][0]["id"] == str(order.id)

    # Controlled ordering.
    ascending = viewer_client.get(
        STAFF_ORDERS, {"ordering": "grand_total_toman"}
    )
    assert ascending.status_code == 200
    totals = [row["grand_total_toman"] for row in ascending.json()["results"]]
    assert totals == sorted(totals)
    descending = viewer_client.get(
        STAFF_ORDERS, {"ordering": "-grand_total_toman"}
    )
    assert [row["grand_total_toman"] for row in descending.json()["results"]] == list(
        reversed(sorted(totals))
    )

    # No reorder route and no generic mutation verbs exist.
    for url in (
        f"{STAFF_ORDERS}{order.id}/reorder/",
        f"{CUSTOMER_ORDERS}{order.id}/reorder/",
        f"{STAFF_ORDERS}{order.id}/production-stop/",
    ):
        assert viewer_client.post(url, {}, format="json").status_code == 404
    for method in ("put", "patch", "delete"):
        assert getattr(viewer_client, method)(
            f"{STAFF_ORDERS}{order.id}/", {}, format="json"
        ).status_code == 405
    assert other_order.pk is not None


def test_staff_convert_api_channels_fulfillment_validation_and_idempotency(
    monkeypatch,
):
    customer = make_order_customer()
    address = customer.addresses.get(is_default=True)
    foreign = make_order_customer()
    foreign_address = foreign.addresses.get(is_default=True)
    converter = make_order_staff("convert_pricequote")
    converter_client = api_client_for(converter)

    # Exact convert permission does not grant read access.
    assert converter_client.get(STAFF_ORDERS).status_code == 403
    assert api_client_for(make_order_staff()).post(
        _convert_url(),
        {"quote": str(uuid4()), "channel": "in_person", "fulfillment_mode": "pickup"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="staff-no-convert-perm-key",
    ).status_code == 403

    quote = make_accepted_quote(customer)
    base_payload = {
        "quote": str(quote.id),
        "channel": OrderChannel.IN_PERSON,
        "fulfillment_mode": FulfillmentMode.PICKUP,
    }

    missing_header = _post(converter_client, _convert_url(), base_payload)
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"
    short_header = _post(
        converter_client, _convert_url(), base_payload, "short"
    )
    assert short_header.status_code == 400
    assert short_header.json()["error"]["code"] == "invalid_idempotency_key"

    for invalid_payload, field in (
        ({"quote": str(quote.id)}, "channel"),
        ({"quote": str(quote.id), "channel": "in_person"}, "fulfillment_mode"),
        (
            {**base_payload, "channel": "online"},
            "channel",
        ),
        (
            {**base_payload, "fulfillment_mode": "shipping"},
            "fulfillment_mode",
        ),
        ({**base_payload, "customer": str(customer.id)}, "customer"),
        ({**base_payload, "status": "cancelled"}, "status"),
        ({**base_payload, "grand_total_toman": 1}, "grand_total_toman"),
        ({**base_payload, "order_number": "ORD-" + "A" * 32}, "order_number"),
    ):
        response = _post(
            converter_client,
            _convert_url(),
            invalid_payload,
            "staff-convert-validation-key",
        )
        assert response.status_code == 400, (field, response.content)
        assert response.json()["error"]["code"] == "invalid"
        assert field in response.json()["error"]["details"]

    bad_contact = _staff_convert(
        converter_client,
        quote,
        key="staff-convert-bad-contact-key",
        contact={"receiver_name": "Staff Contact", "email": "not-an-email"},
    )
    assert bad_contact.status_code == 400
    assert bad_contact.json()["error"]["code"] == "invalid"
    assert "contact" in bad_contact.json()["error"]["details"]
    unknown_contact = _staff_convert(
        converter_client,
        quote,
        key="staff-convert-unknown-contact",
        contact={"unknown": "value"},
    )
    assert unknown_contact.status_code == 400
    assert unknown_contact.json()["error"]["code"] == "invalid"

    no_address = _staff_convert(
        converter_client,
        quote,
        key="staff-convert-no-address-key",
        channel=OrderChannel.ADMIN_CREATED,
        fulfillment_mode=FulfillmentMode.DELIVERY,
    )
    assert no_address.status_code == 400
    assert no_address.json()["error"]["code"] == "invalid_order_input"
    assert "address_id" in no_address.json()["error"]["details"]

    foreign_address_response = _staff_convert(
        converter_client,
        quote,
        key="staff-convert-foreign-address",
        channel=OrderChannel.ADMIN_CREATED,
        fulfillment_mode=FulfillmentMode.DELIVERY,
        address_id=str(foreign_address.id),
    )
    assert foreign_address_response.status_code == 400
    assert foreign_address_response.json()["error"]["code"] == "invalid_order_input"
    assert Order.objects.count() == 0

    # In-person pickup conversion without an address.
    payload = {
        **base_payload,
        "request_id": "req-staff-convert-1",
    }
    created = _post(
        converter_client,
        _convert_url(),
        payload,
        "staff-convert-pickup-key-01",
    )
    assert created.status_code == 201, created.content
    body = created.json()
    order_id = body["id"]
    assert body["order_number"].startswith("ORD-")
    assert body["channel"] == OrderChannel.IN_PERSON
    assert body["fulfillment_mode"] == FulfillmentMode.PICKUP
    assert body["address"] is None
    assert body["customer_id"] == str(customer.id)
    assert body["created_by_id"] == str(converter.id)
    assert body["status"] == OrderStatus.AWAITING_PAYMENT
    assert body["subtotal_toman"] == 1250
    assert body["grand_total_toman"] == 1250
    assert body["on_hold_by_id"] is None
    assert body["on_hold_reason"] == ""
    assert body["cancelled_by_id"] is None
    assert body["cancellation_reason"] == ""
    assert body["revisions"][0]["request_id"] == "req-staff-convert-1"
    _assert_safe(created)
    assert AuditLog.objects.filter(
        action="orders.order.created", entity_id=order_id
    ).count() == 1
    verify_order_integrity(Order.objects.get(pk=order_id))

    replay = _post(
        converter_client,
        _convert_url(),
        payload,
        "staff-convert-pickup-key-01",
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == order_id
    assert Order.objects.count() == 1
    assert OrderIdempotencyRecord.objects.filter(
        operation="order.convert.staff",
        idempotency_key="staff-convert-pickup-key-01",
    ).count() == 1

    conflict = _post(
        converter_client,
        _convert_url(),
        payload | {"request_id": "req-staff-convert-changed"},
        "staff-convert-pickup-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    already_converted = _staff_convert(
        converter_client,
        quote,
        key="staff-convert-reuse-key",
        channel=OrderChannel.IN_PERSON,
        fulfillment_mode=FulfillmentMode.PICKUP,
    )
    assert already_converted.status_code == 409
    assert already_converted.json()["error"]["code"] == "quote_already_converted"

    # Admin-created delivery with explicit address and contact override.
    quote2 = make_accepted_quote(customer)
    admin_order = _staff_convert(
        converter_client,
        quote2,
        key="staff-convert-admin-delivery-key",
        channel=OrderChannel.ADMIN_CREATED,
        fulfillment_mode=FulfillmentMode.DELIVERY,
        contact={
            "receiver_name": "Staff Receiver",
            "phone": "09129999999",
            "email": "staff@example.test",
        },
        address=ADDRESS_INPUT,
        request_id="req-staff-convert-2",
    )
    assert admin_order.status_code == 201, admin_order.content
    admin_body = admin_order.json()
    assert admin_body["channel"] == OrderChannel.ADMIN_CREATED
    assert admin_body["fulfillment_mode"] == FulfillmentMode.DELIVERY
    assert admin_body["contact"]["receiver_name"] == "Staff Receiver"
    assert admin_body["contact"]["phone"] == "09129999999"
    assert admin_body["address"]["address_line"] == ADDRESS_INPUT["address_line"]
    assert admin_body["address"]["postal_code"] == ADDRESS_INPUT["postal_code"]
    verify_order_integrity(Order.objects.get(pk=admin_body["id"]))

    # Admin-created delivery using the target customer's saved address.
    quote3 = make_accepted_quote(customer)
    saved_address_order = _staff_convert(
        converter_client,
        quote3,
        key="staff-convert-saved-address-key",
        channel=OrderChannel.ADMIN_CREATED,
        fulfillment_mode=FulfillmentMode.DELIVERY,
        address_id=str(address.id),
    )
    assert saved_address_order.status_code == 201, saved_address_order.content
    assert (
        saved_address_order.json()["address"]["receiver_name"]
        == ADDRESS_BASE["receiver_name"]
    )

    # Pickup with an explicit optional address snapshot is allowed.
    quote4 = make_accepted_quote(customer)
    pickup_with_address = _staff_convert(
        converter_client,
        quote4,
        key="staff-convert-pickup-address-key",
        channel=OrderChannel.IN_PERSON,
        fulfillment_mode=FulfillmentMode.PICKUP,
        address=ADDRESS_INPUT,
    )
    assert pickup_with_address.status_code == 201, pickup_with_address.content
    assert pickup_with_address.json()["fulfillment_mode"] == FulfillmentMode.PICKUP
    assert pickup_with_address.json()["address"]["city"] == ADDRESS_INPUT["city"]
    verify_order_integrity(Order.objects.get(pk=pickup_with_address.json()["id"]))

    # Ineligible quotes fail closed with controlled codes.
    unaccepted = issue_test_quote(customer, accept=False)
    unaccepted_response = _staff_convert(
        converter_client,
        unaccepted,
        key="staff-convert-unaccepted-key",
        channel=OrderChannel.IN_PERSON,
        fulfillment_mode=FulfillmentMode.PICKUP,
    )
    assert unaccepted_response.status_code == 409
    assert unaccepted_response.json()["error"]["code"] == "quote_not_convertible"

    expired = make_accepted_quote(customer)
    future = timezone.now() + timedelta(days=2)
    monkeypatch.setattr(order_services, "database_now", lambda: future)
    expired_response = _staff_convert(
        converter_client,
        expired,
        key="staff-convert-expired-key",
        channel=OrderChannel.IN_PERSON,
        fulfillment_mode=FulfillmentMode.PICKUP,
    )
    assert expired_response.status_code == 409
    assert expired_response.json()["error"]["code"] == "quote_expired"
    monkeypatch.undo()

    missing_quote = _post(
        converter_client,
        _convert_url(),
        {
            "quote": str(uuid4()),
            "channel": OrderChannel.IN_PERSON,
            "fulfillment_mode": FulfillmentMode.PICKUP,
        },
        "staff-convert-missing-quote-key",
    )
    assert missing_quote.status_code == 404
    assert missing_quote.json()["error"]["code"] == "quote_not_found"


def test_staff_transition_api_hold_resume_conflict_and_reserved_fail_closed():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("change_orderstatus")
    client = api_client_for(staff)
    url = f"{STAFF_ORDERS}{order.id}/transition/"

    base = {
        "target_status": OrderStatus.ON_HOLD,
        "expected_status": OrderStatus.AWAITING_PAYMENT,
        "expected_revision": 1,
        "reason": "Synthetic hold reason",
        "request_id": "req-transition-1",
    }

    missing_header = _post(client, url, base)
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"

    for invalid_payload, field in (
        (base | {"target_status": "bogus"}, "target_status"),
        (base | {"expected_status": "bogus"}, "expected_status"),
        (base | {"expected_revision": 0}, "expected_revision"),
        (base | {"expected_revision": 1.0}, "expected_revision"),
        (base | {"expected_revision": True}, "expected_revision"),
        (base | {"reason": "   "}, "reason"),
        (base | {"status": "on_hold"}, "status"),
        (base | {"on_hold_reason": "tamper"}, "on_hold_reason"),
    ):
        response = _post(
            client, url, invalid_payload, "transition-validation-key"
        )
        assert response.status_code == 400, (field, response.content)
        assert response.json()["error"]["code"] == "invalid"
        assert field in response.json()["error"]["details"]

    for target, code in (
        (OrderStatus.CANCELLED, "invalid_order_transition"),
        (OrderStatus.CANCELLATION_REQUESTED, "invalid_order_transition"),
        (OrderStatus.IN_PRODUCTION, "invalid_order_transition"),
        (OrderStatus.PAID, "transition_not_enabled"),
    ):
        response = _post(
            client,
            url,
            base | {"target_status": target},
            f"transition-reserved-{target}-key",
        )
        assert response.status_code == 409, (target, response.content)
        assert response.json()["error"]["code"] == code

    stale_status = _post(
        client,
        url,
        base | {"expected_status": OrderStatus.ON_HOLD},
        "transition-stale-status-key",
    )
    assert stale_status.status_code == 409
    assert stale_status.json()["error"]["code"] == "order_conflict"

    stale_revision = _post(
        client,
        url,
        base | {"expected_revision": 2},
        "transition-stale-revision-key",
    )
    assert stale_revision.status_code == 409
    assert stale_revision.json()["error"]["code"] == "revision_conflict"

    held = _post(client, url, base, "transition-hold-key-01")
    assert held.status_code == 200, held.content
    held_body = held.json()
    assert held_body["status"] == OrderStatus.ON_HOLD
    assert held_body["on_hold_at"] is not None
    assert held_body["on_hold_by_id"] == str(staff.id)
    assert held_body["on_hold_reason"] == "Synthetic hold reason"
    assert len(held_body["status_history"]) == 2
    assert held_body["status_history"][1]["from_status"] == OrderStatus.AWAITING_PAYMENT
    assert held_body["status_history"][1]["to_status"] == OrderStatus.ON_HOLD
    assert held_body["status_history"][1]["actor_id"] == str(staff.id)
    assert held_body["status_history"][1]["request_id"] == "req-transition-1"
    assert AuditLog.objects.filter(
        action="orders.order.status_changed", entity_id=str(order.id)
    ).count() == 1
    verify_order_integrity(Order.objects.get(pk=order.id))

    replay = _post(client, url, base, "transition-hold-key-01")
    assert replay.status_code == 200
    assert replay.json()["status"] == OrderStatus.ON_HOLD
    assert (
        OrderStatusHistory.objects.filter(order=order).count() == 2
    )
    assert AuditLog.objects.filter(
        action="orders.order.status_changed", entity_id=str(order.id)
    ).count() == 1

    conflict = _post(
        client,
        url,
        base | {"reason": "Different reason"},
        "transition-hold-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    repeat_hold = _post(
        client,
        url,
        base | {"expected_status": OrderStatus.ON_HOLD},
        "transition-hold-key-02",
    )
    assert repeat_hold.status_code == 409
    assert repeat_hold.json()["error"]["code"] == "invalid_order_transition"

    resumed = _post(
        client,
        url,
        base
        | {
            "target_status": OrderStatus.AWAITING_PAYMENT,
            "expected_status": OrderStatus.ON_HOLD,
            "reason": "Synthetic resume reason",
            "request_id": "req-transition-2",
        },
        "transition-resume-key-01",
    )
    assert resumed.status_code == 200, resumed.content
    resumed_body = resumed.json()
    assert resumed_body["status"] == OrderStatus.AWAITING_PAYMENT
    assert resumed_body["on_hold_at"] is None
    assert resumed_body["on_hold_by_id"] is None
    assert resumed_body["on_hold_reason"] == ""
    assert len(resumed_body["status_history"]) == 3
    verify_order_integrity(Order.objects.get(pk=order.id))

    # Permission separation and generic missing order behavior.
    viewer_client = api_client_for(make_order_staff("view_order"))
    denied = _post(
        viewer_client,
        url,
        base | {"expected_status": OrderStatus.AWAITING_PAYMENT},
        "transition-viewer-denied-key",
    )
    assert denied.status_code == 403
    customer_client = api_client_for(customer.user)
    assert _post(
        customer_client,
        url,
        base | {"expected_status": OrderStatus.AWAITING_PAYMENT},
        "transition-customer-denied-key",
    ).status_code == 403

    missing = _post(
        client,
        f"{STAFF_ORDERS}{uuid4()}/transition/",
        base | {"expected_status": OrderStatus.AWAITING_PAYMENT},
        "transition-missing-order-key",
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "order_not_found"
    malformed = _post(
        client,
        f"{STAFF_ORDERS}not-a-uuid/transition/",
        base | {"expected_status": OrderStatus.AWAITING_PAYMENT},
        "transition-malformed-order-key",
    )
    assert malformed.status_code == 404


def test_staff_revision_api_metadata_priced_and_redaction(monkeypatch):
    customer = make_order_customer()
    order, original_quote = make_order_for_customer(customer)
    staff = make_order_staff("revise_order", "view_order")
    client = api_client_for(staff)
    url = f"{STAFF_ORDERS}{order.id}/revisions/"
    original_contact = OrderContactSnapshot.objects.get(
        revision__order=order, revision__revision_number=1
    )

    base = {
        "expected_revision": 1,
        "change_reason": "Customer corrected contact name",
        "contact": {"receiver_name": "New Receiver", "email": "new@example.test"},
        "request_id": "req-revision-1",
    }

    missing_header = _post(client, url, base)
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"

    for invalid_payload, field in (
        (base | {"expected_revision": 0}, "expected_revision"),
        (base | {"expected_revision": 1.0}, "expected_revision"),
        (base | {"expected_revision": True}, "expected_revision"),
        (base | {"change_reason": "   "}, "change_reason"),
        (base | {"subtotal_toman": 1}, "subtotal_toman"),
        (base | {"grand_total_toman": 1}, "grand_total_toman"),
        (base | {"snapshot_hash": "a" * 64}, "snapshot_hash"),
        (base | {"revision_type": "priced"}, "revision_type"),
        (base | {"actor": str(staff.id)}, "actor"),
    ):
        response = _post(client, url, invalid_payload, "revision-validation-key")
        assert response.status_code == 400, (field, response.content)
        assert response.json()["error"]["code"] == "invalid"
        assert field in response.json()["error"]["details"]

    stale = _post(
        client,
        url,
        base | {"expected_revision": 5},
        "revision-stale-key",
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "revision_conflict"

    revised = _post(client, url, base, "revision-contact-key-01")
    assert revised.status_code == 201, revised.content
    body = revised.json()
    assert body["current_revision_number"] == 2
    assert body["grand_total_toman"] == 1250
    assert body["contact"]["receiver_name"] == "New Receiver"
    assert body["contact"]["email"] == "new@example.test"
    assert body["address"]["address_line"] == ADDRESS_BASE["address_line"]
    assert len(body["revisions"]) == 2
    revision2 = body["revisions"][1]
    assert revision2["revision_number"] == 2
    assert revision2["revision_type"] == RevisionType.METADATA
    assert revision2["source_quote_id"] is None
    assert revision2["previous_revision_number"] == 1
    assert revision2["change_reason"] == "Customer corrected contact name"
    assert revision2["actor_id"] == str(staff.id)
    assert revision2["request_id"] == "req-revision-1"
    assert revision2["diff"]["changed_sections"] == ["contact"]
    assert revision2["diff"]["changes"]["contact.receiver_name"] == {
        "before": original_contact.receiver_name,
        "after": "New Receiver",
    }
    assert "snapshot" not in revision2
    assert "snapshot_hash" not in revision2
    _assert_safe(revised)
    assert OrderContactSnapshot.objects.get(
        revision__order=order, revision__revision_number=1
    ).receiver_name == original_contact.receiver_name
    assert OrderContactSnapshot.objects.get(
        revision__order=order, revision__revision_number=2
    ).receiver_name == "New Receiver"
    verify_order_integrity(Order.objects.get(pk=order.id))

    replay = _post(client, url, base, "revision-contact-key-01")
    assert replay.status_code == 201
    assert replay.json()["current_revision_number"] == 2
    assert OrderRevision.objects.filter(order=order).count() == 2

    conflict = _post(
        client,
        url,
        base | {"change_reason": "Different reason"},
        "revision-contact-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    noop = _post(
        client,
        url,
        {
            "expected_revision": 2,
            "change_reason": "No actual change",
            "contact": {"receiver_name": "New Receiver"},
        },
        "revision-noop-key",
    )
    assert noop.status_code == 400
    assert noop.json()["error"]["code"] == "invalid_order_input"
    assert "change_reason" in noop.json()["error"]["details"]

    # Switch to explicit pickup drops the address snapshot.
    pickup = _post(
        client,
        url,
        {
            "expected_revision": 2,
            "change_reason": "Customer will pick up",
            "fulfillment_mode": FulfillmentMode.PICKUP,
        },
        "revision-pickup-key-01",
    )
    assert pickup.status_code == 201, pickup.content
    pickup_body = pickup.json()
    assert pickup_body["current_revision_number"] == 3
    assert pickup_body["fulfillment_mode"] == FulfillmentMode.PICKUP
    assert pickup_body["address"] is None
    revision3 = pickup_body["revisions"][2]
    assert revision3["fulfillment_mode"] == FulfillmentMode.PICKUP
    assert revision3["diff"]["changed_sections"] == ["fulfillment_mode", "address"]
    verify_order_integrity(Order.objects.get(pk=order.id))

    # Switching back to delivery requires an address because pickup had none.
    back_without_address = _post(
        client,
        url,
        {
            "expected_revision": 3,
            "change_reason": "Back to delivery without address",
            "fulfillment_mode": FulfillmentMode.DELIVERY,
        },
        "revision-delivery-no-address-key",
    )
    assert back_without_address.status_code == 400
    assert back_without_address.json()["error"]["code"] == "invalid_order_input"
    assert "address_id" in back_without_address.json()["error"]["details"]

    second_address = make_customer_address(
        customer,
        is_default=False,
        address_line="Second Synthetic Street, No. 2",
        postal_code="9876543210",
    )
    delivery = _post(
        client,
        url,
        {
            "expected_revision": 3,
            "change_reason": "Back to delivery with saved address",
            "fulfillment_mode": FulfillmentMode.DELIVERY,
            "address_id": str(second_address.id),
        },
        "revision-delivery-address-key",
    )
    assert delivery.status_code == 201, delivery.content
    delivery_body = delivery.json()
    assert delivery_body["current_revision_number"] == 4
    assert delivery_body["fulfillment_mode"] == FulfillmentMode.DELIVERY
    assert delivery_body["address"]["address_line"] == second_address.address_line
    verify_order_integrity(Order.objects.get(pk=order.id))

    # Priced revisions require a new customer-accepted quote.
    issued = issue_test_quote(customer, accept=False, base_price_toman=2000)
    unaccepted = _post(
        client,
        url,
        {
            "expected_revision": 4,
            "change_reason": "Unaccepted quote",
            "new_quote": str(issued.id),
        },
        "revision-priced-unaccepted-key",
    )
    assert unaccepted.status_code == 409
    assert unaccepted.json()["error"]["code"] == "quote_not_convertible"

    pricing_staff = make_actor()
    grant_pricing_permissions(pricing_staff, "change_pricequote")
    staff_accepted = issue_test_quote(
        customer,
        accepted_by=pricing_staff,
        base_price_toman=2000,
    )
    approval_required = _post(
        client,
        url,
        {
            "expected_revision": 4,
            "change_reason": "Staff accepted quote",
            "new_quote": str(staff_accepted.id),
        },
        "revision-priced-staff-accepted-key",
    )
    assert approval_required.status_code == 409
    assert approval_required.json()["error"]["code"] == "quote_approval_required"

    expiring = make_accepted_quote(customer, base_price_toman=2000)
    monkeypatch.setattr(
        order_services, "database_now", lambda: expiring.valid_until
    )
    expired_response = _post(
        client,
        url,
        {
            "expected_revision": 4,
            "change_reason": "Expired quote",
            "new_quote": str(expiring.id),
        },
        "revision-priced-expired-key",
    )
    assert expired_response.status_code == 409
    assert expired_response.json()["error"]["code"] == "quote_expired"
    monkeypatch.undo()

    other = make_order_customer()
    foreign_quote = make_accepted_quote(other, base_price_toman=2000)
    foreign_response = _post(
        client,
        url,
        {
            "expected_revision": 4,
            "change_reason": "Foreign quote",
            "new_quote": str(foreign_quote.id),
        },
        "revision-priced-foreign-key",
    )
    assert foreign_response.status_code == 409
    assert foreign_response.json()["error"]["code"] == "quote_not_convertible"

    reuse_original = _post(
        client,
        url,
        {
            "expected_revision": 4,
            "change_reason": "Reuse original quote",
            "new_quote": str(original_quote.id),
        },
        "revision-priced-reuse-original-key",
    )
    assert reuse_original.status_code == 409
    assert reuse_original.json()["error"]["code"] == "quote_already_converted"

    new_quote = make_accepted_quote(customer, base_price_toman=2000)
    priced = _post(
        client,
        url,
        {
            "expected_revision": 4,
            "change_reason": "Customer accepted new price",
            "new_quote": str(new_quote.id),
            "request_id": "req-priced-revision",
        },
        "revision-priced-key-01",
    )
    assert priced.status_code == 201, priced.content
    priced_body = priced.json()
    assert priced_body["current_revision_number"] == 5
    assert priced_body["subtotal_toman"] == 2250
    assert priced_body["adjustments_total_toman"] == 0
    assert priced_body["grand_total_toman"] == 2250
    assert priced_body["items"][0]["line_total_toman"] == 2250
    revision5 = priced_body["revisions"][4]
    assert revision5["revision_number"] == 5
    assert revision5["revision_type"] == RevisionType.PRICED
    assert revision5["source_quote_id"] == str(new_quote.id)
    assert revision5["previous_revision_number"] == 4
    assert "totals" in revision5["diff"]["changed_sections"]
    assert "items" in revision5["diff"]["changed_sections"]
    assert "snapshot_hash" not in str(revision5)
    _assert_safe(priced)
    assert AuditLog.objects.filter(
        action="orders.order.revision_created", entity_id=str(order.id)
    ).count() == 4
    verify_order_integrity(Order.objects.get(pk=order.id))

    reuse_new = _post(
        client,
        url,
        {
            "expected_revision": 5,
            "change_reason": "Reuse priced quote",
            "new_quote": str(new_quote.id),
        },
        "revision-priced-reuse-new-key",
    )
    assert reuse_new.status_code == 409
    assert reuse_new.json()["error"]["code"] == "quote_already_converted"

    # Revisions fail closed after cancellation starts or production starts.
    pending_order, _ = make_order_for_customer(customer)
    order_services.request_cancellation(
        order_id=pending_order.id,
        actor=customer.user,
        reason="Customer cancel pending",
        idempotency_key="revision-pending-cancel-key",
    )
    pending_response = _post(
        client,
        f"{STAFF_ORDERS}{pending_order.id}/revisions/",
        {
            "expected_revision": 1,
            "change_reason": "Revise pending cancellation",
            "contact": {"receiver_name": "Blocked"},
        },
        "revision-pending-key",
    )
    assert pending_response.status_code == 409
    assert pending_response.json()["error"]["code"] == "order_not_revisable"

    cancelled_order, _ = make_order_for_customer(customer)
    cancellation = order_services.request_cancellation(
        order_id=cancelled_order.id,
        actor=customer.user,
        reason="Customer cancel final",
        idempotency_key="revision-cancel-request-key",
    )
    reviewer = make_order_staff("review_order_cancellation")
    order_services.review_cancellation(
        order_id=cancelled_order.id,
        cancellation_request_id=cancellation.id,
        actor=reviewer,
        approve=True,
        decision_reason="Approved for revision guard",
        idempotency_key="revision-cancel-approve-key",
    )
    cancelled_response = _post(
        client,
        f"{STAFF_ORDERS}{cancelled_order.id}/revisions/",
        {
            "expected_revision": 1,
            "change_reason": "Revise cancelled order",
            "contact": {"receiver_name": "Blocked"},
        },
        "revision-cancelled-key",
    )
    assert cancelled_response.status_code == 409
    assert cancelled_response.json()["error"]["code"] == "order_not_revisable"

    production_order, _ = make_order_for_customer(customer)
    _move_status_raw(production_order, staff, OrderStatus.IN_PRODUCTION)
    production_response = _post(
        client,
        f"{STAFF_ORDERS}{production_order.id}/revisions/",
        {
            "expected_revision": 1,
            "change_reason": "Revise production order",
            "contact": {"receiver_name": "Blocked"},
        },
        "revision-production-key",
    )
    assert production_response.status_code == 409
    assert production_response.json()["error"]["code"] == "order_not_revisable"

    # Revisions remain allowed while the order is on hold.
    held_order, _ = make_order_for_customer(customer)
    holder = make_order_staff("change_orderstatus")
    order_services.transition_order(
        order_id=held_order.id,
        actor=holder,
        target_status=OrderStatus.ON_HOLD,
        expected_status=OrderStatus.AWAITING_PAYMENT,
        expected_revision=1,
        reason="Hold for revision test",
        idempotency_key="revision-held-hold-key",
    )
    held_response = _post(
        client,
        f"{STAFF_ORDERS}{held_order.id}/revisions/",
        {
            "expected_revision": 1,
            "change_reason": "Revise on-hold order",
            "contact": {"receiver_name": "On Hold Contact"},
        },
        "revision-held-key",
    )
    assert held_response.status_code == 201, held_response.content
    assert held_response.json()["current_revision_number"] == 2

    # Permission and actor restrictions.
    viewer_client = api_client_for(make_order_staff("view_order"))
    assert _post(
        viewer_client,
        f"{STAFF_ORDERS}{held_order.id}/revisions/",
        {
            "expected_revision": 2,
            "change_reason": "Viewer cannot revise",
            "contact": {"receiver_name": "Denied"},
        },
        "revision-viewer-denied-key",
    ).status_code == 403
    assert _post(
        api_client_for(customer.user),
        f"{STAFF_ORDERS}{held_order.id}/revisions/",
        {
            "expected_revision": 2,
            "change_reason": "Customer cannot revise",
            "contact": {"receiver_name": "Denied"},
        },
        "revision-customer-denied-key",
    ).status_code == 403
    assert _post(
        client,
        f"{STAFF_ORDERS}{uuid4()}/revisions/",
        {
            "expected_revision": 1,
            "change_reason": "Missing order",
            "contact": {"receiver_name": "Missing"},
        },
        "revision-missing-order-key",
    ).status_code == 404


def test_staff_note_api_visibility_audit_redaction_and_validation():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("add_ordernote")
    client = api_client_for(staff)
    url = f"{STAFF_ORDERS}{order.id}/notes/"
    secret_body = "INTERNAL_SECRET_NOTE_BODY_12345"

    missing_header = _post(
        client, url, {"visibility": "internal", "body": "hello"}
    )
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"

    for invalid_payload, field in (
        ({"visibility": "internal", "body": "   "}, "body"),
        ({"visibility": "internal", "body": "x" * 4001}, "body"),
        ({"visibility": "public", "body": "hello"}, "visibility"),
        ({"visibility": "internal", "body": "hello", "author": str(staff.id)}, "author"),
        ({"visibility": "internal", "body": "hello", "order": str(order.id)}, "order"),
        ({"visibility": "internal", "body": "hello", "created_at": "2020-01-01T00:00:00Z"}, "created_at"),
    ):
        response = _post(client, url, invalid_payload, "note-validation-key")
        assert response.status_code == 400, (field, response.content)
        assert response.json()["error"]["code"] == "invalid"
        assert field in response.json()["error"]["details"]

    payload = {
        "visibility": NoteVisibility.INTERNAL,
        "body": secret_body,
        "request_id": "req-note-1",
    }
    created = _post(client, url, payload, "note-internal-key-01")
    assert created.status_code == 201, created.content
    note_body = created.json()
    note_id = note_body["id"]
    assert note_body["visibility"] == NoteVisibility.INTERNAL
    assert note_body["body"] == secret_body
    assert note_body["author_id"] == str(staff.id)
    assert note_body["request_id"] == "req-note-1"
    assert set(note_body) == {
        "id",
        "visibility",
        "body",
        "author_id",
        "request_id",
        "created_at",
    }
    audit = AuditLog.objects.get(
        action="orders.note.added", entity_id=str(order.id)
    )
    assert audit.actor_id == staff.id
    assert audit.after_state == {
        "note_id": note_id,
        "visibility": NoteVisibility.INTERNAL,
        "body_length": len(secret_body),
    }
    assert secret_body not in str(audit.before_state)
    assert secret_body not in str(audit.after_state)
    assert secret_body not in audit.reason

    replay = _post(client, url, payload, "note-internal-key-01")
    assert replay.status_code == 201
    assert replay.json()["id"] == note_id
    assert OrderNote.objects.filter(order=order).count() == 1
    assert AuditLog.objects.filter(
        action="orders.note.added", entity_id=str(order.id)
    ).count() == 1

    conflict = _post(
        client,
        url,
        payload | {"body": "Different body"},
        "note-internal-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    visible = _post(
        client,
        url,
        {
            "visibility": NoteVisibility.CUSTOMER_VISIBLE,
            "body": "Customer visible update",
            "request_id": "req-note-2",
        },
        "note-visible-key-01",
    )
    assert visible.status_code == 201, visible.content
    assert visible.json()["visibility"] == NoteVisibility.CUSTOMER_VISIBLE
    assert OrderNote.objects.filter(order=order).count() == 2

    customer_detail = api_client_for(customer.user).get(
        f"{CUSTOMER_ORDERS}{order.id}/"
    )
    assert customer_detail.status_code == 200
    assert [note["body"] for note in customer_detail.json()["notes"]] == [
        "Customer visible update"
    ]
    assert secret_body not in customer_detail.content.decode()

    # Notes can be appended to cancelled orders.
    cancelled_order, _ = make_order_for_customer(customer)
    cancellation = order_services.request_cancellation(
        order_id=cancelled_order.id,
        actor=customer.user,
        reason="Cancel for note test",
        idempotency_key="note-cancel-request-key",
    )
    reviewer = make_order_staff("review_order_cancellation")
    order_services.review_cancellation(
        order_id=cancelled_order.id,
        cancellation_request_id=cancellation.id,
        actor=reviewer,
        approve=True,
        decision_reason="Approved for note test",
        idempotency_key="note-cancel-approve-key",
    )
    cancelled_note = _post(
        client,
        f"{STAFF_ORDERS}{cancelled_order.id}/notes/",
        {"visibility": "internal", "body": "Post-cancel internal note"},
        "note-cancelled-key-01",
    )
    assert cancelled_note.status_code == 201, cancelled_note.content

    # Permission and generic missing order behavior.
    viewer_client = api_client_for(make_order_staff("view_order"))
    assert _post(
        viewer_client,
        url,
        {"visibility": "internal", "body": "Denied"},
        "note-viewer-denied-key",
    ).status_code == 403
    assert _post(
        api_client_for(customer.user),
        url,
        {"visibility": "internal", "body": "Denied"},
        "note-customer-denied-key",
    ).status_code == 403
    missing = _post(
        client,
        f"{STAFF_ORDERS}{uuid4()}/notes/",
        {"visibility": "internal", "body": "Missing order"},
        "note-missing-order-key",
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "order_not_found"


def test_staff_cancellation_api_list_request_withdraw_review_and_guards():
    customer = make_order_customer()
    customer_client = api_client_for(customer.user)
    requester = make_order_staff("request_order_cancellation")
    requester2 = make_order_staff("request_order_cancellation")
    reviewer = make_order_staff("review_order_cancellation", "view_order")
    manager = make_order_staff(
        "request_order_cancellation", "review_order_cancellation"
    )
    viewer = make_order_staff("view_order")
    requester_client = api_client_for(requester)
    requester2_client = api_client_for(requester2)
    reviewer_client = api_client_for(reviewer)
    manager_client = api_client_for(manager)
    viewer_client = api_client_for(viewer)

    order1, _quote1 = make_order_for_customer(customer)
    list_url = f"{STAFF_ORDERS}{order1.id}/cancellation-requests/"
    request_url = list_url

    assert APIClient().get(list_url).status_code == 401
    assert api_client_for(make_order_staff()).get(list_url).status_code == 403
    empty_list = viewer_client.get(list_url)
    assert empty_list.status_code == 200
    assert empty_list.json()["count"] == 0
    assert viewer_client.get(
        f"{STAFF_ORDERS}{uuid4()}/cancellation-requests/"
    ).status_code == 404

    missing_header = _post(
        requester_client, request_url, {"reason": "Staff requested cancellation"}
    )
    assert missing_header.status_code == 400
    assert missing_header.json()["error"]["code"] == "invalid_idempotency_key"

    for invalid_payload, field in (
        ({"reason": "   "}, "reason"),
        ({"reason": "Valid", "status": "approved"}, "status"),
        ({"reason": "Valid", "reviewer": str(reviewer.id)}, "reviewer"),
        ({"reason": "Valid", "previous_order_status": "on_hold"}, "previous_order_status"),
    ):
        response = _post(
            requester_client, request_url, invalid_payload, "cancel-validation-key"
        )
        assert response.status_code == 400, (field, response.content)
        assert response.json()["error"]["code"] == "invalid"
        assert field in response.json()["error"]["details"]

    payload = {
        "reason": "Staff requested cancellation",
        "request_id": "req-staff-cancel-1",
    }
    created = _post(
        requester_client, request_url, payload, "staff-cancel-request-key-01"
    )
    assert created.status_code == 201, created.content
    cancellation = created.json()
    cancellation_id = cancellation["id"]
    assert cancellation["order_id"] == str(order1.id)
    assert cancellation["order_status"] == OrderStatus.CANCELLATION_REQUESTED
    assert cancellation["status"] == CancellationRequestStatus.PENDING
    assert cancellation["requester_id"] == str(requester.id)
    assert cancellation["initiated_by_staff"] is True
    assert cancellation["previous_order_status"] == OrderStatus.AWAITING_PAYMENT
    assert cancellation["reviewer_id"] is None
    assert cancellation["decision_reason"] == ""
    assert cancellation["reviewed_at"] is None
    assert cancellation["request_id"] == "req-staff-cancel-1"
    assert set(cancellation) == {
        "id",
        "order_id",
        "order_status",
        "status",
        "requester_id",
        "initiated_by_staff",
        "reason",
        "previous_order_status",
        "reviewer_id",
        "decision_reason",
        "reviewed_at",
        "request_id",
        "created_at",
    }
    assert AuditLog.objects.filter(
        action="orders.cancellation.requested", entity_id=str(order1.id)
    ).count() == 1
    assert Order.objects.get(pk=order1.id).status == OrderStatus.CANCELLATION_REQUESTED

    listed = viewer_client.get(list_url)
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["results"][0]["id"] == cancellation_id

    replay = _post(
        requester_client, request_url, payload, "staff-cancel-request-key-01"
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == cancellation_id
    assert OrderCancellationRequest.objects.filter(order=order1).count() == 1

    conflict = _post(
        requester_client,
        request_url,
        payload | {"reason": "Different reason"},
        "staff-cancel-request-key-01",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    duplicate = _post(
        requester_client,
        request_url,
        {"reason": "Second pending"},
        "staff-cancel-request-key-02",
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "cancellation_request_exists"

    # No-self-approval for staff-initiated requests.
    order2, _quote2 = make_order_for_customer(customer)
    list_url2 = f"{STAFF_ORDERS}{order2.id}/cancellation-requests/"
    manager_request = _post(
        manager_client,
        list_url2,
        {"reason": "Manager requested cancellation"},
        "manager-cancel-request-key-01",
    )
    assert manager_request.status_code == 201
    manager_cancellation_id = manager_request.json()["id"]
    self_approve_url = (
        f"{STAFF_ORDERS}{order2.id}/cancellation-requests/"
        f"{manager_cancellation_id}/approve/"
    )
    self_approve = _post(
        manager_client,
        self_approve_url,
        {"decision_reason": "Approving own request"},
        "manager-self-approve-key",
    )
    assert self_approve.status_code == 403
    assert self_approve.json()["error"]["code"] == "order_permission_denied"
    assert Order.objects.get(pk=order2.id).status == OrderStatus.CANCELLATION_REQUESTED

    denied_approve = _post(
        requester_client,
        self_approve_url,
        {"decision_reason": "Requester lacks review permission"},
        "requester-approve-denied-key",
    )
    assert denied_approve.status_code == 403
    assert denied_approve.json()["error"]["code"] == "permission_denied"

    approve_payload = {
        "decision_reason": "Approved by independent reviewer",
        "request_id": "req-approve-order2",
    }
    approved = _post(
        reviewer_client, self_approve_url, approve_payload, "reviewer-approve-key-01"
    )
    assert approved.status_code == 200, approved.content
    approved_body = approved.json()
    assert approved_body["status"] == CancellationRequestStatus.APPROVED
    assert approved_body["order_status"] == OrderStatus.CANCELLED
    assert approved_body["reviewer_id"] == str(reviewer.id)
    assert approved_body["decision_reason"] == "Approved by independent reviewer"
    assert approved_body["reviewed_at"] is not None
    cancelled = Order.objects.get(pk=order2.id)
    assert cancelled.status == OrderStatus.CANCELLED
    assert cancelled.cancelled_by_id == reviewer.id
    assert cancelled.cancelled_at is not None
    assert cancelled.cancellation_reason == "Approved by independent reviewer"
    assert AuditLog.objects.filter(
        action="orders.cancellation.approved", entity_id=str(order2.id)
    ).count() == 1

    approve_replay = _post(
        reviewer_client, self_approve_url, approve_payload, "reviewer-approve-key-01"
    )
    assert approve_replay.status_code == 200
    assert approve_replay.json()["status"] == CancellationRequestStatus.APPROVED
    assert AuditLog.objects.filter(
        action="orders.cancellation.approved", entity_id=str(order2.id)
    ).count() == 1

    approve_new_key = _post(
        reviewer_client,
        self_approve_url,
        approve_payload | {"decision_reason": "Second approval"},
        "reviewer-approve-key-02",
    )
    assert approve_new_key.status_code == 409
    assert approve_new_key.json()["error"]["code"] == "order_conflict"

    reject_url2 = (
        f"{STAFF_ORDERS}{order2.id}/cancellation-requests/"
        f"{manager_cancellation_id}/reject/"
    )
    reject_after = _post(
        reviewer_client,
        reject_url2,
        {"decision_reason": "Too late"},
        "reviewer-reject-after-key",
    )
    assert reject_after.status_code == 409
    assert reject_after.json()["error"]["code"] == "order_conflict"

    # Staff requester withdraws own pending request.
    order3, _quote3 = make_order_for_customer(customer)
    list_url3 = f"{STAFF_ORDERS}{order3.id}/cancellation-requests/"
    request3 = _post(
        requester_client,
        list_url3,
        {"reason": "Request to withdraw"},
        "staff-cancel-request-key-03",
    )
    assert request3.status_code == 201
    cancellation3_id = request3.json()["id"]
    withdraw3_url = (
        f"{STAFF_ORDERS}{order3.id}/cancellation-requests/"
        f"{cancellation3_id}/withdraw/"
    )
    missing_withdraw_header = _post(requester_client, withdraw3_url, {})
    assert missing_withdraw_header.status_code == 400
    assert (
        missing_withdraw_header.json()["error"]["code"]
        == "invalid_idempotency_key"
    )
    withdrawn = _post(
        requester_client,
        withdraw3_url,
        {"reason": "No longer needed", "request_id": "req-withdraw-3"},
        "staff-withdraw-key-01",
    )
    assert withdrawn.status_code == 200, withdrawn.content
    withdrawn_body = withdrawn.json()
    assert withdrawn_body["status"] == CancellationRequestStatus.WITHDRAWN
    assert withdrawn_body["order_status"] == OrderStatus.AWAITING_PAYMENT
    assert withdrawn_body["reviewer_id"] is None
    assert withdrawn_body["reviewed_at"] is not None
    assert withdrawn_body["decision_reason"] == "No longer needed"
    assert Order.objects.get(pk=order3.id).status == OrderStatus.AWAITING_PAYMENT

    withdraw_replay = _post(
        requester_client,
        withdraw3_url,
        {"reason": "No longer needed", "request_id": "req-withdraw-3"},
        "staff-withdraw-key-01",
    )
    assert withdraw_replay.status_code == 200
    withdraw_new_key = _post(
        requester_client,
        withdraw3_url,
        {"reason": "Again"},
        "staff-withdraw-key-02",
    )
    assert withdraw_new_key.status_code == 409
    assert withdraw_new_key.json()["error"]["code"] == "order_conflict"

    # Another staff requester cannot withdraw someone else's staff request;
    # the customer owner may withdraw it.
    order4, _quote4 = make_order_for_customer(customer)
    list_url4 = f"{STAFF_ORDERS}{order4.id}/cancellation-requests/"
    request4 = _post(
        requester_client,
        list_url4,
        {"reason": "Staff initiated for customer"},
        "staff-cancel-request-key-04",
    )
    assert request4.status_code == 201
    cancellation4_id = request4.json()["id"]
    staff_withdraw4_url = (
        f"{STAFF_ORDERS}{order4.id}/cancellation-requests/"
        f"{cancellation4_id}/withdraw/"
    )
    other_staff_withdraw = _post(
        requester2_client,
        staff_withdraw4_url,
        {"reason": "Not my request"},
        "staff-withdraw-other-key",
    )
    assert other_staff_withdraw.status_code == 403
    assert other_staff_withdraw.json()["error"]["code"] == "order_permission_denied"

    customer_withdraw4_url = (
        f"{CUSTOMER_ORDERS}{order4.id}/cancellation-requests/"
        f"{cancellation4_id}/withdraw/"
    )
    customer_withdraw = _post(
        customer_client,
        customer_withdraw4_url,
        {"reason": "Customer withdrew"},
        "customer-withdraw-staff-initiated-key",
    )
    assert customer_withdraw.status_code == 200, customer_withdraw.content
    assert customer_withdraw.json()["status"] == CancellationRequestStatus.WITHDRAWN
    assert Order.objects.get(pk=order4.id).status == OrderStatus.AWAITING_PAYMENT

    # Reject flow restores the previous status and records audit.
    order5, _quote5 = make_order_for_customer(customer)
    customer_request = _post(
        customer_client,
        f"{CUSTOMER_ORDERS}{order5.id}/cancellation-requests/",
        {"reason": "Customer asks to cancel"},
        "customer-cancel-for-reject-key",
    )
    assert customer_request.status_code == 201
    cancellation5_id = customer_request.json()["id"]
    reject_url5 = (
        f"{STAFF_ORDERS}{order5.id}/cancellation-requests/"
        f"{cancellation5_id}/reject/"
    )
    missing_decision_header = _post(
        reviewer_client, reject_url5, {"decision_reason": "Rejected"}
    )
    assert missing_decision_header.status_code == 400
    assert (
        missing_decision_header.json()["error"]["code"]
        == "invalid_idempotency_key"
    )
    blank_decision = _post(
        reviewer_client,
        reject_url5,
        {"decision_reason": "   "},
        "reviewer-reject-blank-key",
    )
    assert blank_decision.status_code == 400
    assert blank_decision.json()["error"]["code"] == "invalid"

    rejected = _post(
        reviewer_client,
        reject_url5,
        {"decision_reason": "Order can still be fulfilled", "request_id": "req-reject-5"},
        "reviewer-reject-key-01",
    )
    assert rejected.status_code == 200, rejected.content
    rejected_body = rejected.json()
    assert rejected_body["status"] == CancellationRequestStatus.REJECTED
    assert rejected_body["order_status"] == OrderStatus.AWAITING_PAYMENT
    assert rejected_body["reviewer_id"] == str(reviewer.id)
    assert rejected_body["decision_reason"] == "Order can still be fulfilled"
    restored = Order.objects.get(pk=order5.id)
    assert restored.status == OrderStatus.AWAITING_PAYMENT
    assert restored.cancelled_at is None
    assert restored.cancelled_by_id is None
    assert restored.cancellation_reason == ""
    assert AuditLog.objects.filter(
        action="orders.cancellation.rejected", entity_id=str(order5.id)
    ).count() == 1
    verify_order_integrity(restored)

    reject_replay = _post(
        reviewer_client,
        reject_url5,
        {"decision_reason": "Order can still be fulfilled", "request_id": "req-reject-5"},
        "reviewer-reject-key-01",
    )
    assert reject_replay.status_code == 200
    reject_again = _post(
        reviewer_client,
        reject_url5,
        {"decision_reason": "Rejected twice"},
        "reviewer-reject-key-02",
    )
    assert reject_again.status_code == 409
    assert reject_again.json()["error"]["code"] == "order_conflict"

    # Cancellation of an already cancelled order is not allowed.
    cancelled_request = _post(
        requester_client,
        list_url2,
        {"reason": "Cancel already cancelled"},
        "staff-cancel-cancelled-key",
    )
    assert cancelled_request.status_code == 409
    assert cancelled_request.json()["error"]["code"] == "cancellation_not_allowed"

    # Production-started orders fail closed for request and review.
    order6, _quote6 = make_order_for_customer(customer)
    _move_status_raw(order6, reviewer, OrderStatus.IN_PRODUCTION)
    production_request = _post(
        requester_client,
        f"{STAFF_ORDERS}{order6.id}/cancellation-requests/",
        {"reason": "Cancel after production"},
        "staff-cancel-production-key",
    )
    assert production_request.status_code == 409
    assert (
        production_request.json()["error"]["code"]
        == "production_started_cancellation_forbidden"
    )

    order7, _quote7 = make_order_for_customer(customer)
    request7 = _post(
        customer_client,
        f"{CUSTOMER_ORDERS}{order7.id}/cancellation-requests/",
        {"reason": "Pending before production"},
        "customer-cancel-before-production-key",
    )
    assert request7.status_code == 201
    cancellation7_id = request7.json()["id"]
    _move_status_raw(order7, reviewer, OrderStatus.IN_PRODUCTION)
    approve7 = _post(
        reviewer_client,
        f"{STAFF_ORDERS}{order7.id}/cancellation-requests/"
        f"{cancellation7_id}/approve/",
        {"decision_reason": "Approve after production"},
        "reviewer-approve-production-key",
    )
    assert approve7.status_code == 409
    assert (
        approve7.json()["error"]["code"]
        == "production_started_cancellation_forbidden"
    )
    assert Order.objects.get(pk=order7.id).status == OrderStatus.IN_PRODUCTION

    # Cancellation request id must belong to the order in the URL.
    cross_order = _post(
        reviewer_client,
        f"{STAFF_ORDERS}{order1.id}/cancellation-requests/"
        f"{cancellation3_id}/approve/",
        {"decision_reason": "Wrong order"},
        "reviewer-cross-order-cancel-key",
    )
    assert cross_order.status_code == 404
    assert cross_order.json()["error"]["code"] == "order_not_found"

    # Staff without request permission cannot request or withdraw.
    denied_request = _post(
        viewer_client,
        f"{STAFF_ORDERS}{order5.id}/cancellation-requests/",
        {"reason": "Viewer cannot request"},
        "viewer-cancel-request-denied-key",
    )
    assert denied_request.status_code == 403
    assert denied_request.json()["error"]["code"] == "permission_denied"
    denied_withdraw = _post(
        viewer_client,
        withdraw3_url,
        {},
        "viewer-cancel-withdraw-denied-key",
    )
    assert denied_withdraw.status_code == 403
    assert OrderCancellationRequest.objects.filter(order=order1).count() == 1
