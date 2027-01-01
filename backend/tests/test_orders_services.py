"""Comprehensive service-level tests for Sprint 4 Orders on PostgreSQL."""

from __future__ import annotations

import time
from datetime import timedelta
from unittest import mock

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
    RevisionType,
)
from apps.orders.errors import (
    CancellationNotAllowed,
    CancellationRequestExists,
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidOrderInput,
    InvalidOrderTransition,
    OrderConflict,
    OrderIntegrityError,
    OrderNotRevisable,
    OrderNotFound,
    OrderPermissionDenied,
    ProductionStartedCancellationForbidden,
    QuoteAlreadyConverted,
    QuoteApprovalRequired,
    QuoteExpired,
    QuoteIntegrityError,
    QuoteNotConvertible,
    QuoteNotFound,
    RevisionConflict,
    TransitionNotEnabled,
)
from apps.orders.models import (
    Order,
    OrderAddressSnapshot,
    OrderCancellationRequest,
    OrderContactSnapshot,
    OrderEvent,
    OrderIdempotencyRecord,
    OrderItem,
    OrderNote,
    OrderRevision,
    OrderSource,
    OrderStatusHistory,
)
from apps.orders.snapshots import verify_order_integrity
from apps.pricing.models import PriceQuote, QuoteStatus
from tests.orders_helpers import (
    ADDRESS_BASE,
    ADDRESS_INPUT,
    create_order_from_quote,
    grant_order_permissions,
    make_accepted_quote,
    make_customer_address,
    make_order_customer,
    make_order_for_customer,
    make_order_staff,
    make_published_rule,
    issue_test_quote,
)
from tests.pricing_helpers import (
    grant_pricing_permissions,
    make_actor,
    make_quote,
)
from tests.utils import create_customer

pytestmark = pytest.mark.django_db


# --- Helpers ---------------------------------------------------------------


def _transition(order, staff, target, expected, key=None, **overrides):
    values = {
        "order_id": order.id,
        "actor": staff,
        "target_status": target,
        "expected_status": expected,
        "reason": "Synthetic transition reason",
        "idempotency_key": key or f"transition-key-{order.id.hex[:12]}-{target}",
        "expected_revision": order.current_revision_number,
        "request_id": f"req-transition-{target}",
    }
    values.update(overrides)
    return order_services.transition_order(**values)


def _request_cancel(order, actor, key=None, reason="Synthetic cancel reason"):
    return order_services.request_cancellation(
        order_id=order.id,
        actor=actor,
        reason=reason,
        idempotency_key=key or f"cancel-request-{order.id.hex[:12]}",
        request_id="req-cancel-request",
    )


def _revision(order, staff, key=None, **overrides):
    values = {
        "order_id": order.id,
        "actor": staff,
        "expected_revision": order.current_revision_number,
        "change_reason": "Synthetic revision reason",
        "idempotency_key": key or f"revision-key-{order.id.hex[:12]}",
        "request_id": "req-revision",
    }
    values.update(overrides)
    return order_services.create_order_revision(**values)


# --- Conversion ------------------------------------------------------------


def test_convert_online_order_exact_snapshot_smoke():
    customer = make_order_customer()
    quote = make_accepted_quote(customer)

    order = create_order_from_quote(quote)

    assert order.status == "awaiting_payment"
    assert order.currency == "TOM"
    assert order.grand_total_toman == quote.grand_total_toman == 1250
    assert order.current_revision_number == 1
    assert OrderSource.objects.filter(order=order, quote=quote).exists()
    revision = OrderRevision.objects.get(order=order, revision_number=1)
    assert revision.snapshot["quote_snapshot"] == quote.snapshot
    assert OrderStatusHistory.objects.filter(order=order).count() == 1
    assert OrderEvent.objects.filter(order=order).count() == 1
    verify_order_integrity(order)


def test_convert_online_order_full_snapshot_contact_address_items_audit():
    customer = make_order_customer()
    quote = make_accepted_quote(customer, quantity="2")
    address = customer.addresses.get(is_default=True)
    contact = {
        "receiver_name": "Synthetic Receiver",
        "phone": "09121112233",
        "email": "receiver@example.test",
    }

    order = order_services.convert_quote_to_order(
        actor=customer.user,
        quote_id=quote.id,
        channel=OrderChannel.ONLINE,
        idempotency_key="convert-full-snapshot-key",
        contact=contact,
        address_id=address.id,
        customer=customer,
        request_id="req-convert-full",
    )

    assert order.order_number.startswith("ORD-")
    assert len(order.order_number) == 36
    assert order.status == OrderStatus.AWAITING_PAYMENT
    assert order.customer_id == customer.id
    assert order.customer_group_id == quote.customer_group_id
    assert order.created_by_id == customer.user_id
    assert order.request_id == "req-convert-full"
    assert order.confirmed_at is not None
    assert order.subtotal_toman == quote.subtotal_toman
    assert order.adjustments_total_toman == quote.adjustments_total_toman
    assert order.grand_total_toman == quote.grand_total_toman
    assert order.grand_total_toman == 1250

    source = OrderSource.objects.get(order=order)
    assert source.channel == OrderChannel.ONLINE
    assert source.quote_id == quote.id
    revision = OrderRevision.objects.get(order=order, revision_number=1)
    assert revision.revision_type == RevisionType.INITIAL
    assert revision.fulfillment_mode == FulfillmentMode.DELIVERY
    assert revision.source_quote_id == quote.id
    assert revision.actor_id == customer.user_id
    assert revision.previous_revision is None
    assert revision.snapshot["schema_version"] == 1
    assert revision.snapshot["quote_snapshot"] == quote.snapshot
    assert revision.snapshot["source_quote"]["id"] == str(quote.id)
    assert revision.snapshot["source_quote"]["snapshot_hash"] == quote.snapshot_hash
    assert revision.snapshot["contact"] == contact
    assert revision.snapshot["address"] == {
        key: getattr(address, key) for key in ADDRESS_BASE if key in {
            "receiver_name",
            "receiver_phone",
            "province",
            "city",
            "postal_code",
            "address_line",
        }
    }
    assert revision.snapshot["totals"] == {
        "subtotal_toman": quote.subtotal_toman,
        "adjustments_total_toman": quote.adjustments_total_toman,
        "grand_total_toman": quote.grand_total_toman,
    }

    contact_snapshot = OrderContactSnapshot.objects.get(revision=revision)
    assert contact_snapshot.receiver_name == "Synthetic Receiver"
    assert contact_snapshot.phone == "09121112233"
    assert contact_snapshot.email == "receiver@example.test"
    address_snapshot = OrderAddressSnapshot.objects.get(revision=revision)
    assert address_snapshot.postal_code == address.postal_code
    assert address_snapshot.address_line == address.address_line

    items = list(OrderItem.objects.filter(revision=revision).order_by("line_number"))
    quote_items = list(quote.items.order_by("line_number"))
    assert len(items) == len(quote_items) == 1
    item = items[0]
    assert item.order_id == order.id
    assert item.source_quote_item_id == quote_items[0].id
    assert item.line_total_toman == quote_items[0].line_total_toman == 1250
    assert item.currency == "TOM"
    assert item.product_id == quote_items[0].product_id
    assert item.quantity == quote_items[0].quantity

    history = list(OrderStatusHistory.objects.filter(order=order))
    assert len(history) == 1
    assert history[0].sequence == 1
    assert history[0].from_status is None
    assert history[0].to_status == OrderStatus.AWAITING_PAYMENT
    assert history[0].actor_id == customer.user_id
    assert history[0].request_id == "req-convert-full"

    events = list(OrderEvent.objects.filter(order=order))
    assert len(events) == 1
    assert events[0].event_type == "order.created"
    assert events[0].payload == {
        "order_number": order.order_number,
        "channel": OrderChannel.ONLINE,
        "quote_id": str(quote.id),
        "revision_number": 1,
    }

    audit = AuditLog.objects.get(action="orders.order.created", entity_id=str(order.id))
    assert audit.actor_id == customer.user_id
    assert audit.entity_type == "Order"
    assert audit.request_id == "req-convert-full"
    assert audit.after_state["quote_id"] == str(quote.id)
    assert audit.after_state["grand_total_toman"] == quote.grand_total_toman
    assert audit.before_state == {}
    assert OrderIdempotencyRecord.objects.filter(
        actor_scope=f"user:{customer.user_id}",
        operation="order.convert.customer",
        idempotency_key="convert-full-snapshot-key",
        result_type="Order",
        result_id=str(order.id),
    ).exists()
    verify_order_integrity(order)


def test_convert_order_preserves_negative_discount_adjustments():
    customer = make_order_customer()
    quote = make_accepted_quote(customer, discount_amount_toman=150)
    assert quote.subtotal_toman == 1250
    assert quote.adjustments_total_toman == -150
    assert quote.grand_total_toman == 1100

    order = create_order_from_quote(quote)

    assert order.subtotal_toman == 1250
    assert order.adjustments_total_toman == -150
    assert order.grand_total_toman == 1100
    assert order.grand_total_toman == (
        order.subtotal_toman + order.adjustments_total_toman
    )
    verify_order_integrity(order)
    revision = OrderRevision.objects.get(order=order, revision_number=1)
    assert revision.snapshot["totals"]["adjustments_total_toman"] == -150


