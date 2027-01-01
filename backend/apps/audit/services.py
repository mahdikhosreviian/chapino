"""Synchronous append-only audit, security-event and data-access services.

Callers must invoke these inside the same ``transaction.atomic`` block as the
sensitive action so success/failure commits or rolls back together. For
authentication failure flows the caller invokes a safe wrapper that never
replaces the original authentication error.
"""

from __future__ import annotations

import json
import logging
from decimal import Decimal
from decimal import InvalidOperation as DecimalInvalidOperation

from apps.audit.errors import InvalidAuditPayload
from apps.audit.models import AuditLog, DataAccessLog, SecurityEvent

logger = logging.getLogger("chapino.audit")

MAX_PAYLOAD_DEPTH = 8
MAX_PAYLOAD_ITEMS = 500
MAX_PAYLOAD_BYTES = 32_768
MAX_STRING_LENGTH = 4096
MAX_KEY_LENGTH = 128
MAX_DECIMAL_TEXT_LENGTH = 64
MAX_IDENTIFIER_LENGTH = 128
MAX_PATH_LENGTH = 255
FORBIDDEN_KEY_PARTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "authorization",
    "api_key",
    "apikey",
    "card",
    "cvv",
    "otp",
)
_REQUIRED_TEXT_FIELDS = {
    "action": 100,
    "entity_type": 100,
    "entity_id": 128,
    "system_actor": 100,
    "request_id": 64,
}


def _canonical_decimal(value: Decimal) -> str:
    if not value.is_finite():
        raise InvalidAuditPayload("Audit payload decimals must be finite.")
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def _sanitize_key(key) -> str:
    if not isinstance(key, str) or not key or len(key) > MAX_KEY_LENGTH:
        raise InvalidAuditPayload("Audit payload keys must be bounded strings.")
    lowered = key.lower()
    if any(part in lowered for part in FORBIDDEN_KEY_PARTS):
        raise InvalidAuditPayload("Audit payload contains a forbidden key.")
    return key


def sanitize_payload(value, *, depth: int = 0, counter: list[int] | None = None):
    """Return a JSON-safe payload without floats or sensitive keys."""

    if counter is None:
        counter = [0]
    if depth > MAX_PAYLOAD_DEPTH:
        raise InvalidAuditPayload("Audit payload is too deeply nested.")
    counter[0] += 1
    if counter[0] > MAX_PAYLOAD_ITEMS:
        raise InvalidAuditPayload("Audit payload contains too many values.")

    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        raise InvalidAuditPayload("Audit payload must not contain floats.")
    if isinstance(value, Decimal):
        return _canonical_decimal(value)
    if isinstance(value, str):
        if len(value) > MAX_STRING_LENGTH:
            raise InvalidAuditPayload("Audit payload string is too long.")
        return value
    if isinstance(value, (list, tuple)):
        return [
            sanitize_payload(item, depth=depth + 1, counter=counter)
            for item in value
        ]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            safe_key = _sanitize_key(key)
            result[safe_key] = sanitize_payload(
                item, depth=depth + 1, counter=counter
            )
        return result
    raise InvalidAuditPayload("Audit payload value type is not supported.")


def _validate_text_field(name: str, value, *, required: bool) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise InvalidAuditPayload(f"{name} must be a string.")
    value = value.strip() if required else value
    if required and not value:
        raise InvalidAuditPayload(f"{name} is required.")
    max_length = _REQUIRED_TEXT_FIELDS[name]
    if len(value) > max_length:
        raise InvalidAuditPayload(f"{name} is too long.")
    return value


def _validate_bounded_text(
    name: str, value, *, max_length: int, required: bool = False
) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise InvalidAuditPayload(f"{name} must be a string.")
    value = value.strip() if required else value
    if required and not value:
        raise InvalidAuditPayload(f"{name} is required.")
    if len(value) > max_length:
        raise InvalidAuditPayload(f"{name} is too long.")
    return value


def _validate_saved_actor(actor) -> None:
    state = getattr(actor, "_state", None)
    if not (
        getattr(actor, "pk", None)
        and state is not None
        and not getattr(state, "adding", True)
        and getattr(state, "db", None)
    ):
        raise InvalidAuditPayload("Actor must be a saved user instance.")


def _validate_ip(value):
    if value in (None, ""):
        return None
    import ipaddress

    try:
        return str(ipaddress.ip_address(str(value)))
    except ValueError as exc:
        raise InvalidAuditPayload("ip_address is invalid.") from exc


