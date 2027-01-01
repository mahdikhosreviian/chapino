"""Transactional services for the Sprint 7 Delivery domain.

Shipping providers/rates are explicit staff setup records; no tariff is
invented or applied automatically. Shipments snapshot the order current
revision items and (for courier/freight) address exactly. Dispatch calls the
production delivery-readiness guard and fails closed with its blockers.
"""

from __future__ import annotations

import uuid

from django.db import transaction

from apps.common.domain import (
    BIGINT_MAX,
    actor_scope,
    audit,
    clean_bool,
    clean_code,
    clean_int,
    clean_money,
    clean_request_id,
    clean_text,
    get_or_not_found,
    hash_payload,
    iso,
    require_permission,
    require_staff,
    run_idempotent,
    validate_idempotency_key,
)

from .constants import (
    CURRENCY_TOMAN,
    DELIVERY_PERMISSIONS,
    MAX_ADDRESS_LINE_LENGTH,
    MAX_CITY_LENGTH,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_EMAIL_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_PHONE_LENGTH,
    MAX_POSTAL_CODE_LENGTH,
    MAX_PROVINCE_LENGTH,
    MAX_REASON_LENGTH,
    MAX_TRACKING_CODE_LENGTH,
    MAX_URL_TEMPLATE_LENGTH,
    OPERATION_PROVIDER_CREATE,
    OPERATION_PROVIDER_UPDATE,
    OPERATION_RATE_CREATE,
    OPERATION_RATE_UPDATE,
    OPERATION_SHIPMENT_CANCEL,
    OPERATION_SHIPMENT_CONFIRM,
    OPERATION_SHIPMENT_CREATE,
    OPERATION_SHIPMENT_DISPATCH,
    OPERATION_SHIPMENT_FAIL,
    OPERATION_SHIPMENT_IN_TRANSIT,
    REJECTED_ORDER_STATUSES,
    DeliveryMethod,
    ShipmentStatus,
    ShippingProviderType,
)
from .errors import (
    DeliveryConflict,
    DeliveryError,
    DeliveryIntegrityError,
    DeliveryNotFound,
    DeliveryNotReady,
    DeliveryPermissionDenied,
    IdempotencyConflict,
    InvalidDeliveryInput,
    InvalidDeliveryState,
    InvalidIdempotencyKey,
)
from .locking import (
    acquire_transaction_lock,
    acquire_transaction_locks,
    database_now,
    idempotency_scope,
    order_scope,
    provider_scope,
    rate_scope,
    shipment_scope,
)
from .models import (
    Delivery,
    DeliveryAddressSnapshot,
    DeliveryConfirmation,
    DeliveryIdempotencyRecord,
    Shipment,
    ShipmentItem,
    ShippingProvider,
    ShippingRate,
)

_ALLOWED_PROVIDER_UPDATES = frozenset(
    {
        "name",
        "provider_type",
        "phone",
        "email",
        "tracking_url_template",
        "is_active",
        "notes",
    }
)
_ALLOWED_RATE_UPDATES = frozenset({"name", "price_toman", "is_active", "notes"})
_TERMINAL_BLOCKED_ORDER_STATUSES = frozenset(
    set(REJECTED_ORDER_STATUSES) | {"delivered", "completed"}
)


def _new_number(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex.upper()}"


def _clean_request_id_value(value) -> str:
    return clean_request_id(value, InvalidDeliveryInput)


def _check_permission(actor, permission: str):
    return require_permission(actor, permission, DeliveryPermissionDenied)


def _validate_key(key) -> str:
    try:
        return validate_idempotency_key(key, InvalidDeliveryInput)
    except InvalidDeliveryInput as exc:
        raise InvalidIdempotencyKey(str(exc)) from exc


def _clean_text_value(value, field, *, max_length, required=True) -> str:
    return clean_text(
        value,
        field,
        max_length=max_length,
        required=required,
        error_cls=InvalidDeliveryInput,
    )


def _clean_code_value(value, field="code") -> str:
    return clean_code(
        value,
        field,
        error_cls=InvalidDeliveryInput,
        max_length=MAX_CODE_LENGTH,
    )


def _clean_bool_value(value, field) -> bool:
    return clean_bool(value, field, error_cls=InvalidDeliveryInput)


def _clean_int_value(value, field, *, minimum=0, maximum=BIGINT_MAX, allow_none=False):
    return clean_int(
        value,
        field,
        minimum=minimum,
        maximum=maximum,
        allow_none=allow_none,
        error_cls=InvalidDeliveryInput,
    )