def test_convert_online_uses_default_address_and_profile_contact():
    customer = make_order_customer()
    default_address = customer.addresses.get(is_default=True)
    quote = make_accepted_quote(customer)

    order = create_order_from_quote(quote)

    revision = OrderRevision.objects.get(order=order, revision_number=1)
    address_snapshot = OrderAddressSnapshot.objects.get(revision=revision)
    assert address_snapshot.postal_code == default_address.postal_code
    contact_snapshot = OrderContactSnapshot.objects.get(revision=revision)
    assert contact_snapshot.phone == customer.user.phone_number
    assert contact_snapshot.receiver_name


def test_convert_online_requires_saved_address_and_rejects_pickup_and_explicit_address():
    customer = make_order_customer(with_address=False)
    quote = make_accepted_quote(customer)

    with pytest.raises(InvalidOrderInput) as exc:
        create_order_from_quote(quote)
    assert exc.value.field == "address_id"

    with pytest.raises(InvalidOrderInput):
        order_services.convert_quote_to_order(
            actor=customer.user,
            quote_id=quote.id,
            channel=OrderChannel.ONLINE,
            idempotency_key="convert-pickup-key-01",
            fulfillment_mode=FulfillmentMode.PICKUP,
            customer=customer,
        )

    with pytest.raises(InvalidOrderInput):
        order_services.convert_quote_to_order(
            actor=customer.user,
            quote_id=quote.id,
            channel=OrderChannel.ONLINE,
            idempotency_key="convert-explicit-address-key",
            address=ADDRESS_BASE,
            customer=customer,
        )

    # A non-default address is not silently used; explicit selection works.
    non_default = make_customer_address(customer, is_default=False)
    with pytest.raises(InvalidOrderInput):
        create_order_from_quote(quote)
    order = create_order_from_quote(quote, address_id=non_default.id)
    assert order.status == OrderStatus.AWAITING_PAYMENT


def test_convert_online_rejects_other_customers_address_and_invalid_contact():
    customer = make_order_customer()
    other = make_order_customer()
    other_address = other.addresses.get(is_default=True)
    quote = make_accepted_quote(customer)

    with pytest.raises(InvalidOrderInput):
        create_order_from_quote(quote, address_id=other_address.id)
    with pytest.raises(InvalidOrderInput):
        create_order_from_quote(
            quote, contact={"receiver_name": "X", "phone": "not-a-phone"}
        )
    with pytest.raises(InvalidOrderInput):
        create_order_from_quote(quote, contact={"unknown": "field"})
    with pytest.raises(InvalidOrderInput):
        create_order_from_quote(quote, contact={"email": "not-an-email"})
    with pytest.raises(InvalidOrderInput):
        create_order_from_quote(quote, contact={"receiver_name": "   "})

    assert Order.objects.count() == 0


def test_convert_staff_channels_require_permission_explicit_fulfillment_and_support_addresses():
    customer = make_order_customer()
    quote = make_accepted_quote(customer)
    staff = make_order_staff("convert_pricequote")
    no_perm_staff = make_order_staff()

    with pytest.raises(OrderPermissionDenied):
        create_order_from_quote(
            quote,
            actor=no_perm_staff,
            channel=OrderChannel.IN_PERSON,
            fulfillment_mode=FulfillmentMode.PICKUP,
        )
    with pytest.raises(OrderPermissionDenied):
        create_order_from_quote(
            quote,
            actor=customer.user,
            channel=OrderChannel.ADMIN_CREATED,
            fulfillment_mode=FulfillmentMode.PICKUP,
        )
    with pytest.raises(InvalidOrderInput):
        order_services.convert_quote_to_order(
            actor=staff,
            quote_id=quote.id,
            channel=OrderChannel.IN_PERSON,
            fulfillment_mode=None,
            idempotency_key="staff-convert-no-mode",
        )
    with pytest.raises(InvalidOrderInput):
        order_services.convert_quote_to_order(
            actor=staff,
            quote_id=quote.id,
            channel=OrderChannel.IN_PERSON,
            fulfillment_mode=FulfillmentMode.DELIVERY,
            idempotency_key="staff-convert-no-address",
        )

    pickup_order = create_order_from_quote(
        quote,
        actor=staff,
        channel=OrderChannel.IN_PERSON,
        fulfillment_mode=FulfillmentMode.PICKUP,
        key="staff-pickup-convert-key",
    )
    assert pickup_order.status == OrderStatus.AWAITING_PAYMENT
    assert pickup_order.created_by_id == staff.id
    source = OrderSource.objects.get(order=pickup_order)
    assert source.channel == OrderChannel.IN_PERSON
    revision = OrderRevision.objects.get(order=pickup_order, revision_number=1)
    assert revision.fulfillment_mode == FulfillmentMode.PICKUP
    assert not OrderAddressSnapshot.objects.filter(revision=revision).exists()
    assert OrderContactSnapshot.objects.filter(revision=revision).exists()
    verify_order_integrity(pickup_order)

    # Staff delivery conversion with an explicit address snapshot.
    quote2 = make_accepted_quote(customer)
    delivery_order = create_order_from_quote(
        quote2,
        actor=staff,
        channel=OrderChannel.ADMIN_CREATED,
        fulfillment_mode=FulfillmentMode.DELIVERY,
        address=ADDRESS_INPUT,
        key="staff-delivery-convert-key",
    )
    revision2 = OrderRevision.objects.get(order=delivery_order, revision_number=1)
    assert revision2.fulfillment_mode == FulfillmentMode.DELIVERY
    snapshot = OrderAddressSnapshot.objects.get(revision=revision2)
    assert snapshot.address_line == ADDRESS_BASE["address_line"]
    verify_order_integrity(delivery_order)


def test_pickup_with_optional_address_snapshot_is_allowed_and_verified():
    customer = make_order_customer()
    staff = make_order_staff("convert_pricequote", "revise_order")
    quote = make_accepted_quote(customer)
    order = create_order_from_quote(
        quote,
        actor=staff,
        channel=OrderChannel.IN_PERSON,
        fulfillment_mode=FulfillmentMode.PICKUP,
        address=ADDRESS_INPUT,
        key="pickup-address-convert-key",
    )
    revision = OrderRevision.objects.get(order=order, revision_number=1)
    assert revision.fulfillment_mode == FulfillmentMode.PICKUP
    snapshot = OrderAddressSnapshot.objects.get(revision=revision)
    assert snapshot.address_line == ADDRESS_INPUT["address_line"]
    verify_order_integrity(order)

    order2, _quote2 = make_order_for_customer(customer)
    revised = order_services.create_order_revision(
        order_id=order2.id,
        actor=staff,
        expected_revision=1,
        change_reason="Switch to pickup with address",
        idempotency_key="pickup-address-revision-key",
        fulfillment_mode=FulfillmentMode.PICKUP,
        address=ADDRESS_INPUT,
    )
    revision2 = OrderRevision.objects.get(order=revised, revision_number=2)
    assert revision2.fulfillment_mode == FulfillmentMode.PICKUP
    assert OrderAddressSnapshot.objects.filter(revision=revision2).count() == 1
    verify_order_integrity(revised)


def test_convert_staff_can_use_customer_address_id_and_rejects_foreign_address():
    customer = make_order_customer()
    other = make_order_customer()
    quote = make_accepted_quote(customer)
    staff = make_order_staff("convert_pricequote")
    own_address = customer.addresses.get(is_default=True)
    foreign_address = other.addresses.get(is_default=True)

    with pytest.raises(InvalidOrderInput):
        create_order_from_quote(
            quote,
            actor=staff,
            channel=OrderChannel.ADMIN_CREATED,
            fulfillment_mode=FulfillmentMode.DELIVERY,
            address_id=foreign_address.id,
        )

    order = create_order_from_quote(
        quote,
        actor=staff,
        channel=OrderChannel.ADMIN_CREATED,
        fulfillment_mode=FulfillmentMode.DELIVERY,
        address_id=own_address.id,
    )
    assert OrderAddressSnapshot.objects.filter(order=order).count() == 1


def test_convert_rejects_ineligible_quotes():
    customer = make_order_customer()
    staff = make_order_staff("convert_pricequote")
    other = make_order_customer()

    issued = issue_test_quote(customer, accept=False)
    with pytest.raises(QuoteNotConvertible):
        create_order_from_quote(issued)

    cancelled = issue_test_quote(customer, accept=False)
    PriceQuote.objects.filter(pk=cancelled.pk).update(
        status=QuoteStatus.CANCELLED,
        cancelled_at=timezone.now(),
        cancelled_by=staff,
        cancellation_reason="Synthetic cancel",
    )
    with pytest.raises(QuoteNotConvertible):
        create_order_from_quote(cancelled)

    superseded = issue_test_quote(customer, accept=False)
    PriceQuote.objects.filter(pk=superseded.pk).update(
        status=QuoteStatus.SUPERSEDED
    )
    with pytest.raises(QuoteNotConvertible):
        create_order_from_quote(superseded)

    expired = issue_test_quote(customer, valid_for=timedelta(seconds=1))
    with pytest.raises(QuoteExpired):
        with mock.patch.object(
            order_services, "database_now", return_value=expired.valid_until
        ):
            create_order_from_quote(expired)

    accepted = make_accepted_quote(customer)
    with pytest.raises(QuoteNotFound):
        order_services.convert_quote_to_order(
            actor=other.user,
            quote_id=accepted.id,
            channel=OrderChannel.ONLINE,
            idempotency_key="cross-customer-convert",
            customer=other,
        )
    with pytest.raises(QuoteNotConvertible):
        order_services.convert_quote_to_order(
            actor=staff,
            quote_id=accepted.id,
            channel=OrderChannel.IN_PERSON,
            fulfillment_mode=FulfillmentMode.PICKUP,
            idempotency_key="staff-wrong-customer-convert",
            customer=other,
        )
    with pytest.raises(OrderNotFound):
        create_order_from_quote(accepted, actor=staff, channel=OrderChannel.ONLINE)
    with pytest.raises(QuoteNotFound):
        order_services.convert_quote_to_order(
            actor=customer.user,
            quote_id="00000000-0000-0000-0000-000000000000",
            channel=OrderChannel.ONLINE,
            idempotency_key="missing-quote-convert",
            customer=customer,
        )
    assert Order.objects.count() == 0


