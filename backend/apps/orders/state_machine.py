"""Explicit order state machine.

Active Sprint 4 transitions are limited to the four active statuses. All other
specification statuses/transitions are reserved for future owning modules and
fail closed in the order transition service.
"""

from __future__ import annotations

from dataclasses import dataclass

from .constants import (
    INITIAL_STATUS_BY_CHANNEL,
    PRE_PRODUCTION_CANCELLABLE_STATUSES,
    PRODUCTION_STARTED_STATUSES,
    REVISABLE_ACTIVE_STATUSES,
    OrderChannel,
    OrderStatus,
)
from .errors import (
    InvalidOrderTransition,
    OrderNotRevisable,
    ProductionStartedCancellationForbidden,
    TransitionNotEnabled,
)


@dataclass(frozen=True)
class Transition:
    source: str
    target: str
    actor_domain: str
    reason_required: bool
    active: bool = False
    name: str = ""


ACTIVE_TRANSITIONS = (
    Transition(
        source=OrderStatus.AWAITING_PAYMENT,
        target=OrderStatus.ON_HOLD,
        actor_domain="staff",
        reason_required=True,
        active=True,
        name="hold",
    ),
    Transition(
        source=OrderStatus.ON_HOLD,
        target=OrderStatus.AWAITING_PAYMENT,
        actor_domain="staff",
        reason_required=True,
        active=True,
        name="resume",
    ),
    Transition(
        source=OrderStatus.AWAITING_PAYMENT,
        target=OrderStatus.CANCELLATION_REQUESTED,
        actor_domain="customer_or_staff",
        reason_required=True,
        active=True,
        name="request_cancellation",
    ),
    Transition(
        source=OrderStatus.ON_HOLD,
        target=OrderStatus.CANCELLATION_REQUESTED,
        actor_domain="customer_or_staff",
        reason_required=True,
        active=True,
        name="request_cancellation",
    ),
    Transition(
        source=OrderStatus.CANCELLATION_REQUESTED,
        target=OrderStatus.CANCELLED,
        actor_domain="cancellation_reviewer",
        reason_required=True,
        active=True,
        name="approve_cancellation",
    ),
    Transition(
        source=OrderStatus.CANCELLATION_REQUESTED,
        target=OrderStatus.AWAITING_PAYMENT,
        actor_domain="cancellation_reviewer_or_requester",
        reason_required=False,
        active=True,
        name="restore_awaiting_payment",
    ),
    Transition(
        source=OrderStatus.CANCELLATION_REQUESTED,
        target=OrderStatus.ON_HOLD,
        actor_domain="cancellation_reviewer_or_requester",
        reason_required=False,
        active=True,
        name="restore_on_hold",
    ),
)

# Reserved future transitions: defined for documentation/completeness only.
# None are executable in Sprint 4.
RESERVED_TRANSITIONS = (
    Transition(OrderStatus.DRAFT, OrderStatus.AWAITING_QUOTE, "customer", False),
    Transition(OrderStatus.AWAITING_QUOTE, OrderStatus.QUOTE_SENT, "staff", False),
    Transition(
        OrderStatus.QUOTE_SENT,
        OrderStatus.AWAITING_CUSTOMER_APPROVAL,
        "system",
        False,
    ),
    Transition(
        OrderStatus.AWAITING_CUSTOMER_APPROVAL,
        OrderStatus.AWAITING_PAYMENT,
        "customer",
        False,
    ),
    Transition(
        OrderStatus.AWAITING_CUSTOMER_APPROVAL,
        OrderStatus.REJECTED,
        "customer",
        False,
    ),
    Transition(OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID, "finance", False),
    Transition(OrderStatus.PAID, OrderStatus.AWAITING_FILE, "system", False),
    Transition(OrderStatus.AWAITING_FILE, OrderStatus.PREPRESS_REVIEW, "system", False),
    Transition(
        OrderStatus.PREPRESS_REVIEW,
        OrderStatus.AWAITING_FILE_REVISION,
        "prepress",
        True,
    ),
    Transition(
        OrderStatus.AWAITING_FILE_REVISION,
        OrderStatus.PREPRESS_REVIEW,
        "customer",
        False,
    ),
    Transition(
        OrderStatus.PREPRESS_REVIEW,
        OrderStatus.AWAITING_PRODUCTION,
        "prepress",
        True,
    ),
    Transition(
        OrderStatus.AWAITING_PRODUCTION,
        OrderStatus.IN_PRODUCTION,
        "production",
        True,
    ),
    Transition(
        OrderStatus.IN_PRODUCTION,
        OrderStatus.QUALITY_CONTROL,
        "production",
        False,
    ),
    Transition(
        OrderStatus.QUALITY_CONTROL,
        OrderStatus.READY_FOR_DELIVERY,
        "production",
        True,
    ),
    Transition(
        OrderStatus.READY_FOR_DELIVERY,
        OrderStatus.SHIPPED,
        "delivery",
        False,
    ),
    Transition(OrderStatus.SHIPPED, OrderStatus.DELIVERED, "delivery", False),
    Transition(OrderStatus.DELIVERED, OrderStatus.COMPLETED, "delivery", False),
    Transition(
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_PENDING,
        "finance",
        True,
    ),
    Transition(OrderStatus.REFUND_PENDING, OrderStatus.REFUNDED, "finance", True),
)

ALL_KNOWN_TRANSITIONS = ACTIVE_TRANSITIONS + RESERVED_TRANSITIONS


def initial_status_for_channel(channel: str) -> str:
    try:
        return INITIAL_STATUS_BY_CHANNEL[channel]
    except KeyError as exc:
        raise InvalidOrderTransition("Unknown order creation channel.") from exc


def is_production_started(status: str) -> bool:
    return status in PRODUCTION_STARTED_STATUSES


def ensure_not_production_started_for_cancellation(status: str) -> None:
    if is_production_started(status):
        raise ProductionStartedCancellationForbidden()


def is_pre_production_cancellable(status: str) -> bool:
    return status in PRE_PRODUCTION_CANCELLABLE_STATUSES


def is_revisable_status(status: str) -> bool:
    return status in REVISABLE_ACTIVE_STATUSES


def ensure_revisable_status(status: str) -> None:
    if is_production_started(status):
        raise OrderNotRevisable(
            "Orders with production started cannot be revised."
        )
    if not is_revisable_status(status):
        raise OrderNotRevisable()


def find_transition(source: str, target: str) -> Transition | None:
    for transition in ALL_KNOWN_TRANSITIONS:
        if transition.source == source and transition.target == target:
            return transition
    return None


def validate_active_transition(source: str, target: str) -> Transition:
    transition = find_transition(source, target)
    if transition is None:
        raise InvalidOrderTransition(
            f"Transition from {source!r} to {target!r} is not allowed."
        )
    if not transition.active:
        raise TransitionNotEnabled(
            f"Transition from {source!r} to {target!r} is reserved and not enabled."
        )
    return transition


def validate_channel(channel: str) -> str:
    if channel not in OrderChannel.values:
        raise InvalidOrderTransition("Unknown order creation channel.")
    return channel
