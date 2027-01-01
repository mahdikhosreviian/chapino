"""Service and integrity tests for Sprint 7 Delivery on PostgreSQL."""

from __future__ import annotations

import pytest

from apps.audit.models import AuditLog
from apps.delivery import services
from apps.delivery.constants import (
    DeliveryMethod,
    ShipmentStatus,
    ShippingProviderType,
)
from apps.delivery.errors import (
    DeliveryConflict,
    DeliveryNotReady,
    DeliveryNotFound,
    DeliveryPermissionDenied,
    IdempotencyConflict,
    InvalidDeliveryInput,
    InvalidDeliveryState,
    InvalidIdempotencyKey,
)
from apps.delivery.models import (
    Delivery,
    DeliveryAddressSnapshot,
    DeliveryConfirmation,
    Shipment,
    ShipmentItem,
    ShippingProvider,
    ShippingRate,
)
from tests.catalog_helpers import unique_suffix
from tests.sprint7_helpers import (
    all_delivery_staff,
    key,
    make_customer_order,
    make_delivery_ready_order,
    make_delivery_staff,
    make_shipping_provider,
    make_shipping_rate,
)

pytestmark = pytest.mark.django_db


def _provider_snapshot(provider):
    return {
        "id": str(provider.pk),
        "code": provider.code,
        "name": provider.name,
        "provider_type": provider.provider_type,
        "phone": provider.phone,
        "email": provider.email,
        "tracking_url_template": provider.tracking_url_template,
        "is_active": provider.is_active,
        "notes": provider.notes,
    }


def _rate_snapshot(rate):
    return {
        "id": str(rate.pk),
        "provider_id": str(rate.provider_id),
        "code": rate.code,
        "name": rate.name,
        "price_toman": rate.price_toman,
        "is_active": rate.is_active,
        "notes": rate.notes,
    }