def test_convert_rejects_tampered_quote_snapshot_integrity():
    customer = make_order_customer()
    now = timezone.now()
    tampered = make_quote(
        customer,
        status=QuoteStatus.ACCEPTED,
        accepted_by=customer.user,
        accepted_at=now,
        valid_from=now - timedelta(minutes=5),
        valid_until=now + timedelta(hours=1),
        snapshot={"currency": "TOM", "items": [], "tampered": True},
        snapshot_hash="a" * 64,
    )
    with pytest.raises(QuoteIntegrityError):
        create_order_from_quote(tampered)
    assert Order.objects.count() == 0


def test_convert_expiry_boundary_uses_conversion_clock():
    customer = make_order_customer()
    quote = make_accepted_quote(customer)
    now = timezone.now()
    before = quote.valid_until - timedelta(seconds=1)
    at_boundary = quote.valid_until

    with mock.patch.object(
        order_services, "database_now", return_value=before
    ):
        order = create_order_from_quote(quote)
    assert order.pk is not None

    quote2 = make_accepted_quote(customer)
    with mock.patch.object(
        order_services, "database_now", return_value=quote2.valid_until
    ):
        with pytest.raises(QuoteExpired):
            create_order_from_quote(quote2)
    with mock.patch.object(
        order_services, "database_now", return_value=now - timedelta(days=5)
    ):
        with pytest.raises(QuoteNotConvertible):
            create_order_from_quote(quote2)


def test_convert_one_use_per_quote_and_idempotency_replay_conflict():
    customer = make_order_customer()
    quote = make_accepted_quote(customer)
    first = create_order_from_quote(quote, key="convert-idem-key-0001")
    replay = create_order_from_quote(
        quote,
        key="convert-idem-key-0001",
        contact=None,
    )
    assert replay.id == first.id
    assert Order.objects.count() == 1
    assert OrderRevision.objects.filter(order=first).count() == 1
    assert OrderStatusHistory.objects.filter(order=first).count() == 1
    assert OrderEvent.objects.filter(order=first).count() == 1
    assert (
        AuditLog.objects.filter(
            action="orders.order.created", entity_id=str(first.id)
        ).count()
        == 1
    )

    with pytest.raises(IdempotencyConflict):
        create_order_from_quote(
            quote,
            key="convert-idem-key-0001",
            contact={"receiver_name": "Different"},
        )
    with pytest.raises(QuoteAlreadyConverted):
        create_order_from_quote(quote, key="convert-idem-key-0002")
    assert Order.objects.count() == 1

    # Same key used by another actor is isolated (and quote ownership still enforced).
    other = make_order_customer()
    with pytest.raises(QuoteNotFound):
        order_services.convert_quote_to_order(
            actor=other.user,
            quote_id=quote.id,
            channel=OrderChannel.ONLINE,
            idempotency_key="convert-idem-key-0001",
            customer=other,
        )
    with pytest.raises(QuoteNotFound):
        order_services.convert_quote_to_order(
            actor=other.user,
            quote_id="00000000-0000-0000-0000-000000000001",
            channel=OrderChannel.ONLINE,
            idempotency_key="convert-idem-key-0001",
            customer=other,
        )


def test_convert_invalid_idempotency_keys_and_request_id_validation():
    customer = make_order_customer()
    quote = make_accepted_quote(customer)

    for key in (None, "", "short", "bad key with spaces", "x" * 129, 123):
        with pytest.raises(InvalidIdempotencyKey):
            order_services.convert_quote_to_order(
                actor=customer.user,
                quote_id=quote.id,
                channel=OrderChannel.ONLINE,
                idempotency_key=key,
                customer=customer,
            )
    with pytest.raises(InvalidOrderInput):
        order_services.convert_quote_to_order(
            actor=customer.user,
            quote_id=quote.id,
            channel=OrderChannel.ONLINE,
            idempotency_key="valid-key-123",
            customer=customer,
            request_id="x" * 65,
        )
    with pytest.raises(InvalidOrderInput):
        order_services.convert_quote_to_order(
            actor=customer.user,
            quote_id=quote.id,
            channel=OrderChannel.ONLINE,
            idempotency_key="valid-key-123",
            customer=customer,
            request_id=123,
        )
    with pytest.raises(InvalidOrderTransition):
        order_services.convert_quote_to_order(
            actor=customer.user,
            quote_id=quote.id,
            channel="guest",
            idempotency_key="valid-key-123",
            customer=customer,
        )
    with pytest.raises(OrderPermissionDenied):
        order_services.convert_quote_to_order(
            actor=customer.user,
            quote_id=quote.id,
            channel=OrderChannel.ONLINE,
            idempotency_key="valid-key-123",
            customer=None,
        )
    assert Order.objects.count() == 0


def test_convert_rolls_back_atomically_on_injected_failure(monkeypatch):
    customer = make_order_customer()
    quote = make_accepted_quote(customer)

    def fail_audit(*args, **kwargs):
        raise RuntimeError("injected audit failure")

    audit_count = AuditLog.objects.count()
    monkeypatch.setattr(order_services, "record_audit", fail_audit)
    with pytest.raises(RuntimeError):
        create_order_from_quote(quote, key="atomic-rollback-key")
    assert Order.objects.count() == 0
    assert OrderSource.objects.count() == 0
    assert OrderRevision.objects.count() == 0
    assert OrderStatusHistory.objects.count() == 0
    assert OrderEvent.objects.count() == 0
    assert OrderIdempotencyRecord.objects.count() == 0
    assert AuditLog.objects.count() == audit_count


def test_convert_inactive_or_anonymous_actor_rejected():
    customer = make_order_customer()
    quote = make_accepted_quote(customer)
    quote.customer.user.is_active = False
    quote.customer.user.save(update_fields=["is_active"])
    with pytest.raises(OrderPermissionDenied):
        create_order_from_quote(quote)
    with pytest.raises(OrderPermissionDenied):
        order_services.convert_quote_to_order(
            actor=None,
            quote_id=quote.id,
            channel=OrderChannel.ONLINE,
            idempotency_key="anonymous-convert-key",
            customer=customer,
        )
    assert Order.objects.count() == 0


def test_conversion_does_not_recalculate_after_pricing_changes():
    customer = make_order_customer()
    quote = make_accepted_quote(customer, base_price_toman=1000)
    order = create_order_from_quote(quote)
    revision = OrderRevision.objects.get(order=order, revision_number=1)
    snapshot_before = revision.snapshot
    quote_snapshot_before = PriceQuote.objects.get(pk=quote.pk).snapshot

    # Change live catalog metadata after order creation; published pricing
    # rows are immutable by trigger, so catalog data is the mutable live input.
    from apps.catalog.models import Product

    Product.objects.filter(pk=quote.items.first().product_id).update(
        name="Changed product name", sku="CHANGED-SKU"
    )

    order.refresh_from_db()
    revision.refresh_from_db()
    quote.refresh_from_db()
    assert revision.snapshot == snapshot_before
    assert quote.snapshot == quote_snapshot_before
    assert order.grand_total_toman == 1250
    verify_order_integrity(order)


# --- Active transitions ----------------------------------------------------


def test_transition_hold_and_resume_probe():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("change_orderstatus")

    held = _transition(order, staff, "on_hold", "awaiting_payment", key="probe-hold-key-01")
    assert held.status == "on_hold"
    assert held.on_hold_at is not None
    assert held.on_hold_by_id == staff.id
    assert held.on_hold_reason == "Synthetic transition reason"
    verify_order_integrity(held)

    resumed = _transition(
        held,
        staff,
        "awaiting_payment",
        "on_hold",
        key="probe-resume-key-01",
        reason="Synthetic resume reason",
    )
    assert resumed.status == "awaiting_payment"
    assert resumed.on_hold_at is None
    assert resumed.on_hold_by_id is None
    assert resumed.on_hold_reason == ""
    verify_order_integrity(resumed)

    history = list(OrderStatusHistory.objects.filter(order=order).order_by("sequence"))
    assert [(h.sequence, h.from_status, h.to_status) for h in history] == [
        (1, None, "awaiting_payment"),
        (2, "awaiting_payment", "on_hold"),
        (3, "on_hold", "awaiting_payment"),
    ]
    events = list(OrderEvent.objects.filter(order=order).order_by("sequence"))
    assert [e.event_type for e in events] == [
        "order.created",
        "order.status_changed",
        "order.status_changed",
    ]
    audits = AuditLog.objects.filter(action="orders.order.status_changed")
    assert audits.count() == 2
    assert audits.filter(reason="Synthetic hold probe").exists() is False
    hold_audit = audits.get(reason="Synthetic transition reason")
    assert hold_audit.before_state == {"status": "awaiting_payment"}
    assert hold_audit.after_state == {"status": "on_hold", "on_hold": True}


