"""Canonical JSON and SHA-256 helpers for immutable pricing snapshots."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal
from uuid import UUID

from django.utils import timezone

from apps.pricing.errors import InvalidPricingInput, QuoteIntegrityError
from apps.pricing.money import canonical_decimal_string


def to_jsonable(value):
    """Convert a pricing value to deterministic JSON-safe data.

    Decimals become exact canonical strings, UUIDs/dates become ISO strings,
    and binary floats are rejected rather than silently rounded.
    """

    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        raise InvalidPricingInput("Pricing snapshots must not contain floats.")
    if isinstance(value, Decimal):
        return canonical_decimal_string(value)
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
                raise InvalidPricingInput("Snapshot keys must be strings.")
            result[key] = to_jsonable(item)
        return result
    raise InvalidPricingInput(
        f"Unsupported snapshot value type: {type(value).__name__}."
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
        raise QuoteIntegrityError("Stored snapshot hash is malformed.")
    actual = hash_payload(payload)
    if not hmac.compare_digest(actual, expected_hash):
        raise QuoteIntegrityError("Stored snapshot hash does not match its payload.")