def _payload_dict(value) -> dict:
    sanitized = sanitize_payload({} if value is None else value)
    if not isinstance(sanitized, dict):
        raise InvalidAuditPayload("Payload must be an object.")
    try:
        encoded_size = len(
            json.dumps(
                sanitized,
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("ascii")
        )
    except (TypeError, ValueError, DecimalInvalidOperation) as exc:
        raise InvalidAuditPayload("Payload is not JSON serializable.") from exc
    if encoded_size > MAX_PAYLOAD_BYTES:
        raise InvalidAuditPayload("Payload is too large.")
    return sanitized


def record_audit(
    *,
    action: str,
    entity_type: str,
    entity_id: str,
    actor=None,
    system_actor: str = "",
    reason: str = "",
    request_id: str = "",
    before=None,
    after=None,
) -> AuditLog:
    """Create one append-only audit row.

    No best-effort swallowing is performed: database or payload failures raise
    so the caller's atomic transaction rolls back completely.
    """

    action = _validate_text_field("action", action, required=True)
    entity_type = _validate_text_field("entity_type", entity_type, required=True)
    entity_id = _validate_text_field("entity_id", entity_id, required=True)
    system_actor = _validate_text_field(
        "system_actor", system_actor, required=False
    )
    request_id = _validate_text_field("request_id", request_id, required=False)

    if actor is None and not system_actor.strip():
        raise InvalidAuditPayload("An actor or explicit system_actor is required.")
    if actor is not None:
        _validate_saved_actor(actor)
    if not isinstance(reason, str):
        raise InvalidAuditPayload("reason must be a string.")
    if len(reason) > MAX_STRING_LENGTH:
        raise InvalidAuditPayload("reason is too long.")

    before_state = sanitize_payload({} if before is None else before)
    after_state = sanitize_payload({} if after is None else after)
    if not isinstance(before_state, dict) or not isinstance(after_state, dict):
        raise InvalidAuditPayload("before and after payloads must be objects.")

    try:
        encoded_size = len(
            json.dumps(
                {"before": before_state, "after": after_state},
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("ascii")
        )
    except (TypeError, ValueError, DecimalInvalidOperation) as exc:
        raise InvalidAuditPayload("Audit payload is not JSON serializable.") from exc
    if encoded_size > MAX_PAYLOAD_BYTES:
        raise InvalidAuditPayload("Audit payload is too large.")

    return AuditLog.objects.create(
        actor=actor,
        system_actor=system_actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        reason=reason,
        request_id=request_id,
        before_state=before_state,
        after_state=after_state,
    )


def record_security_event(
    *,
    event_type: str,
    outcome: str,
    actor=None,
    identifier: str = "",
    ip_address=None,
    request_id: str = "",
    path: str = "",
    metadata=None,
) -> SecurityEvent:
    event_type = _validate_bounded_text(
        "event_type", event_type, max_length=100, required=True
    )
    outcome = _validate_bounded_text(
        "outcome", outcome, max_length=16, required=True
    )
    allowed_outcomes = {value for value, _ in SecurityEvent.Outcome.choices}
    if outcome not in allowed_outcomes:
        raise InvalidAuditPayload("Security event outcome is invalid.")
    identifier = _validate_bounded_text(
        "identifier", identifier, max_length=MAX_IDENTIFIER_LENGTH
    )
    request_id = _validate_bounded_text("request_id", request_id, max_length=64)
    path = _validate_bounded_text("path", path, max_length=MAX_PATH_LENGTH)
    ip_address = _validate_ip(ip_address)
    if actor is None and not identifier.strip():
        raise InvalidAuditPayload(
            "A security event requires an actor or identifier."
        )
    if actor is not None:
        _validate_saved_actor(actor)
    safe_metadata = _payload_dict(metadata)
    return SecurityEvent.objects.create(
        event_type=event_type,
        outcome=outcome,
        actor=actor,
        identifier=identifier,
        ip_address=ip_address,
        request_id=request_id,
        path=path,
        metadata=safe_metadata,
    )


def record_data_access(
    *,
    access_type: str,
    entity_type: str,
    entity_id,
    actor=None,
    system_actor: str = "",
    reason: str = "",
    ip_address=None,
    request_id: str = "",
    metadata=None,
) -> DataAccessLog:
    access_type = _validate_bounded_text(
        "access_type", access_type, max_length=64, required=True
    )
    entity_type = _validate_bounded_text(
        "entity_type", entity_type, max_length=100, required=True
    )
    entity_id = _validate_bounded_text(
        "entity_id", str(entity_id) if entity_id is not None else "",
        max_length=128,
        required=True,
    )
    system_actor = _validate_bounded_text(
        "system_actor", system_actor, max_length=100
    )
    request_id = _validate_bounded_text("request_id", request_id, max_length=64)
    if actor is None and not system_actor.strip():
        raise InvalidAuditPayload(
            "A data access log requires an actor or system_actor."
        )
    if actor is not None:
        _validate_saved_actor(actor)
    if not isinstance(reason, str) or len(reason) > MAX_STRING_LENGTH:
        raise InvalidAuditPayload("reason is invalid.")
    ip_address = _validate_ip(ip_address)
    safe_metadata = _payload_dict(metadata)
    return DataAccessLog.objects.create(
        actor=actor,
        system_actor=system_actor,
        access_type=access_type,
        entity_type=entity_type,
        entity_id=entity_id,
        reason=reason,
        ip_address=ip_address,
        request_id=request_id,
        metadata=safe_metadata,
    )


def safe_record_security_event(**kwargs) -> SecurityEvent | None:
    """Best-effort security event writer for authentication flows.

    A logging failure must never change the authentication response or leak
    details to the caller; it is logged with only the event type and error type.
    """

    from django.db import transaction

    try:
        with transaction.atomic():
            return record_security_event(**kwargs)
    except Exception as exc:  # noqa: BLE001 - defence in depth for auth flows
        try:
            transaction.set_rollback(False)
        except Exception:  # pragma: no cover - outside atomic
            pass
        logger.warning(
            "security_event.write_failed",
            extra={
                "event": "security_event.write_failed",
                "event_type": kwargs.get("event_type", ""),
                "error_type": type(exc).__name__,
            },
        )
        return None


def safe_record_data_access(**kwargs) -> DataAccessLog | None:
    from django.db import transaction

    try:
        with transaction.atomic():
            return record_data_access(**kwargs)
    except Exception as exc:  # noqa: BLE001 - never break the primary action
        logger.warning(
            "data_access.write_failed",
            extra={
                "event": "data_access.write_failed",
                "access_type": kwargs.get("access_type", ""),
                "error_type": type(exc).__name__,
            },
        )
        return None