def test_transition_permissions_actor_validation_and_idempotency():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("change_orderstatus")
    no_perm = make_order_staff()
    inactive = make_order_staff("change_orderstatus")
    inactive.is_active = False
    inactive.save(update_fields=["is_active"])

    for actor in (customer.user, no_perm, inactive, None):
        with pytest.raises(OrderPermissionDenied):
            _transition(order, actor, "on_hold", "awaiting_payment")

    held = _transition(order, staff, "on_hold", "awaiting_payment", key="trans-idem-key-1")
    replay = _transition(order, staff, "on_hold", "awaiting_payment", key="trans-idem-key-1")
    assert replay.id == held.id
    assert OrderStatusHistory.objects.filter(order=order).count() == 2
    assert AuditLog.objects.filter(action="orders.order.status_changed").count() == 1

    with pytest.raises(IdempotencyConflict):
        _transition(
            order,
            staff,
            "on_hold",
            "awaiting_payment",
            key="trans-idem-key-1",
            reason="Different reason",
        )
    with pytest.raises(OrderConflict):
        _transition(held, staff, "awaiting_payment", "awaiting_payment", key="trans-stale-status")
    with pytest.raises(RevisionConflict):
        _transition(
            held,
            staff,
            "awaiting_payment",
            "on_hold",
            key="trans-stale-rev",
            expected_revision=2,
        )
    with pytest.raises(InvalidOrderInput):
        _transition(
            held,
            staff,
            "awaiting_payment",
            "on_hold",
            key="trans-bad-rev",
            expected_revision=0,
        )
    with pytest.raises(InvalidOrderInput):
        _transition(
            held,
            staff,
            "awaiting_payment",
            "on_hold",
            key="trans-bool-rev",
            expected_revision=True,
        )


def test_transition_reason_and_target_validation():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("change_orderstatus")

    for reason in ("", "   ", None, "x" * 2001, 123):
        with pytest.raises(InvalidOrderInput):
            _transition(
                order,
                staff,
                "on_hold",
                "awaiting_payment",
                reason=reason,
            )
    with pytest.raises(InvalidOrderTransition):
        _transition(order, staff, "not_a_status", "awaiting_payment")
    with pytest.raises(InvalidOrderTransition):
        _transition(order, staff, "awaiting_payment", "not_a_status")
    with pytest.raises(InvalidOrderTransition):
        _transition(order, staff, "cancelled", "awaiting_payment")
    with pytest.raises(InvalidOrderTransition):
        _transition(order, staff, "cancellation_requested", "awaiting_payment")
    with pytest.raises(TransitionNotEnabled):
        _transition(order, staff, "paid", "awaiting_payment")
    with pytest.raises(InvalidOrderTransition):
        _transition(order, staff, "awaiting_payment", "awaiting_payment")
    assert OrderStatusHistory.objects.filter(order=order).count() == 1
    assert Order.objects.get(pk=order.pk).status == "awaiting_payment"


def test_transition_from_cancelled_fails_closed_and_cancellation_workflow_only():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("change_orderstatus")
    requester = make_order_staff("request_order_cancellation")
    reviewer = make_order_staff("review_order_cancellation")

    cancellation = _request_cancel(order, customer.user, key="trans-cancel-req")
    with pytest.raises(InvalidOrderTransition):
        _transition(order, staff, "cancelled", "cancellation_requested")
    with pytest.raises(OrderPermissionDenied):
        _transition(order, staff, "on_hold", "cancellation_requested")
    with pytest.raises(OrderPermissionDenied):
        _transition(order, staff, "awaiting_payment", "cancellation_requested")

    approved = order_services.review_cancellation(
        order_id=order.id,
        cancellation_request_id=cancellation.id,
        actor=reviewer,
        approve=True,
        decision_reason="Synthetic approval",
        idempotency_key="trans-cancel-approve",
    )
    assert approved.status == CancellationRequestStatus.APPROVED
    with pytest.raises(InvalidOrderTransition):
        _transition(order, staff, "on_hold", "cancelled")
    with pytest.raises(TransitionNotEnabled):
        _transition(order, staff, "refund_pending", "cancelled")
    with pytest.raises(OrderNotRevisable):
        _revision(order, make_order_staff("revise_order"))
    assert requester.pk is not None


# --- Revisions -------------------------------------------------------------


def test_metadata_revision_contact_change_creates_immutable_version_and_diff():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("revise_order")
    original_revision = OrderRevision.objects.get(order=order, revision_number=1)
    original_snapshot = original_revision.snapshot
    original_hash = original_revision.snapshot_hash
    original_item = OrderItem.objects.get(revision=original_revision)
    original_contact = OrderContactSnapshot.objects.get(revision=original_revision)

    revised = _revision(
        order,
        staff,
        key="metadata-revision-key-1",
        change_reason="Customer corrected contact name",
        contact={"receiver_name": "New Receiver", "email": "new@example.test"},
        request_id="req-metadata-revision",
    )

    assert revised.current_revision_number == 2
    assert revised.subtotal_toman == order.subtotal_toman
    assert revised.grand_total_toman == order.grand_total_toman
    assert revised.current_revision_number == 2

    original_revision.refresh_from_db()
    assert original_revision.snapshot == original_snapshot
    assert original_revision.snapshot_hash == original_hash
    assert OrderItem.objects.get(pk=original_item.pk).line_total_toman == original_item.line_total_toman
    original_contact.refresh_from_db()
    assert original_contact.receiver_name != "New Receiver"

    revision2 = OrderRevision.objects.get(order=revised, revision_number=2)
    assert revision2.revision_type == RevisionType.METADATA
    assert revision2.source_quote_id is None
    assert revision2.previous_revision_id == original_revision.id
    assert revision2.change_reason == "Customer corrected contact name"
    assert revision2.actor_id == staff.id
    assert revision2.request_id == "req-metadata-revision"
    assert revision2.fulfillment_mode == FulfillmentMode.DELIVERY
    assert revision2.snapshot["contact"]["receiver_name"] == "New Receiver"
    assert revision2.snapshot["contact"]["email"] == "new@example.test"
    assert revision2.snapshot["contact"]["phone"] == original_contact.phone
    assert revision2.snapshot["totals"] == original_snapshot["totals"]
    assert revision2.snapshot["items"] == original_snapshot["items"]
    assert revision2.snapshot["quote_snapshot"] == original_snapshot["quote_snapshot"]
    assert revision2.diff["changed_sections"] == ["contact"]
    assert revision2.diff["changes"]["contact.receiver_name"] == {
        "before": original_contact.receiver_name,
        "after": "New Receiver",
    }
    assert revision2.diff["changes"]["contact.email"] == {
        "before": original_contact.email,
        "after": "new@example.test",
    }
    # Internal pricing internals must not leak into stored diffs.
    assert "internal_breakdown" not in str(revision2.diff)
    assert "rate_formula_snapshot" not in str(revision2.diff)
    assert "snapshot_hash" not in str(revision2.diff)

    contact2 = OrderContactSnapshot.objects.get(revision=revision2)
    assert contact2.receiver_name == "New Receiver"
    address2 = OrderAddressSnapshot.objects.get(revision=revision2)
    assert address2.address_line == OrderAddressSnapshot.objects.get(
        revision=original_revision
    ).address_line
    items2 = list(OrderItem.objects.filter(revision=revision2))
    assert len(items2) == 1
    assert items2[0].id != original_item.id
    assert items2[0].line_total_toman == original_item.line_total_toman
    assert items2[0].source_quote_item_id == original_item.source_quote_item_id

    assert OrderEvent.objects.filter(order=order, event_type="order.revision_created").count() == 1
    audit = AuditLog.objects.get(
        action="orders.order.revision_created", entity_id=str(order.id)
    )
    assert audit.actor_id == staff.id
    assert audit.reason == "Customer corrected contact name"
    assert audit.before_state["current_revision_number"] == 1
    assert audit.after_state["current_revision_number"] == 2
    assert audit.after_state["revision_type"] == RevisionType.METADATA
    assert OrderIdempotencyRecord.objects.filter(
        operation="order.revision",
        idempotency_key="metadata-revision-key-1",
        result_id=str(order.id),
    ).exists()
    verify_order_integrity(revised)


