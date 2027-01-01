"""Unit and integrity tests for Orders snapshots, selectors and API mapping."""

from __future__ import annotations

import copy
from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.orders import errors
from apps.orders.api.exceptions import (
    OrderAPIException,
    call_order_service,
    map_order_exception,
    raise_order_exception,
)
from apps.orders.api.permissions import HasOrderPermission
from apps.orders.api.serializers import _safe_visible_entries
from apps.orders.models import (
    OrderAddressSnapshot,
    OrderContactSnapshot,
    OrderRevision,
    OrderSource,
    OrderStatusHistory,
)
from apps.orders.selectors import (
    address_snapshot_for,
    contact_snapshot_for,
    current_revision_for,
    customer_order_detail_queryset,
    customer_order_queryset,
    source_for,
)
from apps.orders.snapshots import (
    _bounded_changes,
    _safe_diff_adjustment,
    _safe_diff_item,
    _safe_diff_section,
    _safe_diff_source_quote,
    canonical_decimal,
    canonical_json,
    compute_revision_diff,
    hash_payload,
    to_jsonable,
    verify_hash,
    verify_order_integrity,
    verify_order_revision_integrity,
)
from tests.orders_helpers import make_order_customer, make_order_for_customer

# --- Snapshot canonicalization, hashing and diff helpers --------------------


