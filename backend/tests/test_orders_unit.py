"""Unit tests for Sprint 4 Orders foundation helpers (PostgreSQL test env)."""

from __future__ import annotations

from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from apps.orders import locking, snapshots
from apps.orders.constants import (
    ACTIVE_STATUSES,
    CANCELLATION_FORBIDDEN_AFTER_PRODUCTION,
    CURRENCY_TOMAN,
    ORDER_NUMBER_REGEX,
    PRODUCTION_STARTED_STATUSES,
    REVISABLE_ACTIVE_STATUSES,
    OrderChannel,
    OrderStatus,
)
from apps.orders.errors import (
    InvalidOrderInput,
    InvalidOrderTransition,
    OrderIntegrityError,
    OrderNotRevisable,
    ProductionStartedCancellationForbidden,
    TransitionNotEnabled,
)
from apps.orders.state_machine import (
    ACTIVE_TRANSITIONS,
    ALL_KNOWN_TRANSITIONS,
    RESERVED_TRANSITIONS,
    ensure_not_production_started_for_cancellation,
    ensure_revisable_status,
    find_transition,
    initial_status_for_channel,
    is_pre_production_cancellable,
    is_production_started,
    is_revisable_status,
    validate_active_transition,
    validate_channel,
)


def test_active_transition_matrix_matches_approved_baseline():
    pairs = {(t.source, t.target) for t in ACTIVE_TRANSITIONS}
    assert pairs == {
        (OrderStatus.AWAITING_PAYMENT, OrderStatus.ON_HOLD),
        (OrderStatus.ON_HOLD, OrderStatus.AWAITING_PAYMENT),
        (OrderStatus.AWAITING_PAYMENT, OrderStatus.CANCELLATION_REQUESTED),
        (OrderStatus.ON_HOLD, OrderStatus.CANCELLATION_REQUESTED),
        (OrderStatus.CANCELLATION_REQUESTED, OrderStatus.CANCELLED),
        (OrderStatus.CANCELLATION_REQUESTED, OrderStatus.AWAITING_PAYMENT),
        (OrderStatus.CANCELLATION_REQUESTED, OrderStatus.ON_HOLD),
    }
    assert all(t.active for t in ACTIVE_TRANSITIONS)
    for transition in ACTIVE_TRANSITIONS:
        assert transition.name
        assert transition.actor_domain
        assert find_transition(transition.source, transition.target) is transition
        validated = validate_active_transition(
            transition.source, transition.target
        )
        assert validated is transition


def test_reserved_transitions_fail_closed():
    assert RESERVED_TRANSITIONS
    assert not any(t.active for t in RESERVED_TRANSITIONS)
    for transition in RESERVED_TRANSITIONS:
        with pytest.raises(TransitionNotEnabled):
            validate_active_transition(transition.source, transition.target)


def test_unknown_statuses_and_transitions_fail_closed():
    with pytest.raises(InvalidOrderTransition):
        validate_active_transition("not_a_status", OrderStatus.ON_HOLD)
    with pytest.raises(InvalidOrderTransition):
        validate_active_transition(OrderStatus.AWAITING_PAYMENT, "nope")
    with pytest.raises(InvalidOrderTransition):
        validate_active_transition(
            OrderStatus.AWAITING_PAYMENT, OrderStatus.CANCELLED
        )
    with pytest.raises(InvalidOrderTransition):
        validate_active_transition(
            OrderStatus.CANCELLED, OrderStatus.AWAITING_PAYMENT
        )
    assert find_transition("missing", "missing") is None
    assert len(ALL_KNOWN_TRANSITIONS) == len(ACTIVE_TRANSITIONS) + len(
        RESERVED_TRANSITIONS
    )


def test_initial_status_and_channel_validation():
    for channel in (
        OrderChannel.ONLINE,
        OrderChannel.IN_PERSON,
        OrderChannel.ADMIN_CREATED,
    ):
        assert initial_status_for_channel(channel) == OrderStatus.AWAITING_PAYMENT
        assert validate_channel(channel) == channel
    with pytest.raises(InvalidOrderTransition):
        initial_status_for_channel("guest")
    with pytest.raises(InvalidOrderTransition):
        validate_channel("guest")
    with pytest.raises(InvalidOrderTransition):
        validate_channel(None)