def test_metadata_revision_address_and_fulfillment_changes():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("revise_order")
    second_address = make_customer_address(
        customer,
        is_default=False,
        address_line="Second Synthetic Street, No. 2",
        postal_code="9876543210",
    )

    revised = _revision(
        order,
        staff,
        key="metadata-address-key-1",
        address_id=second_address.id,
    )
    revision2 = OrderRevision.objects.get(order=revised, revision_number=2)
    assert OrderAddressSnapshot.objects.get(revision=revision2).postal_code == second_address.postal_code
    assert "address" in revision2.diff["changed_sections"]

    revised2 = _revision(
        revised,
        staff,
        key="metadata-address-key-2",
        address={
            **ADDRESS_INPUT,
            "address_line": "New Synthetic Address Line",
            "postal_code": "9876543210",
        },
    )
    revision3 = OrderRevision.objects.get(order=revised2, revision_number=3)
    assert OrderAddressSnapshot.objects.get(revision=revision3).address_line == "New Synthetic Address Line"

    # Switch to pickup: address snapshot is intentionally dropped.
    revised3 = _revision(
        revised2,
        staff,
        key="metadata-pickup-key-1",
        fulfillment_mode=FulfillmentMode.PICKUP,
    )
    revision4 = OrderRevision.objects.get(order=revised3, revision_number=4)
    assert revision4.fulfillment_mode == FulfillmentMode.PICKUP
    assert revision4.snapshot["address"] is None
    assert not OrderAddressSnapshot.objects.filter(revision=revision4).exists()
    assert OrderContactSnapshot.objects.filter(revision=revision4).exists()
    assert "fulfillment_mode" in revision4.diff["changed_sections"]
    assert "address" in revision4.diff["changed_sections"]
    verify_order_integrity(revised3)

    # Switching back to delivery requires an explicit address.
    with pytest.raises(InvalidOrderInput):
        _revision(
            revised3,
            staff,
            key="metadata-delivery-missing-address",
            fulfillment_mode=FulfillmentMode.DELIVERY,
        )
    revised4 = _revision(
        revised3,
        staff,
        key="metadata-delivery-key-1",
        fulfillment_mode=FulfillmentMode.DELIVERY,
        address=ADDRESS_INPUT,
    )
    revision5 = OrderRevision.objects.get(order=revised4, revision_number=5)
    assert revision5.fulfillment_mode == FulfillmentMode.DELIVERY
    assert OrderAddressSnapshot.objects.filter(revision=revision5).exists()
    verify_order_integrity(revised4)

    # Foreign address is rejected.
    other = make_order_customer()
    foreign = other.addresses.get(is_default=True)
    with pytest.raises(InvalidOrderInput):
        _revision(revised4, staff, key="metadata-foreign-address", address_id=foreign.id)
    with pytest.raises(InvalidOrderInput):
        _revision(
            revised4,
            staff,
            key="metadata-both-address",
            address_id=foreign.id,
            address=ADDRESS_INPUT,
        )


def test_metadata_revision_validation_permissions_status_and_idempotency():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("revise_order")
    no_perm = make_order_staff()

    with pytest.raises(OrderPermissionDenied):
        _revision(order, customer.user)
    with pytest.raises(OrderPermissionDenied):
        _revision(order, no_perm)
    with pytest.raises(InvalidOrderInput):
        _revision(order, staff, change_reason="")
    with pytest.raises(InvalidOrderInput):
        _revision(order, staff, change_reason="   ")
    with pytest.raises(InvalidOrderInput):
        _revision(order, staff, expected_revision=0)
    with pytest.raises(InvalidOrderInput):
        _revision(order, staff, expected_revision=True)
    with pytest.raises(InvalidOrderInput):
        _revision(order, staff)  # no actual change
    with pytest.raises(InvalidOrderInput):
        _revision(order, staff, fulfillment_mode="teleport")
    with pytest.raises(InvalidOrderInput):
        _revision(order, staff, contact={"unknown": "x"})
    with pytest.raises(RevisionConflict):
        _revision(order, staff, expected_revision=2)
    with pytest.raises(OrderNotFound):
        _revision(
            Order(id="00000000-0000-0000-0000-000000000000"),
            staff,
            key="metadata-missing-order",
        )
    assert OrderRevision.objects.filter(order=order).count() == 1

    revised = _revision(
        order,
        staff,
        key="metadata-idem-key-1",
        contact={"receiver_name": "Idempotent Name"},
        request_id="req-idem-revision",
    )
    replay = _revision(
        order,
        staff,
        key="metadata-idem-key-1",
        contact={"receiver_name": "Idempotent Name"},
        request_id="req-idem-revision",
        expected_revision=1,
    )
    assert replay.id == revised.id
    assert OrderRevision.objects.filter(order=order).count() == 2
    with pytest.raises(IdempotencyConflict):
        _revision(
            order,
            staff,
            key="metadata-idem-key-1",
            contact={"receiver_name": "Different Name"},
            request_id="req-idem-revision",
            expected_revision=1,
        )
    with pytest.raises(RevisionConflict):
        _revision(
            order,
            staff,
            key="metadata-stale-key-2",
            contact={"receiver_name": "Another Name"},
            expected_revision=1,
        )

    # Revision allowed in on_hold, blocked in cancellation_requested/cancelled.
    held = _transition(
        revised,
        make_order_staff("change_orderstatus"),
        "on_hold",
        "awaiting_payment",
        key="revised-hold-key",
    )
    held_revised = _revision(
        held,
        staff,
        key="metadata-on-hold-key",
        contact={"receiver_name": "On Hold Name"},
    )
    assert held_revised.current_revision_number == 3

    cancel = _request_cancel(held_revised, customer.user, key="revised-cancel-key")
    with pytest.raises(OrderNotRevisable):
        _revision(
            held_revised,
            staff,
            key="metadata-cancellation-requested-key",
            contact={"receiver_name": "Blocked Name"},
        )
    order_services.withdraw_cancellation(
        order_id=held_revised.id,
        cancellation_request_id=cancel.id,
        actor=customer.user,
        idempotency_key="revised-cancel-withdraw-key",
    )
    order_services.request_cancellation(
        order_id=held_revised.id,
        actor=customer.user,
        reason="Cancel again",
        idempotency_key="revised-cancel-key-2",
    )
    pending = OrderCancellationRequest.objects.get(
        order=held_revised, status=CancellationRequestStatus.PENDING
    )
    order_services.review_cancellation(
        order_id=held_revised.id,
        cancellation_request_id=pending.id,
        actor=make_order_staff("review_order_cancellation"),
        approve=True,
        decision_reason="Approved",
        idempotency_key="revised-cancel-approve-key",
    )
    with pytest.raises(OrderNotRevisable):
        _revision(
            held_revised,
            staff,
            key="metadata-cancelled-key",
            contact={"receiver_name": "Cancelled Name"},
        )


def test_priced_revision_requires_new_customer_accepted_quote_and_updates_totals():
    customer = make_order_customer()
    original_quote = make_accepted_quote(customer, base_price_toman=1000)
    order = create_order_from_quote(original_quote)
    staff = make_order_staff("revise_order")
    original_revision = OrderRevision.objects.get(order=order, revision_number=1)
    original_snapshot = original_revision.snapshot
    original_total = order.grand_total_toman
    assert original_total == 1250

    # Unaccepted quote rejected.
    issued = issue_test_quote(customer, accept=False, base_price_toman=2000)
    with pytest.raises(QuoteNotConvertible):
        _revision(order, staff, key="priced-issued-key", new_quote_id=issued.id)

    # Accepted by staff (not customer) requires customer approval.
    pricing_staff = make_actor()
    grant_pricing_permissions(pricing_staff, "change_pricequote")
    staff_accepted = issue_test_quote(
        customer,
        accepted_by=pricing_staff,
        base_price_toman=2000,
    )
    with pytest.raises(QuoteApprovalRequired):
        _revision(
            order,
            staff,
            key="priced-staff-accepted-key",
            new_quote_id=staff_accepted.id,
        )

    # Expired new quote rejected.
    expiring = make_accepted_quote(customer, base_price_toman=2000)
    with mock.patch.object(
        order_services, "database_now", return_value=expiring.valid_until
    ):
        with pytest.raises(QuoteExpired):
            _revision(
                order,
                staff,
                key="priced-expired-key",
                new_quote_id=expiring.id,
            )

    # Quote belonging to another customer rejected.
    other = make_order_customer()
    other_quote = make_accepted_quote(other, base_price_toman=2000)
    with pytest.raises(QuoteNotConvertible):
        _revision(
            order,
            staff,
            key="priced-foreign-quote-key",
            new_quote_id=other_quote.id,
        )

    # Old quote cannot be reused.
    with pytest.raises(QuoteAlreadyConverted):
        _revision(
            order,
            staff,
            key="priced-old-quote-key",
            new_quote_id=original_quote.id,
        )

    new_quote = make_accepted_quote(
        customer,
        base_price_toman=2000,
        discount_amount_toman=300,
        quantity="2",
    )
    assert new_quote.grand_total_toman == 1950
    assert new_quote.adjustments_total_toman == -300
    revised = _revision(
        order,
        staff,
        key="priced-revision-key-1",
        change_reason="Customer added quantity and accepted new quote",
        new_quote_id=new_quote.id,
        contact={"receiver_name": "Priced Revision Contact"},
        request_id="req-priced-revision",
    )

    assert revised.current_revision_number == 2
    assert revised.subtotal_toman == new_quote.subtotal_toman == 2250
    assert revised.adjustments_total_toman == -300
    assert revised.grand_total_toman == 1950
    revision2 = OrderRevision.objects.get(order=revised, revision_number=2)
    assert revision2.revision_type == RevisionType.PRICED
    assert revision2.source_quote_id == new_quote.id
    assert revision2.previous_revision_id == original_revision.id
    assert revision2.snapshot["quote_snapshot"] == new_quote.snapshot
    assert revision2.snapshot["totals"] == {
        "subtotal_toman": 2250,
        "adjustments_total_toman": -300,
        "grand_total_toman": 1950,
    }
    assert revision2.snapshot["contact"]["receiver_name"] == "Priced Revision Contact"
    assert revision2.diff["changed_sections"]
    for section in ("source_quote", "totals", "contact", "items", "adjustments"):
        assert section in revision2.diff["changed_sections"], section
    assert "snapshot_hash" not in str(revision2.diff)
    assert "internal_breakdown" not in str(revision2.diff)

    original_revision.refresh_from_db()
    assert original_revision.snapshot == original_snapshot
    assert OrderRevision.objects.get(order=revised, revision_number=1).snapshot["totals"][
        "grand_total_toman"
    ] == 1250

    new_items = list(OrderItem.objects.filter(revision=revision2).order_by("line_number"))
    assert len(new_items) == 1
    assert new_items[0].line_total_toman == new_quote.items.get().line_total_toman
    assert new_items[0].source_quote_item_id == new_quote.items.get().id
    assert new_items[0].quantity == new_quote.items.get().quantity

    # The new quote cannot be reused by another revision or order.
    with pytest.raises(QuoteAlreadyConverted):
        _revision(
            revised,
            staff,
            key="priced-reuse-quote-key",
            new_quote_id=new_quote.id,
            expected_revision=2,
        )
    with pytest.raises(QuoteAlreadyConverted):
        create_order_from_quote(new_quote)

    audit = AuditLog.objects.filter(
        action="orders.order.revision_created", entity_id=str(order.id)
    ).order_by("-created_at").first()
    assert audit.reason == "Customer added quantity and accepted new quote"
    assert audit.before_state["grand_total_toman"] == 1250
    assert audit.after_state["grand_total_toman"] == 1950
    assert audit.after_state["source_quote_id"] == str(new_quote.id)
    verify_order_integrity(revised)