def test_canonical_decimal_and_to_jsonable_branches():
    assert canonical_decimal(Decimal("12.3400")) == "12.34"
    assert canonical_decimal(Decimal("-0.00")) == "0"
    assert canonical_decimal(Decimal("1000")) == "1000"
    for invalid in (1, Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
        with pytest.raises(errors.InvalidOrderInput):
            canonical_decimal(invalid)

    identifier = uuid4()
    naive = datetime(2026, 1, 2, 3, 4, 5)
    aware = datetime(2026, 1, 2, 3, 4, 5, tzinfo=dt_timezone.utc)
    assert to_jsonable(None) is None
    assert to_jsonable(True) is True
    assert to_jsonable(7) == 7
    assert to_jsonable("x") == "x"
    assert to_jsonable(Decimal("1.500")) == "1.5"
    assert to_jsonable(identifier) == str(identifier)
    assert to_jsonable(naive) == "2026-01-02T03:04:05+00:00"
    assert to_jsonable(aware) == "2026-01-02T03:04:05+00:00"
    assert to_jsonable(date(2026, 1, 2)) == "2026-01-02"
    assert to_jsonable((Decimal("2.0"), [1, "a"])) == ["2", [1, "a"]]
    assert to_jsonable({"b": 1, "a": 2}) == {"b": 1, "a": 2}

    with pytest.raises(errors.InvalidOrderInput):
        to_jsonable(1.5)
    with pytest.raises(errors.InvalidOrderInput):
        to_jsonable({1: "value"})
    with pytest.raises(errors.InvalidOrderInput):
        to_jsonable(object())


def test_canonical_json_hash_and_verify_hash_branches():
    first = canonical_json({"b": 1, "a": Decimal("2.50")})
    second = canonical_json({"a": Decimal("2.5"), "b": 1})
    assert first == second == '{"a":"2.5","b":1}'
    digest = hash_payload({"a": 1})
    assert len(digest) == 64
    verify_hash({"a": 1}, digest)

    with pytest.raises(errors.OrderIntegrityError):
        verify_hash({"a": 1}, "short")
    with pytest.raises(errors.OrderIntegrityError):
        verify_hash({"a": 1}, 123)
    with pytest.raises(errors.OrderIntegrityError):
        verify_hash({"a": 2}, digest)


def test_bounded_changes_depth_truncation_and_type_changes():
    nested_before = {"a": {"b": {"c": {"d": {"e": {"f": {"g": 1}}}}}}}
    nested_after = {"a": {"b": {"c": {"d": {"e": {"f": {"g": 2}}}}}}}
    depth_diff = _bounded_changes(nested_before, nested_after)
    assert list(depth_diff.values())[0] == {"before": "…", "after": "…"}

    assert _bounded_changes(1, "1") == {"$": {"before": 1, "after": "1"}}
    assert _bounded_changes({"a": 1}, {"b": 2}) == {
        "a": {"before": 1, "after": None},
        "b": {"before": None, "after": 2},
    }
    assert _bounded_changes([1, 2], [1, 2]) == {}
    long_before = list(range(30))
    long_after = list(range(1, 31))
    assert _bounded_changes(long_before, long_after) == {
        "$": {"before": long_before[:20], "after": long_after[:20]}
    }
    many_before = {f"k{index}": 0 for index in range(130)}
    many_after = {f"k{index}": 1 for index in range(130)}
    assert len(_bounded_changes(many_before, many_after)) == 100
    assert _bounded_changes("same", "same") == {}


def test_safe_diff_projection_and_compute_revision_diff_branches():
    assert _safe_diff_item("raw") == "raw"
    assert _safe_diff_item(
        {
            "line_number": 1,
            "target": {
                "kind": "product",
                "name": "Synthetic",
                "sku": "SKU-1",
                "internal_rule_id": "secret",
                "formula_snapshot": {"secret": True},
            },
            "quantity": "2",
            "attributes": {"size": "A4"},
            "line_total_toman": 1000,
            "internal_breakdown": {"secret": True},
        }
    ) == {
        "line_number": 1,
        "target": {"kind": "product", "name": "Synthetic", "sku": "SKU-1"},
        "quantity": "2",
        "selected_production_method_id": None,
        "attributes": {"size": "A4"},
        "line_total_toman": 1000,
    }
    assert _safe_diff_item(
        {"line_number": 2, "target": "raw-target", "quantity": "1"}
    )["target"] == "raw-target"
    assert _safe_diff_adjustment("raw") == "raw"
    assert _safe_diff_adjustment(
        {
            "line_number": 1,
            "kind": "discount",
            "label": "Synthetic",
            "amount_toman": -100,
            "sequence": 1,
            "internal_note": "secret",
        }
    ) == {
        "line_number": 1,
        "kind": "discount",
        "label": "Synthetic",
        "amount_toman": -100,
        "sequence": 1,
    }
    assert _safe_diff_source_quote("raw") == "raw"
    assert _safe_diff_source_quote(
        {"id": "q", "quote_number": "Q-1", "snapshot_hash": "secret"}
    ) == {"id": "q", "quote_number": "Q-1"}
    assert _safe_diff_section("items", "not-a-list") == "not-a-list"
    assert _safe_diff_section("adjustments", "not-a-list") == "not-a-list"

    assert compute_revision_diff(None, None) == {
        "changed_sections": [],
        "changes": {},
    }
    diff = compute_revision_diff(
        {
            "source_quote": {"id": "q1", "snapshot_hash": "secret-1"},
            "items": [
                {
                    "line_number": 1,
                    "target": {"kind": "product", "name": "A", "internal": "x"},
                    "quantity": "1",
                    "line_total_toman": 1000,
                    "internal_breakdown": {"secret": 1},
                }
            ],
        },
        {
            "source_quote": {"id": "q2", "snapshot_hash": "secret-2"},
            "items": [
                {
                    "line_number": 1,
                    "target": {"kind": "product", "name": "B", "internal": "y"},
                    "quantity": "2",
                    "line_total_toman": 2000,
                    "internal_breakdown": {"secret": 2},
                }
            ],
        },
    )
    assert diff["changed_sections"] == ["source_quote", "items"]
    serialized = str(diff)
    assert "secret" not in serialized
    assert "internal_breakdown" not in serialized
    assert "source_quote.id" in diff["changes"]
    assert "items" in diff["changes"]


def _valid_revision_fixture(*, revision_number=1, revision_type="initial", with_quote=True):
    quote_id = uuid4()
    order = SimpleNamespace(
        order_number=f"ORD-{uuid4().hex.upper()}",
        customer_id=uuid4(),
        currency="TOM",
        subtotal_toman=900,
        adjustments_total_toman=-100,
        grand_total_toman=800,
        current_revision_number=revision_number,
    )
    quote_snapshot = {
        "quote": {
            "subtotal_toman": 900,
            "adjustments_total_toman": -100,
            "grand_total_toman": 800,
        },
        "items": [{"line_number": 1, "target": {"kind": "product", "name": "X"}}],
        "adjustments": [{"kind": "discount", "amount_toman": -100}],
    }
    snapshot = {
        "revision_number": revision_number,
        "fulfillment_mode": "delivery",
        "totals": {
            "subtotal_toman": 900,
            "adjustments_total_toman": -100,
            "grand_total_toman": 800,
        },
        "source_quote": {
            "id": str(quote_id),
            "snapshot_hash": hash_payload(quote_snapshot),
        },
        "quote_snapshot": quote_snapshot,
        "items": copy.deepcopy(quote_snapshot["items"]),
        "adjustments": copy.deepcopy(quote_snapshot["adjustments"]),
        "order": {
            "order_number": order.order_number,
            "customer_id": str(order.customer_id),
            "currency": "TOM",
        },
    }
    revision = SimpleNamespace(
        snapshot=snapshot,
        snapshot_hash=hash_payload(snapshot),
        revision_number=revision_number,
        fulfillment_mode="delivery",
        revision_type=revision_type,
        source_quote_id=quote_id if with_quote else None,
        order=order,
    )
    return revision


def _rehash(revision):
    revision.snapshot_hash = hash_payload(revision.snapshot)
    return revision


def test_verify_revision_integrity_accepts_valid_initial_and_priced_revisions():
    initial = _valid_revision_fixture()
    assert verify_order_revision_integrity(initial) == {
        "subtotal_toman": 900,
        "adjustments_total_toman": -100,
        "grand_total_toman": 800,
    }
    priced = _valid_revision_fixture(revision_number=2, revision_type="priced")
    assert verify_order_revision_integrity(priced)["grand_total_toman"] == 800
    metadata = _valid_revision_fixture(
        revision_number=2, revision_type="metadata", with_quote=False
    )
    assert verify_order_revision_integrity(metadata)["grand_total_toman"] == 800


def test_verify_revision_integrity_rejects_snapshot_and_header_tampering():
    base = _valid_revision_fixture()
    cases = []

    revision = copy.deepcopy(base)
    revision.snapshot = {}
    revision.snapshot_hash = hash_payload({})
    cases.append((revision, "snapshot is missing"))

    revision = copy.deepcopy(base)
    revision.snapshot["revision_number"] = 99
    cases.append((_rehash(revision), "Revision number does not match"))

    revision = copy.deepcopy(base)
    revision.fulfillment_mode = "drone"
    cases.append((revision, "fulfillment mode is invalid"))

    revision = copy.deepcopy(base)
    revision.fulfillment_mode = "pickup"
    cases.append((revision, "does not match its snapshot"))

    revision = copy.deepcopy(base)
    revision.revision_type = "metadata"
    cases.append((revision, "Revision 1 must be an initial priced revision"))

    revision = _valid_revision_fixture(revision_number=2, revision_type="metadata")
    cases.append((revision, "metadata revision must not carry a source quote"))

    revision = _valid_revision_fixture(
        revision_number=2, revision_type="priced", with_quote=False
    )
    cases.append((revision, "priced revision requires a source quote"))

    revision = _valid_revision_fixture(
        revision_number=2, revision_type="unknown", with_quote=False
    )
    cases.append((revision, "revision type is invalid"))

    revision = copy.deepcopy(base)
    revision.snapshot["totals"] = "bad"
    cases.append((_rehash(revision), "totals are missing"))

    revision = copy.deepcopy(base)
    revision.snapshot["totals"]["subtotal_toman"] = True
    cases.append((_rehash(revision), "must be integer Toman"))

    revision = copy.deepcopy(base)
    revision.snapshot["totals"] = {
        "subtotal_toman": -1,
        "adjustments_total_toman": -1,
        "grand_total_toman": -2,
    }
    cases.append((_rehash(revision), "non-negative integer Toman"))

    revision = copy.deepcopy(base)
    revision.snapshot["totals"]["grand_total_toman"] = 999
    cases.append((_rehash(revision), "total invariant is broken"))

    revision = copy.deepcopy(base)
    revision.snapshot["source_quote"] = {}
    cases.append((_rehash(revision), "source quote metadata"))

    revision = copy.deepcopy(base)
    revision.snapshot["quote_snapshot"] = {}
    cases.append((_rehash(revision), "quote snapshot is missing"))

    revision = copy.deepcopy(base)
    revision.snapshot["source_quote"]["snapshot_hash"] = "0" * 64
    cases.append((_rehash(revision), "quote snapshot hash does not match"))

    revision = copy.deepcopy(base)
    revision.snapshot["quote_snapshot"]["quote"] = "bad"
    revision.snapshot["source_quote"]["snapshot_hash"] = hash_payload(
        revision.snapshot["quote_snapshot"]
    )
    cases.append((_rehash(revision), "quote snapshot header is missing"))

    revision = copy.deepcopy(base)
    revision.snapshot["quote_snapshot"]["quote"]["grand_total_toman"] = 1
    revision.snapshot["source_quote"]["snapshot_hash"] = hash_payload(
        revision.snapshot["quote_snapshot"]
    )
    cases.append((_rehash(revision), "totals do not match"))

    revision = copy.deepcopy(base)
    revision.snapshot["items"] = []
    cases.append((_rehash(revision), "items do not match"))

    revision = copy.deepcopy(base)
    revision.snapshot["adjustments"] = []
    cases.append((_rehash(revision), "adjustments do not match"))

    revision = copy.deepcopy(base)
    revision.snapshot["order"] = "bad"
    cases.append((_rehash(revision), "order metadata is missing"))

    revision = copy.deepcopy(base)
    revision.snapshot["order"]["order_number"] = "ORD-OTHER"
    cases.append((_rehash(revision), "order number does not match"))

    revision = copy.deepcopy(base)
    revision.snapshot["order"]["customer_id"] = str(uuid4())
    cases.append((_rehash(revision), "customer does not match"))

    revision = copy.deepcopy(base)
    revision.snapshot["order"]["currency"] = "USD"
    cases.append((_rehash(revision), "currency does not match"))

    revision = copy.deepcopy(base)
    revision.order.subtotal_toman = 1
    cases.append((revision, "subtotal does not match"))

    revision = copy.deepcopy(base)
    revision.order.adjustments_total_toman = 0
    cases.append((revision, "adjustments total does not match"))

    revision = copy.deepcopy(base)
    revision.order.grand_total_toman = 1
    cases.append((revision, "grand total does not match"))

    for revision, message in cases:
        with pytest.raises(errors.OrderIntegrityError, match=message):
            verify_order_revision_integrity(revision)


# --- Aggregate integrity verification --------------------------------------


@pytest.mark.django_db
def test_verify_order_integrity_rejects_aggregate_and_history_tampering():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    verify_order_integrity(order)

    tampered = copy.copy(order)
    tampered.currency = "USD"
    with pytest.raises(errors.OrderIntegrityError, match="currency"):
        verify_order_integrity(tampered)

    tampered = copy.copy(order)
    tampered.subtotal_toman = True
    with pytest.raises(errors.OrderIntegrityError, match="integer Toman"):
        verify_order_integrity(tampered)

    tampered = copy.copy(order)
    tampered.grand_total_toman = -1
    with pytest.raises(errors.OrderIntegrityError, match="non-negative"):
        verify_order_integrity(tampered)

    tampered = copy.copy(order)
    tampered.grand_total_toman = 1
    with pytest.raises(errors.OrderIntegrityError, match="total invariant"):
        verify_order_integrity(tampered)

    tampered = copy.copy(order)
    tampered.current_revision_number = 0
    with pytest.raises(errors.OrderIntegrityError, match="current revision"):
        verify_order_integrity(tampered)

    tampered = copy.copy(order)
    tampered.current_revision_number = 99
    with pytest.raises(errors.OrderIntegrityError, match="revision record is missing"):
        verify_order_integrity(tampered)

    tampered = copy.copy(order)
    tampered.status = "on_hold"
    with pytest.raises(errors.OrderIntegrityError, match="latest status history"):
        verify_order_integrity(tampered)


@pytest.mark.django_db
def test_verify_order_integrity_rejects_missing_related_records(monkeypatch):
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)

    fake = mock.MagicMock()
    fake.filter.return_value.exists.return_value = False
    monkeypatch.setattr(OrderContactSnapshot, "objects", fake)
    with pytest.raises(errors.OrderIntegrityError, match="contact snapshot"):
        verify_order_integrity(order)
    monkeypatch.undo()

    fake = mock.MagicMock()
    fake.filter.return_value.exists.return_value = False
    monkeypatch.setattr(OrderAddressSnapshot, "objects", fake)
    with pytest.raises(errors.OrderIntegrityError, match="address snapshot"):
        verify_order_integrity(order)
    monkeypatch.undo()

    fake = mock.MagicMock()
    fake.filter.return_value.first.return_value = None
    monkeypatch.setattr(OrderSource, "objects", fake)
    with pytest.raises(errors.OrderIntegrityError, match="source record is missing"):
        verify_order_integrity(order)
    monkeypatch.undo()

    revision = OrderRevision.objects.get(order=order, revision_number=1)
    fake = mock.MagicMock()
    fake.select_related.return_value.get.return_value = revision
    fake.filter.return_value.first.return_value = SimpleNamespace(
        source_quote_id=uuid4()
    )
    monkeypatch.setattr(OrderRevision, "objects", fake)
    with pytest.raises(errors.OrderIntegrityError, match="source quote does not match"):
        verify_order_integrity(order)
    monkeypatch.undo()

    fake = mock.MagicMock()
    fake.filter.return_value.order_by.return_value.first.return_value = None
    monkeypatch.setattr(OrderStatusHistory, "objects", fake)
    with pytest.raises(errors.OrderIntegrityError, match="latest status history"):
        verify_order_integrity(order)