def _clean_money_value(value, field, *, allow_none=False, allow_zero=False):
    return clean_money(
        value,
        field,
        allow_none=allow_none,
        allow_zero=allow_zero,
        error_cls=InvalidDeliveryInput,
    )


def _run_idempotent(
    *,
    actor,
    operation,
    key,
    request_hash,
    result_type,
    model,
    handler,
    response_builder,
    request_id="",
):
    scope = actor_scope(actor)
    return run_idempotent(
        record_model=DeliveryIdempotencyRecord,
        lock_scope=idempotency_scope(scope, operation, key),
        acquire_lock=acquire_transaction_lock,
        actor=actor,
        actor_scope_value=scope,
        operation=operation,
        key=key,
        request_hash=request_hash,
        result_type=result_type,
        result_model=model,
        handler=handler,
        response_builder=response_builder,
        request_id=request_id,
        conflict_cls=IdempotencyConflict,
        integrity_cls=DeliveryIntegrityError,
    )


def _audit(*, action, entity_type, entity_id, actor, request_id, before=None, after=None, reason=""):
    return audit(
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor=actor,
        request_id=request_id,
        reason=reason,
        before=before,
        after=after,
    )


def _provider_snapshot(obj: ShippingProvider) -> dict:
    return {
        "id": str(obj.pk),
        "code": obj.code,
        "name": obj.name,
        "provider_type": obj.provider_type,
        "phone": obj.phone,
        "email": obj.email,
        "tracking_url_template": obj.tracking_url_template,
        "is_active": obj.is_active,
        "notes": obj.notes,
    }


def _rate_snapshot(obj: ShippingRate) -> dict:
    return {
        "id": str(obj.pk),
        "provider_id": str(obj.provider_id),
        "code": obj.code,
        "name": obj.name,
        "price_toman": obj.price_toman,
        "is_active": obj.is_active,
        "notes": obj.notes,
    }


def _shipment_snapshot(obj: Shipment) -> dict:
    items = []
    for item in ShipmentItem.objects.filter(shipment=obj).order_by(
        "line_number", "id"
    ):
        items.append(
            {
                "id": str(item.pk),
                "order_item_id": str(item.order_item_id),
                "line_number": item.line_number,
                "description": item.description,
                "quantity": str(item.quantity),
            }
        )
    address = DeliveryAddressSnapshot.objects.filter(shipment=obj).first()
    return {
        "id": str(obj.pk),
        "shipment_number": obj.shipment_number,
        "order_id": str(obj.order_id),
        "delivery_method": obj.delivery_method,
        "provider_id": str(obj.provider_id) if obj.provider_id else None,
        "rate_id": str(obj.rate_id) if obj.rate_id else None,
        "shipping_cost_toman": obj.shipping_cost_toman,
        "currency": obj.currency,
        "status": obj.status,
        "tracking_code": obj.tracking_code,
        "failure_reason": obj.failure_reason,
        "cancellation_reason": obj.cancellation_reason,
        "dispatched_at": iso(obj.dispatched_at),
        "delivered_at": iso(obj.delivered_at),
        "cancelled_at": iso(obj.cancelled_at),
        "notes": obj.notes,
        "items": items,
        "address_snapshot": (
            {
                "receiver_name": address.receiver_name,
                "receiver_phone": address.receiver_phone,
                "province": address.province,
                "city": address.city,
                "postal_code": address.postal_code,
                "address_line": address.address_line,
            }
            if address is not None
            else None
        ),
    }


def _delivery_snapshot(obj: Delivery) -> dict:
    return {
        "id": str(obj.pk),
        "shipment_id": str(obj.shipment_id),
        "responsible_person_name": obj.responsible_person_name,
        "tracking_code": obj.tracking_code,
        "dispatched_at": iso(obj.dispatched_at),
        "delivered_at": iso(obj.delivered_at),
        "notes": obj.notes,
        "dispatched_by_id": str(obj.dispatched_by_id),
    }


def _confirmation_snapshot(obj: DeliveryConfirmation) -> dict:
    return {
        "id": str(obj.pk),
        "delivery_id": str(obj.delivery_id),
        "recipient_name": obj.recipient_name,
        "signature_recorded": obj.signature_recorded,
        "proof_note": obj.proof_note,
        "has_discrepancy": obj.has_discrepancy,
        "discrepancy_notes": obj.discrepancy_notes,
        "has_damage": obj.has_damage,
        "damage_notes": obj.damage_notes,
        "confirmed_by_id": str(obj.confirmed_by_id),
        "confirmed_at": iso(obj.confirmed_at),
    }