def test_priced_revision_preserves_address_and_copies_previous_metadata():
    customer = make_order_customer()
    order, quote = make_order_for_customer(customer)
    staff = make_order_staff("revise_order")
    previous_revision = OrderRevision.objects.get(order=order, revision_number=1)
    previous_address = OrderAddressSnapshot.objects.get(revision=previous_revision)

    new_quote = make_accepted_quote(customer, base_price_toman=1500)
    revised = _revision(
        order,
        staff,
        key="priced-keep-address-key",
        new_quote_id=new_quote.id,
    )
    revision2 = OrderRevision.objects.get(order=revised, revision_number=2)
    assert OrderAddressSnapshot.objects.get(revision=revision2).address_line == previous_address.address_line
    assert revision2.snapshot["contact"]["receiver_name"] == previous_revision.contact_snapshot.receiver_name
    assert "address" not in revision2.diff["changed_sections"]
    assert "contact" not in revision2.diff["changed_sections"]
    verify_order_integrity(revised)

    # Priced revision in on_hold is allowed and switching to pickup drops address.
    held = _transition(
        revised,
        make_order_staff("change_orderstatus"),
        "on_hold",
        "awaiting_payment",
        key="priced-hold-key",
    )
    new_quote2 = make_accepted_quote(customer, base_price_toman=1800)
    revised2 = _revision(
        held,
        staff,
        key="priced-pickup-key",
        new_quote_id=new_quote2.id,
        fulfillment_mode=FulfillmentMode.PICKUP,
    )
    revision3 = OrderRevision.objects.get(order=revised2, revision_number=3)
    assert revision3.fulfillment_mode == FulfillmentMode.PICKUP
    assert not OrderAddressSnapshot.objects.filter(revision=revision3).exists()
    assert revision3.snapshot["address"] is None
    verify_order_integrity(revised2)


def test_revision_diff_does_not_expose_internal_pricing_fields():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("revise_order")
    new_quote = make_accepted_quote(customer, base_price_toman=1600)
    revised = _revision(order, staff, key="priced-secret-diff-key", new_quote_id=new_quote.id)
    revision2 = OrderRevision.objects.get(order=revised, revision_number=2)
    text = str(revision2.diff)
    for forbidden in (
        "internal_breakdown",
        "rate_formula_snapshot",
        "snapshot_hash",
        "customer_visible_breakdown",
        "attribute_schema_snapshot",
    ):
        assert forbidden not in text
    assert set(revision2.diff) == {"changed_sections", "changes"}


# --- Cancellation workflow -------------------------------------------------


def test_cancellation_request_approve_restores_metadata_and_audit():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    reviewer = make_order_staff("review_order_cancellation")
    original_revision = OrderRevision.objects.get(order=order, revision_number=1)

    cancellation = _request_cancel(
        order,
        customer.user,
        key="cancel-request-key-1",
        reason="Customer no longer needs the order",
    )
    assert cancellation.status == CancellationRequestStatus.PENDING
    assert cancellation.previous_order_status == OrderStatus.AWAITING_PAYMENT
    assert cancellation.initiated_by_staff is False
    assert cancellation.requester_id == customer.user_id
    assert cancellation.reviewer_id is None
    assert cancellation.reviewed_at is None

    order.refresh_from_db()
    assert order.status == OrderStatus.CANCELLATION_REQUESTED
    history = list(OrderStatusHistory.objects.filter(order=order).order_by("sequence"))
    assert [(h.sequence, h.from_status, h.to_status) for h in history] == [
        (1, None, "awaiting_payment"),
        (2, "awaiting_payment", "cancellation_requested"),
    ]
    assert history[-1].reason == "Customer no longer needs the order"
    assert OrderEvent.objects.filter(order=order, event_type="order.cancellation_requested").count() == 1
    audit = AuditLog.objects.get(action="orders.cancellation.requested", entity_id=str(order.id))
    assert audit.actor_id == customer.user_id
    assert audit.reason == "Customer no longer needs the order"
    assert audit.after_state["previous_order_status"] == "awaiting_payment"

    with pytest.raises(CancellationRequestExists):
        _request_cancel(order, customer.user, key="cancel-request-key-2")
    with pytest.raises(CancellationRequestExists):
        _request_cancel(order, make_order_staff("request_order_cancellation"), key="cancel-request-key-3")

    approved = order_services.review_cancellation(
        order_id=order.id,
        cancellation_request_id=cancellation.id,
        actor=reviewer,
        approve=True,
        decision_reason="Approved synthetic cancellation",
        idempotency_key="cancel-approve-key-1",
        request_id="req-cancel-approve",
    )
    assert approved.status == CancellationRequestStatus.APPROVED
    assert approved.reviewer_id == reviewer.id
    assert approved.reviewed_at is not None
    assert approved.decision_reason == "Approved synthetic cancellation"

    order.refresh_from_db()
    assert order.status == OrderStatus.CANCELLED
    assert order.cancelled_at is not None
    assert order.cancelled_by_id == reviewer.id
    assert order.cancellation_reason == "Approved synthetic cancellation"
    history = list(OrderStatusHistory.objects.filter(order=order).order_by("sequence"))
    assert [(h.sequence, h.from_status, h.to_status) for h in history] == [
        (1, None, "awaiting_payment"),
        (2, "awaiting_payment", "cancellation_requested"),
        (3, "cancellation_requested", "cancelled"),
    ]
    assert OrderEvent.objects.filter(order=order, event_type="order.cancelled").count() == 1
    audit = AuditLog.objects.get(action="orders.cancellation.approved", entity_id=str(order.id))
    assert audit.actor_id == reviewer.id
    assert audit.reason == "Approved synthetic cancellation"
    assert audit.after_state["status"] == "cancelled"
    # Historical order financial snapshot remains unchanged after cancellation.
    assert order.grand_total_toman == 1250
    assert OrderRevision.objects.get(order=order, revision_number=1).snapshot == original_revision.snapshot
    verify_order_integrity(order)

    # Decided requests cannot be decided or withdrawn again.
    for action in ("approve", "reject"):
        with pytest.raises(OrderConflict):
            order_services.review_cancellation(
                order_id=order.id,
                cancellation_request_id=cancellation.id,
                actor=reviewer,
                approve=action == "approve",
                decision_reason="Again",
                idempotency_key=f"cancel-again-{action}",
            )
    with pytest.raises(OrderConflict):
        order_services.withdraw_cancellation(
            order_id=order.id,
            cancellation_request_id=cancellation.id,
            actor=customer.user,
            idempotency_key="cancel-withdraw-decided",
        )
    with pytest.raises(CancellationNotAllowed):
        _request_cancel(order, customer.user, key="cancel-after-cancelled")