def test_shipping_provider_and_rate_setup_permissions_idempotency_validation():
    actor = all_delivery_staff()
    viewer = make_delivery_staff("view_shipment")
    with pytest.raises(DeliveryPermissionDenied):
        services.create_shipping_provider(
            actor=viewer,
            code="NOPE-1",
            name="Blocked Provider",
            provider_type=ShippingProviderType.COURIER,
            idempotency_key=key(),
        )

    create_key = key("provider-create")
    provider = services.create_shipping_provider(
        actor=actor,
        code=f"SHP-{unique_suffix()[:12]}",
        name="Synthetic Courier Provider",
        provider_type=ShippingProviderType.COURIER,
        phone="02100000000",
        email="provider@example.test",
        tracking_url_template="https://tracking.example.test/{code}",
        notes="Synthetic provider notes",
        idempotency_key=create_key,
        request_id="req-s7-provider",
    )
    replay = services.create_shipping_provider(
        actor=actor,
        code=provider.code,
        name="Synthetic Courier Provider",
        provider_type=ShippingProviderType.COURIER,
        phone="02100000000",
        email="provider@example.test",
        tracking_url_template="https://tracking.example.test/{code}",
        notes="Synthetic provider notes",
        idempotency_key=create_key,
        request_id="req-s7-provider",
    )
    assert replay.pk == provider.pk
    with pytest.raises(IdempotencyConflict):
        services.create_shipping_provider(
            actor=actor,
            code=provider.code,
            name="Different Provider Name",
            provider_type=ShippingProviderType.COURIER,
            idempotency_key=create_key,
        )
    with pytest.raises(DeliveryConflict):
        services.create_shipping_provider(
            actor=actor,
            code=provider.code,
            name="Duplicate Code",
            provider_type=ShippingProviderType.COURIER,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidIdempotencyKey):
        services.create_shipping_provider(
            actor=actor,
            code=f"SHP-{unique_suffix()[:12]}",
            name="Bad Key",
            provider_type=ShippingProviderType.COURIER,
            idempotency_key="short",
        )
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.create_shipping_provider(
            actor=actor,
            code="bad code",
            name="Bad Code Provider",
            provider_type=ShippingProviderType.COURIER,
            idempotency_key=key(),
        )
    assert exc.value.field == "code"
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.create_shipping_provider(
            actor=actor,
            code=f"SHP-{unique_suffix()[:12]}",
            name="Bad Type Provider",
            provider_type="teleport",
            idempotency_key=key(),
        )
    assert exc.value.field == "provider_type"

    updated = services.update_shipping_provider(
        actor=actor,
        provider_id=provider.id,
        updates={"name": "Updated Provider", "phone": "02111111111", "is_active": False},
        idempotency_key=key(),
    )
    assert updated.name == "Updated Provider"
    assert updated.phone == "02111111111"
    assert updated.is_active is False
    with pytest.raises(InvalidDeliveryInput):
        services.update_shipping_provider(
            actor=actor,
            provider_id=provider.id,
            updates={},
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryInput):
        services.update_shipping_provider(
            actor=actor,
            provider_id=provider.id,
            updates={"code": "CHANGED-CODE"},
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryInput):
        services.update_shipping_provider(
            actor=actor,
            provider_id=provider.id,
            updates={"is_active": "not-a-bool"},
            idempotency_key=key(),
        )
    with pytest.raises(DeliveryNotFound):
        services.update_shipping_provider(
            actor=actor,
            provider_id="00000000-0000-0000-0000-000000000000",
            updates={"name": "Missing"},
            idempotency_key=key(),
        )

    # Inactive provider cannot receive new active rates.
    with pytest.raises(InvalidDeliveryState):
        services.create_shipping_rate(
            actor=actor,
            provider_id=provider.id,
            code="RATE-INACTIVE",
            name="Rate For Inactive Provider",
            price_toman=1000,
            idempotency_key=key(),
        )
    services.update_shipping_provider(
        actor=actor,
        provider_id=provider.id,
        updates={"is_active": True},
        idempotency_key=key(),
    )

    rate_key = key("rate-create")
    rate = services.create_shipping_rate(
        actor=actor,
        provider_id=provider.id,
        code="RATE-STD",
        name="Synthetic Standard Rate",
        price_toman=5000,
        notes="Synthetic rate notes",
        idempotency_key=rate_key,
    )
    assert rate.provider_id == provider.id
    assert rate.price_toman == 5000
    assert rate.is_active is True
    replay_rate = services.create_shipping_rate(
        actor=actor,
        provider_id=provider.id,
        code="RATE-STD",
        name="Synthetic Standard Rate",
        price_toman=5000,
        notes="Synthetic rate notes",
        idempotency_key=rate_key,
    )
    assert replay_rate.pk == rate.pk
    with pytest.raises(IdempotencyConflict):
        services.create_shipping_rate(
            actor=actor,
            provider_id=provider.id,
            code="RATE-STD",
            name="Synthetic Standard Rate",
            price_toman=5001,
            notes="Synthetic rate notes",
            idempotency_key=rate_key,
        )
    with pytest.raises(DeliveryConflict):
        services.create_shipping_rate(
            actor=actor,
            provider_id=provider.id,
            code="RATE-STD",
            name="Duplicate Rate Code",
            price_toman=5000,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.create_shipping_rate(
            actor=actor,
            provider_id=provider.id,
            code="RATE-ZERO",
            name="Zero Rate",
            price_toman=0,
            idempotency_key=key(),
        )
    assert exc.value.field == "price_toman"
    with pytest.raises(InvalidDeliveryInput):
        services.create_shipping_rate(
            actor=actor,
            provider_id=provider.id,
            code="RATE-BOOL",
            name="Bool Rate",
            price_toman=True,
            idempotency_key=key(),
        )
    with pytest.raises(DeliveryNotFound):
        services.create_shipping_rate(
            actor=actor,
            provider_id="00000000-0000-0000-0000-000000000000",
            code="RATE-MISSING",
            name="Missing Provider",
            price_toman=1000,
            idempotency_key=key(),
        )

    updated_rate = services.update_shipping_rate(
        actor=actor,
        rate_id=rate.id,
        updates={"price_toman": 6500, "is_active": False, "notes": "Updated rate"},
        idempotency_key=key(),
    )
    assert updated_rate.price_toman == 6500
    assert updated_rate.is_active is False
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.update_shipping_rate(
            actor=actor,
            rate_id=rate.id,
            updates={"price_toman": 0},
            idempotency_key=key(),
        )
    assert exc.value.field == "price_toman"
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.update_shipping_rate(
            actor=actor,
            rate_id=rate.id,
            updates={"provider_id": str(provider.id)},
            idempotency_key=key(),
        )
    assert exc.value.field == "updates"
    with pytest.raises(DeliveryNotFound):
        services.update_shipping_rate(
            actor=actor,
            rate_id="00000000-0000-0000-0000-000000000000",
            updates={"name": "Missing"},
            idempotency_key=key(),
        )

    assert ShippingProvider.objects.filter(pk=provider.pk).exists()
    assert ShippingRate.objects.filter(pk=rate.pk).exists()
    assert AuditLog.objects.filter(
        action="delivery.shipping_provider.created", entity_id=provider.pk
    ).exists()
    assert AuditLog.objects.filter(
        action="delivery.shipping_provider.updated", entity_id=provider.pk
    ).exists()
    assert AuditLog.objects.filter(
        action="delivery.shipping_rate.created", entity_id=rate.pk
    ).exists()
    assert AuditLog.objects.filter(
        action="delivery.shipping_rate.updated", entity_id=rate.pk
    ).exists()

    # Unrelated staff cannot manage setup through service calls.
    with pytest.raises(DeliveryPermissionDenied):
        services.update_shipping_rate(
            actor=make_delivery_staff("view_shipment"),
            rate_id=rate.id,
            updates={"name": "Forbidden"},
            idempotency_key=key(),
        )


def test_pickup_shipment_snapshots_items_and_cannot_reference_provider_or_cost():
    actor = all_delivery_staff()
    provider = make_shipping_provider(actor)
    rate = make_shipping_rate(actor, provider)
    _customer, order = make_customer_order(quantity="2")

    with pytest.raises(InvalidDeliveryInput) as exc:
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.PICKUP,
            provider_id=provider.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "provider_id"
    with pytest.raises(InvalidDeliveryInput):
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.PICKUP,
            rate_id=rate.id,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.PICKUP,
            shipping_cost_toman=100,
            idempotency_key=key(),
        )
    assert exc.value.field == "shipping_cost_toman"
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method="drone",
            idempotency_key=key(),
        )
    assert exc.value.field == "delivery_method"
    with pytest.raises(InvalidDeliveryInput):
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.PICKUP,
            shipping_cost_toman=-1,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryInput):
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.PICKUP,
            shipping_cost_toman=True,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidIdempotencyKey):
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.PICKUP,
            idempotency_key="short",
        )
    with pytest.raises(DeliveryNotFound):
        services.create_shipment(
            actor=actor,
            order_id="00000000-0000-0000-0000-000000000000",
            delivery_method=DeliveryMethod.PICKUP,
            idempotency_key=key(),
        )
    with pytest.raises(DeliveryPermissionDenied):
        services.create_shipment(
            actor=make_delivery_staff("view_shipment"),
            order_id=order.id,
            delivery_method=DeliveryMethod.PICKUP,
            idempotency_key=key(),
        )
    assert Shipment.objects.filter(order=order).count() == 0

    create_key = key("shipment-pickup")
    shipment = services.create_shipment(
        actor=actor,
        order_id=order.id,
        delivery_method=DeliveryMethod.PICKUP,
        shipping_cost_toman=0,
        tracking_code="SYNTH-TRACK-1",
        notes="Synthetic pickup notes",
        idempotency_key=create_key,
        request_id="req-s7-pickup",
    )
    assert shipment.shipment_number.startswith("SHP-")
    assert shipment.order_id == order.id
    assert shipment.delivery_method == DeliveryMethod.PICKUP
    assert shipment.provider_id is None
    assert shipment.rate_id is None
    assert shipment.shipping_cost_toman == 0
    assert shipment.currency == "TOM"
    assert shipment.status == ShipmentStatus.PLANNED
    assert shipment.created_by_id == actor.id
    assert shipment.request_id == "req-s7-pickup"
    assert DeliveryAddressSnapshot.objects.filter(shipment=shipment).count() == 0

    items = list(ShipmentItem.objects.filter(shipment=shipment).order_by("line_number"))
    order_items = list(order.items.order_by("line_number"))
    assert len(items) == len(order_items) >= 1
    for snap, source in zip(items, order_items):
        assert snap.order_item_id == source.id
        assert snap.line_number == source.line_number
        assert snap.quantity == source.quantity
        assert snap.description.strip()

    replay = services.create_shipment(
        actor=actor,
        order_id=order.id,
        delivery_method=DeliveryMethod.PICKUP,
        shipping_cost_toman=0,
        tracking_code="SYNTH-TRACK-1",
        notes="Synthetic pickup notes",
        idempotency_key=create_key,
        request_id="req-s7-pickup",
    )
    assert replay.pk == shipment.pk
    assert Shipment.objects.filter(order=order).count() == 1
    with pytest.raises(IdempotencyConflict):
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.PICKUP,
            notes="Different notes",
            idempotency_key=create_key,
        )

    # A second non-cancelled shipment is rejected for the same order.
    with pytest.raises(DeliveryConflict):
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.PICKUP,
            idempotency_key=key(),
        )
    assert AuditLog.objects.filter(
        action="delivery.shipment.created", entity_id=shipment.pk
    ).exists()

    cancelled = services.cancel_shipment(
        actor=actor,
        shipment_id=shipment.id,
        cancellation_reason="Synthetic pickup cancellation",
        idempotency_key=key(),
    )
    assert cancelled.status == ShipmentStatus.CANCELLED
    assert cancelled.cancelled_at is not None
    assert cancelled.cancellation_reason == "Synthetic pickup cancellation"
    with pytest.raises(InvalidDeliveryState):
        services.cancel_shipment(
            actor=actor,
            shipment_id=shipment.id,
            cancellation_reason="Again",
            idempotency_key=key(),
        )

    # A cancelled shipment releases the order for a replacement shipment.
    replacement = services.create_shipment(
        actor=actor,
        order_id=order.id,
        delivery_method=DeliveryMethod.PICKUP,
        idempotency_key=key(),
    )
    assert replacement.pk != shipment.pk
    assert replacement.shipping_cost_toman == 0
    assert Shipment.objects.filter(order=order).count() == 2