def test_status_sets_and_production_guards():
    assert ACTIVE_STATUSES == {
        OrderStatus.AWAITING_PAYMENT,
        OrderStatus.ON_HOLD,
        OrderStatus.CANCELLATION_REQUESTED,
        OrderStatus.CANCELLED,
    }
    assert PRODUCTION_STARTED_STATUSES == CANCELLATION_FORBIDDEN_AFTER_PRODUCTION
    for status in PRODUCTION_STARTED_STATUSES:
        assert is_production_started(status)
        with pytest.raises(ProductionStartedCancellationForbidden):
            ensure_not_production_started_for_cancellation(status)
        assert not is_revisable_status(status)
        with pytest.raises(OrderNotRevisable):
            ensure_revisable_status(status)
    for status in REVISABLE_ACTIVE_STATUSES:
        assert is_revisable_status(status)
        assert is_pre_production_cancellable(status)
        assert not is_production_started(status)
        ensure_revisable_status(status)
        ensure_not_production_started_for_cancellation(status)
    for status in (
        OrderStatus.CANCELLATION_REQUESTED,
        OrderStatus.CANCELLED,
    ):
        assert not is_pre_production_cancellable(status)
        assert not is_revisable_status(status)
        with pytest.raises(OrderNotRevisable):
            ensure_revisable_status(status)


def test_canonical_decimal_and_to_jsonable():
    assert snapshots.canonical_decimal(Decimal("12.5000")) == "12.5"
    assert snapshots.canonical_decimal(Decimal("10")) == "10"
    assert snapshots.canonical_decimal(Decimal("-0.00")) == "0"
    with pytest.raises(InvalidOrderInput):
        snapshots.canonical_decimal(Decimal("NaN"))
    with pytest.raises(InvalidOrderInput):
        snapshots.canonical_decimal("12")
    with pytest.raises(InvalidOrderInput):
        snapshots.canonical_decimal(Decimal("Infinity"))

    uid = uuid4()
    aware = datetime(2026, 1, 2, 3, 4, 5, tzinfo=dt_timezone.utc)
    naive = datetime(2026, 1, 2, 3, 4, 5)
    payload = {
        "decimal": Decimal("2.50"),
        "uuid": uid,
        "date": date(2026, 1, 2),
        "aware": aware,
        "naive": naive,
        "list": (Decimal("1.0"), None, True, 3, "x"),
    }
    converted = snapshots.to_jsonable(payload)
    assert converted == {
        "decimal": "2.5",
        "uuid": str(uid),
        "date": "2026-01-02",
        "aware": aware.isoformat(),
        "naive": naive.replace(tzinfo=dt_timezone.utc).isoformat(),
        "list": ["1", None, True, 3, "x"],
    }
    with pytest.raises(InvalidOrderInput):
        snapshots.to_jsonable({"bad": 1.25})
    with pytest.raises(InvalidOrderInput):
        snapshots.to_jsonable({"bad": object()})
    with pytest.raises(InvalidOrderInput):
        snapshots.to_jsonable({1: "bad-key"})


def test_canonical_json_and_hash_are_deterministic():
    first = {"b": 1, "a": [Decimal("1.50"), "x"]}
    second = {"a": ["1.5", "x"], "b": 1}
    assert snapshots.canonical_json(first) == '{"a":["1.5","x"],"b":1}'
    assert snapshots.hash_payload(first) == snapshots.hash_payload(second)
    digest = snapshots.hash_payload(first)
    assert len(digest) == 64
    snapshots.verify_hash(first, digest)
    with pytest.raises(OrderIntegrityError):
        snapshots.verify_hash(first, "not-a-hash")
    with pytest.raises(OrderIntegrityError):
        snapshots.verify_hash({"changed": True}, digest)
    with pytest.raises(InvalidOrderInput):
        snapshots.canonical_json({"x": float("nan")})


