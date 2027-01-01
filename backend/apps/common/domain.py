"""Shared validation and idempotency helpers for transactional domain services.

Money is always integer Toman; quantities and other non-money decimals are
validated with Decimal and never floats. Helpers raise the caller's typed
domain error so each app keeps a stable public error contract.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from decimal import Decimal
from decimal import InvalidOperation as DecimalInvalidOperation

from django.utils import timezone as django_timezone
from django.utils.dateparse import parse_datetime

from apps.audit.services import record_audit

BIGINT_MAX = 9_223_372_036_854_775_807
MAX_REQUEST_ID_LENGTH = 64
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)
CODE_REGEX = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"
HASH_REGEX = r"^[0-9a-f]{64}$"
QUANTITY_MAX_DIGITS = 18
QUANTITY_DECIMAL_PLACES = 3
QUANTITY_STEP = Decimal(1).scaleb(-QUANTITY_DECIMAL_PLACES)
MAX_QUANTITY = Decimal(10) ** (QUANTITY_MAX_DIGITS - QUANTITY_DECIMAL_PLACES)
_INT_RE = re.compile(r"-?[0-9]+")


def hash_payload(payload) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def iso(value):
    return value.isoformat() if value else None


def clean_request_id(value, error_cls) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise error_cls("request_id must be a string.", field="request_id")
    value = value.strip()
    if len(value) > MAX_REQUEST_ID_LENGTH:
        raise error_cls("request_id is too long.", field="request_id")
    return value


def validate_idempotency_key(key, error_cls) -> str:
    if not isinstance(key, str) or not re.fullmatch(
        IDEMPOTENCY_KEY_REGEX, key
    ):
        raise error_cls(
            "Idempotency keys must be 8-128 URL-safe characters."
        )
    return key


def clean_text(
    value,
    field: str,
    *,
    max_length: int,
    required: bool = True,
    error_cls,
) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise error_cls(f"{field} must be a string.", field=field)
    value = value.strip()
    if required and not value:
        raise error_cls(f"{field} is required.", field=field)
    if len(value) > max_length:
        raise error_cls(f"{field} is too long.", field=field)
    return value


def clean_code(
    value, field: str, *, error_cls, max_length: int = 64, regex: str = CODE_REGEX
) -> str:
    value = clean_text(
        value, field, max_length=max_length, required=True, error_cls=error_cls
    )
    if not re.fullmatch(regex, value):
        raise error_cls(
            f"{field} must be 1-{max_length} letters, digits, '.', '_' or '-'.",
            field=field,
        )
    return value


def clean_bool(value, field: str, *, error_cls) -> bool:
    if not isinstance(value, bool):
        raise error_cls(f"{field} must be a boolean.", field=field)
    return value


def _parse_int(value, field: str, error_cls) -> int:
    if value is None or value == "":
        raise error_cls(f"{field} is required.", field=field)
    if isinstance(value, bool) or isinstance(value, float):
        raise error_cls(f"{field} must be an integer.", field=field)
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not _INT_RE.fullmatch(text):
            raise error_cls(f"{field} must be an integer.", field=field)
        return int(text)
    raise error_cls(f"{field} must be an integer.", field=field)


def clean_int(
    value,
    field: str,
    *,
    error_cls,
    minimum: int = 0,
    maximum: int | None = BIGINT_MAX,
    allow_none: bool = False,
) -> int | None:
    if value is None or value == "":
        if allow_none:
            return None
        raise error_cls(f"{field} is required.", field=field)
    number = _parse_int(value, field, error_cls)
    if number < minimum:
        raise error_cls(f"{field} must be at least {minimum}.", field=field)
    if maximum is not None and number > maximum:
        raise error_cls(f"{field} is too large.", field=field)
    return number


def clean_money(
    value,
    field: str,
    *,
    error_cls,
    allow_none: bool = False,
    allow_zero: bool = False,
    minimum: int | None = None,
) -> int | None:
    if value is None or value == "":
        if allow_none:
            return None
        raise error_cls(f"{field} is required.", field=field)
    floor = minimum
    if floor is None:
        floor = 0 if allow_zero else 1
    return clean_int(
        value,
        field,
        error_cls=error_cls,
        minimum=floor,
        maximum=BIGINT_MAX,
    )


def clean_quantity(
    value,
    field: str,
    *,
    error_cls,
    allow_zero: bool = False,
    allow_none: bool = False,
) -> Decimal | None:
    if value is None or value == "":
        if allow_none:
            return None
        raise error_cls(f"{field} is required.", field=field)
    if isinstance(value, bool) or isinstance(value, float):
        raise error_cls(f"{field} must be a decimal value.", field=field)
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, (int, str)):
        try:
            number = Decimal(str(value).strip())
        except DecimalInvalidOperation as exc:
            raise error_cls(
                f"{field} must be a decimal value.", field=field
            ) from exc
    else:
        raise error_cls(f"{field} must be a decimal value.", field=field)
    if not number.is_finite():
        raise error_cls(f"{field} must be finite.", field=field)
    if allow_zero:
        if number < 0:
            raise error_cls(f"{field} must be non-negative.", field=field)
    elif number <= 0:
        raise error_cls(f"{field} must be positive.", field=field)
    if number >= MAX_QUANTITY:
        raise error_cls(f"{field} is too large.", field=field)
    try:
        quantized = number.quantize(QUANTITY_STEP)
    except DecimalInvalidOperation as exc:
        raise error_cls(
            f"{field} has too many decimal places.", field=field
        ) from exc
    if quantized != number:
        raise error_cls(
            f"{field} supports at most {QUANTITY_DECIMAL_PLACES} decimal places.",
            field=field,
        )
    return Decimal("0.000") if quantized == 0 else quantized


def clean_datetime(
    value,
    field: str,
    *,
    error_cls,
    allow_none: bool = False,
) -> datetime | None:
    if value is None or value == "":
        if allow_none:
            return None
        raise error_cls(f"{field} is required.", field=field)
    if isinstance(value, str):
        value = parse_datetime(value)
    if not isinstance(value, datetime):
        raise error_cls(f"{field} must be a datetime.", field=field)
    if django_timezone.is_naive(value):
        raise error_cls(
            f"{field} must include a timezone offset.", field=field
        )
    return value


def clean_date(
    value,
    field: str,
    *,
    error_cls,
    allow_none: bool = False,
) -> date | None:
    if value is None or value == "":
        if allow_none:
            return None
        raise error_cls(f"{field} is required.", field=field)
    if isinstance(value, datetime):
        raise error_cls(f"{field} must be a date.", field=field)
    if isinstance(value, date):
        return value
    raise error_cls(f"{field} must be a date.", field=field)


def audit(
    *,
    action: str,
    entity_type: str,
    entity_id,
    actor,
    request_id: str = "",
    reason: str = "",
    before=None,
    after=None,
    system_actor: str = "",
):
    return record_audit(
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        actor=actor,
        system_actor=system_actor,
        reason=reason,
        request_id=request_id,
        before=before or {},
        after=after or {},
    )


def require_active_actor(actor, error_cls, message="A saved authenticated actor is required."):
    if actor is None or not getattr(actor, "pk", None):
        raise error_cls(message)
    if not getattr(actor, "is_active", False):
        raise error_cls("The actor account is not active.")
    return actor


def require_staff(actor, error_cls):
    require_active_actor(actor, error_cls)
    if not getattr(actor, "is_staff", False):
        raise error_cls("A staff actor is required.")
    return actor


def require_permission(actor, permission: str, error_cls):
    require_staff(actor, error_cls)
    if not actor.has_perm(permission):
        raise error_cls(f"Missing permission: {permission}")
    return actor


def require_permissions(actor, permissions, error_cls):
    require_staff(actor, error_cls)
    for permission in permissions:
        if not actor.has_perm(permission):
            raise error_cls(f"Missing permission: {permission}")
    return actor


def get_or_not_found(model, pk, label: str, not_found_cls):
    try:
        return model.objects.get(pk=pk)
    except (ValueError, TypeError, model.DoesNotExist) as exc:
        raise not_found_cls(f"The requested {label} does not exist.") from exc


def actor_scope(actor) -> str:
    return f"user:{actor.pk}"


def run_idempotent(
    *,
    record_model,
    lock_scope: str,
    acquire_lock,
    actor,
    actor_scope_value: str,
    operation: str,
    key: str,
    request_hash: str,
    result_type: str,
    result_model,
    handler,
    response_builder,
    request_id: str = "",
    conflict_cls,
    integrity_cls,
):
    import hmac

    from django.db import transaction

    with transaction.atomic():
        acquire_lock(lock_scope)
        existing = record_model.objects.filter(
            actor_scope=actor_scope_value,
            operation=operation,
            idempotency_key=key,
        ).first()
        if existing is not None:
            if not hmac.compare_digest(existing.request_hash, request_hash):
                raise conflict_cls(
                    "The idempotency key was reused with a different request."
                )
            if existing.result_type != result_type:
                raise integrity_cls(
                    "The stored idempotency result type is invalid."
                )
            try:
                return result_model.objects.get(pk=existing.result_id)
            except (ValueError, TypeError, result_model.DoesNotExist) as exc:
                raise integrity_cls(
                    "The stored idempotency result could not be loaded."
                ) from exc
        obj = handler()
        record_model.objects.create(
            actor=actor,
            actor_scope=actor_scope_value,
            operation=operation,
            idempotency_key=key,
            request_hash=request_hash,
            result_type=result_type,
            result_id=str(obj.pk),
            response_hash=hash_payload(response_builder(obj)),
            request_id=request_id,
        )
        return obj