# --- Selectors --------------------------------------------------------------


@pytest.mark.django_db
def test_selector_helpers_cover_prefetched_fallbacks_and_missing_relations():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    revision = OrderRevision.objects.get(order=order, revision_number=1)

    order_with_summaries = copy.copy(order)
    order_with_summaries.revision_summaries = [revision]
    assert current_revision_for(order_with_summaries) == revision
    order_with_summaries.current_revision_number = 2
    assert current_revision_for(order_with_summaries) is None

    order_with_prefetch = copy.copy(order)
    order_with_prefetch._prefetched_objects_cache = {"revisions": [revision]}
    assert current_revision_for(order_with_prefetch) == revision
    order_with_prefetch.current_revision_number = 2
    assert current_revision_for(order_with_prefetch) is None

    fallback = copy.copy(order)
    fallback._prefetched_objects_cache = {}
    assert current_revision_for(fallback).pk == revision.pk

    assert source_for(order) is not None

    class NoSource:
        @property
        def source(self):
            raise OrderSource.DoesNotExist

    assert source_for(NoSource()) is None
    assert contact_snapshot_for(None) is None
    assert address_snapshot_for(None) is None
    assert contact_snapshot_for(revision) is not None
    assert address_snapshot_for(revision) is not None

    class NoContact:
        @property
        def contact_snapshot(self):
            raise OrderContactSnapshot.DoesNotExist

    class NoAddress:
        @property
        def address_snapshot(self):
            raise OrderAddressSnapshot.DoesNotExist

    assert contact_snapshot_for(NoContact()) is None
    assert address_snapshot_for(NoAddress()) is None

    assert list(customer_order_queryset(None)) == []
    assert list(customer_order_queryset(SimpleNamespace(pk=None))) == []
    assert list(customer_order_detail_queryset(None)) == []
    assert list(customer_order_detail_queryset(SimpleNamespace(pk=None))) == []


