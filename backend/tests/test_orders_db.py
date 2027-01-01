"""PostgreSQL constraints, triggers and read-only admin tests for Orders."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib import admin
from django.db import DatabaseError, connection, IntegrityError, transaction
from django.utils import timezone

from apps.orders.constants import (
    CancellationRequestStatus,
    FulfillmentMode,
    OrderChannel,
    OrderStatus,
    RevisionType,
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
from tests.orders_helpers import (
    ADDRESS_BASE,
    ADDRESS_INPUT,
    create_order_from_quote,
    make_accepted_quote,
    make_order_customer,
    make_order_for_customer,
    make_order_staff,
)

pytestmark = pytest.mark.django_db


def assert_db_rejects(function):
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            function()


def assert_deferred_rejects(function):
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            function()
            with connection.cursor() as cursor:
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")


def _raw_order(customer, staff, with_history=True, **overrides):
    values = {
        "order_number": f"ORD-{uuid4().hex.upper()}",
        "customer": customer,
        "created_by": staff,
        "status": OrderStatus.AWAITING_PAYMENT,
        "currency": "TOM",
        "subtotal_toman": 100,
        "adjustments_total_toman": 0,
        "grand_total_toman": 100,
        "current_revision_number": 1,
        "request_id": "",
    }
    values.update(overrides)
    order = Order.objects.create(**values)
    if with_history:
        OrderStatusHistory.objects.create(
            order=order,
            sequence=1,
            from_status=None,
            to_status=order.status,
            actor=staff,
            reason="Raw test order history",
        )
    return order


# --- Constraint tests ------------------------------------------------------


def test_order_constraints_reject_invalid_enums_totals_currency_number_and_metadata():
    customer = make_order_customer()
    staff = make_order_staff()

    assert_db_rejects(lambda: _raw_order(customer, staff, status="unknown"))
    assert_db_rejects(lambda: _raw_order(customer, staff, currency="IRR"))
    assert_db_rejects(lambda: _raw_order(customer, staff, subtotal_toman=-1))
    assert_db_rejects(lambda: _raw_order(customer, staff, grand_total_toman=-1))
    assert_db_rejects(
        lambda: _raw_order(
            customer,
            staff,
            subtotal_toman=100,
            adjustments_total_toman=10,
            grand_total_toman=100,
        )
    )
    assert_db_rejects(
        lambda: _raw_order(customer, staff, current_revision_number=0)
    )
    assert_db_rejects(lambda: _raw_order(customer, staff, order_number="ORD-123"))
    assert_db_rejects(
        lambda: _raw_order(customer, staff, order_number="ord-" + "a" * 32)
    )
    assert_db_rejects(
        lambda: _raw_order(
            customer,
            staff,
            status=OrderStatus.CANCELLED,
            cancelled_at=None,
            cancelled_by=None,
            cancellation_reason="",
        )
    )
    assert_db_rejects(
        lambda: _raw_order(
            customer,
            staff,
            cancellation_reason="not allowed for awaiting",
        )
    )

    # Negative adjustments are valid only when totals remain consistent.
    order = _raw_order(
        customer,
        staff,
        subtotal_toman=100,
        adjustments_total_toman=-25,
        grand_total_toman=75,
    )
    assert order.grand_total_toman == 75
    # Unique order number.
    assert_db_rejects(
        lambda: _raw_order(customer, staff, order_number=order.order_number)
    )


def test_order_source_and_revision_quote_reuse_constraints():
    customer = make_order_customer()
    staff = make_order_staff("convert_pricequote", "revise_order")
    quote = make_accepted_quote(customer)
    order = create_order_from_quote(quote, actor=staff, channel=OrderChannel.IN_PERSON, fulfillment_mode=FulfillmentMode.PICKUP)
    source = OrderSource.objects.get(order=order)
    revision1 = OrderRevision.objects.get(order=order, revision_number=1)

    # Duplicate conversion/source quote use.
    other_order = _raw_order(customer, staff)
    assert_db_rejects(
        lambda: OrderSource.objects.create(
            order=other_order, channel=OrderChannel.IN_PERSON, quote=quote
        )
    )
    quote2 = make_accepted_quote(customer)
    assert_db_rejects(
        lambda: OrderSource.objects.create(
            order=other_order, channel="unknown", quote=quote2
        )
    )
    assert_db_rejects(lambda: OrderSource.objects.filter(pk=source.pk).update(channel="online"))
    assert_db_rejects(lambda: source.delete())

    # Reusing the original source quote in a later revision is rejected.
    assert_db_rejects(
        lambda: OrderRevision.objects.create(
            order=order,
            revision_number=2,
            previous_revision=revision1,
            source_quote=quote,
            revision_type=RevisionType.PRICED,
            fulfillment_mode=FulfillmentMode.PICKUP,
            change_reason="reuse source quote",
            actor=staff,
            snapshot={},
            snapshot_hash="a" * 64,
            diff={},
        )
    )
    # Duplicate revision sequence.
    assert_db_rejects(
        lambda: OrderRevision.objects.create(
            order=order,
            revision_number=1,
            previous_revision=None,
            source_quote=quote,
            revision_type=RevisionType.INITIAL,
            fulfillment_mode=FulfillmentMode.PICKUP,
            change_reason="",
            actor=staff,
            snapshot={},
            snapshot_hash="b" * 64,
            diff={},
        )
    )
    # Invalid revision metadata combinations.
    assert_db_rejects(
        lambda: OrderRevision.objects.create(
            order=order,
            revision_number=2,
            previous_revision=revision1,
            source_quote=None,
            revision_type=RevisionType.PRICED,
            fulfillment_mode=FulfillmentMode.PICKUP,
            change_reason="priced without quote",
            actor=staff,
            snapshot={},
            snapshot_hash="c" * 64,
            diff={},
        )
    )
    assert_db_rejects(
        lambda: OrderRevision.objects.create(
            order=order,
            revision_number=2,
            previous_revision=revision1,
            source_quote=None,
            revision_type=RevisionType.METADATA,
            fulfillment_mode=FulfillmentMode.PICKUP,
            change_reason="   ",
            actor=staff,
            snapshot={},
            snapshot_hash="d" * 64,
            diff={},
        )
    )
    assert_db_rejects(
        lambda: OrderRevision.objects.create(
            order=order,
            revision_number=2,
            previous_revision=revision1,
            source_quote=None,
            revision_type=RevisionType.METADATA,
            fulfillment_mode="teleport",
            change_reason="invalid mode",
            actor=staff,
            snapshot={},
            snapshot_hash="e" * 64,
            diff={},
        )
    )


def test_item_constraints_and_immutability():
    customer = make_order_customer()
    order, quote = make_order_for_customer(customer)
    revision = OrderRevision.objects.get(order=order, revision_number=1)
    item = OrderItem.objects.get(revision=revision)
    product = item.product
    from apps.pricing.models import PricingServiceCode

    service_code = PricingServiceCode.objects.create(
        code=f"svc-{uuid4().hex[:8]}", label="Synthetic service"
    )

    assert_db_rejects(
        lambda: OrderItem.objects.create(
            order=order,
            revision=revision,
            line_number=2,
            item_kind="product",
            product=None,
            service_code=service_code,
            quantity=Decimal("1"),
            line_total_toman=100,
            currency="TOM",
        )
    )
    assert_db_rejects(
        lambda: OrderItem.objects.create(
            order=order,
            revision=revision,
            line_number=2,
            item_kind="product",
            product=product,
            service_code=service_code,
            quantity=Decimal("1"),
            line_total_toman=100,
            currency="TOM",
        )
    )
    assert_db_rejects(
        lambda: OrderItem.objects.create(
            order=order,
            revision=revision,
            line_number=2,
            item_kind="unknown",
            product=product,
            quantity=Decimal("1"),
            line_total_toman=100,
            currency="TOM",
        )
    )
    assert_db_rejects(
        lambda: OrderItem.objects.create(
            order=order,
            revision=revision,
            line_number=2,
            item_kind="product",
            product=product,
            quantity=Decimal("0.5"),
            line_total_toman=100,
            currency="TOM",
        )
    )
    assert_db_rejects(
        lambda: OrderItem.objects.create(
            order=order,
            revision=revision,
            line_number=2,
            item_kind="product",
            product=product,
            quantity=Decimal("1"),
            line_total_toman=-1,
            currency="TOM",
        )
    )
    assert_db_rejects(
        lambda: OrderItem.objects.create(
            order=order,
            revision=revision,
            line_number=2,
            item_kind="product",
            product=product,
            quantity=Decimal("1"),
            line_total_toman=100,
            currency="IRR",
        )
    )
    # Duplicate line number.
    assert_db_rejects(
        lambda: OrderItem.objects.create(
            order=order,
            revision=revision,
            line_number=item.line_number,
            item_kind="product",
            product=product,
            quantity=Decimal("1"),
            line_total_toman=100,
            currency="TOM",
        )
    )
    # Wrong order/revision ownership.
    other_order, _ = make_order_for_customer(make_order_customer())
    other_revision = OrderRevision.objects.get(order=other_order, revision_number=1)
    assert_db_rejects(
        lambda: OrderItem.objects.create(
            order=other_order,
            revision=revision,
            line_number=99,
            item_kind="product",
            product=product,
            quantity=Decimal("1"),
            line_total_toman=100,
            currency="TOM",
        )
    )
    # Immutable item row.
    assert_db_rejects(
        lambda: OrderItem.objects.filter(pk=item.pk).update(
            line_total_toman=999999
        )
    )
    assert_db_rejects(lambda: item.delete())
    assert other_revision.pk is not None


def test_contact_address_snapshot_constraints_and_immutability():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    revision = OrderRevision.objects.get(order=order, revision_number=1)
    contact = OrderContactSnapshot.objects.get(revision=revision)
    address = OrderAddressSnapshot.objects.get(revision=revision)

    # Use a fresh revision to exercise snapshot check constraints without
    # colliding with the existing revision-1 snapshots.
    staff = make_order_staff("revise_order")
    revision2 = OrderRevision.objects.create(
        order=order,
        revision_number=2,
        previous_revision=revision,
        source_quote=None,
        revision_type=RevisionType.METADATA,
        fulfillment_mode=FulfillmentMode.PICKUP,
        change_reason="Snapshot constraint probe",
        actor=staff,
        snapshot={},
        snapshot_hash="9" * 64,
        diff={},
    )

    assert_db_rejects(
        lambda: OrderContactSnapshot.objects.create(
            order=order,
            revision=revision2,
            receiver_name="   ",
            phone="09120000000",
            email="",
        )
    )
    assert_db_rejects(
        lambda: OrderContactSnapshot.objects.create(
            order=order,
            revision=revision2,
            receiver_name="Name",
            phone="   ",
            email="",
        )
    )

    delivery_revision = OrderRevision.objects.create(
        order=order,
        revision_number=3,
        previous_revision=revision2,
        source_quote=None,
        revision_type=RevisionType.METADATA,
        fulfillment_mode=FulfillmentMode.DELIVERY,
        change_reason="Address constraint probe",
        actor=staff,
        snapshot={},
        snapshot_hash="8" * 64,
        diff={},
    )
    OrderContactSnapshot.objects.create(
        order=order,
        revision=delivery_revision,
        receiver_name="Valid",
        phone="09120000000",
        email="",
    )
    assert_db_rejects(
        lambda: OrderAddressSnapshot.objects.create(
            order=order,
            revision=delivery_revision,
            receiver_name="Name",
            receiver_phone="09120000000",
            province="   ",
            city="City",
            postal_code="1234567890",
            address_line="Line",
        )
    )
    assert_db_rejects(
        lambda: OrderAddressSnapshot.objects.create(
            order=order,
            revision=delivery_revision,
            receiver_name="Name",
            receiver_phone="09120000000",
            province="Province",
            city="City",
            postal_code="1234567890",
            address_line="   ",
        )
    )
    # Wrong order/revision ownership.
    other_order, _ = make_order_for_customer(make_order_customer())
    assert_db_rejects(
        lambda: OrderContactSnapshot.objects.create(
            order=other_order,
            revision=revision,
            receiver_name="Name",
            phone="09120000000",
            email="",
        )
    )
    assert_db_rejects(
        lambda: OrderAddressSnapshot.objects.create(
            order=other_order,
            revision=revision,
            **ADDRESS_INPUT,
        )
    )
    # Complete the probe revisions so deferred completeness passes at teardown.
    OrderContactSnapshot.objects.create(
        order=order,
        revision=revision2,
        receiver_name="Valid",
        phone="09120000000",
        email="",
    )
    OrderAddressSnapshot.objects.create(
        order=order,
        revision=delivery_revision,
        **ADDRESS_INPUT,
    )
    # Immutable snapshots.
    assert_db_rejects(
        lambda: OrderContactSnapshot.objects.filter(pk=contact.pk).update(
            receiver_name="Tampered"
        )
    )
    assert_db_rejects(lambda: contact.delete())
    assert_db_rejects(
        lambda: OrderAddressSnapshot.objects.filter(pk=address.pk).update(
            address_line="Tampered"
        )
    )
    assert_db_rejects(lambda: address.delete())


def test_deferred_revision_completeness_rejects_missing_contact_and_address():
    customer = make_order_customer()
    staff = make_order_staff("revise_order")
    order, _quote = make_order_for_customer(customer)
    revision1 = OrderRevision.objects.get(order=order, revision_number=1)

    def add_revision_without_contact():
        OrderRevision.objects.create(
            order=order,
            revision_number=2,
            previous_revision=revision1,
            source_quote=None,
            revision_type=RevisionType.METADATA,
            fulfillment_mode=FulfillmentMode.DELIVERY,
            change_reason="missing snapshots",
            actor=staff,
            snapshot={},
            snapshot_hash="f" * 64,
            diff={},
        )

    assert_deferred_rejects(add_revision_without_contact)

    def add_delivery_revision_without_address():
        revision = OrderRevision.objects.create(
            order=order,
            revision_number=2,
            previous_revision=revision1,
            source_quote=None,
            revision_type=RevisionType.METADATA,
            fulfillment_mode=FulfillmentMode.DELIVERY,
            change_reason="missing address",
            actor=staff,
            snapshot={},
            snapshot_hash="1" * 64,
            diff={},
        )
        OrderContactSnapshot.objects.create(
            order=order,
            revision=revision,
            receiver_name="Receiver",
            phone="09120000000",
            email="",
        )

    assert_deferred_rejects(add_delivery_revision_without_address)

    # Pickup with an explicit address snapshot is allowed by OD-07, but
    # pickup still requires a contact snapshot.
    def add_pickup_revision_without_contact():
        OrderRevision.objects.create(
            order=order,
            revision_number=2,
            previous_revision=revision1,
            source_quote=None,
            revision_type=RevisionType.METADATA,
            fulfillment_mode=FulfillmentMode.PICKUP,
            change_reason="pickup without contact",
            actor=staff,
            snapshot={},
            snapshot_hash="3" * 64,
            diff={},
        )
        OrderAddressSnapshot.objects.create(
            order=order, revision=OrderRevision.objects.get(
                order=order, revision_number=2
            ), **ADDRESS_INPUT
        )

    assert_deferred_rejects(add_pickup_revision_without_contact)

    pickup_revision = OrderRevision.objects.create(
        order=order,
        revision_number=2,
        previous_revision=revision1,
        source_quote=None,
        revision_type=RevisionType.METADATA,
        fulfillment_mode=FulfillmentMode.PICKUP,
        change_reason="pickup with optional address",
        actor=staff,
        snapshot={},
        snapshot_hash="4" * 64,
        diff={},
    )
    OrderContactSnapshot.objects.create(
        order=order,
        revision=pickup_revision,
        receiver_name="Receiver",
        phone="09120000000",
        email="",
    )
    OrderAddressSnapshot.objects.create(
        order=order, revision=pickup_revision, **ADDRESS_INPUT
    )


def test_status_history_constraints_append_only_and_consistency():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    history = OrderStatusHistory.objects.get(order=order, sequence=1)

    assert_db_rejects(
        lambda: OrderStatusHistory.objects.filter(pk=history.pk).update(
            reason="Tampered"
        )
    )
    assert_db_rejects(lambda: history.delete())
    # Duplicate sequence is rejected by unique/trigger.
    assert_db_rejects(
        lambda: OrderStatusHistory.objects.create(
            order=order,
            sequence=1,
            from_status=None,
            to_status=OrderStatus.AWAITING_PAYMENT,
            actor=order.created_by,
            reason="duplicate",
        )
    )
    # Non-contiguous sequence.
    assert_db_rejects(
        lambda: OrderStatusHistory.objects.create(
            order=order,
            sequence=3,
            from_status=OrderStatus.AWAITING_PAYMENT,
            to_status=OrderStatus.ON_HOLD,
            actor=order.created_by,
            reason="gap",
        )
    )
    # Wrong from_status.
    assert_db_rejects(
        lambda: OrderStatusHistory.objects.create(
            order=order,
            sequence=2,
            from_status=OrderStatus.ON_HOLD,
            to_status=OrderStatus.ON_HOLD,
            actor=order.created_by,
            reason="wrong from",
        )
    )
    # Actor required.
    assert_db_rejects(
        lambda: OrderStatusHistory.objects.create(
            order=order,
            sequence=2,
            from_status=OrderStatus.AWAITING_PAYMENT,
            to_status=OrderStatus.ON_HOLD,
            actor=None,
            system_actor="",
            reason="no actor",
        )
    )
    # Initial history must have null from_status (trigger check).
    def bad_initial_history():
        raw = _raw_order(customer, order.created_by, with_history=False)
        OrderStatusHistory.objects.create(
            order=raw,
            sequence=1,
            from_status=OrderStatus.AWAITING_PAYMENT,
            to_status=OrderStatus.AWAITING_PAYMENT,
            actor=order.created_by,
            reason="bad initial",
        )

    assert_db_rejects(bad_initial_history)

    # Direct status update without history is rejected.
    assert_db_rejects(
        lambda: Order.objects.filter(pk=order.pk).update(
            status=OrderStatus.ON_HOLD
        )
    )
    # Identity/currency/totals cannot be mutated directly.
    assert_db_rejects(
        lambda: Order.objects.filter(pk=order.pk).update(order_number="ORD-" + "A" * 32)
    )
    assert_db_rejects(
        lambda: Order.objects.filter(pk=order.pk).update(currency="IRR")
    )
    assert_db_rejects(
        lambda: Order.objects.filter(pk=order.pk).update(grand_total_toman=1)
    )
    assert_db_rejects(
        lambda: Order.objects.filter(pk=order.pk).update(current_revision_number=2)
    )
    assert_db_rejects(lambda: order.delete())


def test_event_note_idempotency_and_cancellation_trigger_immutability():
    customer = make_order_customer()
    staff = make_order_staff("add_ordernote", "request_order_cancellation")
    order, _quote = make_order_for_customer(customer)
    event = OrderEvent.objects.get(order=order)
    record = OrderIdempotencyRecord.objects.get(result_id=str(order.id))

    assert_db_rejects(
        lambda: OrderEvent.objects.filter(pk=event.pk).update(event_type="tampered")
    )
    assert_db_rejects(lambda: event.delete())
    assert_db_rejects(
        lambda: OrderEvent.objects.create(
            order=order,
            sequence=3,
            event_type="gap",
            actor=staff,
        )
    )
    assert_db_rejects(
        lambda: OrderEvent.objects.create(
            order=order,
            sequence=2,
            event_type="   ",
            actor=staff,
        )
    )
    assert_db_rejects(
        lambda: OrderEvent.objects.create(
            order=order,
            sequence=2,
            event_type="no.actor",
            actor=None,
            system_actor="",
        )
    )

    # Notes append-only and body bounds.
    note = OrderNote.objects.create(
        order=order,
        visibility="internal",
        body="Valid note",
        author=staff,
    )
    assert_db_rejects(lambda: OrderNote.objects.filter(pk=note.pk).update(body="x"))
    assert_db_rejects(lambda: note.delete())
    assert_db_rejects(
        lambda: OrderNote.objects.create(
            order=order, visibility="internal", body="", author=staff
        )
    )
    assert_db_rejects(
        lambda: OrderNote.objects.create(
            order=order, visibility="internal", body="x" * 4001, author=staff
        )
    )
    assert_db_rejects(
        lambda: OrderNote.objects.create(
            order=order, visibility="public", body="valid", author=staff
        )
    )

    # Idempotency records append-only.
    assert_db_rejects(
        lambda: OrderIdempotencyRecord.objects.filter(pk=record.pk).update(
            result_id="tampered"
        )
    )
    assert_db_rejects(lambda: record.delete())

    # Cancellation request workflow and immutability.
    cancellation = OrderCancellationRequest.objects.create(
        order=order,
        requester=customer.user,
        initiated_by_staff=False,
        status=CancellationRequestStatus.PENDING,
        reason="Direct pending request",
        previous_order_status=OrderStatus.AWAITING_PAYMENT,
    )
    # A second pending request for the same order is rejected.
    assert_db_rejects(
        lambda: OrderCancellationRequest.objects.create(
            order=order,
            requester=customer.user,
            initiated_by_staff=False,
            status=CancellationRequestStatus.PENDING,
            reason="Second pending",
            previous_order_status=OrderStatus.AWAITING_PAYMENT,
        )
    )
    # Identity/reason immutable while pending.
    assert_db_rejects(
        lambda: OrderCancellationRequest.objects.filter(pk=cancellation.pk).update(
            reason="Tampered reason"
        )
    )
    # Decision requires order status cancellation_requested.
    assert_db_rejects(
        lambda: OrderCancellationRequest.objects.filter(pk=cancellation.pk).update(
            status=CancellationRequestStatus.APPROVED,
            reviewer=staff,
            reviewed_at=timezone.now(),
            decision_reason="Approved directly",
        )
    )
    # Cancelled/decided rows immutable and cannot be deleted.
    OrderStatusHistory.objects.create(
        order=order,
        sequence=2,
        from_status=OrderStatus.AWAITING_PAYMENT,
        to_status=OrderStatus.CANCELLATION_REQUESTED,
        actor=customer.user,
        reason="Direct status change",
    )
    Order.objects.filter(pk=order.pk).update(
        status=OrderStatus.CANCELLATION_REQUESTED
    )
    OrderCancellationRequest.objects.filter(pk=cancellation.pk).update(
        status=CancellationRequestStatus.REJECTED,
        reviewer=staff,
        reviewed_at=timezone.now(),
        decision_reason="Rejected directly",
    )
    assert_db_rejects(
        lambda: OrderCancellationRequest.objects.filter(pk=cancellation.pk).update(
            decision_reason="Changed"
        )
    )
    assert_db_rejects(lambda: cancellation.delete())
    # Trigger requires order status cancellation_requested on insert.
    other_customer = make_order_customer()
    other_order, _ = make_order_for_customer(other_customer)
    other_order.status = OrderStatus.IN_PRODUCTION
    OrderStatusHistory.objects.create(
        order=other_order,
        sequence=2,
        from_status=OrderStatus.AWAITING_PAYMENT,
        to_status=OrderStatus.IN_PRODUCTION,
        actor=staff,
        reason="Future production state",
    )
    Order.objects.filter(pk=other_order.pk).update(status=OrderStatus.IN_PRODUCTION)
    assert_db_rejects(
        lambda: OrderCancellationRequest.objects.create(
            order=other_order,
            requester=other_customer.user,
            initiated_by_staff=False,
            status=CancellationRequestStatus.PENDING,
            reason="Post production",
            previous_order_status=OrderStatus.IN_PRODUCTION,
        )
    )


def test_cancellation_metadata_check_and_pending_uniqueness():
    customer = make_order_customer()
    staff = make_order_staff()
    order = _raw_order(customer, staff)
    # First pending insert is allowed by trigger/constraint; second is blocked
    # by the partial unique constraint (order remains awaiting_payment).
    OrderCancellationRequest.objects.create(
        order=order,
        requester=customer.user,
        initiated_by_staff=False,
        status=CancellationRequestStatus.PENDING,
        reason="First pending",
        previous_order_status=OrderStatus.AWAITING_PAYMENT,
    )
    assert_db_rejects(
        lambda: OrderCancellationRequest.objects.create(
            order=order,
            requester=customer.user,
            initiated_by_staff=False,
            status=CancellationRequestStatus.PENDING,
            reason="Second pending",
            previous_order_status=OrderStatus.AWAITING_PAYMENT,
        )
    )
    # Invalid cancellation decision metadata.
    assert_db_rejects(
        lambda: OrderCancellationRequest.objects.create(
            order=order,
            requester=customer.user,
            initiated_by_staff=False,
            status=CancellationRequestStatus.APPROVED,
            reason="Invalid decision",
            previous_order_status=OrderStatus.AWAITING_PAYMENT,
            reviewer=None,
            reviewed_at=None,
            decision_reason="",
        )
    )


def test_revision_immutability_and_order_revision_guard():
    customer = make_order_customer()
    staff = make_order_staff("revise_order")
    order, _quote = make_order_for_customer(customer)
    revision = OrderRevision.objects.get(order=order, revision_number=1)
    new_quote = make_accepted_quote(customer, base_price_toman=1500)

    from apps.orders.services import create_order_revision

    order = create_order_revision(
        order_id=order.id,
        actor=staff,
        expected_revision=1,
        change_reason="Synthetic DB revision",
        idempotency_key="db-revision-key-1",
        new_quote_id=new_quote.id,
    )
    revision2 = OrderRevision.objects.get(order=order, revision_number=2)
    assert revision2.revision_type == RevisionType.PRICED

    assert_db_rejects(
        lambda: OrderRevision.objects.filter(pk=revision.pk).update(
            change_reason="tampered"
        )
    )
    assert_db_rejects(lambda: revision.delete())
    assert_db_rejects(
        lambda: OrderRevision.objects.filter(pk=revision2.pk).update(
            snapshot={"tampered": True}
        )
    )
    assert_db_rejects(lambda: revision2.delete())
    # Order current revision must advance by one and reference an existing row.
    assert_db_rejects(
        lambda: Order.objects.filter(pk=order.pk).update(
            current_revision_number=4
        )
    )
    assert_db_rejects(
        lambda: Order.objects.filter(pk=order.pk).update(
            current_revision_number=1
        )
    )
    # Total changes require matching priced revision snapshot.
    assert_db_rejects(
        lambda: Order.objects.filter(pk=order.pk).update(
            current_revision_number=3
        )
    )


def test_orders_admin_is_read_only():
    from apps.orders import admin as orders_admin

    registered = [
        Order,
        OrderSource,
        OrderRevision,
        OrderItem,
        OrderContactSnapshot,
        OrderAddressSnapshot,
        OrderStatusHistory,
        OrderEvent,
        OrderNote,
        OrderCancellationRequest,
        OrderIdempotencyRecord,
    ]
    for model in registered:
        assert model in admin.site._registry
        model_admin = admin.site._registry[model]
        assert model_admin.has_add_permission(None) is False
        assert model_admin.has_change_permission(None) is False
        assert model_admin.has_delete_permission(None) is False
        assert getattr(model_admin, "actions", None) is None