def test_courier_shipment_requires_provider_rate_consistency_and_address_snapshot():
    actor = all_delivery_staff()
    _customer, order = make_customer_order()
    provider = make_shipping_provider(actor)
    other_provider = make_shipping_provider(actor)
    rate = make_shipping_rate(actor, provider, price_toman=7500)
    other_rate = make_shipping_rate(actor, other_provider, price_toman=9000)
    inactive_rate = make_shipping_rate(actor, provider, price_toman=8000)
    services.update_shipping_rate(
        actor=actor,
        rate_id=inactive_rate.id,
        updates={"is_active": False},
        idempotency_key=key(),
    )
    inactive_provider = make_shipping_provider(actor)
    services.update_shipping_provider(
        actor=actor,
        provider_id=inactive_provider.id,
        updates={"is_active": False},
        idempotency_key=key(),
    )

    with pytest.raises(InvalidDeliveryInput) as exc:
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.COURIER,
            shipping_cost_toman=1000,
            idempotency_key=key(),
        )
    assert exc.value.field == "provider_id"
    with pytest.raises(DeliveryNotFound):
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.COURIER,
            provider_id="00000000-0000-0000-0000-000000000000",
            shipping_cost_toman=1000,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryState):
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.COURIER,
            provider_id=inactive_provider.id,
            shipping_cost_toman=1000,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.COURIER,
            provider_id=provider.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "shipping_cost_toman"
    with pytest.raises(DeliveryNotFound):
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.COURIER,
            provider_id=provider.id,
            rate_id="00000000-0000-0000-0000-000000000000",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.COURIER,
            provider_id=provider.id,
            rate_id=other_rate.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "rate_id"
    with pytest.raises(InvalidDeliveryState):
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.COURIER,
            provider_id=provider.id,
            rate_id=inactive_rate.id,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.create_shipment(
            actor=actor,
            order_id=order.id,
            delivery_method=DeliveryMethod.COURIER,
            provider_id=provider.id,
            rate_id=rate.id,
            shipping_cost_toman=7501,
            idempotency_key=key(),
        )
    assert exc.value.field == "shipping_cost_toman"
    assert Shipment.objects.filter(order=order).count() == 0

    shipped = services.create_shipment(
        actor=actor,
        order_id=order.id,
        delivery_method=DeliveryMethod.COURIER,
        provider_id=provider.id,
        rate_id=rate.id,
        tracking_code="SYNTH-COURIER-1",
        notes="Synthetic courier shipment",
        idempotency_key=key(),
    )
    assert shipped.provider_id == provider.id
    assert shipped.rate_id == rate.id
    assert shipped.shipping_cost_toman == 7500
    assert shipped.status == ShipmentStatus.PLANNED
    address = DeliveryAddressSnapshot.objects.get(shipment=shipped)
    snapshot = order.revisions.get(
        revision_number=order.current_revision_number
    ).address_snapshot
    assert address.receiver_name == snapshot.receiver_name
    assert address.receiver_phone == snapshot.receiver_phone
    assert address.province == snapshot.province
    assert address.city == snapshot.city
    assert address.postal_code == snapshot.postal_code
    assert address.address_line == snapshot.address_line

    # Freight with explicit cost and no rate is allowed.
    _customer2, order2 = make_customer_order()
    freight = services.create_shipment(
        actor=actor,
        order_id=order2.id,
        delivery_method=DeliveryMethod.FREIGHT,
        provider_id=provider.id,
        shipping_cost_toman=0,
        idempotency_key=key(),
    )
    assert freight.delivery_method == DeliveryMethod.FREIGHT
    assert freight.rate_id is None
    assert freight.shipping_cost_toman == 0
    assert DeliveryAddressSnapshot.objects.filter(shipment=freight).exists()

    # Explicit cost matching a supplied rate is accepted.
    _customer3, order3 = make_customer_order()
    matched = services.create_shipment(
        actor=actor,
        order_id=order3.id,
        delivery_method=DeliveryMethod.COURIER,
        provider_id=provider.id,
        rate_id=rate.id,
        shipping_cost_toman=7500,
        idempotency_key=key(),
    )
    assert matched.shipping_cost_toman == 7500