# --- Permissions and API exception mapping ---------------------------------


def test_has_order_permission_requires_staff_and_exact_codenames():
    permission = HasOrderPermission()

    def request_for(user):
        return SimpleNamespace(user=user, method="GET")

    anonymous = SimpleNamespace(
        is_authenticated=False, is_active=True, is_staff=False
    )
    assert permission.has_permission(request_for(anonymous), SimpleNamespace()) is False

    customer = SimpleNamespace(
        is_authenticated=True, is_active=True, is_staff=False
    )
    assert permission.has_permission(request_for(customer), SimpleNamespace()) is False

    def staff(granted):
        return SimpleNamespace(
            is_authenticated=True,
            is_active=True,
            is_staff=True,
            has_perm=lambda codename: codename in granted,
        )

    view_without_requirement = SimpleNamespace()
    assert (
        permission.has_permission(
            request_for(staff({"orders.view_order"})), view_without_requirement
        )
        is False
    )
    blank_requirement = SimpleNamespace(required_order_permission="")
    assert (
        permission.has_permission(
            request_for(staff({"orders.view_order"})), blank_requirement
        )
        is False
    )

    view = SimpleNamespace(required_order_permission="orders.view_order")
    assert permission.has_permission(
        request_for(staff({"orders.view_order"})), view
    )
    assert not permission.has_permission(
        request_for(staff({"orders.revise_order"})), view
    )

    tuple_view = SimpleNamespace(
        required_order_permission=(
            "orders.view_order",
            "orders.revise_order",
        )
    )
    assert permission.has_permission(
        request_for(staff({"orders.view_order", "orders.revise_order"})),
        tuple_view,
    )
    assert not permission.has_permission(
        request_for(staff({"orders.view_order"})), tuple_view
    )


