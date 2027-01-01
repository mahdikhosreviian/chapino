"""Canonical order snapshot, hashing and revision-diff helpers."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal
from uuid import UUID

from django.utils import timezone

from .errors import InvalidOrderInput, OrderIntegrityError


def canonical_decimal(value: Decimal) -> str:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise InvalidOrderInput("A finite decimal value is required.")
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def to_jsonable(value):
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        raise InvalidOrderInput("Order snapshots must not contain floats.")
    if isinstance(value, Decimal):
        return canonical_decimal(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        if timezone.is_naive(value):
            value = timezone.make_aware(value, dt_timezone.utc)
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise InvalidOrderInput("Snapshot keys must be strings.")
            result[key] = to_jsonable(item)
        return result
    raise InvalidOrderInput(
        f"Unsupported order snapshot value type: {type(value).__name__}."
    )


def canonical_json(payload) -> str:
    return json.dumps(
        to_jsonable(payload),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def hash_payload(payload) -> str:
    return hashlib.sha256(canonical_json(payload).encode("ascii")).hexdigest()


def verify_hash(payload, expected_hash: str) -> None:
    if not isinstance(expected_hash, str) or len(expected_hash) != 64:
        raise OrderIntegrityError("Stored order snapshot hash is malformed.")
    if hash_payload(payload) != expected_hash:
        raise OrderIntegrityError(
            "Stored order snapshot hash does not match its payload."
        )


def verify_order_revision_integrity(revision) -> dict:
    if not isinstance(revision.snapshot, dict) or not revision.snapshot:
        raise OrderIntegrityError("The order revision snapshot is missing.")
    verify_hash(revision.snapshot, revision.snapshot_hash)
    if revision.snapshot.get("revision_number") != revision.revision_number:
        raise OrderIntegrityError("Revision number does not match its snapshot.")
    if revision.fulfillment_mode not in {"delivery", "pickup"}:
        raise OrderIntegrityError("The order revision fulfillment mode is invalid.")
    if revision.snapshot.get("fulfillment_mode") != revision.fulfillment_mode:
        raise OrderIntegrityError(
            "Revision fulfillment mode does not match its snapshot."
        )
    if revision.revision_number == 1:
        if revision.revision_type != "initial" or revision.source_quote_id is None:
            raise OrderIntegrityError("Revision 1 must be an initial priced revision.")
    elif revision.revision_type == "metadata":
        if revision.source_quote_id is not None:
            raise OrderIntegrityError("A metadata revision must not carry a source quote.")
    elif revision.revision_type == "priced":
        if revision.source_quote_id is None:
            raise OrderIntegrityError("A priced revision requires a source quote.")
    else:
        raise OrderIntegrityError("The order revision type is invalid.")

    totals = revision.snapshot.get("totals")
    if not isinstance(totals, dict):
        raise OrderIntegrityError("Revision totals are missing from the snapshot.")
    amounts = {}
    for key in (
        "subtotal_toman",
        "adjustments_total_toman",
        "grand_total_toman",
    ):
        value = totals.get(key)
        if not isinstance(value, int) or isinstance(value, bool):
            raise OrderIntegrityError(
                "Revision totals must be integer Toman."
            )
        amounts[key] = value
    if amounts["subtotal_toman"] < 0 or amounts["grand_total_toman"] < 0:
        raise OrderIntegrityError(
            "Revision payable amounts must be non-negative integer Toman."
        )
    if (
        amounts["subtotal_toman"] + amounts["adjustments_total_toman"]
        != amounts["grand_total_toman"]
    ):
        raise OrderIntegrityError("Revision total invariant is broken.")

    if revision.source_quote_id is not None:
        source_section = revision.snapshot.get("source_quote")
        if (
            not isinstance(source_section, dict)
            or source_section.get("id") != str(revision.source_quote_id)
        ):
            raise OrderIntegrityError(
                "Revision source quote metadata is missing or mismatched."
            )
        quote_snapshot = revision.snapshot.get("quote_snapshot")
        if not isinstance(quote_snapshot, dict) or not quote_snapshot:
            raise OrderIntegrityError(
                "Revision quote snapshot is missing."
            )
        if hash_payload(quote_snapshot) != source_section.get("snapshot_hash"):
            raise OrderIntegrityError(
                "Revision quote snapshot hash does not match its source metadata."
            )
        quote_header = quote_snapshot.get("quote")
        if not isinstance(quote_header, dict):
            raise OrderIntegrityError("Revision quote snapshot header is missing.")
        for key, value in amounts.items():
            if quote_header.get(key) != value:
                raise OrderIntegrityError(
                    "Revision totals do not match the copied quote snapshot."
                )
        if revision.snapshot.get("items") != quote_snapshot.get("items"):
            raise OrderIntegrityError(
                "Revision items do not match the copied quote snapshot."
            )
        if revision.snapshot.get("adjustments") != quote_snapshot.get(
            "adjustments"
        ):
            raise OrderIntegrityError(
                "Revision adjustments do not match the copied quote snapshot."
            )

    order = revision.order
    order_section = revision.snapshot.get("order")
    if not isinstance(order_section, dict):
        raise OrderIntegrityError("Revision order metadata is missing.")
    if order_section.get("order_number") != order.order_number:
        raise OrderIntegrityError("Revision order number does not match the order.")
    if order_section.get("customer_id") != str(order.customer_id):
        raise OrderIntegrityError("Revision customer does not match the order.")
    if order_section.get("currency") != order.currency:
        raise OrderIntegrityError("Revision currency does not match the order.")

    if revision.revision_number == order.current_revision_number:
        if amounts["subtotal_toman"] != order.subtotal_toman:
            raise OrderIntegrityError("Revision subtotal does not match the order.")
        if amounts["adjustments_total_toman"] != order.adjustments_total_toman:
            raise OrderIntegrityError(
                "Revision adjustments total does not match the order."
            )
        if amounts["grand_total_toman"] != order.grand_total_toman:
            raise OrderIntegrityError(
                "Revision grand total does not match the order."
            )
    return amounts


def verify_order_integrity(order):
    """Verify the current order aggregate, revision, snapshots and history.

    Historical revisions are not compared to the current order totals because
    priced revisions intentionally change the aggregate totals while preserving
    prior revision snapshots.
    """

    from .models import (
        OrderAddressSnapshot,
        OrderContactSnapshot,
        OrderRevision,
        OrderSource,
        OrderStatusHistory,
    )

    if order.currency != "TOM":
        raise OrderIntegrityError("The order currency must be TOM.")
    for field in (
        "subtotal_toman",
        "adjustments_total_toman",
        "grand_total_toman",
    ):
        value = getattr(order, field)
        if not isinstance(value, int) or isinstance(value, bool):
            raise OrderIntegrityError("Order totals must be integer Toman.")
    if order.subtotal_toman < 0 or order.grand_total_toman < 0:
        raise OrderIntegrityError(
            "Order payable amounts must be non-negative integer Toman."
        )
    if (
        order.subtotal_toman + order.adjustments_total_toman
        != order.grand_total_toman
    ):
        raise OrderIntegrityError("The order total invariant is broken.")
    if (
        not isinstance(order.current_revision_number, int)
        or isinstance(order.current_revision_number, bool)
        or order.current_revision_number < 1
    ):
        raise OrderIntegrityError("The order current revision is invalid.")

    try:
        revision = OrderRevision.objects.select_related("order").get(
            order_id=order.pk,
            revision_number=order.current_revision_number,
        )
    except OrderRevision.DoesNotExist as exc:
        raise OrderIntegrityError(
            "The order current revision record is missing."
        ) from exc
    verify_order_revision_integrity(revision)

    if not OrderContactSnapshot.objects.filter(revision_id=revision.pk).exists():
        raise OrderIntegrityError("The order revision contact snapshot is missing.")
    if revision.fulfillment_mode == "delivery" and not (
        OrderAddressSnapshot.objects.filter(revision_id=revision.pk).exists()
    ):
        raise OrderIntegrityError("The delivery order address snapshot is missing.")

    source = OrderSource.objects.filter(order_id=order.pk).first()
    if source is None:
        raise OrderIntegrityError("The order source record is missing.")
    initial = OrderRevision.objects.filter(
        order_id=order.pk, revision_number=1
    ).first()
    if initial is None or initial.source_quote_id != source.quote_id:
        raise OrderIntegrityError(
            "The order source quote does not match revision 1."
        )

    latest_history = (
        OrderStatusHistory.objects.filter(order_id=order.pk)
        .order_by("-sequence")
        .first()
    )
    if latest_history is None or latest_history.to_status != order.status:
        raise OrderIntegrityError(
            "The order status does not match its latest status history."
        )
    return revision


def _bounded_changes(before, after, *, path="", depth=0):
    """Return deterministic changed leaves, bounded in size."""
    if depth > 6:
        return {path or "$": {"before": "…", "after": "…"}}
    if type(before) is not type(after):
        return {path or "$": {"before": before, "after": after}}
    if isinstance(before, dict):
        changes = {}
        for key in sorted(set(before) | set(after)):
            child = f"{path}.{key}" if path else key
            if key not in before:
                changes[child] = {"before": None, "after": after[key]}
            elif key not in after:
                changes[child] = {"before": before[key], "after": None}
            else:
                changes.update(
                    _bounded_changes(
                        before[key], after[key], path=child, depth=depth + 1
                    )
                )
            if len(changes) >= 100:
                break
        return changes
    if isinstance(before, list):
        if before == after:
            return {}
        return {path or "$": {"before": before[:20], "after": after[:20]}}
    if before != after:
        return {path or "$": {"before": before, "after": after}}
    return {}


def _safe_diff_item(item):
    if not isinstance(item, dict):
        return item
    target = item.get("target")
    if isinstance(target, dict):
        target = {
            key: target.get(key)
            for key in ("kind", "name", "sku", "label", "code")
            if key in target
        }
    return {
        "line_number": item.get("line_number"),
        "target": target,
        "quantity": item.get("quantity"),
        "selected_production_method_id": item.get(
            "selected_production_method_id"
        ),
        "attributes": item.get("attributes"),
        "line_total_toman": item.get("line_total_toman"),
    }


def _safe_diff_adjustment(adjustment):
    if not isinstance(adjustment, dict):
        return adjustment
    return {
        key: adjustment.get(key)
        for key in (
            "line_number",
            "kind",
            "label",
            "amount_toman",
            "sequence",
        )
        if key in adjustment
    }


def _safe_diff_source_quote(section):
    if not isinstance(section, dict):
        return section
    return {
        key: section.get(key)
        for key in (
            "id",
            "quote_number",
            "status",
            "accepted_by_id",
            "accepted_at",
            "valid_from",
            "valid_until",
            "pricing_policy_version",
            "rounding_policy",
        )
        if key in section
    }


def _safe_diff_section(section, value):
    """Project stored snapshots to safe, non-internal diff data.

    Pricing rule internals, formula/component snapshots and snapshot hashes are
    deliberately excluded so staff with ``orders.view_order`` cannot read
    internal pricing details through a revision diff.
    """

    if section == "items" and isinstance(value, list):
        return [_safe_diff_item(item) for item in value]
    if section == "adjustments" and isinstance(value, list):
        return [_safe_diff_adjustment(item) for item in value]
    if section == "source_quote":
        return _safe_diff_source_quote(value)
    return value


def compute_revision_diff(previous_snapshot, new_snapshot) -> dict:
    """Server-computed bounded diff between two immutable snapshots."""
    sections = (
        "source_quote",
        "order",
        "totals",
        "fulfillment_mode",
        "contact",
        "address",
        "items",
        "adjustments",
    )
    changed_sections = []
    changes = {}
    for section in sections:
        before = _safe_diff_section(
            section, (previous_snapshot or {}).get(section)
        )
        after = _safe_diff_section(
            section, (new_snapshot or {}).get(section)
        )
        if before != after:
            changed_sections.append(section)
            section_diff = _bounded_changes(
                before, after, path=section, depth=0
            )
            if section_diff:
                changes.update(section_diff)
    return {
        "changed_sections": changed_sections,
        "changes": changes,
    }