def test_shipment_creation_blocks_terminal_order_statuses():
    from django.db.models import Max

    from apps.orders.models import OrderStatusHistory

    actor = all_delivery_staff()
    blocked = (
        "cancelled",
        "rejected",
        "refunded",
        "delivered",
        "completed",
    )
    for status in blocked:
        _customer, order = make_customer_order()
        previous = order.status
        sequence = (
            OrderStatusHistory.objects.filter(order=order).aggregate(
                max_sequence=Max("sequence")
            )["max_sequence"]
            or 0
        ) + 1
        OrderStatusHistory.objects.create(
            order=order,
            sequence=sequence,
            from_status=previous,
            to_status=status,
            actor=actor,
            reason="Synthetic terminal state for delivery guard test.",
        )
        order.status = status
        update_fields = ["status", "updated_at"]
        if status == "cancelled":
            from django.utils import timezone

            order.cancelled_at = timezone.now()
            order.cancelled_by = actor
            order.cancellation_reason = "Synthetic cancellation for guard test."
            update_fields.extend(
                ["cancelled_at", "cancelled_by", "cancellation_reason"]
            )
        order.save(update_fields=update_fields)
        with pytest.raises(InvalidDeliveryState):
            services.create_shipment(
                actor=actor,
                order_id=order.id,
                delivery_method=DeliveryMethod.PICKUP,
                idempotency_key=key(),
            )
        assert Shipment.objects.filter(order=order).count() == 0