def test_order_exception_mapping_and_service_wrapper():
    assert map_order_exception(ValueError("other")) is None

    mapped = map_order_exception(errors.OrderPermissionDenied())
    assert mapped.status_code == 403
    assert mapped.default_code == "order_permission_denied"

    mapped = map_order_exception(errors.OrderNotFound())
    assert mapped.status_code == 404
    assert mapped.default_code == "order_not_found"

    mapped = map_order_exception(errors.QuoteNotFound())
    assert mapped.status_code == 404
    assert mapped.default_code == "quote_not_found"

    mapped = map_order_exception(errors.InvalidIdempotencyKey())
    assert mapped.status_code == 400
    assert mapped.default_code == "invalid_idempotency_key"

    mapped = map_order_exception(
        errors.InvalidOrderInput("Bad reason.", field="reason")
    )
    assert mapped.status_code == 400
    assert mapped.default_code == "invalid_order_input"
    assert mapped.detail == {"reason": ["Bad reason."]}

    mapped = map_order_exception(errors.OrderIntegrityError())
    assert mapped.status_code == 409
    assert mapped.default_code == "order_integrity_error"
    assert "integrity" in str(mapped.detail)

    mapped = map_order_exception(errors.OrderConflict("Conflict."))
    assert mapped.status_code == 409
    assert mapped.default_code == "order_conflict"
    assert mapped.detail == "Conflict."

    class UnknownOrderError(errors.OrderError):
        code = "unknown_order_error"

    mapped = map_order_exception(UnknownOrderError())
    assert mapped.status_code == 409
    assert mapped.default_code == "order_error"
    assert mapped.detail == "The order operation could not be completed."

    with pytest.raises(ValueError):
        raise_order_exception(ValueError("other"))
    with pytest.raises(OrderAPIException) as caught:
        raise_order_exception(errors.OrderConflict("Conflict."))
    assert caught.value.default_code == "order_conflict"

    assert call_order_service(lambda value: value + 1, 1) == 2
    with pytest.raises(OrderAPIException):
        call_order_service(
            lambda: (_ for _ in ()).throw(errors.OrderConflict("Conflict."))
        )
    with pytest.raises(ValueError):
        call_order_service(
            lambda: (_ for _ in ()).throw(ValueError("other"))
        )


def test_safe_visible_entries_filters_untrusted_shapes():
    assert _safe_visible_entries("not-a-list") == []
    assert _safe_visible_entries(None) == []
    assert _safe_visible_entries(
        [
            "raw",
            {"label": "Valid", "amount_toman": 1000},
            {"label": "Negative", "amount_toman": -50},
            {"label": "Bool", "amount_toman": True},
            {"label": 123, "amount_toman": 10},
            {"label": "Missing"},
        ]
    ) == [
        {"label": "Valid", "amount_toman": 1000},
        {"label": "Negative", "amount_toman": -50},
    ]