# --- Shipping providers and rates -------------------------------------------


def create_shipping_provider(
    *,
    actor,
    code,
    name,
    provider_type,
    phone="",
    email="",
    tracking_url_template="",
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, DELIVERY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id_value(request_id)
    key = _validate_key(idempotency_key)
    clean_code_value = _clean_code_value(code, "code")
    clean_name = _clean_text_value(name, "name", max_length=MAX_NAME_LENGTH)
    if not isinstance(provider_type, str) or provider_type not in {
        value for value, _ in ShippingProviderType.choices
    }:
        raise InvalidDeliveryInput(
            "Unsupported shipping provider type.", field="provider_type"
        )
    clean_phone = _clean_text_value(
        phone, "phone", max_length=MAX_PHONE_LENGTH, required=False
    )
    clean_email = _clean_text_value(
        email, "email", max_length=MAX_EMAIL_LENGTH, required=False
    )
    clean_tracking = _clean_text_value(
        tracking_url_template,
        "tracking_url_template",
        max_length=MAX_URL_TEMPLATE_LENGTH,
        required=False,
    )
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "code": clean_code_value,
            "name": clean_name,
            "provider_type": provider_type,
            "phone": clean_phone,
            "email": clean_email,
            "tracking_url_template": clean_tracking,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(provider_scope(f"code:{clean_code_value}"))
        if ShippingProvider.objects.filter(code=clean_code_value).exists():
            raise DeliveryConflict(
                "A shipping provider with this code already exists."
            )
        provider = ShippingProvider.objects.create(
            code=clean_code_value,
            name=clean_name,
            provider_type=provider_type,
            phone=clean_phone,
            email=clean_email,
            tracking_url_template=clean_tracking,
            notes=clean_notes,
        )
        _audit(
            action="delivery.shipping_provider.created",
            entity_type="ShippingProvider",
            entity_id=provider.pk,
            actor=actor,
            request_id=request_id,
            after=_provider_snapshot(provider),
        )
        return provider

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_PROVIDER_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="ShippingProvider",
        model=ShippingProvider,
        handler=handler,
        response_builder=_provider_snapshot,
        request_id=request_id,
    )