def test_dispatch_requires_production_readiness_and_records_delivery():
    actor = all_delivery_staff()
    executor = make_delivery_staff("execute_delivery")
    _customer, order = make_customer_order()
    shipment = services.create_shipment(
        actor=actor,
        order_id=order.id,
        delivery_method=DeliveryMethod.PICKUP,
        idempotency_key=key(),
    )

    with pytest.raises(DeliveryNotReady) as exc:
        services.dispatch_shipment(
            actor=executor,
            shipment_id=shipment.id,
            responsible_person_name="Synthetic Responsible Person",
            idempotency_key=key(),
        )
    assert "no_production_jobs" in {
        blocker["code"] for blocker in exc.value.blockers
    }
    shipment.refresh_from_db()
    assert shipment.status == ShipmentStatus.PLANNED
    assert Delivery.objects.filter(shipment=shipment).count() == 0

    with pytest.raises(InvalidDeliveryInput):
        services.dispatch_shipment(
            actor=executor,
            shipment_id=shipment.id,
            responsible_person_name="   ",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidIdempotencyKey):
        services.dispatch_shipment(
            actor=executor,
            shipment_id=shipment.id,
            responsible_person_name="Synthetic Responsible Person",
            idempotency_key="short",
        )
    with pytest.raises(DeliveryPermissionDenied):
        services.dispatch_shipment(
            actor=make_delivery_staff("view_shipment"),
            shipment_id=shipment.id,
            responsible_person_name="Synthetic Responsible Person",
            idempotency_key=key(),
        )
    with pytest.raises(DeliveryNotFound):
        services.dispatch_shipment(
            actor=executor,
            shipment_id="00000000-0000-0000-0000-000000000000",
            responsible_person_name="Synthetic Responsible Person",
            idempotency_key=key(),
        )

    # Ready order completes the full lifecycle.
    ready = make_delivery_ready_order()
    ready_order = ready["order"]
    ready_shipment = services.create_shipment(
        actor=actor,
        order_id=ready_order.id,
        delivery_method=DeliveryMethod.PICKUP,
        tracking_code="PLANNED-TRACK",
        idempotency_key=key(),
    )
    dispatch_key = key("dispatch")
    dispatched = services.dispatch_shipment(
        actor=executor,
        shipment_id=ready_shipment.id,
        responsible_person_name="Synthetic Courier Person",
        notes="Synthetic dispatch notes",
        idempotency_key=dispatch_key,
        request_id="req-s7-dispatch",
    )
    assert dispatched.status == ShipmentStatus.DISPATCHED
    assert dispatched.dispatched_at is not None
    assert dispatched.delivered_at is None
    assert dispatched.tracking_code == "PLANNED-TRACK"
    delivery = Delivery.objects.get(shipment=ready_shipment)
    assert delivery.responsible_person_name == "Synthetic Courier Person"
    assert delivery.tracking_code == "PLANNED-TRACK"
    assert delivery.dispatched_at == dispatched.dispatched_at
    assert delivery.delivered_at is None
    assert delivery.dispatched_by_id == executor.id
    assert delivery.notes == "Synthetic dispatch notes"
    assert delivery.request_id == "req-s7-dispatch"

    replay = services.dispatch_shipment(
        actor=executor,
        shipment_id=ready_shipment.id,
        responsible_person_name="Synthetic Courier Person",
        notes="Synthetic dispatch notes",
        idempotency_key=dispatch_key,
        request_id="req-s7-dispatch",
    )
    assert replay.status == ShipmentStatus.DISPATCHED
    assert Delivery.objects.filter(shipment=ready_shipment).count() == 1
    with pytest.raises(IdempotencyConflict):
        services.dispatch_shipment(
            actor=executor,
            shipment_id=ready_shipment.id,
            responsible_person_name="Different Person",
            notes="Synthetic dispatch notes",
            idempotency_key=dispatch_key,
        )

    # Dispatched shipments cannot be cancelled or dispatched again.
    with pytest.raises(InvalidDeliveryState):
        services.cancel_shipment(
            actor=actor,
            shipment_id=ready_shipment.id,
            cancellation_reason="Too late",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryState):
        services.dispatch_shipment(
            actor=executor,
            shipment_id=ready_shipment.id,
            responsible_person_name="Second Dispatch",
            idempotency_key=key(),
        )
    assert AuditLog.objects.filter(
        action="delivery.delivery.dispatched", entity_id=delivery.pk
    ).exists()
    assert AuditLog.objects.filter(
        action="delivery.shipment.dispatched", entity_id=ready_shipment.pk
    ).exists()