def test_bounded_changes_and_diff_projection():
    before = {
        "contact": {"receiver_name": "A", "phone": "1", "email": ""},
        "address": None,
        "fulfillment_mode": "delivery",
        "totals": {
            "subtotal_toman": 1,
            "adjustments_total_toman": 0,
            "grand_total_toman": 1,
        },
    }
    after = {
        "contact": {"receiver_name": "B", "phone": "1", "email": ""},
        "address": None,
        "fulfillment_mode": "pickup",
        "totals": {
            "subtotal_toman": 1,
            "adjustments_total_toman": 0,
            "grand_total_toman": 1,
        },
    }
    diff = snapshots.compute_revision_diff(before, after)
    assert diff["changed_sections"] == ["fulfillment_mode", "contact"]
    assert diff["changes"]["contact.receiver_name"] == {
        "before": "A",
        "after": "B",
    }
    assert diff["changes"]["fulfillment_mode"] == {
        "before": "delivery",
        "after": "pickup",
    }

    bounded = snapshots._bounded_changes(
        {"items": list(range(50))}, {"items": list(range(60))}, path="x"
    )
    assert len(bounded["x.items"]["before"]) == 20
    assert len(bounded["x.items"]["after"]) == 20

    deep = snapshots._bounded_changes(
        {"a": {"b": {"c": {"d": {"e": {"f": {"g": 1}}}}}}},
        {"a": {"b": {"c": {"d": {"e": {"f": {"g": 2}}}}}}},
    )
    assert "a.b.c.d.e.f.g" in deep

    many = snapshots._bounded_changes(
        {f"k{i}": i for i in range(150)},
        {f"k{i}": i + 1 for i in range(150)},
    )
    assert len(many) <= 100

    # Internal pricing fields and hashes are projected out of revision diffs.
    snapshot_before = {
        "source_quote": {
            "id": "q1",
            "quote_number": "Q-1",
            "snapshot_hash": "a" * 64,
            "status": "accepted",
        },
        "items": [
            {
                "line_number": 1,
                "target": {"kind": "product", "name": "N", "sku": "S"},
                "quantity": "1",
                "line_total_toman": 100,
                "rate_formula_snapshot": {"secret": "HIDDEN"},
                "internal_breakdown": {"cost": 5},
                "customer_visible_breakdown": {"components": []},
            }
        ],
        "adjustments": [
            {
                "kind": "discount",
                "label": "D",
                "amount_toman": -10,
                "snapshot": {"secret": "HIDDEN"},
                "sequence": 1,
            }
        ],
    }
    snapshot_after = {
        "source_quote": {
            "id": "q1",
            "quote_number": "Q-1",
            "snapshot_hash": "b" * 64,
            "status": "accepted",
        },
        "items": [
            {
                "line_number": 1,
                "target": {"kind": "product", "name": "N", "sku": "S"},
                "quantity": "2",
                "line_total_toman": 200,
                "rate_formula_snapshot": {"secret": "OTHER"},
                "internal_breakdown": {"cost": 9},
                "customer_visible_breakdown": {"components": []},
            }
        ],
        "adjustments": [
            {
                "kind": "discount",
                "label": "D",
                "amount_toman": -20,
                "snapshot": {"secret": "OTHER"},
                "sequence": 1,
            }
        ],
    }
    projected = snapshots.compute_revision_diff(snapshot_before, snapshot_after)
    assert "source_quote" not in projected["changed_sections"]
    assert "items" in projected["changed_sections"]
    assert "adjustments" in projected["changed_sections"]
    text = str(projected)
    assert "HIDDEN" not in text
    assert "secret" not in text
    assert "internal_breakdown" not in text
    assert "rate_formula_snapshot" not in text


def test_advisory_lock_helpers():
    key = locking.advisory_lock_key("orders:test")
    assert isinstance(key, int)
    assert key == locking.advisory_lock_key("orders:test")
    assert key != locking.advisory_lock_key("orders:other")
    with pytest.raises(ValueError):
        locking.advisory_lock_key("")
    with pytest.raises(ValueError):
        locking.advisory_lock_key(None)
    assert locking.order_scope_for_order("abc") == "orders:order:abc"
    assert locking.quote_scope_for_quote("xyz") == "orders:quote:xyz"


def test_order_number_regex_and_currency_constants():
    import re

    assert CURRENCY_TOMAN == "TOM"
    assert re.fullmatch(ORDER_NUMBER_REGEX, "ORD-" + "A" * 32)
    assert not re.fullmatch(ORDER_NUMBER_REGEX, "ORD-" + "a" * 32)
    assert not re.fullmatch(ORDER_NUMBER_REGEX, "ORD-123")