def update_shipping_provider(
    *, actor, provider_id, updates, idempotency_key, request_id=""
):
    _check_permission(actor, DELIVERY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id_value(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidDeliveryInput("No updates were supplied.", field="updates")
    unknown = set(updates) - _ALLOWED_PROVIDER_UPDATES
    if unknown:
        raise InvalidDeliveryInput(
            f"Unsupported provider fields: {', '.join(sorted(unknown))}.",
            field="updates",
        )
    clean = {}
    if "name" in updates:
        clean["name"] = _clean_text_value(
            updates["name"], "name", max_length=MAX_NAME_LENGTH
        )
    if "provider_type" in updates:
        value = updates["provider_type"]
        if not isinstance(value, str) or value not in {
            item for item, _ in ShippingProviderType.choices
        }:
            raise InvalidDeliveryInput(
                "Unsupported shipping provider type.", field="provider_type"
            )
        clean["provider_type"] = value
    if "phone" in updates:
        clean["phone"] = _clean_text_value(
            updates["phone"], "phone", max_length=MAX_PHONE_LENGTH, required=False
        )
    if "email" in updates:
        clean["email"] = _clean_text_value(
            updates["email"], "email", max_length=MAX_EMAIL_LENGTH, required=False
        )
    if "tracking_url_template" in updates:
        clean["tracking_url_template"] = _clean_text_value(
            updates["tracking_url_template"],
            "tracking_url_template",
            max_length=MAX_URL_TEMPLATE_LENGTH,
            required=False,
        )
    if "is_active" in updates:
        clean["is_active"] = _clean_bool_value(updates["is_active"], "is_active")
    if "notes" in updates:
        clean["notes"] = _clean_text_value(
            updates["notes"], "notes", max_length=MAX_NOTES_LENGTH, required=False
        )
    request_hash = hash_payload(
        {
            "provider_id": str(provider_id),
            "updates": clean,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(provider_scope(provider_id))
        provider = get_or_not_found(
            ShippingProvider, provider_id, "shipping provider", DeliveryNotFound
        )
        before = _provider_snapshot(provider)
        for field_name, value in clean.items():
            setattr(provider, field_name, value)
        provider.save()
        _audit(
            action="delivery.shipping_provider.updated",
            entity_type="ShippingProvider",
            entity_id=provider.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_provider_snapshot(provider),
        )
        return provider

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_PROVIDER_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="ShippingProvider",
        model=ShippingProvider,
        handler=handler,
        response_builder=_provider_snapshot,
        request_id=request_id,
    )


def create_shipping_rate(
    *,
    actor,
    provider_id,
    code,
    name,
    price_toman,
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, DELIVERY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id_value(request_id)
    key = _validate_key(idempotency_key)
    clean_code_value = _clean_code_value(code, "code")
    clean_name = _clean_text_value(name, "name", max_length=MAX_NAME_LENGTH)
    clean_price = _clean_money_value(price_toman, "price_toman", allow_zero=False)
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "provider_id": str(provider_id),
            "code": clean_code_value,
            "name": clean_name,
            "price_toman": clean_price,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(provider_scope(provider_id))
        provider = get_or_not_found(
            ShippingProvider, provider_id, "shipping provider", DeliveryNotFound
        )
        if not provider.is_active:
            raise InvalidDeliveryState("The shipping provider is not active.")
        if ShippingRate.objects.filter(
            provider=provider, code=clean_code_value
        ).exists():
            raise DeliveryConflict(
                "A shipping rate with this code already exists for the provider."
            )
        rate = ShippingRate.objects.create(
            provider=provider,
            code=clean_code_value,
            name=clean_name,
            price_toman=clean_price,
            notes=clean_notes,
        )
        _audit(
            action="delivery.shipping_rate.created",
            entity_type="ShippingRate",
            entity_id=rate.pk,
            actor=actor,
            request_id=request_id,
            after=_rate_snapshot(rate),
        )
        return rate

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_RATE_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="ShippingRate",
        model=ShippingRate,
        handler=handler,
        response_builder=_rate_snapshot,
        request_id=request_id,
    )


def update_shipping_rate(
    *, actor, rate_id, updates, idempotency_key, request_id=""
):
    _check_permission(actor, DELIVERY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id_value(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidDeliveryInput("No updates were supplied.", field="updates")
    unknown = set(updates) - _ALLOWED_RATE_UPDATES
    if unknown:
        raise InvalidDeliveryInput(
            f"Unsupported rate fields: {', '.join(sorted(unknown))}.",
            field="updates",
        )
    clean = {}
    if "name" in updates:
        clean["name"] = _clean_text_value(
            updates["name"], "name", max_length=MAX_NAME_LENGTH
        )
    if "price_toman" in updates:
        clean["price_toman"] = _clean_money_value(
            updates["price_toman"], "price_toman", allow_zero=False
        )
    if "is_active" in updates:
        clean["is_active"] = _clean_bool_value(updates["is_active"], "is_active")
    if "notes" in updates:
        clean["notes"] = _clean_text_value(
            updates["notes"], "notes", max_length=MAX_NOTES_LENGTH, required=False
        )
    request_hash = hash_payload(
        {
            "rate_id": str(rate_id),
            "updates": clean,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(rate_scope(rate_id))
        rate = get_or_not_found(
            ShippingRate, rate_id, "shipping rate", DeliveryNotFound
        )
        before = _rate_snapshot(rate)
        for field_name, value in clean.items():
            setattr(rate, field_name, value)
        rate.save()
        _audit(
            action="delivery.shipping_rate.updated",
            entity_type="ShippingRate",
            entity_id=rate.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_rate_snapshot(rate),
        )
        return rate

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_RATE_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="ShippingRate",
        model=ShippingRate,
        handler=handler,
        response_builder=_rate_snapshot,
        request_id=request_id,
    )


# --- Shipments ---------------------------------------------------------------


def _snapshot_item_descriptions(revision) -> dict[int, str]:
    snapshot = revision.snapshot if isinstance(revision.snapshot, dict) else {}
    descriptions: dict[int, str] = {}
    items = snapshot.get("items")
    if not isinstance(items, list):
        return descriptions
    for entry in items:
        if not isinstance(entry, dict):
            continue
        try:
            line_number = int(entry.get("line_number"))
        except (TypeError, ValueError):
            continue
        target = entry.get("target")
        text = ""
        if isinstance(target, dict):
            text = str(
                target.get("name")
                or target.get("label")
                or target.get("sku")
                or target.get("code")
                or ""
            ).strip()
        if text:
            descriptions[line_number] = text
    return descriptions


def _order_item_description(order, item, descriptions) -> str:
    text = descriptions.get(item.line_number, "")
    if not text:
        if item.product_id and getattr(item.product, "name", None):
            text = str(item.product.name)
        elif item.service_code_id and getattr(item.service_code, "label", None):
            text = str(item.service_code.label)
    if not text:
        text = f"Order {order.order_number} line {item.line_number}"
    return text[:MAX_DESCRIPTION_LENGTH]


def create_shipment(
    *,
    actor,
    order_id,
    delivery_method,
    provider_id=None,
    rate_id=None,
    shipping_cost_toman=None,
    tracking_code="",
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, DELIVERY_PERMISSIONS["manage_shipment"])
    request_id = _clean_request_id_value(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(delivery_method, str) or delivery_method not in {
        value for value, _ in DeliveryMethod.choices
    }:
        raise InvalidDeliveryInput(
            "Unsupported delivery method.", field="delivery_method"
        )
    clean_cost = _clean_int_value(
        shipping_cost_toman,
        "shipping_cost_toman",
        minimum=0,
        maximum=BIGINT_MAX,
        allow_none=True,
    )
    clean_tracking = _clean_text_value(
        tracking_code,
        "tracking_code",
        max_length=MAX_TRACKING_CODE_LENGTH,
        required=False,
    )
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    if delivery_method == DeliveryMethod.PICKUP:
        if provider_id or rate_id:
            raise InvalidDeliveryInput(
                "Pickup shipments cannot reference a provider or rate.",
                field="provider_id",
            )
        if clean_cost not in (None, 0):
            raise InvalidDeliveryInput(
                "Pickup shipments have zero shipping cost.", field="shipping_cost_toman"
            )
    else:
        if not provider_id:
            raise InvalidDeliveryInput(
                "Courier and freight shipments require a shipping provider.",
                field="provider_id",
            )
    request_hash = hash_payload(
        {
            "order_id": str(order_id),
            "delivery_method": delivery_method,
            "provider_id": str(provider_id) if provider_id else None,
            "rate_id": str(rate_id) if rate_id else None,
            "shipping_cost_toman": clean_cost,
            "tracking_code": clean_tracking,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.orders.models import Order, OrderAddressSnapshot, OrderItem

        lock_scopes = [order_scope(order_id)]
        if provider_id:
            lock_scopes.append(provider_scope(provider_id))
        if rate_id:
            lock_scopes.append(rate_scope(rate_id))
        acquire_transaction_locks(lock_scopes)
        order = get_or_not_found(Order, order_id, "order", DeliveryNotFound)
        if order.status in _TERMINAL_BLOCKED_ORDER_STATUSES:
            raise InvalidDeliveryState(
                "Shipments cannot be created for this order status."
            )
        if (
            Shipment.objects.filter(order=order)
            .exclude(status=ShipmentStatus.CANCELLED)
            .exists()
        ):
            raise DeliveryConflict(
                "The order already has a non-cancelled shipment."
            )
        revision = (
            order.revisions.filter(revision_number=order.current_revision_number)
            .first()
        )
        if revision is None:
            raise DeliveryIntegrityError(
                "The order current revision could not be loaded."
            )
        order_items = list(
            OrderItem.objects.filter(revision=revision)
            .select_related("product", "service_code", "order")
            .order_by("line_number", "id")
        )
        if not order_items:
            raise DeliveryIntegrityError(
                "The order current revision has no items to ship."
            )
        descriptions = _snapshot_item_descriptions(revision)
        provider = None
        rate = None
        address_snapshot = None
        if delivery_method == DeliveryMethod.PICKUP:
            final_cost = 0
        else:
            provider = get_or_not_found(
                ShippingProvider, provider_id, "shipping provider", DeliveryNotFound
            )
            if not provider.is_active:
                raise InvalidDeliveryState("The shipping provider is not active.")
            if rate_id:
                rate = get_or_not_found(
                    ShippingRate, rate_id, "shipping rate", DeliveryNotFound
                )
                if rate.provider_id != provider.id:
                    raise InvalidDeliveryInput(
                        "The shipping rate does not belong to the provider.",
                        field="rate_id",
                    )
                if not rate.is_active:
                    raise InvalidDeliveryState("The shipping rate is not active.")
                if clean_cost is None:
                    final_cost = rate.price_toman
                elif clean_cost != rate.price_toman:
                    raise InvalidDeliveryInput(
                        "The shipping cost must match the selected rate.",
                        field="shipping_cost_toman",
                    )
                else:
                    final_cost = clean_cost
            else:
                if clean_cost is None:
                    raise InvalidDeliveryInput(
                        "An explicit shipping cost or an active rate is required.",
                        field="shipping_cost_toman",
                    )
                final_cost = clean_cost
            address_snapshot = OrderAddressSnapshot.objects.filter(
                revision=revision, order=order
            ).first()
            if address_snapshot is None:
                raise InvalidDeliveryInput(
                    "The order current revision has no delivery address snapshot.",
                    field="address",
                )
        shipment = Shipment.objects.create(
            shipment_number=_new_number("SHP-"),
            order=order,
            delivery_method=delivery_method,
            provider=provider,
            rate=rate,
            shipping_cost_toman=final_cost,
            status=ShipmentStatus.PLANNED,
            tracking_code=clean_tracking,
            notes=clean_notes,
            created_by=actor,
            request_id=request_id,
        )
        for item in order_items:
            ShipmentItem.objects.create(
                shipment=shipment,
                order_item=item,
                line_number=item.line_number,
                description=_order_item_description(order, item, descriptions),
                quantity=item.quantity,
            )
        if address_snapshot is not None:
            DeliveryAddressSnapshot.objects.create(
                shipment=shipment,
                receiver_name=address_snapshot.receiver_name,
                receiver_phone=address_snapshot.receiver_phone,
                province=address_snapshot.province,
                city=address_snapshot.city,
                postal_code=address_snapshot.postal_code,
                address_line=address_snapshot.address_line,
            )
        _audit(
            action="delivery.shipment.created",
            entity_type="Shipment",
            entity_id=shipment.pk,
            actor=actor,
            request_id=request_id,
            after=_shipment_snapshot(shipment),
        )
        return shipment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_SHIPMENT_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="Shipment",
        model=Shipment,
        handler=handler,
        response_builder=_shipment_snapshot,
        request_id=request_id,
    )


def cancel_shipment(
    *, actor, shipment_id, cancellation_reason, idempotency_key, request_id=""
):
    _check_permission(actor, DELIVERY_PERMISSIONS["manage_shipment"])
    request_id = _clean_request_id_value(request_id)
    key = _validate_key(idempotency_key)
    clean_reason = _clean_text_value(
        cancellation_reason, "cancellation_reason", max_length=MAX_REASON_LENGTH
    )
    request_hash = hash_payload(
        {
            "shipment_id": str(shipment_id),
            "cancellation_reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(shipment_scope(shipment_id))
        shipment = get_or_not_found(
            Shipment, shipment_id, "shipment", DeliveryNotFound
        )
        if shipment.status != ShipmentStatus.PLANNED:
            raise InvalidDeliveryState(
                "Only planned shipments can be cancelled."
            )
        before = _shipment_snapshot(shipment)
        shipment.status = ShipmentStatus.CANCELLED
        shipment.cancelled_at = database_now()
        shipment.cancellation_reason = clean_reason
        shipment.save()
        _audit(
            action="delivery.shipment.cancelled",
            entity_type="Shipment",
            entity_id=shipment.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            before=before,
            after=_shipment_snapshot(shipment),
        )
        return shipment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_SHIPMENT_CANCEL,
        key=key,
        request_hash=request_hash,
        result_type="Shipment",
        model=Shipment,
        handler=handler,
        response_builder=_shipment_snapshot,
        request_id=request_id,
    )


def dispatch_shipment(
    *,
    actor,
    shipment_id,
    responsible_person_name,
    tracking_code="",
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, DELIVERY_PERMISSIONS["execute"])
    request_id = _clean_request_id_value(request_id)
    key = _validate_key(idempotency_key)
    clean_responsible = _clean_text_value(
        responsible_person_name,
        "responsible_person_name",
        max_length=MAX_NAME_LENGTH,
    )
    clean_tracking = _clean_text_value(
        tracking_code,
        "tracking_code",
        max_length=MAX_TRACKING_CODE_LENGTH,
        required=False,
    )
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "shipment_id": str(shipment_id),
            "responsible_person_name": clean_responsible,
            "tracking_code": clean_tracking,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.production import services as production_services
        from apps.production.errors import ProductionNotReady

        acquire_transaction_lock(shipment_scope(shipment_id))
        shipment = get_or_not_found(
            Shipment, shipment_id, "shipment", DeliveryNotFound
        )
        if shipment.status != ShipmentStatus.PLANNED:
            raise InvalidDeliveryState("Only planned shipments can be dispatched.")
        try:
            production_services.ensure_order_ready_for_delivery(
                order_id=shipment.order_id
            )
        except ProductionNotReady as exc:
            raise DeliveryNotReady(
                "The order is not ready for delivery.",
                blockers=list(exc.blockers),
            ) from exc
        now = database_now()
        final_tracking = clean_tracking or shipment.tracking_code
        delivery = Delivery.objects.create(
            shipment=shipment,
            responsible_person_name=clean_responsible,
            tracking_code=final_tracking,
            dispatched_at=now,
            notes=clean_notes,
            dispatched_by=actor,
            request_id=request_id,
        )
        before = _shipment_snapshot(shipment)
        shipment.status = ShipmentStatus.DISPATCHED
        shipment.dispatched_at = now
        shipment.tracking_code = final_tracking
        shipment.save()
        _audit(
            action="delivery.delivery.dispatched",
            entity_type="Delivery",
            entity_id=delivery.pk,
            actor=actor,
            request_id=request_id,
            after=_delivery_snapshot(delivery),
        )
        _audit(
            action="delivery.shipment.dispatched",
            entity_type="Shipment",
            entity_id=shipment.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_shipment_snapshot(shipment),
        )
        from apps.notifications.services import safe_dispatch_event

        order = shipment.order
        safe_dispatch_event(
            recipient=order.customer.user,
            event_type="shipment_dispatched",
            context={
                "order_number": order.order_number,
                "tracking_code": final_tracking[:1000],
                "delivery_method": shipment.delivery_method,
            },
            idempotency_key=f"shipment-dispatched:{shipment.id}",
            customer=order.customer,
            source_type="Shipment",
            source_id=str(shipment.id),
            request_id=request_id,
            actor=actor,
        )
        return shipment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_SHIPMENT_DISPATCH,
        key=key,
        request_hash=request_hash,
        result_type="Shipment",
        model=Shipment,
        handler=handler,
        response_builder=_shipment_snapshot,
        request_id=request_id,
    )


def mark_shipment_in_transit(
    *, actor, shipment_id, tracking_code=None, idempotency_key, request_id=""
):
    _check_permission(actor, DELIVERY_PERMISSIONS["execute"])
    request_id = _clean_request_id_value(request_id)
    key = _validate_key(idempotency_key)
    clean_tracking = None
    if tracking_code is not None:
        clean_tracking = _clean_text_value(
            tracking_code,
            "tracking_code",
            max_length=MAX_TRACKING_CODE_LENGTH,
            required=False,
        )
    request_hash = hash_payload(
        {
            "shipment_id": str(shipment_id),
            "tracking_code": clean_tracking,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(shipment_scope(shipment_id))
        shipment = get_or_not_found(
            Shipment, shipment_id, "shipment", DeliveryNotFound
        )
        if shipment.status != ShipmentStatus.DISPATCHED:
            raise InvalidDeliveryState(
                "Only dispatched shipments can move to in-transit."
            )
        before = _shipment_snapshot(shipment)
        shipment.status = ShipmentStatus.IN_TRANSIT
        if clean_tracking is not None:
            shipment.tracking_code = clean_tracking
        shipment.save()
        _audit(
            action="delivery.shipment.in_transit",
            entity_type="Shipment",
            entity_id=shipment.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_shipment_snapshot(shipment),
        )
        return shipment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_SHIPMENT_IN_TRANSIT,
        key=key,
        request_hash=request_hash,
        result_type="Shipment",
        model=Shipment,
        handler=handler,
        response_builder=_shipment_snapshot,
        request_id=request_id,
    )


def fail_shipment(
    *, actor, shipment_id, failure_reason, idempotency_key, request_id=""
):
    _check_permission(actor, DELIVERY_PERMISSIONS["execute"])
    request_id = _clean_request_id_value(request_id)
    key = _validate_key(idempotency_key)
    clean_reason = _clean_text_value(
        failure_reason, "failure_reason", max_length=MAX_REASON_LENGTH
    )
    request_hash = hash_payload(
        {
            "shipment_id": str(shipment_id),
            "failure_reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(shipment_scope(shipment_id))
        shipment = get_or_not_found(
            Shipment, shipment_id, "shipment", DeliveryNotFound
        )
        if shipment.status not in (
            ShipmentStatus.DISPATCHED,
            ShipmentStatus.IN_TRANSIT,
        ):
            raise InvalidDeliveryState(
                "Only dispatched or in-transit shipments can be marked failed."
            )
        before = _shipment_snapshot(shipment)
        shipment.status = ShipmentStatus.FAILED
        shipment.failure_reason = clean_reason
        shipment.save()
        _audit(
            action="delivery.shipment.failed",
            entity_type="Shipment",
            entity_id=shipment.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            before=before,
            after=_shipment_snapshot(shipment),
        )
        return shipment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_SHIPMENT_FAIL,
        key=key,
        request_hash=request_hash,
        result_type="Shipment",
        model=Shipment,
        handler=handler,
        response_builder=_shipment_snapshot,
        request_id=request_id,
    )


def confirm_shipment_delivery(
    *,
    actor,
    shipment_id,
    recipient_name,
    signature_recorded=False,
    proof_note="",
    has_discrepancy=False,
    discrepancy_notes="",
    has_damage=False,
    damage_notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, DELIVERY_PERMISSIONS["confirm"])
    request_id = _clean_request_id_value(request_id)
    key = _validate_key(idempotency_key)
    clean_recipient = _clean_text_value(
        recipient_name, "recipient_name", max_length=MAX_NAME_LENGTH
    )
    clean_signature = _clean_bool_value(signature_recorded, "signature_recorded")
    clean_proof = _clean_text_value(
        proof_note, "proof_note", max_length=MAX_NOTES_LENGTH, required=False
    )
    clean_discrepancy_flag = _clean_bool_value(has_discrepancy, "has_discrepancy")
    clean_discrepancy_notes = _clean_text_value(
        discrepancy_notes,
        "discrepancy_notes",
        max_length=MAX_NOTES_LENGTH,
        required=clean_discrepancy_flag,
    )
    if not clean_discrepancy_flag and clean_discrepancy_notes:
        raise InvalidDeliveryInput(
            "discrepancy_notes must be blank when has_discrepancy is false.",
            field="discrepancy_notes",
        )
    clean_damage_flag = _clean_bool_value(has_damage, "has_damage")
    clean_damage_notes = _clean_text_value(
        damage_notes,
        "damage_notes",
        max_length=MAX_NOTES_LENGTH,
        required=clean_damage_flag,
    )
    if not clean_damage_flag and clean_damage_notes:
        raise InvalidDeliveryInput(
            "damage_notes must be blank when has_damage is false.",
            field="damage_notes",
        )
    request_hash = hash_payload(
        {
            "shipment_id": str(shipment_id),
            "recipient_name": clean_recipient,
            "signature_recorded": clean_signature,
            "proof_note": clean_proof,
            "has_discrepancy": clean_discrepancy_flag,
            "discrepancy_notes": clean_discrepancy_notes,
            "has_damage": clean_damage_flag,
            "damage_notes": clean_damage_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(shipment_scope(shipment_id))
        shipment = get_or_not_found(
            Shipment, shipment_id, "shipment", DeliveryNotFound
        )
        if shipment.status not in (
            ShipmentStatus.DISPATCHED,
            ShipmentStatus.IN_TRANSIT,
        ):
            raise InvalidDeliveryState(
                "Only dispatched or in-transit shipments can be confirmed delivered."
            )
        delivery = Delivery.objects.filter(shipment=shipment).first()
        if delivery is None:
            raise DeliveryIntegrityError(
                "The shipment has no dispatch record to confirm."
            )
        now = database_now()
        confirmation = DeliveryConfirmation.objects.create(
            delivery=delivery,
            recipient_name=clean_recipient,
            signature_recorded=clean_signature,
            proof_note=clean_proof,
            has_discrepancy=clean_discrepancy_flag,
            discrepancy_notes=clean_discrepancy_notes,
            has_damage=clean_damage_flag,
            damage_notes=clean_damage_notes,
            confirmed_by=actor,
            confirmed_at=now,
            request_id=request_id,
        )
        delivery.delivered_at = now
        delivery.save(update_fields=["delivered_at", "updated_at"])
        before = _shipment_snapshot(shipment)
        shipment.status = ShipmentStatus.DELIVERED
        shipment.delivered_at = now
        shipment.save()
        _audit(
            action="delivery.confirmation.created",
            entity_type="DeliveryConfirmation",
            entity_id=confirmation.pk,
            actor=actor,
            request_id=request_id,
            after=_confirmation_snapshot(confirmation),
        )
        _audit(
            action="delivery.shipment.delivered",
            entity_type="Shipment",
            entity_id=shipment.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_shipment_snapshot(shipment),
        )
        from apps.notifications.services import safe_dispatch_event

        order = shipment.order
        safe_dispatch_event(
            recipient=order.customer.user,
            event_type="delivery_confirmed",
            context={"order_number": order.order_number},
            idempotency_key=f"delivery-confirmed:{shipment.id}",
            customer=order.customer,
            source_type="Shipment",
            source_id=str(shipment.id),
            request_id=request_id,
            actor=actor,
        )
        return shipment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_SHIPMENT_CONFIRM,
        key=key,
        request_hash=request_hash,
        result_type="Shipment",
        model=Shipment,
        handler=handler,
        response_builder=_shipment_snapshot,
        request_id=request_id,
    )