def test_shipment_lifecycle_fail_from_dispatched_and_terminal_state():
    actor = all_delivery_staff()
    executor = make_delivery_staff("execute_delivery")
    confirmer = make_delivery_staff("confirm_delivery")

    # Shipment that fails while dispatched.
    ready_fail = make_delivery_ready_order()
    failed_shipment = services.create_shipment(
        actor=actor,
        order_id=ready_fail["order"].id,
        delivery_method=DeliveryMethod.PICKUP,
        idempotency_key=key(),
    )
    with pytest.raises(InvalidDeliveryState):
        services.fail_shipment(
            actor=executor,
            shipment_id=failed_shipment.id,
            failure_reason="Not dispatched yet",
            idempotency_key=key(),
        )
    services.dispatch_shipment(
        actor=executor,
        shipment_id=failed_shipment.id,
        responsible_person_name="Synthetic Dispatcher",
        idempotency_key=key(),
    )
    with pytest.raises(InvalidDeliveryInput):
        services.fail_shipment(
            actor=executor,
            shipment_id=failed_shipment.id,
            failure_reason="   ",
            idempotency_key=key(),
        )
    with pytest.raises(DeliveryPermissionDenied):
        services.fail_shipment(
            actor=confirmer,
            shipment_id=failed_shipment.id,
            failure_reason="Forbidden actor",
            idempotency_key=key(),
        )
    failed = services.fail_shipment(
        actor=executor,
        shipment_id=failed_shipment.id,
        failure_reason="Synthetic delivery failure",
        idempotency_key=key(),
    )
    assert failed.status == ShipmentStatus.FAILED
    assert failed.failure_reason == "Synthetic delivery failure"
    assert failed.cancelled_at is None
    with pytest.raises(InvalidDeliveryState):
        services.confirm_shipment_delivery(
            actor=confirmer,
            shipment_id=failed_shipment.id,
            recipient_name="Synthetic Recipient",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryState):
        services.mark_shipment_in_transit(
            actor=executor,
            shipment_id=failed_shipment.id,
            idempotency_key=key(),
        )
    assert AuditLog.objects.filter(
        action="delivery.shipment.failed", entity_id=failed_shipment.pk
    ).exists()