def test_cancellation_request_on_hold_and_reject_restores_on_hold():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("change_orderstatus")
    held = _transition(order, staff, "on_hold", "awaiting_payment", key="cancel-hold-key")
    assert held.status == "on_hold"

    cancellation = _request_cancel(held, customer.user, key="cancel-on-hold-req")
    assert cancellation.previous_order_status == "on_hold"
    held.refresh_from_db()
    assert held.status == "cancellation_requested"

    reviewer = make_order_staff("review_order_cancellation")
    rejected = order_services.review_cancellation(
        order_id=held.id,
        cancellation_request_id=cancellation.id,
        actor=reviewer,
        approve=False,
        decision_reason="Production slot reserved; reject synthetic cancellation",
        idempotency_key="cancel-on-hold-reject",
    )
    assert rejected.status == CancellationRequestStatus.REJECTED
    assert rejected.reviewer_id == reviewer.id
    held.refresh_from_db()
    assert held.status == "on_hold"
    assert held.on_hold_at is not None
    assert held.on_hold_by_id == staff.id
    assert held.cancelled_at is None
    assert held.cancelled_by_id is None
    assert held.cancellation_reason == ""
    history = list(OrderStatusHistory.objects.filter(order=held).order_by("sequence"))
    assert [(h.from_status, h.to_status) for h in history] == [
        (None, "awaiting_payment"),
        ("awaiting_payment", "on_hold"),
        ("on_hold", "cancellation_requested"),
        ("cancellation_requested", "on_hold"),
    ]
    assert OrderEvent.objects.filter(order=held, event_type="order.cancellation_rejected").count() == 1
    assert AuditLog.objects.filter(action="orders.cancellation.rejected").count() == 1
    verify_order_integrity(held)

    # A new request is allowed after rejection.
    second = _request_cancel(held, customer.user, key="cancel-on-hold-req-2")
    assert second.status == CancellationRequestStatus.PENDING


def test_cancellation_withdraw_by_customer_and_restore_status():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    cancellation = _request_cancel(order, customer.user, key="withdraw-req-key")

    withdrawn = order_services.withdraw_cancellation(
        order_id=order.id,
        cancellation_request_id=cancellation.id,
        actor=customer.user,
        idempotency_key="withdraw-key-1",
        reason="Customer changed their mind",
        request_id="req-withdraw",
    )
    assert withdrawn.status == CancellationRequestStatus.WITHDRAWN
    assert withdrawn.reviewer_id is None
    assert withdrawn.reviewed_at is not None
    assert withdrawn.decision_reason == "Customer changed their mind"
    order.refresh_from_db()
    assert order.status == "awaiting_payment"
    assert order.cancelled_at is None
    history = list(OrderStatusHistory.objects.filter(order=order).order_by("sequence"))
    assert [(h.sequence, h.from_status, h.to_status) for h in history] == [
        (1, None, "awaiting_payment"),
        (2, "awaiting_payment", "cancellation_requested"),
        (3, "cancellation_requested", "awaiting_payment"),
    ]
    assert history[-1].reason == "Customer changed their mind"
    assert OrderEvent.objects.filter(order=order, event_type="order.cancellation_withdrawn").count() == 1
    assert AuditLog.objects.filter(action="orders.cancellation.withdrawn").count() == 1
    verify_order_integrity(order)

    # Withdrawal reason is optional.
    second = _request_cancel(order, customer.user, key="withdraw-req-key-2")
    withdrawn2 = order_services.withdraw_cancellation(
        order_id=order.id,
        cancellation_request_id=second.id,
        actor=customer.user,
        idempotency_key="withdraw-key-2",
    )
    assert withdrawn2.status == CancellationRequestStatus.WITHDRAWN
    assert withdrawn2.decision_reason == ""
    order.refresh_from_db()
    assert order.status == "awaiting_payment"

    # Withdrawing a non-pending or nonexistent request fails.
    with pytest.raises(OrderConflict):
        order_services.withdraw_cancellation(
            order_id=order.id,
            cancellation_request_id=withdrawn.id,
            actor=customer.user,
            idempotency_key="withdraw-key-3",
        )
    with pytest.raises(OrderNotFound):
        order_services.withdraw_cancellation(
            order_id=order.id,
            cancellation_request_id="00000000-0000-0000-0000-000000000000",
            actor=customer.user,
            idempotency_key="withdraw-key-4",
        )


def test_cancellation_request_ownership_permissions_and_validation():
    customer = make_order_customer()
    other = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff_requester = make_order_staff("request_order_cancellation")
    no_perm_staff = make_order_staff()
    reviewer = make_order_staff("review_order_cancellation")

    with pytest.raises(OrderNotFound):
        _request_cancel(order, other.user, key="cancel-other-key")
    with pytest.raises(OrderPermissionDenied):
        _request_cancel(order, no_perm_staff, key="cancel-no-perm-key")
    for reason in ("", "   ", None, 123, "x" * 2001):
        with pytest.raises(InvalidOrderInput):
            _request_cancel(order, customer.user, reason=reason)
    with pytest.raises(InvalidIdempotencyKey):
        _request_cancel(order, customer.user, reason="ok", key="short")
    assert Order.objects.get(pk=order.pk).status == "awaiting_payment"
    assert OrderCancellationRequest.objects.count() == 0

    # Staff-initiated request: separation of duties and withdrawal rules.
    staff_cancel = _request_cancel(order, staff_requester, key="cancel-staff-key-1")
    assert staff_cancel.initiated_by_staff is True
    assert staff_cancel.requester_id == staff_requester.id
    with pytest.raises(OrderPermissionDenied):
        order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=staff_cancel.id,
            actor=staff_requester,
            approve=True,
            decision_reason="Self approval attempt",
            idempotency_key="cancel-self-approve",
        )
    # Reviewer without permission is denied.
    with pytest.raises(OrderPermissionDenied):
        order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=staff_cancel.id,
            actor=no_perm_staff,
            approve=True,
            decision_reason="No permission",
            idempotency_key="cancel-no-perm-review",
        )
    # Customer cannot review.
    with pytest.raises(OrderPermissionDenied):
        order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=staff_cancel.id,
            actor=customer.user,
            approve=True,
            decision_reason="Customer review",
            idempotency_key="cancel-customer-review",
        )
    # Another staff with request permission but not the requester cannot withdraw.
    other_staff = make_order_staff("request_order_cancellation")
    with pytest.raises(OrderPermissionDenied):
        order_services.withdraw_cancellation(
            order_id=order.id,
            cancellation_request_id=staff_cancel.id,
            actor=other_staff,
            idempotency_key="cancel-other-staff-withdraw",
        )
    with pytest.raises(OrderPermissionDenied):
        order_services.withdraw_cancellation(
            order_id=order.id,
            cancellation_request_id=staff_cancel.id,
            actor=no_perm_staff,
            idempotency_key="cancel-no-perm-withdraw",
        )
    with pytest.raises(OrderNotFound):
        order_services.withdraw_cancellation(
            order_id=order.id,
            cancellation_request_id=staff_cancel.id,
            actor=other.user,
            idempotency_key="cancel-other-customer-withdraw",
        )
    # Customer owner may withdraw a staff-initiated request.
    withdrawn = order_services.withdraw_cancellation(
        order_id=order.id,
        cancellation_request_id=staff_cancel.id,
        actor=customer.user,
        idempotency_key="cancel-owner-withdraw",
    )
    assert withdrawn.status == CancellationRequestStatus.WITHDRAWN
    order.refresh_from_db()
    assert order.status == "awaiting_payment"

    # Reject with blank reason fails; cross-order request id is not found.
    pending = _request_cancel(order, customer.user, key="cancel-for-validation")
    for reason in ("", "  ", None, 123):
        with pytest.raises(InvalidOrderInput):
            order_services.review_cancellation(
                order_id=order.id,
                cancellation_request_id=pending.id,
                actor=reviewer,
                approve=True,
                decision_reason=reason,
                idempotency_key="cancel-invalid-decision",
            )
    other_order, _ = make_order_for_customer(other)
    with pytest.raises(OrderNotFound):
        order_services.review_cancellation(
            order_id=other_order.id,
            cancellation_request_id=pending.id,
            actor=reviewer,
            approve=True,
            decision_reason="Wrong order",
            idempotency_key="cancel-wrong-order-review",
        )
    with pytest.raises(OrderNotFound):
        order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id="00000000-0000-0000-0000-000000000000",
            actor=reviewer,
            approve=True,
            decision_reason="Missing request",
            idempotency_key="cancel-missing-review",
        )
    with pytest.raises(OrderNotFound):
        order_services.withdraw_cancellation(
            order_id=other_order.id,
            cancellation_request_id=pending.id,
            actor=customer.user,
            idempotency_key="cancel-wrong-order-withdraw",
        )


def test_cancellation_idempotency_and_decision_validation():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    reviewer = make_order_staff("review_order_cancellation")

    first = _request_cancel(order, customer.user, key="cancel-idem-key-1", reason="Idem reason")
    replay = _request_cancel(order, customer.user, key="cancel-idem-key-1", reason="Idem reason")
    assert replay.id == first.id
    assert OrderCancellationRequest.objects.filter(order=order).count() == 1
    assert AuditLog.objects.filter(action="orders.cancellation.requested").count() == 1
    with pytest.raises(IdempotencyConflict):
        _request_cancel(order, customer.user, key="cancel-idem-key-1", reason="Different reason")

    with pytest.raises(InvalidOrderInput):
        order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=first.id,
            actor=reviewer,
            approve="yes",
            decision_reason="Bad approve type",
            idempotency_key="cancel-bad-approve-type",
        )

    approved = order_services.review_cancellation(
        order_id=order.id,
        cancellation_request_id=first.id,
        actor=reviewer,
        approve=True,
        decision_reason="Idempotent approval",
        idempotency_key="cancel-approve-idem-key",
        request_id="req-approve-idem",
    )
    replay_approve = order_services.review_cancellation(
        order_id=order.id,
        cancellation_request_id=first.id,
        actor=reviewer,
        approve=True,
        decision_reason="Idempotent approval",
        idempotency_key="cancel-approve-idem-key",
        request_id="req-approve-idem",
    )
    assert replay_approve.id == approved.id
    assert AuditLog.objects.filter(action="orders.cancellation.approved").count() == 1
    with pytest.raises(IdempotencyConflict):
        order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=first.id,
            actor=reviewer,
            approve=True,
            decision_reason="Changed approval",
            idempotency_key="cancel-approve-idem-key",
            request_id="req-approve-idem",
        )
    # Same key under reject operation is a separate operation bucket and
    # conflicts because the request is already decided.
    with pytest.raises(OrderConflict):
        order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=first.id,
            actor=reviewer,
            approve=False,
            decision_reason="Idempotent approval",
            idempotency_key="cancel-approve-idem-key",
            request_id="req-approve-idem",
        )


