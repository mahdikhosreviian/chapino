"""Transactional order services for Sprint 4.

All sensitive writes go through this module: quote-to-order conversion,
active state-machine transitions, immutable revisions, pre-production
cancellation workflow, notes, events, audit and idempotency. Correctness relies
on PostgreSQL transactions, row/advisory locks, constraints and triggers; no
cache/Redis dependency is used for correctness.
"""

from __future__ import annotations

import copy
import hmac
import re
import uuid
from contextlib import ExitStack

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Max

from apps.accounts.phone import normalize_phone_number
from apps.audit.services import record_audit
from apps.customers.models import CustomerAddress
from apps.customers.validators import normalize_postal_code
from apps.files.services import import_quote_artwork
from apps.pricing.calculation import verify_quote_integrity
from apps.pricing.errors import QuoteIntegrityError as PricingQuoteIntegrityError
from apps.pricing.models import PriceQuote, QuoteStatus

from .constants import (
    CANCELLATION_FORBIDDEN_AFTER_PRODUCTION,
    CURRENCY_TOMAN,
    IDEMPOTENCY_KEY_REGEX,
    MAX_EMAIL_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTE_LENGTH,
    MAX_PHONE_LENGTH,
    MAX_PROVINCE_LENGTH,
    MAX_CITY_LENGTH,
    MAX_POSTAL_CODE_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_TEXT_LENGTH,
    ORDER_NUMBER_MAX_ATTEMPTS,
    ORDER_NUMBER_PREFIX,
    ORDER_PERMISSIONS,
    PRE_PRODUCTION_CANCELLABLE_STATUSES,
    CancellationRequestStatus,
    FulfillmentMode,
    NoteVisibility,
    OrderChannel,
    OrderStatus,
    RevisionType,
    OPERATION_ORDER_CANCEL_APPROVE,
    OPERATION_ORDER_CANCEL_REJECT,
    OPERATION_ORDER_CANCEL_REQUEST,
    OPERATION_ORDER_CANCEL_WITHDRAW,
    OPERATION_ORDER_CONVERT_CUSTOMER,
    OPERATION_ORDER_CONVERT_STAFF,
    OPERATION_ORDER_NOTE,
    OPERATION_ORDER_REVISION,
    OPERATION_ORDER_TRANSITION,
)
from .errors import (
    CancellationNotAllowed,
    CancellationRequestExists,
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidOrderInput,
    InvalidOrderTransition,
    OrderConflict,
    OrderError,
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
from .locking import acquire_transaction_lock, database_now
from .models import (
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
from .snapshots import (
    compute_revision_diff,
    hash_payload,
    to_jsonable,
    verify_order_integrity,
    verify_order_revision_integrity,
)
from .state_machine import (
    ensure_not_production_started_for_cancellation,
    ensure_revisable_status,
    initial_status_for_channel,
    validate_active_transition,
    validate_channel,
)

_IDEMPOTENCY_KEY_RE = re.compile(IDEMPOTENCY_KEY_REGEX)
_CONTACT_KEYS = frozenset({"receiver_name", "phone", "email"})
_ADDRESS_KEYS = frozenset(
    {
        "receiver_name",
        "receiver_phone",
        "province",
        "city",
        "postal_code",
        "address_line",
    }
)


# --- Common validation / helpers --------------------------------------------


def _require_active_actor(actor):
    if actor is None or not getattr(actor, "pk", None):
        raise OrderPermissionDenied("A saved authenticated actor is required.")
    if not getattr(actor, "is_active", False):
        raise OrderPermissionDenied("The acting user is inactive.")
    return actor


def _require_staff(actor):
    _require_active_actor(actor)
    if not getattr(actor, "is_staff", False):
        raise OrderPermissionDenied("A staff actor is required.")
    return actor


def _require_permission(actor, permission: str):
    _require_staff(actor)
    if not actor.has_perm(permission):
        raise OrderPermissionDenied(f"Missing permission: {permission}")
    return actor


def _clean_request_id(request_id) -> str:
    if request_id is None:
        return ""
    if not isinstance(request_id, str):
        raise InvalidOrderInput("request_id must be a string.", field="request_id")
    request_id = request_id.strip()
    if len(request_id) > MAX_REQUEST_ID_LENGTH:
        raise InvalidOrderInput("request_id is too long.", field="request_id")
    return request_id


def _validate_idempotency_key(key) -> str:
    if not isinstance(key, str) or not _IDEMPOTENCY_KEY_RE.fullmatch(key):
        raise InvalidIdempotencyKey(
            "Idempotency keys must be 8-128 URL-safe characters."
        )
    return key


def _actor_scope(actor) -> str:
    return f"user:{actor.pk}"


def _lock_idempotency(actor_scope: str, operation: str, key: str) -> None:
    acquire_transaction_lock(
        f"orders:idempotency:{actor_scope}:{operation}:{key}"
    )


def _existing_idempotency(
    *, actor_scope: str, operation: str, key: str, request_hash: str
):
    record = OrderIdempotencyRecord.objects.filter(
        actor_scope=actor_scope,
        operation=operation,
        idempotency_key=key,
    ).first()
    if record is None:
        return None
    if not hmac.compare_digest(record.request_hash, request_hash):
        raise IdempotencyConflict(
            "The idempotency key was reused with a different request."
        )
    return record


def _record_idempotency(
    *,
    actor,
    actor_scope: str,
    operation: str,
    key: str,
    request_hash: str,
    result_type: str,
    result_id,
    response_hash: str,
):
    return OrderIdempotencyRecord.objects.create(
        actor=actor,
        actor_scope=actor_scope,
        operation=operation,
        idempotency_key=key,
        request_hash=request_hash,
        result_type=result_type,
        result_id=str(result_id),
        response_hash=response_hash,
    )


def _load_result(record, *, expected_type: str, model):
    if record.result_type != expected_type:
        raise OrderIntegrityError(
            "The idempotency record points to the wrong result type."
        )
    try:
        return model.objects.get(pk=record.result_id)
    except (model.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise OrderIntegrityError(
            "The idempotent order result no longer exists."
        ) from exc


def _order_result(record) -> Order:
    order = _load_result(record, expected_type="Order", model=Order)
    verify_order_integrity(order)
    return order


def _lock_order(order_id) -> Order:
    try:
        return Order.objects.select_for_update(of=("self",)).select_related(
            "customer__user", "customer_group"
        ).get(pk=order_id)
    except (Order.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise OrderNotFound() from exc


def _clean_text(
    value,
    field: str,
    *,
    max_length: int,
    required: bool = True,
) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise InvalidOrderInput(f"{field} must be text.", field=field)
    value = value.strip()
    if required and not value:
        raise InvalidOrderInput(f"{field} is required.", field=field)
    if len(value) > max_length:
        raise InvalidOrderInput(f"{field} is too long.", field=field)
    return value


def _clean_reason(reason, *, field: str = "reason") -> str:
    if not isinstance(reason, str):
        raise InvalidOrderInput(f"{field} must be text.", field=field)
    reason = reason.strip()
    if not reason:
        raise InvalidOrderInput(f"{field} is required.", field=field)
    if len(reason) > MAX_REASON_LENGTH:
        raise InvalidOrderInput(f"{field} is too long.", field=field)
    return reason


def _clean_optional_reason(reason, *, field: str = "reason") -> str:
    if reason is None:
        return ""
    if not isinstance(reason, str):
        raise InvalidOrderInput(f"{field} must be text.", field=field)
    reason = reason.strip()
    if len(reason) > MAX_REASON_LENGTH:
        raise InvalidOrderInput(f"{field} is too long.", field=field)
    return reason


def _validate_fulfillment_mode(
    mode,
    *,
    channel: str,
    required: bool,
    default: str | None = None,
):
    if mode is None or mode == "":
        if default is not None:
            mode = default
        elif channel == OrderChannel.ONLINE:
            mode = FulfillmentMode.DELIVERY
        elif required:
            raise InvalidOrderInput(
                "fulfillment_mode is required.", field="fulfillment_mode"
            )
        else:
            return None
    if not isinstance(mode, str) or mode not in FulfillmentMode.values:
        raise InvalidOrderInput(
            "Invalid fulfillment mode.", field="fulfillment_mode"
        )
    if channel == OrderChannel.ONLINE and mode != FulfillmentMode.DELIVERY:
        raise InvalidOrderInput(
            "Online orders currently support delivery only.",
            field="fulfillment_mode",
        )
    return mode


def _profile_contact(customer) -> dict:
    user = customer.user
    name = (
        (user.get_full_name() or "").strip()
        or (customer.company_name or "").strip()
        or user.get_username()
    )
    return {
        "receiver_name": name,
        "phone": user.phone_number or "",
        "email": user.email or "",
    }


def _resolve_contact(customer, contact, *, base=None) -> dict:
    if contact is not None and not isinstance(contact, dict):
        raise InvalidOrderInput("contact must be an object.", field="contact")
    if contact:
        unknown = sorted(set(contact) - _CONTACT_KEYS)
        if unknown:
            raise InvalidOrderInput(
                f"Unknown contact field: {unknown[0]}.", field="contact"
            )
    defaults = dict(base) if base is not None else _profile_contact(customer)
    merged = dict(defaults)
    if contact:
        for key, value in contact.items():
            if value is not None:
                merged[key] = value

    receiver_name = _clean_text(
        merged.get("receiver_name"),
        "receiver_name",
        max_length=MAX_NAME_LENGTH,
    )
    raw_phone = merged.get("phone")
    if raw_phone is None or not str(raw_phone).strip():
        raise InvalidOrderInput("phone is required.", field="phone")
    try:
        phone = normalize_phone_number(str(raw_phone))
    except DjangoValidationError as exc:
        raise InvalidOrderInput(
            "Enter a valid phone number.", field="phone"
        ) from exc
    if len(phone) > MAX_PHONE_LENGTH:
        raise InvalidOrderInput("phone is too long.", field="phone")

    raw_email = merged.get("email")
    if raw_email is not None and not isinstance(raw_email, str):
        raise InvalidOrderInput("email must be text.", field="email")
    email = (raw_email or "").strip()
    if email:
        if len(email) > MAX_EMAIL_LENGTH:
            raise InvalidOrderInput("email is too long.", field="email")
        try:
            validate_email(email)
        except DjangoValidationError as exc:
            raise InvalidOrderInput(
                "Enter a valid email address.", field="email"
            ) from exc
    return {"receiver_name": receiver_name, "phone": phone, "email": email}


def _contact_from_snapshot(snapshot) -> dict:
    return {
        "receiver_name": snapshot.receiver_name,
        "phone": snapshot.phone,
        "email": snapshot.email,
    }


def _address_from_model(address) -> dict:
    return {field: getattr(address, field) for field in _ADDRESS_KEYS}


def _address_from_snapshot(snapshot) -> dict:
    return {field: getattr(snapshot, field) for field in _ADDRESS_KEYS}


def _validate_address_values(values, *, base=None) -> dict:
    if values is not None and not isinstance(values, dict):
        raise InvalidOrderInput("address must be an object.", field="address")
    if values:
        unknown = sorted(set(values) - _ADDRESS_KEYS)
        if unknown:
            raise InvalidOrderInput(
                f"Unknown address field: {unknown[0]}.", field="address"
            )
    merged = dict(base) if base is not None else {}
    if values:
        for key, value in values.items():
            if value is not None:
                merged[key] = value

    receiver_name = _clean_text(
        merged.get("receiver_name"),
        "receiver_name",
        max_length=MAX_NAME_LENGTH,
    )
    raw_phone = merged.get("receiver_phone")
    if raw_phone is None or not str(raw_phone).strip():
        raise InvalidOrderInput(
            "receiver_phone is required.", field="receiver_phone"
        )
    try:
        receiver_phone = normalize_phone_number(str(raw_phone))
    except DjangoValidationError as exc:
        raise InvalidOrderInput(
            "Enter a valid receiver phone number.", field="receiver_phone"
        ) from exc
    if len(receiver_phone) > MAX_PHONE_LENGTH:
        raise InvalidOrderInput("receiver_phone is too long.", field="receiver_phone")
    province = _clean_text(
        merged.get("province"), "province", max_length=MAX_PROVINCE_LENGTH
    )
    city = _clean_text(
        merged.get("city"), "city", max_length=MAX_CITY_LENGTH
    )
    raw_postal = merged.get("postal_code")
    if raw_postal is None or not str(raw_postal).strip():
        raise InvalidOrderInput("postal_code is required.", field="postal_code")
    try:
        postal_code = normalize_postal_code(str(raw_postal))
    except DjangoValidationError as exc:
        raise InvalidOrderInput(
            "Enter a valid 10-digit postal code.", field="postal_code"
        ) from exc
    if len(postal_code) > MAX_POSTAL_CODE_LENGTH:
        raise InvalidOrderInput("postal_code is too long.", field="postal_code")
    address_line = _clean_text(
        merged.get("address_line"),
        "address_line",
        max_length=MAX_TEXT_LENGTH,
    )
    return {
        "receiver_name": receiver_name,
        "receiver_phone": receiver_phone,
        "province": province,
        "city": city,
        "postal_code": postal_code,
        "address_line": address_line,
    }


def _resolve_address(
    customer,
    *,
    address_id=None,
    address=None,
    fulfillment_mode: str,
    existing=None,
    allow_default: bool = False,
    allow_explicit: bool = True,
):
    if address_id is not None and address is not None:
        raise InvalidOrderInput(
            "Provide either address_id or address, not both.",
            field="address_id",
        )
    if address_id is not None:
        try:
            saved = CustomerAddress.objects.get(
                pk=address_id, customer=customer
            )
        except (
            CustomerAddress.DoesNotExist,
            ValueError,
            DjangoValidationError,
        ) as exc:
            raise InvalidOrderInput(
                "The selected address does not belong to the order customer.",
                field="address_id",
            ) from exc
        return _validate_address_values(_address_from_model(saved))
    if address is not None:
        if not allow_explicit:
            raise InvalidOrderInput(
                "Online orders must use a saved customer address.",
                field="address",
            )
        return _validate_address_values(address)
    if existing is not None:
        return _validate_address_values(existing)
    if fulfillment_mode == FulfillmentMode.DELIVERY:
        if allow_default:
            default = CustomerAddress.objects.filter(
                customer=customer, is_default=True
            ).first()
            if default is not None:
                return _validate_address_values(_address_from_model(default))
        raise InvalidOrderInput(
            "A delivery address is required.", field="address_id"
        )
    return None


def _resolve_revision_address(
    customer,
    *,
    fulfillment_mode: str,
    address_id=None,
    address=None,
    previous_address=None,
):
    """Resolve the address for a new revision.

    Explicit address input is validated for either fulfillment mode. Without
    explicit input, delivery keeps the prior revision's address (or fails if
    none exists) and pickup intentionally drops the address snapshot.
    """

    if address_id is not None or address is not None:
        return _resolve_address(
            customer,
            address_id=address_id,
            address=address,
            fulfillment_mode=fulfillment_mode,
            allow_default=False,
            allow_explicit=True,
        )
    if fulfillment_mode == FulfillmentMode.PICKUP:
        return None
    if previous_address is not None:
        return _validate_address_values(previous_address)
    raise InvalidOrderInput(
        "A delivery address is required.", field="address_id"
    )


def _canonical_quote_snapshot(quote: PriceQuote) -> dict:
    try:
        verify_quote_integrity(quote)
    except PricingQuoteIntegrityError as exc:
        raise QuoteIntegrityError(str(exc)) from exc
    if not isinstance(quote.snapshot, dict) or not quote.snapshot:
        raise QuoteIntegrityError("The quote snapshot is missing.")
    snapshot = to_jsonable(copy.deepcopy(quote.snapshot))
    if hash_payload(snapshot) != quote.snapshot_hash:
        raise QuoteIntegrityError("The quote snapshot hash does not match.")
    return snapshot


def _validate_quote_for_order(
    quote: PriceQuote,
    *,
    customer,
    now,
    require_customer_acceptance: bool = False,
) -> None:
    if quote.status != QuoteStatus.ACCEPTED:
        raise QuoteNotConvertible("Only accepted quotes can be converted.")
    if quote.customer_id != customer.id:
        raise QuoteNotConvertible(
            "The quote does not belong to the order customer."
        )
    if quote.currency != CURRENCY_TOMAN:
        raise QuoteIntegrityError("The quote currency must be TOM.")
    for field in (
        "subtotal_toman",
        "adjustments_total_toman",
        "grand_total_toman",
    ):
        value = getattr(quote, field)
        if not isinstance(value, int) or isinstance(value, bool):
            raise QuoteIntegrityError(
                "Quote payable amounts must be integer Toman."
            )
    if quote.subtotal_toman < 0 or quote.grand_total_toman < 0:
        raise QuoteIntegrityError(
            "Quote payable amounts must be non-negative integer Toman."
        )
    if (
        quote.subtotal_toman + quote.adjustments_total_toman
        != quote.grand_total_toman
    ):
        raise QuoteIntegrityError("The quote total invariant is broken.")
    if require_customer_acceptance and quote.accepted_by_id != customer.user_id:
        raise QuoteApprovalRequired(
            "Priced revisions require customer acceptance of the new quote."
        )
    if quote.valid_from is not None and now < quote.valid_from:
        raise QuoteNotConvertible("The quote is not yet within its validity window.")
    if quote.valid_until is None or now >= quote.valid_until:
        raise QuoteExpired("The quote validity window has ended.")
    _canonical_quote_snapshot(quote)


def _ensure_quote_unused(quote: PriceQuote) -> None:
    if (
        OrderSource.objects.filter(quote_id=quote.id).exists()
        or OrderRevision.objects.filter(source_quote_id=quote.id).exists()
    ):
        raise QuoteAlreadyConverted(
            "The quote has already been converted or used by an order revision."
        )


def _source_quote_section(quote: PriceQuote) -> dict:
    return {
        "id": str(quote.id),
        "quote_number": quote.quote_number,
        "status": quote.status,
        "snapshot_hash": quote.snapshot_hash,
        "accepted_by_id": (
            str(quote.accepted_by_id) if quote.accepted_by_id else None
        ),
        "accepted_at": (
            quote.accepted_at.isoformat() if quote.accepted_at else None
        ),
        "valid_from": quote.valid_from.isoformat(),
        "valid_until": quote.valid_until.isoformat(),
        "pricing_policy_version": quote.pricing_policy_version,
        "rounding_policy": quote.rounding_policy,
    }


def _build_order_snapshot(
    *,
    quote_snapshot: dict,
    source_quote_data: dict,
    order_number: str,
    customer,
    customer_group,
    quote_totals: dict,
    fulfillment_mode: str,
    contact: dict,
    address: dict | None,
    revision_number: int,
) -> dict:
    return to_jsonable(
        {
            "schema_version": 1,
            "revision_number": revision_number,
            "source_quote": copy.deepcopy(source_quote_data),
            "order": {
                "order_number": order_number,
                "customer_id": str(customer.id),
                "customer_group_id": (
                    str(customer_group.id) if customer_group else None
                ),
                "currency": CURRENCY_TOMAN,
            },
            "totals": {
                "subtotal_toman": quote_totals["subtotal_toman"],
                "adjustments_total_toman": quote_totals[
                    "adjustments_total_toman"
                ],
                "grand_total_toman": quote_totals["grand_total_toman"],
            },
            "fulfillment_mode": fulfillment_mode,
            "contact": copy.deepcopy(contact),
            "address": copy.deepcopy(address) if address else None,
            "items": copy.deepcopy(quote_snapshot["items"]),
            "adjustments": copy.deepcopy(quote_snapshot["adjustments"]),
            "quote_snapshot": copy.deepcopy(quote_snapshot),
        }
    )


def _generate_order_number() -> str:
    return f"{ORDER_NUMBER_PREFIX}{uuid.uuid4().hex.upper()}"


def _create_order_record(**kwargs) -> Order:
    for _attempt in range(ORDER_NUMBER_MAX_ATTEMPTS):
        order_number = _generate_order_number()
        if Order.objects.filter(order_number=order_number).exists():
            continue
        try:
            with transaction.atomic():
                return Order.objects.create(
                    order_number=order_number, **kwargs
                )
        except IntegrityError:
            if Order.objects.filter(order_number=order_number).exists():
                continue
            raise
    raise OrderConflict("Could not allocate a unique order number.")


def _json_copy(value):
    return to_jsonable(copy.deepcopy(value))


def _create_items_for_revision(
    order: Order,
    revision: OrderRevision,
    *,
    quote_items=None,
    previous_revision: OrderRevision | None = None,
) -> None:
    if quote_items is not None:
        for item in quote_items:
            OrderItem.objects.create(
                order=order,
                revision=revision,
                line_number=item.line_number,
                item_kind=item.item_kind,
                product_id=item.product_id,
                service_code_id=item.service_code_id,
                source_quote_item=item,
                quantity=item.quantity,
                selected_production_method_id=item.selected_production_method_id,
                attribute_values=_json_copy(item.attribute_values),
                attribute_schema_snapshot=_json_copy(
                    item.attribute_schema_snapshot
                ),
                input_snapshot=_json_copy(item.input_snapshot),
                rate_formula_snapshot=_json_copy(item.rate_formula_snapshot),
                customer_visible_breakdown=_json_copy(
                    item.customer_visible_breakdown
                ),
                line_total_toman=item.line_total_toman,
                currency=item.currency,
            )
        return
    if previous_revision is None:
        raise OrderIntegrityError("A revision item source is required.")
    for item in previous_revision.items.all().order_by("line_number"):
        OrderItem.objects.create(
            order=order,
            revision=revision,
            line_number=item.line_number,
            item_kind=item.item_kind,
            product_id=item.product_id,
            service_code_id=item.service_code_id,
            source_quote_item_id=item.source_quote_item_id,
            quantity=item.quantity,
            selected_production_method_id=item.selected_production_method_id,
            attribute_values=_json_copy(item.attribute_values),
            attribute_schema_snapshot=_json_copy(
                item.attribute_schema_snapshot
            ),
            input_snapshot=_json_copy(item.input_snapshot),
            rate_formula_snapshot=_json_copy(item.rate_formula_snapshot),
            customer_visible_breakdown=_json_copy(
                item.customer_visible_breakdown
            ),
            line_total_toman=item.line_total_toman,
            currency=item.currency,
        )


def _create_snapshots(
    order: Order,
    revision: OrderRevision,
    contact: dict,
    address: dict | None,
) -> None:
    OrderContactSnapshot.objects.create(
        order=order,
        revision=revision,
        receiver_name=contact["receiver_name"],
        phone=contact["phone"],
        email=contact["email"],
    )
    if address is not None:
        OrderAddressSnapshot.objects.create(
            order=order, revision=revision, **address
        )


def _append_status_history(
    *,
    order: Order,
    from_status: str | None,
    to_status: str,
    actor,
    reason: str,
    request_id: str,
) -> OrderStatusHistory:
    current_max = (
        OrderStatusHistory.objects.filter(order=order).aggregate(
            max_sequence=Max("sequence")
        )["max_sequence"]
        or 0
    )
    return OrderStatusHistory.objects.create(
        order=order,
        sequence=current_max + 1,
        from_status=from_status,
        to_status=to_status,
        actor=actor,
        reason=reason,
        request_id=request_id,
    )


def _append_event(
    *,
    order: Order,
    event_type: str,
    actor,
    payload: dict,
    request_id: str,
) -> OrderEvent:
    current_max = (
        OrderEvent.objects.filter(order=order).aggregate(
            max_sequence=Max("sequence")
        )["max_sequence"]
        or 0
    )
    return OrderEvent.objects.create(
        order=order,
        sequence=current_max + 1,
        event_type=event_type,
        actor=actor,
        payload=_json_copy(payload),
        request_id=request_id,
    )


# --- Quote-to-order conversion ----------------------------------------------


def convert_quote_to_order(
    *,
    actor,
    quote_id,
    channel: str,
    idempotency_key: str,
    fulfillment_mode: str | None = None,
    contact: dict | None = None,
    address: dict | None = None,
    address_id=None,
    customer=None,
    request_id: str = "",
) -> Order:
    """Convert one accepted, unexpired quote into an immutable order.

    No prices are accepted from the client and no pricing recalculation occurs.
    """

    actor = _require_active_actor(actor)
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    channel = validate_channel(channel)

    if channel == OrderChannel.ONLINE:
        if customer is None or not getattr(customer, "pk", None):
            raise OrderPermissionDenied("A customer profile is required.")
        if actor.pk != customer.user_id:
            raise OrderNotFound()
    else:
        _require_permission(actor, ORDER_PERMISSIONS["convert"])

    resolved_mode_input = _validate_fulfillment_mode(
        fulfillment_mode,
        channel=channel,
        required=(channel != OrderChannel.ONLINE),
    )
    scope = _actor_scope(actor)
    operation = (
        OPERATION_ORDER_CONVERT_CUSTOMER
        if channel == OrderChannel.ONLINE
        else OPERATION_ORDER_CONVERT_STAFF
    )
    request_payload = {
        "quote_id": str(quote_id),
        "channel": channel,
        "fulfillment_mode": resolved_mode_input,
        "contact": contact,
        "address": address,
        "address_id": str(address_id) if address_id is not None else None,
        "customer_id": str(customer.pk) if customer is not None else None,
        "actor_id": str(actor.pk),
        "request_id": request_id,
    }
    request_hash = hash_payload(request_payload)

    with ExitStack() as files, transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _order_result(existing)

        try:
            quote = (
                PriceQuote.objects.select_for_update(of=("self",))
                .select_related("customer__user", "customer_group", "source_request__artwork")
                .get(pk=quote_id)
            )
        except (
            PriceQuote.DoesNotExist,
            ValueError,
            DjangoValidationError,
        ) as exc:
            raise QuoteNotFound() from exc

        target_customer = quote.customer
        if channel == OrderChannel.ONLINE:
            if target_customer.user_id != actor.pk:
                raise QuoteNotFound()
            if customer is not None and customer.pk != target_customer.pk:
                raise QuoteNotFound()
            customer = target_customer
        else:
            if customer is not None and customer.pk != target_customer.pk:
                raise QuoteNotConvertible(
                    "The quote does not belong to the target customer."
                )
            customer = target_customer

        now = database_now()
        _validate_quote_for_order(
            quote,
            customer=customer,
            now=now,
            require_customer_acceptance=False,
        )
        _ensure_quote_unused(quote)

        mode = resolved_mode_input or FulfillmentMode.DELIVERY
        resolved_contact = _resolve_contact(customer, contact)
        resolved_address = _resolve_address(
            customer,
            address_id=address_id,
            address=address,
            fulfillment_mode=mode,
            allow_default=(channel == OrderChannel.ONLINE),
            allow_explicit=(channel != OrderChannel.ONLINE),
        )
        quote_snapshot = _canonical_quote_snapshot(quote)

        order = _create_order_record(
            customer=customer,
            customer_group=quote.customer_group,
            status=initial_status_for_channel(channel),
            currency=CURRENCY_TOMAN,
            subtotal_toman=quote.subtotal_toman,
            adjustments_total_toman=quote.adjustments_total_toman,
            grand_total_toman=quote.grand_total_toman,
            current_revision_number=1,
            confirmed_at=now,
            created_by=actor,
            request_id=request_id,
        )
        OrderSource.objects.create(
            order=order,
            channel=channel,
            quote=quote,
            quote_request=quote.original_request,
        )
        files.enter_context(import_quote_artwork(order, request_id))

        totals = {
            "subtotal_toman": quote.subtotal_toman,
            "adjustments_total_toman": quote.adjustments_total_toman,
            "grand_total_toman": quote.grand_total_toman,
        }
        snapshot = _build_order_snapshot(
            quote_snapshot=quote_snapshot,
            source_quote_data=_source_quote_section(quote),
            order_number=order.order_number,
            customer=customer,
            customer_group=order.customer_group,
            quote_totals=totals,
            fulfillment_mode=mode,
            contact=resolved_contact,
            address=resolved_address,
            revision_number=1,
        )
        snapshot_hash = hash_payload(snapshot)
        revision = OrderRevision.objects.create(
            order=order,
            revision_number=1,
            previous_revision=None,
            source_quote=quote,
            revision_type=RevisionType.INITIAL,
            fulfillment_mode=mode,
            change_reason="",
            actor=actor,
            request_id=request_id,
            snapshot=snapshot,
            snapshot_hash=snapshot_hash,
            diff={},
        )
        _create_items_for_revision(
            order,
            revision,
            quote_items=list(quote.items.all().order_by("line_number")),
        )
        _create_snapshots(order, revision, resolved_contact, resolved_address)
        _append_status_history(
            order=order,
            from_status=None,
            to_status=order.status,
            actor=actor,
            reason="Order created from an accepted quote.",
            request_id=request_id,
        )
        _append_event(
            order=order,
            event_type="order.created",
            actor=actor,
            payload={
                "order_number": order.order_number,
                "channel": channel,
                "quote_id": str(quote.id),
                "revision_number": 1,
            },
            request_id=request_id,
        )
        record_audit(
            action="orders.order.created",
            entity_type="Order",
            entity_id=str(order.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "order_number": order.order_number,
                "status": order.status,
                "currency": order.currency,
                "subtotal_toman": order.subtotal_toman,
                "adjustments_total_toman": order.adjustments_total_toman,
                "grand_total_toman": order.grand_total_toman,
                "customer_id": str(customer.id),
                "customer_group_id": (
                    str(order.customer_group_id)
                    if order.customer_group_id
                    else None
                ),
                "quote_id": str(quote.id),
                "quote_number": quote.quote_number,
                "channel": channel,
                "revision_number": 1,
            },
        )
        from apps.notifications.services import safe_dispatch_event

        customer_name = (
            customer.company_name
            or customer.user.get_full_name()
            or customer.user.username
        )[:1000]
        safe_dispatch_event(
            recipient=customer.user,
            event_type="order_registered",
            context={
                "order_number": order.order_number,
                "customer_name": customer_name,
                "total_toman": int(order.grand_total_toman),
            },
            idempotency_key=f"order-registered:{order.id}",
            customer=customer,
            source_type="Order",
            source_id=str(order.id),
            request_id=request_id,
            actor=actor,
        )
        response_hash = hash_payload(
            {
                "id": str(order.id),
                "order_number": order.order_number,
                "status": order.status,
                "grand_total_toman": order.grand_total_toman,
                "snapshot_hash": snapshot_hash,
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="Order",
            result_id=order.id,
            response_hash=response_hash,
        )
        verify_order_integrity(order)
        return order


# --- Active status transitions ----------------------------------------------


def transition_order(
    *,
    order_id,
    actor,
    target_status: str,
    expected_status: str,
    reason: str,
    idempotency_key: str,
    expected_revision: int | None = None,
    request_id: str = "",
) -> Order:
    actor = _require_staff(actor)
    _require_permission(actor, ORDER_PERMISSIONS["change_status"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    reason = _clean_reason(reason, field="reason")
    if target_status not in OrderStatus.values:
        raise InvalidOrderTransition("Unknown target status.")
    if target_status in {
        OrderStatus.CANCELLATION_REQUESTED,
        OrderStatus.CANCELLED,
    }:
        raise InvalidOrderTransition(
            "Cancellation transitions must use the cancellation workflow."
        )
    if expected_status not in OrderStatus.values:
        raise InvalidOrderTransition("Unknown expected status.")
    if expected_revision is not None and (
        not isinstance(expected_revision, int)
        or isinstance(expected_revision, bool)
        or expected_revision < 1
    ):
        raise InvalidOrderInput(
            "expected_revision must be a positive integer.",
            field="expected_revision",
        )

    scope = _actor_scope(actor)
    operation = OPERATION_ORDER_TRANSITION
    request_payload = {
        "order_id": str(order_id),
        "actor_id": str(actor.pk),
        "target_status": target_status,
        "expected_status": expected_status,
        "expected_revision": expected_revision,
        "reason": reason,
        "request_id": request_id,
    }
    request_hash = hash_payload(request_payload)

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _order_result(existing)

        order = _lock_order(order_id)
        if expected_status != order.status:
            raise OrderConflict(
                "The order status has changed; refresh and retry."
            )
        if (
            expected_revision is not None
            and expected_revision != order.current_revision_number
        ):
            raise RevisionConflict(
                "The order has been revised; refresh and retry."
            )
        transition = validate_active_transition(order.status, target_status)
        if transition.actor_domain != "staff":
            raise OrderPermissionDenied(
                "This transition is not available to staff."
            )
        if transition.reason_required and not reason:
            raise InvalidOrderInput("reason is required.", field="reason")

        now = database_now()
        previous_status = order.status
        _append_status_history(
            order=order,
            from_status=previous_status,
            to_status=target_status,
            actor=actor,
            reason=reason,
            request_id=request_id,
        )
        order.status = target_status
        update_fields = ["status", "updated_at"]
        if target_status == OrderStatus.ON_HOLD:
            order.on_hold_at = now
            order.on_hold_by = actor
            order.on_hold_reason = reason
            update_fields.extend(
                ["on_hold_at", "on_hold_by", "on_hold_reason"]
            )
        elif target_status == OrderStatus.AWAITING_PAYMENT:
            order.on_hold_at = None
            order.on_hold_by = None
            order.on_hold_reason = ""
            update_fields.extend(
                ["on_hold_at", "on_hold_by", "on_hold_reason"]
            )
        order.save(update_fields=update_fields)
        _append_event(
            order=order,
            event_type="order.status_changed",
            actor=actor,
            payload={
                "from_status": previous_status,
                "to_status": target_status,
                "transition": transition.name,
            },
            request_id=request_id,
        )
        record_audit(
            action="orders.order.status_changed",
            entity_type="Order",
            entity_id=str(order.id),
            actor=actor,
            request_id=request_id,
            reason=reason,
            before={"status": previous_status},
            after={
                "status": target_status,
                "on_hold": target_status == OrderStatus.ON_HOLD,
            },
        )
        if target_status == OrderStatus.READY_FOR_DELIVERY:
            from apps.notifications.services import safe_dispatch_event

            safe_dispatch_event(
                recipient=order.customer.user,
                event_type="ready_for_delivery",
                context={"order_number": order.order_number},
                idempotency_key=f"ready-for-delivery:{order.id}",
                customer=order.customer,
                source_type="Order",
                source_id=str(order.id),
                request_id=request_id,
                actor=actor,
            )
        response_hash = hash_payload(
            {
                "id": str(order.id),
                "status": order.status,
                "current_revision_number": order.current_revision_number,
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="Order",
            result_id=order.id,
            response_hash=response_hash,
        )
        return order


# --- Immutable revisions ----------------------------------------------------


def create_order_revision(
    *,
    order_id,
    actor,
    expected_revision: int,
    change_reason: str,
    idempotency_key: str,
    request_id: str = "",
    new_quote_id=None,
    fulfillment_mode: str | None = None,
    contact: dict | None = None,
    address: dict | None = None,
    address_id=None,
) -> Order:
    actor = _require_staff(actor)
    _require_permission(actor, ORDER_PERMISSIONS["revise"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    change_reason = _clean_reason(change_reason, field="change_reason")
    if (
        not isinstance(expected_revision, int)
        or isinstance(expected_revision, bool)
        or expected_revision < 1
    ):
        raise InvalidOrderInput(
            "expected_revision must be a positive integer.",
            field="expected_revision",
        )
    if address_id is not None and address is not None:
        raise InvalidOrderInput(
            "Provide either address_id or address, not both.",
            field="address_id",
        )

    scope = _actor_scope(actor)
    operation = OPERATION_ORDER_REVISION
    request_payload = {
        "order_id": str(order_id),
        "actor_id": str(actor.pk),
        "expected_revision": expected_revision,
        "change_reason": change_reason,
        "new_quote_id": str(new_quote_id) if new_quote_id is not None else None,
        "fulfillment_mode": fulfillment_mode,
        "contact": contact,
        "address": address,
        "address_id": str(address_id) if address_id is not None else None,
        "request_id": request_id,
    }
    request_hash = hash_payload(request_payload)

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _order_result(existing)

        order = _lock_order(order_id)
        if expected_revision != order.current_revision_number:
            raise RevisionConflict(
                "The order has been revised; refresh and retry."
            )
        ensure_revisable_status(order.status)
        previous = OrderRevision.objects.get(
            order=order, revision_number=order.current_revision_number
        )
        verify_order_revision_integrity(previous)
        previous_contact = _contact_from_snapshot(previous.contact_snapshot)
        try:
            previous_address = _address_from_snapshot(
                previous.address_snapshot
            )
        except OrderAddressSnapshot.DoesNotExist:
            previous_address = None

        if fulfillment_mode is None or fulfillment_mode == "":
            mode = previous.fulfillment_mode
        else:
            if fulfillment_mode not in FulfillmentMode.values:
                raise InvalidOrderInput(
                    "Invalid fulfillment mode.", field="fulfillment_mode"
                )
            mode = fulfillment_mode

        resolved_contact = _resolve_contact(
            order.customer, contact, base=previous_contact
        )

        quote = None
        new_quote_snapshot = None
        if new_quote_id is not None:
            revision_type = RevisionType.PRICED
            try:
                quote = (
                    PriceQuote.objects.select_for_update(of=("self",))
                    .select_related("customer__user", "customer_group")
                    .get(pk=new_quote_id)
                )
            except (
                PriceQuote.DoesNotExist,
                ValueError,
                DjangoValidationError,
            ) as exc:
                raise QuoteNotConvertible(
                    "The new source quote does not exist."
                ) from exc
            now = database_now()
            _validate_quote_for_order(
                quote,
                customer=order.customer,
                now=now,
                require_customer_acceptance=True,
            )
            _ensure_quote_unused(quote)
            new_quote_snapshot = _canonical_quote_snapshot(quote)
            resolved_address = _resolve_revision_address(
                order.customer,
                fulfillment_mode=mode,
                address_id=address_id,
                address=address,
                previous_address=previous_address,
            )
        else:
            revision_type = RevisionType.METADATA
            resolved_address = _resolve_revision_address(
                order.customer,
                fulfillment_mode=mode,
                address_id=address_id,
                address=address,
                previous_address=previous_address,
            )

        new_number = order.current_revision_number + 1
        if revision_type == RevisionType.PRICED:
            totals = {
                "subtotal_toman": quote.subtotal_toman,
                "adjustments_total_toman": quote.adjustments_total_toman,
                "grand_total_toman": quote.grand_total_toman,
            }
            snapshot = _build_order_snapshot(
                quote_snapshot=new_quote_snapshot,
                source_quote_data=_source_quote_section(quote),
                order_number=order.order_number,
                customer=order.customer,
                customer_group=order.customer_group,
                quote_totals=totals,
                fulfillment_mode=mode,
                contact=resolved_contact,
                address=resolved_address,
                revision_number=new_number,
            )
        else:
            snapshot = copy.deepcopy(previous.snapshot)
            snapshot["revision_number"] = new_number
            snapshot["fulfillment_mode"] = mode
            snapshot["contact"] = copy.deepcopy(resolved_contact)
            snapshot["address"] = (
                copy.deepcopy(resolved_address)
                if resolved_address is not None
                else None
            )
            snapshot = to_jsonable(snapshot)

        diff = compute_revision_diff(previous.snapshot, snapshot)
        if revision_type == RevisionType.METADATA and not diff["changed_sections"]:
            raise InvalidOrderInput(
                "The revision does not change any order data.",
                field="change_reason",
            )
        snapshot_hash = hash_payload(snapshot)
        revision = OrderRevision.objects.create(
            order=order,
            revision_number=new_number,
            previous_revision=previous,
            source_quote=quote if revision_type == RevisionType.PRICED else None,
            revision_type=revision_type,
            fulfillment_mode=mode,
            change_reason=change_reason,
            actor=actor,
            request_id=request_id,
            snapshot=snapshot,
            snapshot_hash=snapshot_hash,
            diff=diff,
        )
        if revision_type == RevisionType.PRICED:
            _create_items_for_revision(
                order,
                revision,
                quote_items=list(quote.items.all().order_by("line_number")),
            )
        else:
            _create_items_for_revision(
                order, revision, previous_revision=previous
            )
        _create_snapshots(order, revision, resolved_contact, resolved_address)

        before = {
            "current_revision_number": order.current_revision_number,
            "subtotal_toman": order.subtotal_toman,
            "adjustments_total_toman": order.adjustments_total_toman,
            "grand_total_toman": order.grand_total_toman,
        }
        order.current_revision_number = new_number
        update_fields = ["current_revision_number", "updated_at"]
        if revision_type == RevisionType.PRICED:
            order.subtotal_toman = quote.subtotal_toman
            order.adjustments_total_toman = quote.adjustments_total_toman
            order.grand_total_toman = quote.grand_total_toman
            update_fields.extend(
                [
                    "subtotal_toman",
                    "adjustments_total_toman",
                    "grand_total_toman",
                ]
            )
        order.save(update_fields=update_fields)

        _append_event(
            order=order,
            event_type="order.revision_created",
            actor=actor,
            payload={
                "revision_number": new_number,
                "revision_type": revision_type,
                "source_quote_id": str(quote.id) if quote is not None else None,
            },
            request_id=request_id,
        )
        record_audit(
            action="orders.order.revision_created",
            entity_type="Order",
            entity_id=str(order.id),
            actor=actor,
            request_id=request_id,
            reason=change_reason,
            before=before,
            after={
                "current_revision_number": new_number,
                "revision_type": revision_type,
                "source_quote_id": str(quote.id) if quote is not None else None,
                "subtotal_toman": order.subtotal_toman,
                "adjustments_total_toman": order.adjustments_total_toman,
                "grand_total_toman": order.grand_total_toman,
                "snapshot_hash": snapshot_hash,
            },
        )
        response_hash = hash_payload(
            {
                "id": str(order.id),
                "current_revision_number": new_number,
                "snapshot_hash": snapshot_hash,
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="Order",
            result_id=order.id,
            response_hash=response_hash,
        )
        verify_order_integrity(order)
        return order


# --- Cancellation workflow --------------------------------------------------


def request_cancellation(
    *,
    order_id,
    actor,
    reason: str,
    idempotency_key: str,
    request_id: str = "",
) -> OrderCancellationRequest:
    actor = _require_active_actor(actor)
    is_staff = bool(getattr(actor, "is_staff", False))
    if is_staff:
        _require_permission(actor, ORDER_PERMISSIONS["request_cancellation"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    reason = _clean_reason(reason, field="reason")

    scope = _actor_scope(actor)
    operation = OPERATION_ORDER_CANCEL_REQUEST
    request_payload = {
        "order_id": str(order_id),
        "actor_id": str(actor.pk),
        "reason": reason,
        "request_id": request_id,
    }
    request_hash = hash_payload(request_payload)

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _load_result(
                existing,
                expected_type="OrderCancellationRequest",
                model=OrderCancellationRequest,
            )

        order = _lock_order(order_id)
        if not is_staff and order.customer.user_id != actor.pk:
            raise OrderNotFound()
        ensure_not_production_started_for_cancellation(order.status)
        if order.status not in PRE_PRODUCTION_CANCELLABLE_STATUSES:
            if order.status == OrderStatus.CANCELLATION_REQUESTED or (
                OrderCancellationRequest.objects.filter(
                    order=order,
                    status=CancellationRequestStatus.PENDING,
                ).exists()
            ):
                raise CancellationRequestExists()
            raise CancellationNotAllowed()
        if OrderCancellationRequest.objects.filter(
            order=order, status=CancellationRequestStatus.PENDING
        ).exists():
            raise CancellationRequestExists()

        now = database_now()
        cancellation = OrderCancellationRequest.objects.create(
            order=order,
            requester=actor,
            initiated_by_staff=is_staff,
            status=CancellationRequestStatus.PENDING,
            reason=reason,
            previous_order_status=order.status,
            request_id=request_id,
        )
        previous_status = order.status
        _append_status_history(
            order=order,
            from_status=previous_status,
            to_status=OrderStatus.CANCELLATION_REQUESTED,
            actor=actor,
            reason=reason,
            request_id=request_id,
        )
        order.status = OrderStatus.CANCELLATION_REQUESTED
        order.save(update_fields=["status", "updated_at"])
        _append_event(
            order=order,
            event_type="order.cancellation_requested",
            actor=actor,
            payload={
                "cancellation_request_id": str(cancellation.id),
                "previous_order_status": previous_status,
            },
            request_id=request_id,
        )
        record_audit(
            action="orders.cancellation.requested",
            entity_type="Order",
            entity_id=str(order.id),
            actor=actor,
            request_id=request_id,
            reason=reason,
            before={"status": previous_status},
            after={
                "status": OrderStatus.CANCELLATION_REQUESTED,
                "cancellation_request_id": str(cancellation.id),
                "previous_order_status": previous_status,
            },
        )
        response_hash = hash_payload(
            {
                "id": str(cancellation.id),
                "order_id": str(order.id),
                "status": cancellation.status,
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="OrderCancellationRequest",
            result_id=cancellation.id,
            response_hash=response_hash,
        )
        return cancellation


def withdraw_cancellation(
    *,
    order_id,
    cancellation_request_id,
    actor,
    idempotency_key: str,
    reason: str = "",
    request_id: str = "",
) -> OrderCancellationRequest:
    actor = _require_active_actor(actor)
    is_staff = bool(getattr(actor, "is_staff", False))
    if is_staff:
        _require_permission(actor, ORDER_PERMISSIONS["request_cancellation"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    reason = _clean_optional_reason(reason, field="reason")

    scope = _actor_scope(actor)
    operation = OPERATION_ORDER_CANCEL_WITHDRAW
    request_payload = {
        "order_id": str(order_id),
        "cancellation_request_id": str(cancellation_request_id),
        "actor_id": str(actor.pk),
        "reason": reason,
        "request_id": request_id,
    }
    request_hash = hash_payload(request_payload)

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _load_result(
                existing,
                expected_type="OrderCancellationRequest",
                model=OrderCancellationRequest,
            )

        order = _lock_order(order_id)
        try:
            cancellation = OrderCancellationRequest.objects.select_for_update().get(
                pk=cancellation_request_id, order=order
            )
        except (
            OrderCancellationRequest.DoesNotExist,
            ValueError,
            DjangoValidationError,
        ) as exc:
            raise OrderNotFound(
                "The requested cancellation request does not exist."
            ) from exc

        if is_staff:
            if (
                not cancellation.initiated_by_staff
                or cancellation.requester_id != actor.id
            ):
                raise OrderPermissionDenied(
                    "Staff may only withdraw their own staff-initiated cancellation request."
                )
        elif order.customer.user_id != actor.pk:
            raise OrderNotFound()

        if cancellation.status != CancellationRequestStatus.PENDING:
            raise OrderConflict(
                "The cancellation request is no longer pending."
            )
        ensure_not_production_started_for_cancellation(order.status)
        if order.status != OrderStatus.CANCELLATION_REQUESTED:
            raise OrderConflict(
                "The order is not awaiting cancellation review."
            )
        now = database_now()
        target_status = cancellation.previous_order_status
        cancellation.status = CancellationRequestStatus.WITHDRAWN
        cancellation.reviewer = None
        cancellation.reviewed_at = now
        cancellation.decision_reason = reason
        cancellation.save(
            update_fields=[
                "status",
                "reviewer",
                "reviewed_at",
                "decision_reason",
                "updated_at",
            ]
        )
        _append_status_history(
            order=order,
            from_status=OrderStatus.CANCELLATION_REQUESTED,
            to_status=target_status,
            actor=actor,
            reason=reason or "Cancellation request withdrawn.",
            request_id=request_id,
        )
        order.status = target_status
        order.save(update_fields=["status", "updated_at"])
        _append_event(
            order=order,
            event_type="order.cancellation_withdrawn",
            actor=actor,
            payload={
                "cancellation_request_id": str(cancellation.id),
                "restored_status": target_status,
            },
            request_id=request_id,
        )
        record_audit(
            action="orders.cancellation.withdrawn",
            entity_type="Order",
            entity_id=str(order.id),
            actor=actor,
            request_id=request_id,
            reason=reason,
            before={
                "status": OrderStatus.CANCELLATION_REQUESTED,
                "cancellation_status": CancellationRequestStatus.PENDING,
            },
            after={
                "status": target_status,
                "cancellation_status": CancellationRequestStatus.WITHDRAWN,
                "cancellation_request_id": str(cancellation.id),
            },
        )
        response_hash = hash_payload(
            {
                "id": str(cancellation.id),
                "status": cancellation.status,
                "order_status": order.status,
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="OrderCancellationRequest",
            result_id=cancellation.id,
            response_hash=response_hash,
        )
        return cancellation


def review_cancellation(
    *,
    order_id,
    cancellation_request_id,
    actor,
    approve: bool,
    decision_reason: str,
    idempotency_key: str,
    request_id: str = "",
) -> OrderCancellationRequest:
    actor = _require_staff(actor)
    _require_permission(actor, ORDER_PERMISSIONS["review_cancellation"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    decision_reason = _clean_reason(
        decision_reason, field="decision_reason"
    )
    if not isinstance(approve, bool):
        raise InvalidOrderInput("approve must be a boolean.", field="approve")

    scope = _actor_scope(actor)
    operation = (
        OPERATION_ORDER_CANCEL_APPROVE
        if approve
        else OPERATION_ORDER_CANCEL_REJECT
    )
    request_payload = {
        "order_id": str(order_id),
        "cancellation_request_id": str(cancellation_request_id),
        "actor_id": str(actor.pk),
        "approve": approve,
        "decision_reason": decision_reason,
        "request_id": request_id,
    }
    request_hash = hash_payload(request_payload)

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _load_result(
                existing,
                expected_type="OrderCancellationRequest",
                model=OrderCancellationRequest,
            )

        order = _lock_order(order_id)
        try:
            cancellation = OrderCancellationRequest.objects.select_for_update().get(
                pk=cancellation_request_id, order=order
            )
        except (
            OrderCancellationRequest.DoesNotExist,
            ValueError,
            DjangoValidationError,
        ) as exc:
            raise OrderNotFound(
                "The requested cancellation request does not exist."
            ) from exc

        if cancellation.status != CancellationRequestStatus.PENDING:
            raise OrderConflict(
                "The cancellation request is no longer pending."
            )
        ensure_not_production_started_for_cancellation(order.status)
        if order.status != OrderStatus.CANCELLATION_REQUESTED:
            raise OrderConflict(
                "The order is not awaiting cancellation review."
            )
        if (
            cancellation.initiated_by_staff
            and cancellation.requester_id == actor.id
        ):
            raise OrderPermissionDenied(
                "A staff member cannot review their own cancellation request."
            )

        now = database_now()
        before = {
            "status": OrderStatus.CANCELLATION_REQUESTED,
            "cancellation_status": CancellationRequestStatus.PENDING,
        }
        if approve:
            ensure_not_production_started_for_cancellation(order.status)
            cancellation.status = CancellationRequestStatus.APPROVED
            cancellation.reviewer = actor
            cancellation.reviewed_at = now
            cancellation.decision_reason = decision_reason
            cancellation.save(
                update_fields=[
                    "status",
                    "reviewer",
                    "reviewed_at",
                    "decision_reason",
                    "updated_at",
                ]
            )
            _append_status_history(
                order=order,
                from_status=OrderStatus.CANCELLATION_REQUESTED,
                to_status=OrderStatus.CANCELLED,
                actor=actor,
                reason=decision_reason,
                request_id=request_id,
            )
            order.status = OrderStatus.CANCELLED
            order.cancelled_at = now
            order.cancelled_by = actor
            order.cancellation_reason = decision_reason
            order.save(
                update_fields=[
                    "status",
                    "cancelled_at",
                    "cancelled_by",
                    "cancellation_reason",
                    "updated_at",
                ]
            )
            _append_event(
                order=order,
                event_type="order.cancelled",
                actor=actor,
                payload={
                    "cancellation_request_id": str(cancellation.id),
                    "status": OrderStatus.CANCELLED,
                },
                request_id=request_id,
            )
            record_audit(
                action="orders.cancellation.approved",
                entity_type="Order",
                entity_id=str(order.id),
                actor=actor,
                request_id=request_id,
                reason=decision_reason,
                before=before,
                after={
                    "status": OrderStatus.CANCELLED,
                    "cancellation_status": CancellationRequestStatus.APPROVED,
                    "cancellation_request_id": str(cancellation.id),
                },
            )
        else:
            target_status = cancellation.previous_order_status
            cancellation.status = CancellationRequestStatus.REJECTED
            cancellation.reviewer = actor
            cancellation.reviewed_at = now
            cancellation.decision_reason = decision_reason
            cancellation.save(
                update_fields=[
                    "status",
                    "reviewer",
                    "reviewed_at",
                    "decision_reason",
                    "updated_at",
                ]
            )
            _append_status_history(
                order=order,
                from_status=OrderStatus.CANCELLATION_REQUESTED,
                to_status=target_status,
                actor=actor,
                reason=decision_reason,
                request_id=request_id,
            )
            order.status = target_status
            order.save(update_fields=["status", "updated_at"])
            _append_event(
                order=order,
                event_type="order.cancellation_rejected",
                actor=actor,
                payload={
                    "cancellation_request_id": str(cancellation.id),
                    "restored_status": target_status,
                },
                request_id=request_id,
            )
            record_audit(
                action="orders.cancellation.rejected",
                entity_type="Order",
                entity_id=str(order.id),
                actor=actor,
                request_id=request_id,
                reason=decision_reason,
                before=before,
                after={
                    "status": target_status,
                    "cancellation_status": CancellationRequestStatus.REJECTED,
                    "cancellation_request_id": str(cancellation.id),
                },
            )

        response_hash = hash_payload(
            {
                "id": str(cancellation.id),
                "status": cancellation.status,
                "order_status": order.status,
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="OrderCancellationRequest",
            result_id=cancellation.id,
            response_hash=response_hash,
        )
        return cancellation


# --- Notes ------------------------------------------------------------------


def add_order_note(
    *,
    order_id,
    actor,
    visibility: str,
    body: str,
    idempotency_key: str,
    request_id: str = "",
) -> OrderNote:
    actor = _require_staff(actor)
    _require_permission(actor, ORDER_PERMISSIONS["add_note"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if visibility not in NoteVisibility.values:
        raise InvalidOrderInput(
            "visibility must be internal or customer_visible.",
            field="visibility",
        )
    body = _clean_text(
        body, "body", max_length=MAX_NOTE_LENGTH, required=True
    )

    scope = _actor_scope(actor)
    operation = OPERATION_ORDER_NOTE
    request_payload = {
        "order_id": str(order_id),
        "actor_id": str(actor.pk),
        "visibility": visibility,
        "body": body,
        "request_id": request_id,
    }
    request_hash = hash_payload(request_payload)

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _load_result(
                existing, expected_type="OrderNote", model=OrderNote
            )

        order = _lock_order(order_id)
        note = OrderNote.objects.create(
            order=order,
            visibility=visibility,
            body=body,
            author=actor,
            request_id=request_id,
        )
        _append_event(
            order=order,
            event_type="order.note_added",
            actor=actor,
            payload={
                "note_id": str(note.id),
                "visibility": visibility,
                "body_length": len(body),
            },
            request_id=request_id,
        )
        record_audit(
            action="orders.note.added",
            entity_type="Order",
            entity_id=str(order.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "note_id": str(note.id),
                "visibility": visibility,
                "body_length": len(body),
            },
        )
        response_hash = hash_payload(
            {
                "id": str(note.id),
                "order_id": str(order.id),
                "visibility": visibility,
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="OrderNote",
            result_id=note.id,
            response_hash=response_hash,
        )
        return note