def test_shipment_lifecycle_in_transit_and_confirmation_rules():
    actor = all_delivery_staff()
    executor = make_delivery_staff("execute_delivery")
    confirmer = make_delivery_staff("confirm_delivery")

    # Shipment that moves to in-transit then confirms with discrepancy/damage.
    ready_confirm = make_delivery_ready_order()
    shipment = services.create_shipment(
        actor=actor,
        order_id=ready_confirm["order"].id,
        delivery_method=DeliveryMethod.PICKUP,
        idempotency_key=key(),
    )
    with pytest.raises(InvalidDeliveryState):
        services.mark_shipment_in_transit(
            actor=executor,
            shipment_id=shipment.id,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryState):
        services.confirm_shipment_delivery(
            actor=confirmer,
            shipment_id=shipment.id,
            recipient_name="Synthetic Recipient",
            idempotency_key=key(),
        )
    services.dispatch_shipment(
        actor=executor,
        shipment_id=shipment.id,
        responsible_person_name="Synthetic Dispatcher",
        tracking_code="TRACK-1",
        idempotency_key=key(),
    )
    with pytest.raises(DeliveryPermissionDenied):
        services.mark_shipment_in_transit(
            actor=confirmer,
            shipment_id=shipment.id,
            idempotency_key=key(),
        )
    in_transit = services.mark_shipment_in_transit(
        actor=executor,
        shipment_id=shipment.id,
        tracking_code="TRACK-2",
        idempotency_key=key(),
    )
    assert in_transit.status == ShipmentStatus.IN_TRANSIT
    assert in_transit.tracking_code == "TRACK-2"
    with pytest.raises(InvalidDeliveryState):
        services.mark_shipment_in_transit(
            actor=executor,
            shipment_id=shipment.id,
            idempotency_key=key(),
        )

    # Dispatch record tracking code is immutable; shipment tracking may update
    # before terminal delivery only through the allowed lifecycle steps.
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.confirm_shipment_delivery(
            actor=confirmer,
            shipment_id=shipment.id,
            recipient_name="Synthetic Recipient",
            has_discrepancy=True,
            discrepancy_notes="",
            idempotency_key=key(),
        )
    assert exc.value.field == "discrepancy_notes"
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.confirm_shipment_delivery(
            actor=confirmer,
            shipment_id=shipment.id,
            recipient_name="Synthetic Recipient",
            has_discrepancy=False,
            discrepancy_notes="Not allowed without flag",
            idempotency_key=key(),
        )
    assert exc.value.field == "discrepancy_notes"
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.confirm_shipment_delivery(
            actor=confirmer,
            shipment_id=shipment.id,
            recipient_name="Synthetic Recipient",
            has_damage=True,
            damage_notes="",
            idempotency_key=key(),
        )
    assert exc.value.field == "damage_notes"
    with pytest.raises(InvalidDeliveryInput) as exc:
        services.confirm_shipment_delivery(
            actor=confirmer,
            shipment_id=shipment.id,
            recipient_name="Synthetic Recipient",
            has_damage=False,
            damage_notes="Not allowed without flag",
            idempotency_key=key(),
        )
    assert exc.value.field == "damage_notes"
    with pytest.raises(InvalidDeliveryInput):
        services.confirm_shipment_delivery(
            actor=confirmer,
            shipment_id=shipment.id,
            recipient_name="   ",
            idempotency_key=key(),
        )
    with pytest.raises(DeliveryPermissionDenied):
        services.confirm_shipment_delivery(
            actor=executor,
            shipment_id=shipment.id,
            recipient_name="Synthetic Recipient",
            idempotency_key=key(),
        )
    with pytest.raises(DeliveryNotFound):
        services.confirm_shipment_delivery(
            actor=confirmer,
            shipment_id="00000000-0000-0000-0000-000000000000",
            recipient_name="Synthetic Recipient",
            idempotency_key=key(),
        )
    assert DeliveryConfirmation.objects.filter(
        delivery__shipment=shipment
    ).count() == 0
    shipment.refresh_from_db()
    assert shipment.status == ShipmentStatus.IN_TRANSIT

    confirm_key = key("confirm")
    confirmed = services.confirm_shipment_delivery(
        actor=confirmer,
        shipment_id=shipment.id,
        recipient_name="Synthetic Recipient",
        signature_recorded=True,
        proof_note="Synthetic proof note",
        has_discrepancy=True,
        discrepancy_notes="Synthetic discrepancy notes",
        has_damage=True,
        damage_notes="Synthetic damage notes",
        idempotency_key=confirm_key,
        request_id="req-s7-confirm",
    )
    assert confirmed.status == ShipmentStatus.DELIVERED
    assert confirmed.delivered_at is not None
    assert confirmed.dispatched_at is not None
    assert confirmed.failure_reason == ""
    delivery = Delivery.objects.get(shipment=shipment)
    assert delivery.delivered_at == confirmed.delivered_at
    confirmation = DeliveryConfirmation.objects.get(delivery=delivery)
    assert confirmation.recipient_name == "Synthetic Recipient"
    assert confirmation.signature_recorded is True
    assert confirmation.proof_note == "Synthetic proof note"
    assert confirmation.has_discrepancy is True
    assert confirmation.discrepancy_notes == "Synthetic discrepancy notes"
    assert confirmation.has_damage is True
    assert confirmation.damage_notes == "Synthetic damage notes"
    assert confirmation.confirmed_by_id == confirmer.id
    assert confirmation.confirmed_at == confirmed.delivered_at
    assert confirmation.request_id == "req-s7-confirm"

    replay = services.confirm_shipment_delivery(
        actor=confirmer,
        shipment_id=shipment.id,
        recipient_name="Synthetic Recipient",
        signature_recorded=True,
        proof_note="Synthetic proof note",
        has_discrepancy=True,
        discrepancy_notes="Synthetic discrepancy notes",
        has_damage=True,
        damage_notes="Synthetic damage notes",
        idempotency_key=confirm_key,
        request_id="req-s7-confirm",
    )
    assert replay.status == ShipmentStatus.DELIVERED
    assert DeliveryConfirmation.objects.filter(
        delivery__shipment=shipment
    ).count() == 1
    with pytest.raises(IdempotencyConflict):
        services.confirm_shipment_delivery(
            actor=confirmer,
            shipment_id=shipment.id,
            recipient_name="Different Recipient",
            signature_recorded=True,
            proof_note="Synthetic proof note",
            has_discrepancy=True,
            discrepancy_notes="Synthetic discrepancy notes",
            has_damage=True,
            damage_notes="Synthetic damage notes",
            idempotency_key=confirm_key,
        )

    # Delivered is terminal; no further transitions or duplicate confirmation.
    with pytest.raises(InvalidDeliveryState):
        services.confirm_shipment_delivery(
            actor=confirmer,
            shipment_id=shipment.id,
            recipient_name="Second Confirmation",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryState):
        services.fail_shipment(
            actor=executor,
            shipment_id=shipment.id,
            failure_reason="Cannot fail delivered",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidDeliveryState):
        services.cancel_shipment(
            actor=actor,
            shipment_id=shipment.id,
            cancellation_reason="Cannot cancel delivered",
            idempotency_key=key(),
        )
    assert AuditLog.objects.filter(
        action="delivery.confirmation.created", entity_id=confirmation.pk
    ).exists()
    assert AuditLog.objects.filter(
        action="delivery.shipment.delivered", entity_id=shipment.pk
    ).exists()
    assert AuditLog.objects.filter(
        action="delivery.shipment.in_transit", entity_id=shipment.pk
    ).exists()