def test_cancellation_withdraw_and_review_blocked_for_production_started_orders():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    requester = make_order_staff("request_order_cancellation")

    # Simulate a future production-owned order state reached through valid
    # history rows (direct ORM is used only to construct the reserved state).
    OrderStatusHistory.objects.create(
        order=order,
        sequence=2,
        from_status=OrderStatus.AWAITING_PAYMENT,
        to_status=OrderStatus.IN_PRODUCTION,
        actor=requester,
        reason="Synthetic future production state",
    )
    Order.objects.filter(pk=order.pk).update(status=OrderStatus.IN_PRODUCTION)
    order.refresh_from_db()
    assert order.status == OrderStatus.IN_PRODUCTION

    with pytest.raises(ProductionStartedCancellationForbidden):
        _request_cancel(order, customer.user, key="production-cancel-blocked")
    with pytest.raises(ProductionStartedCancellationForbidden):
        _request_cancel(order, requester, key="production-cancel-staff-blocked")
    assert OrderCancellationRequest.objects.count() == 0

    # Pending cancellation on an order that later enters production also fails
    # closed during withdraw/review (simulated via direct status update).
    other_customer = make_order_customer()
    other_order, _ = make_order_for_customer(other_customer)
    pending = _request_cancel(other_order, other_customer.user, key="prod-pending-key")
    OrderStatusHistory.objects.create(
        order=other_order,
        sequence=3,
        from_status=OrderStatus.CANCELLATION_REQUESTED,
        to_status=OrderStatus.IN_PRODUCTION,
        actor=requester,
        reason="Synthetic production after request",
    )
    Order.objects.filter(pk=other_order.pk).update(status=OrderStatus.IN_PRODUCTION)
    with pytest.raises(ProductionStartedCancellationForbidden):
        order_services.withdraw_cancellation(
            order_id=other_order.id,
            cancellation_request_id=pending.id,
            actor=other_customer.user,
            idempotency_key="prod-withdraw-blocked",
        )
    with pytest.raises(ProductionStartedCancellationForbidden):
        order_services.review_cancellation(
            order_id=other_order.id,
            cancellation_request_id=pending.id,
            actor=make_order_staff("review_order_cancellation"),
            approve=True,
            decision_reason="Blocked review",
            idempotency_key="prod-review-blocked",
        )


def test_cancellation_request_reject_and_withdraw_restore_awaiting_payment():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    reviewer = make_order_staff("review_order_cancellation")

    pending = _request_cancel(order, customer.user, key="reject-restore-key-1")
    rejected = order_services.review_cancellation(
        order_id=order.id,
        cancellation_request_id=pending.id,
        actor=reviewer,
        approve=False,
        decision_reason="Rejected synthetic request",
        idempotency_key="reject-restore-decision",
    )
    assert rejected.status == CancellationRequestStatus.REJECTED
    order.refresh_from_db()
    assert order.status == "awaiting_payment"
    assert order.on_hold_at is None
    verify_order_integrity(order)

    pending2 = _request_cancel(order, customer.user, key="withdraw-restore-key-2")
    withdrawn = order_services.withdraw_cancellation(
        order_id=order.id,
        cancellation_request_id=pending2.id,
        actor=customer.user,
        idempotency_key="withdraw-restore-action",
        reason="Changed mind",
    )
    assert withdrawn.status == CancellationRequestStatus.WITHDRAWN
    order.refresh_from_db()
    assert order.status == "awaiting_payment"
    verify_order_integrity(order)


# --- Notes -----------------------------------------------------------------


def test_notes_append_only_visibility_audit_and_idempotency():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("add_ordernote")
    no_perm = make_order_staff()
    secret_body = "INTERNAL-NOTE-BODY-SECRET-MARKER"

    with pytest.raises(OrderPermissionDenied):
        order_services.add_order_note(
            order_id=order.id,
            actor=no_perm,
            visibility=NoteVisibility.INTERNAL,
            body="Denied",
            idempotency_key="note-no-perm-key",
        )
    with pytest.raises(OrderPermissionDenied):
        order_services.add_order_note(
            order_id=order.id,
            actor=customer.user,
            visibility=NoteVisibility.CUSTOMER_VISIBLE,
            body="Customer note",
            idempotency_key="note-customer-key",
        )
    for visibility in ("", "public", None, "INTERNAL"):
        with pytest.raises(InvalidOrderInput):
            order_services.add_order_note(
                order_id=order.id,
                actor=staff,
                visibility=visibility,
                body="Body",
                idempotency_key="note-bad-visibility",
            )
    for body in ("", "   ", None, 123, "x" * 4001):
        with pytest.raises(InvalidOrderInput):
            order_services.add_order_note(
                order_id=order.id,
                actor=staff,
                visibility=NoteVisibility.INTERNAL,
                body=body,
                idempotency_key="note-bad-body",
            )
    with pytest.raises(InvalidIdempotencyKey):
        order_services.add_order_note(
            order_id=order.id,
            actor=staff,
            visibility=NoteVisibility.INTERNAL,
            body="Body",
            idempotency_key="short",
        )
    with pytest.raises(OrderNotFound):
        order_services.add_order_note(
            order_id="00000000-0000-0000-0000-000000000000",
            actor=staff,
            visibility=NoteVisibility.INTERNAL,
            body="Missing order",
            idempotency_key="note-missing-order-key",
        )
    assert OrderNote.objects.count() == 0

    internal = order_services.add_order_note(
        order_id=order.id,
        actor=staff,
        visibility=NoteVisibility.INTERNAL,
        body=f"  {secret_body}  ",
        idempotency_key="note-internal-key-1",
        request_id="req-note-internal",
    )
    assert internal.visibility == NoteVisibility.INTERNAL
    assert internal.body == secret_body
    assert internal.author_id == staff.id
    assert internal.request_id == "req-note-internal"

    replay = order_services.add_order_note(
        order_id=order.id,
        actor=staff,
        visibility=NoteVisibility.INTERNAL,
        body=secret_body,
        idempotency_key="note-internal-key-1",
        request_id="req-note-internal",
    )
    assert replay.id == internal.id
    assert OrderNote.objects.count() == 1
    assert AuditLog.objects.filter(action="orders.note.added").count() == 1
    assert OrderEvent.objects.filter(order=order, event_type="order.note_added").count() == 1

    with pytest.raises(IdempotencyConflict):
        order_services.add_order_note(
            order_id=order.id,
            actor=staff,
            visibility=NoteVisibility.INTERNAL,
            body="Different body",
            idempotency_key="note-internal-key-1",
            request_id="req-note-internal",
        )

    visible = order_services.add_order_note(
        order_id=order.id,
        actor=staff,
        visibility=NoteVisibility.CUSTOMER_VISIBLE,
        body="Customer-visible synthetic note",
        idempotency_key="note-visible-key-1",
    )
    assert visible.visibility == NoteVisibility.CUSTOMER_VISIBLE

    # Notes do not alter order status, totals, revisions or cancellation state.
    order.refresh_from_db()
    assert order.status == "awaiting_payment"
    assert order.grand_total_toman == 1250
    assert order.current_revision_number == 1

    audit = AuditLog.objects.filter(action="orders.note.added").order_by("created_at")
    for entry in audit:
        text = str(entry.before_state) + str(entry.after_state)
        assert secret_body not in text
        assert "Customer-visible synthetic note" not in text
        assert "body_length" in entry.after_state
    assert AuditLog.objects.get(action="orders.note.added", entity_id=str(order.id), after_state__visibility="internal").after_state["body_length"] == len(secret_body)
    events = OrderEvent.objects.filter(order=order, event_type="order.note_added")
    for event in events:
        assert secret_body not in str(event.payload)
    assert OrderIdempotencyRecord.objects.filter(
        operation="order.note", idempotency_key="note-internal-key-1"
    ).exists()


def test_notes_allowed_on_cancelled_order():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    pending = _request_cancel(order, customer.user, key="note-cancel-req")
    order_services.review_cancellation(
        order_id=order.id,
        cancellation_request_id=pending.id,
        actor=make_order_staff("review_order_cancellation"),
        approve=True,
        decision_reason="Approved for note test",
        idempotency_key="note-cancel-approve",
    )
    order.refresh_from_db()
    assert order.status == "cancelled"
    note = order_services.add_order_note(
        order_id=order.id,
        actor=make_order_staff("add_ordernote"),
        visibility=NoteVisibility.INTERNAL,
        body="Note on cancelled order",
        idempotency_key="note-cancelled-key",
    )
    assert note.pk is not None
    assert OrderNote.objects.filter(order=order).count() == 1
