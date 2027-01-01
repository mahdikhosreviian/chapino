"""Transactional services for the Sprint 6 Machines domain.

Machine availability, downtime, maintenance, operator authorization and
production logs are managed here. PostgreSQL locks serialize per-machine
state changes and triggers provide append-only/transition backstops.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from decimal import InvalidOperation as DecimalInvalidOperation

from django.db import transaction
from django.utils import timezone as django_timezone
from django.utils.dateparse import parse_datetime

from apps.audit.services import record_audit

from .constants import (
    CAPACITY_DECIMAL_PLACES,
    CAPACITY_MAX_DIGITS,
    CODE_REGEX,
    DIMENSION_DECIMAL_PLACES,
    DIMENSION_MAX_DIGITS,
    IDEMPOTENCY_KEY_REGEX,
    MACHINE_PERMISSIONS,
    MAX_DESCRIPTION_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_TITLE_LENGTH,
    OPERATION_CAPABILITY_CREATE,
    OPERATION_COMPATIBILITY_CREATE,
    OPERATION_DOWNTIME_END,
    OPERATION_DOWNTIME_START,
    OPERATION_MAINTENANCE_COMPLETE,
    OPERATION_MAINTENANCE_CREATE,
    OPERATION_MAINTENANCE_START,
    OPERATION_MACHINE_CREATE,
    OPERATION_MACHINE_UPDATE,
    OPERATION_OPERATOR_ASSIGN,
    OPERATION_OPERATOR_DEACTIVATE,
    DowntimeType,
    MachineStatus,
    MaintenanceStatus,
    MaintenanceType,
)
from .errors import (
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidMachineInput,
    MachineConflict,
    MachineError,
    MachineIntegrityError,
    MachineNotCompatible,
    MachineNotFound,
    MachinePermissionDenied,
    MachineStateError,
    MachineUnavailable,
    OperatorNotAuthorized,
)
from .locking import (
    acquire_transaction_lock,
    database_now,
    idempotency_scope,
    machine_scope,
)
from .models import (
    Machine,
    MachineCapability,
    MachineDowntime,
    MachineIdempotencyRecord,
    MachineMaintenance,
    MachineMaterialCompatibility,
    MachineOperatorAssignment,
    MachineProductionLog,
)

_IDEMPOTENCY_KEY_RE = re.compile(IDEMPOTENCY_KEY_REGEX)
_CODE_RE = re.compile(CODE_REGEX)


# --- Common helpers ----------------------------------------------------------


def _hash_payload(payload) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _require_active_actor(actor):
    if actor is None or not getattr(actor, "pk", None):
        raise MachinePermissionDenied("A saved authenticated actor is required.")
    if not getattr(actor, "is_active", False):
        raise MachinePermissionDenied("The actor account is not active.")
    return actor


def _require_staff(actor):
    _require_active_actor(actor)
    if not getattr(actor, "is_staff", False):
        raise MachinePermissionDenied("A staff actor is required.")
    return actor


def _require_permission(actor, permission: str):
    _require_staff(actor)
    if not actor.has_perm(permission):
        raise MachinePermissionDenied(f"Missing permission: {permission}")
    return actor


def _clean_request_id(request_id) -> str:
    if request_id is None:
        return ""
    if not isinstance(request_id, str):
        raise InvalidMachineInput("request_id must be a string.", field="request_id")
    request_id = request_id.strip()
    if len(request_id) > MAX_REQUEST_ID_LENGTH:
        raise InvalidMachineInput("request_id is too long.", field="request_id")
    return request_id


def _validate_idempotency_key(key) -> str:
    if not isinstance(key, str) or not _IDEMPOTENCY_KEY_RE.fullmatch(key):
        raise InvalidIdempotencyKey(
            "Idempotency keys must be 8-128 URL-safe characters."
        )
    return key


def _actor_scope(actor) -> str:
    return f"user:{actor.pk}"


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
        raise InvalidMachineInput(f"{field} must be a string.", field=field)
    value = value.strip()
    if required and not value:
        raise InvalidMachineInput(f"{field} is required.", field=field)
    if len(value) > max_length:
        raise InvalidMachineInput(f"{field} is too long.", field=field)
    return value


def _clean_code(value) -> str:
    if not isinstance(value, str):
        raise InvalidMachineInput("code must be a string.", field="code")
    value = value.strip()
    if not _CODE_RE.fullmatch(value):
        raise InvalidMachineInput(
            "code must be 1-64 letters, digits, '.', '_' or '-'.",
            field="code",
        )
    return value


def _clean_decimal(
    value,
    field: str,
    *,
    max_digits: int,
    decimal_places: int,
    allow_none: bool = True,
    allow_zero: bool = False,
) -> Decimal | None:
    if value is None or value == "":
        if allow_none:
            return None
        raise InvalidMachineInput(f"{field} is required.", field=field)
    if isinstance(value, bool) or isinstance(value, float):
        raise InvalidMachineInput(f"{field} must be a decimal value.", field=field)
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, (int, str)):
        try:
            number = Decimal(str(value))
        except DecimalInvalidOperation as exc:
            raise InvalidMachineInput(
                f"{field} must be a decimal value.", field=field
            ) from exc
    else:
        raise InvalidMachineInput(f"{field} must be a decimal value.", field=field)
    if not number.is_finite():
        raise InvalidMachineInput(f"{field} must be finite.", field=field)
    if number < 0 or (number == 0 and not allow_zero):
        comparator = "non-negative" if allow_zero else "positive"
        raise InvalidMachineInput(f"{field} must be {comparator}.", field=field)
    step = Decimal(1).scaleb(-decimal_places)
    if number >= Decimal(10) ** (max_digits - decimal_places):
        raise InvalidMachineInput(f"{field} is too large.", field=field)
    try:
        quantized = number.quantize(step)
    except DecimalInvalidOperation as exc:
        raise InvalidMachineInput(
            f"{field} has too many decimal places.", field=field
        ) from exc
    if quantized != number:
        raise InvalidMachineInput(
            f"{field} supports at most {decimal_places} decimal places.",
            field=field,
        )
    return quantized


def _clean_datetime(value, field: str) -> datetime:
    if isinstance(value, str):
        value = parse_datetime(value)
    if not isinstance(value, datetime):
        raise InvalidMachineInput(f"{field} must be a datetime.", field=field)
    if django_timezone.is_naive(value):
        raise InvalidMachineInput(
            f"{field} must include a timezone offset.", field=field
        )
    return value


def _get_or_not_found(model, pk, label: str):
    try:
        return model.objects.get(pk=pk)
    except (ValueError, TypeError, model.DoesNotExist) as exc:
        raise MachineNotFound(f"The requested {label} does not exist.") from exc


def _existing_idempotency(
    *, actor_scope: str, operation: str, key: str, request_hash: str
):
    record = MachineIdempotencyRecord.objects.filter(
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
    request_id: str = "",
):
    return MachineIdempotencyRecord.objects.create(
        actor=actor,
        actor_scope=actor_scope,
        operation=operation,
        idempotency_key=key,
        request_hash=request_hash,
        result_type=result_type,
        result_id=str(result_id),
        response_hash=response_hash,
        request_id=request_id,
    )


def _load_result(record, *, expected_type: str, model):
    if record.result_type != expected_type:
        raise MachineIntegrityError("The stored idempotency result type is invalid.")
    try:
        return model.objects.get(pk=record.result_id)
    except (ValueError, TypeError, model.DoesNotExist) as exc:
        raise MachineIntegrityError(
            "The stored idempotency result could not be loaded."
        ) from exc


def _run_idempotent(
    *,
    actor,
    operation: str,
    key: str,
    request_hash: str,
    result_type: str,
    model,
    handler,
    response_builder,
    request_id: str = "",
):
    scope = _actor_scope(actor)
    with transaction.atomic():
        acquire_transaction_lock(idempotency_scope(scope, operation, key))
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _load_result(existing, expected_type=result_type, model=model)
        obj = handler()
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type=result_type,
            result_id=obj.pk,
            response_hash=_hash_payload(response_builder(obj)),
            request_id=request_id,
        )
        return obj


def _audit(
    *,
    action: str,
    entity_type: str,
    entity_id,
    actor,
    request_id: str,
    before=None,
    after=None,
    reason: str = "",
):
    record_audit(
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        actor=actor,
        reason=reason,
        request_id=request_id,
        before=before or {},
        after=after or {},
    )


def _serialize_machine(machine: Machine) -> dict:
    return {
        "id": str(machine.pk),
        "code": machine.code,
        "name": machine.name,
        "description": machine.description,
        "status": machine.status,
        "is_active": machine.is_active,
        "max_width_mm": str(machine.max_width_mm)
        if machine.max_width_mm is not None
        else None,
        "max_height_mm": str(machine.max_height_mm)
        if machine.max_height_mm is not None
        else None,
        "max_units_per_hour": str(machine.max_units_per_hour)
        if machine.max_units_per_hour is not None
        else None,
        "notes": machine.notes,
    }


def _serialize_capability(capability: MachineCapability) -> dict:
    return {
        "id": str(capability.pk),
        "machine_id": str(capability.machine_id),
        "production_method_id": str(capability.production_method_id),
        "min_width_mm": str(capability.min_width_mm)
        if capability.min_width_mm is not None
        else None,
        "max_width_mm": str(capability.max_width_mm)
        if capability.max_width_mm is not None
        else None,
        "min_height_mm": str(capability.min_height_mm)
        if capability.min_height_mm is not None
        else None,
        "max_height_mm": str(capability.max_height_mm)
        if capability.max_height_mm is not None
        else None,
        "notes": capability.notes,
    }


def _serialize_compatibility(compatibility: MachineMaterialCompatibility) -> dict:
    return {
        "id": str(compatibility.pk),
        "machine_id": str(compatibility.machine_id),
        "material_id": str(compatibility.material_id),
        "notes": compatibility.notes,
    }


def _serialize_maintenance(maintenance: MachineMaintenance) -> dict:
    return {
        "id": str(maintenance.pk),
        "machine_id": str(maintenance.machine_id),
        "title": maintenance.title,
        "description": maintenance.description,
        "maintenance_type": maintenance.maintenance_type,
        "status": maintenance.status,
        "scheduled_start_at": maintenance.scheduled_start_at.isoformat()
        if maintenance.scheduled_start_at
        else None,
        "scheduled_end_at": maintenance.scheduled_end_at.isoformat()
        if maintenance.scheduled_end_at
        else None,
        "actual_start_at": maintenance.actual_start_at.isoformat()
        if maintenance.actual_start_at
        else None,
        "actual_end_at": maintenance.actual_end_at.isoformat()
        if maintenance.actual_end_at
        else None,
        "notes": maintenance.notes,
    }


def _serialize_downtime(downtime: MachineDowntime) -> dict:
    return {
        "id": str(downtime.pk),
        "machine_id": str(downtime.machine_id),
        "downtime_type": downtime.downtime_type,
        "reason": downtime.reason,
        "started_at": downtime.started_at.isoformat()
        if downtime.started_at
        else None,
        "ended_at": downtime.ended_at.isoformat() if downtime.ended_at else None,
        "notes": downtime.notes,
    }


def _serialize_operator_assignment(assignment: MachineOperatorAssignment) -> dict:
    return {
        "id": str(assignment.pk),
        "machine_id": str(assignment.machine_id),
        "operator_id": str(assignment.operator_id),
        "is_active": assignment.is_active,
        "assigned_at": assignment.assigned_at.isoformat()
        if assignment.assigned_at
        else None,
        "ended_at": assignment.ended_at.isoformat()
        if assignment.ended_at
        else None,
        "notes": assignment.notes,
    }


def _serialize_log(log: MachineProductionLog) -> dict:
    return {
        "id": str(log.pk),
        "machine_id": str(log.machine_id),
        "production_job_id": str(log.production_job_id),
        "production_stage_id": str(log.production_stage_id),
        "operator_id": str(log.operator_id) if log.operator_id else None,
        "started_at": log.started_at.isoformat() if log.started_at else None,
        "ended_at": log.ended_at.isoformat() if log.ended_at else None,
        "good_quantity": log.good_quantity,
        "defective_quantity": log.defective_quantity,
        "notes": log.notes,
    }


# --- Machine setup services --------------------------------------------------


def create_machine(
    *,
    actor,
    code,
    name,
    description="",
    max_width_mm=None,
    max_height_mm=None,
    max_units_per_hour=None,
    notes="",
    is_active=True,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, MACHINE_PERMISSIONS["manage"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_code = _clean_code(code)
    clean_name = _clean_text(name, "name", max_length=MAX_NAME_LENGTH)
    clean_description = _clean_text(
        description, "description", max_length=MAX_DESCRIPTION_LENGTH, required=False
    )
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    width = _clean_decimal(
        max_width_mm,
        "max_width_mm",
        max_digits=DIMENSION_MAX_DIGITS,
        decimal_places=DIMENSION_DECIMAL_PLACES,
    )
    height = _clean_decimal(
        max_height_mm,
        "max_height_mm",
        max_digits=DIMENSION_MAX_DIGITS,
        decimal_places=DIMENSION_DECIMAL_PLACES,
    )
    capacity = _clean_decimal(
        max_units_per_hour,
        "max_units_per_hour",
        max_digits=CAPACITY_MAX_DIGITS,
        decimal_places=CAPACITY_DECIMAL_PLACES,
    )
    if not isinstance(is_active, bool):
        raise InvalidMachineInput("is_active must be a boolean.", field="is_active")
    request_hash = _hash_payload(
        {
            "code": clean_code,
            "name": clean_name,
            "description": clean_description,
            "max_width_mm": str(width) if width is not None else None,
            "max_height_mm": str(height) if height is not None else None,
            "max_units_per_hour": str(capacity) if capacity is not None else None,
            "notes": clean_notes,
            "is_active": is_active,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        if Machine.objects.filter(code=clean_code).exists():
            raise MachineConflict("A machine with this code exists.")
        machine = Machine.objects.create(
            code=clean_code,
            name=clean_name,
            description=clean_description,
            max_width_mm=width,
            max_height_mm=height,
            max_units_per_hour=capacity,
            notes=clean_notes,
            is_active=is_active,
        )
        _audit(
            action="machines.machine.created",
            entity_type="Machine",
            entity_id=machine.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_machine(machine),
        )
        return machine

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_MACHINE_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="Machine",
        model=Machine,
        handler=handler,
        response_builder=_serialize_machine,
        request_id=request_id,
    )


def update_machine(*, actor, machine_id, updates, idempotency_key, request_id=""):
    _require_permission(actor, MACHINE_PERMISSIONS["manage"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidMachineInput("At least one field must be updated.")
    allowed = {
        "name",
        "description",
        "max_width_mm",
        "max_height_mm",
        "max_units_per_hour",
        "notes",
        "is_active",
    }
    unknown = set(updates) - allowed
    if unknown:
        raise InvalidMachineInput("Unknown machine fields.", field="updates")
    normalized = {}
    if "name" in updates:
        normalized["name"] = _clean_text(
            updates["name"], "name", max_length=MAX_NAME_LENGTH
        )
    if "description" in updates:
        normalized["description"] = _clean_text(
            updates["description"],
            "description",
            max_length=MAX_DESCRIPTION_LENGTH,
            required=False,
        )
    if "notes" in updates:
        normalized["notes"] = _clean_text(
            updates["notes"], "notes", max_length=MAX_NOTES_LENGTH, required=False
        )
    if "max_width_mm" in updates:
        normalized["max_width_mm"] = _clean_decimal(
            updates["max_width_mm"],
            "max_width_mm",
            max_digits=DIMENSION_MAX_DIGITS,
            decimal_places=DIMENSION_DECIMAL_PLACES,
        )
    if "max_height_mm" in updates:
        normalized["max_height_mm"] = _clean_decimal(
            updates["max_height_mm"],
            "max_height_mm",
            max_digits=DIMENSION_MAX_DIGITS,
            decimal_places=DIMENSION_DECIMAL_PLACES,
        )
    if "max_units_per_hour" in updates:
        normalized["max_units_per_hour"] = _clean_decimal(
            updates["max_units_per_hour"],
            "max_units_per_hour",
            max_digits=CAPACITY_MAX_DIGITS,
            decimal_places=CAPACITY_DECIMAL_PLACES,
        )
    if "is_active" in updates:
        if not isinstance(updates["is_active"], bool):
            raise InvalidMachineInput(
                "is_active must be a boolean.", field="is_active"
            )
        normalized["is_active"] = updates["is_active"]
    hash_updates = {
        key_: str(value) if isinstance(value, Decimal) else value
        for key_, value in normalized.items()
    }
    request_hash = _hash_payload(
        {
            "machine_id": str(machine_id),
            "updates": hash_updates,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        machine = _get_or_not_found(Machine, machine_id, "machine")
        acquire_transaction_lock(machine_scope(machine.pk))
        machine = Machine.objects.select_for_update().get(pk=machine.pk)
        before = _serialize_machine(machine)
        for field, value in normalized.items():
            setattr(machine, field, value)
        machine.save()
        after = _serialize_machine(machine)
        _audit(
            action="machines.machine.updated",
            entity_type="Machine",
            entity_id=machine.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=after,
        )
        return machine

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_MACHINE_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="Machine",
        model=Machine,
        handler=handler,
        response_builder=_serialize_machine,
        request_id=request_id,
    )


def create_machine_capability(
    *,
    actor,
    machine_id,
    production_method_id,
    min_width_mm=None,
    max_width_mm=None,
    min_height_mm=None,
    max_height_mm=None,
    notes="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, MACHINE_PERMISSIONS["manage"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    dims = {}
    for field in (
        "min_width_mm",
        "max_width_mm",
        "min_height_mm",
        "max_height_mm",
    ):
        raw = {
            "min_width_mm": min_width_mm,
            "max_width_mm": max_width_mm,
            "min_height_mm": min_height_mm,
            "max_height_mm": max_height_mm,
        }[field]
        dims[field] = _clean_decimal(
            raw,
            field,
            max_digits=DIMENSION_MAX_DIGITS,
            decimal_places=DIMENSION_DECIMAL_PLACES,
            allow_zero=field.startswith("min_"),
        )
    if (
        dims["min_width_mm"] is not None
        and dims["max_width_mm"] is not None
        and dims["min_width_mm"] > dims["max_width_mm"]
    ):
        raise InvalidMachineInput(
            "min_width_mm cannot exceed max_width_mm.", field="min_width_mm"
        )
    if (
        dims["min_height_mm"] is not None
        and dims["max_height_mm"] is not None
        and dims["min_height_mm"] > dims["max_height_mm"]
    ):
        raise InvalidMachineInput(
            "min_height_mm cannot exceed max_height_mm.", field="min_height_mm"
        )
    request_hash = _hash_payload(
        {
            "machine_id": str(machine_id),
            "production_method_id": str(production_method_id),
            **{k: str(v) if v is not None else None for k, v in dims.items()},
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.catalog.models import ProductionMethod

        machine = _get_or_not_found(Machine, machine_id, "machine")
        method = _get_or_not_found(
            ProductionMethod, production_method_id, "production method"
        )
        if MachineCapability.objects.filter(
            machine=machine, production_method=method
        ).exists():
            raise MachineConflict(
                "The machine already has a capability for this production method."
            )
        capability = MachineCapability.objects.create(
            machine=machine,
            production_method=method,
            notes=clean_notes,
            **dims,
        )
        _audit(
            action="machines.capability.created",
            entity_type="MachineCapability",
            entity_id=capability.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_capability(capability),
        )
        return capability

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_CAPABILITY_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="MachineCapability",
        model=MachineCapability,
        handler=handler,
        response_builder=_serialize_capability,
        request_id=request_id,
    )


def create_machine_compatibility(
    *,
    actor,
    machine_id,
    material_id,
    notes="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, MACHINE_PERMISSIONS["manage"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "machine_id": str(machine_id),
            "material_id": str(material_id),
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.inventory.models import Material

        machine = _get_or_not_found(Machine, machine_id, "machine")
        material = _get_or_not_found(Material, material_id, "material")
        if MachineMaterialCompatibility.objects.filter(
            machine=machine, material=material
        ).exists():
            raise MachineConflict(
                "The machine already has compatibility for this material."
            )
        compatibility = MachineMaterialCompatibility.objects.create(
            machine=machine,
            material=material,
            notes=clean_notes,
        )
        _audit(
            action="machines.compatibility.created",
            entity_type="MachineMaterialCompatibility",
            entity_id=compatibility.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_compatibility(compatibility),
        )
        return compatibility

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_COMPATIBILITY_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="MachineMaterialCompatibility",
        model=MachineMaterialCompatibility,
        handler=handler,
        response_builder=_serialize_compatibility,
        request_id=request_id,
    )


def assign_machine_operator(
    *,
    actor,
    machine_id,
    operator_id,
    notes="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, MACHINE_PERMISSIONS["manage"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "machine_id": str(machine_id),
            "operator_id": str(operator_id),
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from django.contrib.auth import get_user_model

        User = get_user_model()
        machine = _get_or_not_found(Machine, machine_id, "machine")
        acquire_transaction_lock(machine_scope(machine.pk))
        operator = _get_or_not_found(User, operator_id, "operator")
        if not operator.is_active or not operator.is_staff:
            raise InvalidMachineInput(
                "The operator must be an active staff user.", field="operator_id"
            )
        now = database_now()
        existing = MachineOperatorAssignment.objects.filter(
            machine=machine, operator=operator
        ).first()
        if existing is not None:
            if existing.is_active:
                raise MachineConflict(
                    "The operator is already authorized for this machine."
                )
            before = _serialize_operator_assignment(existing)
            existing.is_active = True
            existing.assigned_by = actor
            existing.assigned_at = now
            existing.ended_at = None
            existing.notes = clean_notes
            existing.request_id = request_id
            existing.save()
            assignment = existing
            action = "machines.operator.reactivated"
        else:
            before = {}
            assignment = MachineOperatorAssignment.objects.create(
                machine=machine,
                operator=operator,
                is_active=True,
                assigned_by=actor,
                assigned_at=now,
                notes=clean_notes,
                request_id=request_id,
            )
            action = "machines.operator.assigned"
        _audit(
            action=action,
            entity_type="MachineOperatorAssignment",
            entity_id=assignment.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_operator_assignment(assignment),
        )
        return assignment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_OPERATOR_ASSIGN,
        key=key,
        request_hash=request_hash,
        result_type="MachineOperatorAssignment",
        model=MachineOperatorAssignment,
        handler=handler,
        response_builder=_serialize_operator_assignment,
        request_id=request_id,
    )


def deactivate_machine_operator(
    *, actor, assignment_id, idempotency_key, request_id=""
):
    _require_permission(actor, MACHINE_PERMISSIONS["manage"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    request_hash = _hash_payload(
        {
            "assignment_id": str(assignment_id),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        assignment = _get_or_not_found(
            MachineOperatorAssignment, assignment_id, "operator assignment"
        )
        acquire_transaction_lock(machine_scope(assignment.machine_id))
        assignment = MachineOperatorAssignment.objects.select_for_update().get(
            pk=assignment.pk
        )
        if not assignment.is_active:
            raise MachineStateError("The operator assignment is not active.")
        before = _serialize_operator_assignment(assignment)
        assignment.is_active = False
        assignment.ended_at = database_now()
        assignment.save()
        after = _serialize_operator_assignment(assignment)
        _audit(
            action="machines.operator.deactivated",
            entity_type="MachineOperatorAssignment",
            entity_id=assignment.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=after,
        )
        return assignment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_OPERATOR_DEACTIVATE,
        key=key,
        request_hash=request_hash,
        result_type="MachineOperatorAssignment",
        model=MachineOperatorAssignment,
        handler=handler,
        response_builder=_serialize_operator_assignment,
        request_id=request_id,
    )


# --- Maintenance and downtime services --------------------------------------


def schedule_maintenance(
    *,
    actor,
    machine_id,
    title,
    description="",
    maintenance_type,
    scheduled_start_at,
    scheduled_end_at,
    notes="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, MACHINE_PERMISSIONS["manage"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_title = _clean_text(title, "title", max_length=MAX_TITLE_LENGTH)
    clean_description = _clean_text(
        description, "description", max_length=MAX_DESCRIPTION_LENGTH, required=False
    )
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    if maintenance_type not in MaintenanceType.values:
        raise InvalidMachineInput(
            "maintenance_type is invalid.", field="maintenance_type"
        )
    start = _clean_datetime(scheduled_start_at, "scheduled_start_at")
    end = _clean_datetime(scheduled_end_at, "scheduled_end_at")
    if end <= start:
        raise InvalidMachineInput(
            "scheduled_end_at must be after scheduled_start_at.",
            field="scheduled_end_at",
        )
    request_hash = _hash_payload(
        {
            "machine_id": str(machine_id),
            "title": clean_title,
            "description": clean_description,
            "maintenance_type": maintenance_type,
            "scheduled_start_at": start.isoformat(),
            "scheduled_end_at": end.isoformat(),
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        machine = _get_or_not_found(Machine, machine_id, "machine")
        maintenance = MachineMaintenance.objects.create(
            machine=machine,
            title=clean_title,
            description=clean_description,
            maintenance_type=maintenance_type,
            scheduled_start_at=start,
            scheduled_end_at=end,
            notes=clean_notes,
            created_by=actor,
            request_id=request_id,
        )
        _audit(
            action="machines.maintenance.scheduled",
            entity_type="MachineMaintenance",
            entity_id=maintenance.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_maintenance(maintenance),
        )
        return maintenance

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_MAINTENANCE_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="MachineMaintenance",
        model=MachineMaintenance,
        handler=handler,
        response_builder=_serialize_maintenance,
        request_id=request_id,
    )


def start_maintenance(*, actor, maintenance_id, idempotency_key, request_id=""):
    _require_permission(actor, MACHINE_PERMISSIONS["manage"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    request_hash = _hash_payload(
        {
            "maintenance_id": str(maintenance_id),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        maintenance = _get_or_not_found(
            MachineMaintenance, maintenance_id, "maintenance"
        )
        acquire_transaction_lock(machine_scope(maintenance.machine_id))
        maintenance = MachineMaintenance.objects.select_for_update().get(
            pk=maintenance.pk
        )
        machine = Machine.objects.select_for_update().get(pk=maintenance.machine_id)
        if maintenance.status != MaintenanceStatus.SCHEDULED:
            raise MachineStateError("Only scheduled maintenance can be started.")
        if not machine.is_active:
            raise MachineUnavailable("The machine is not active.")
        if MachineDowntime.objects.filter(
            machine=machine, ended_at__isnull=True
        ).exists():
            raise MachineConflict(
                "The machine has active downtime; end it before starting maintenance."
            )
        if MachineMaintenance.objects.filter(
            machine=machine, status=MaintenanceStatus.IN_PROGRESS
        ).exists():
            raise MachineConflict("The machine already has maintenance in progress.")
        now = database_now()
        before = _serialize_maintenance(maintenance)
        machine_before = _serialize_machine(machine)
        maintenance.status = MaintenanceStatus.IN_PROGRESS
        maintenance.actual_start_at = now
        maintenance.save()
        machine.status = MachineStatus.REPAIR
        machine.save()
        _audit(
            action="machines.maintenance.started",
            entity_type="MachineMaintenance",
            entity_id=maintenance.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_maintenance(maintenance),
        )
        _audit(
            action="machines.machine.status_changed",
            entity_type="Machine",
            entity_id=machine.pk,
            actor=actor,
            request_id=request_id,
            before=machine_before,
            after=_serialize_machine(machine),
        )
        return maintenance

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_MAINTENANCE_START,
        key=key,
        request_hash=request_hash,
        result_type="MachineMaintenance",
        model=MachineMaintenance,
        handler=handler,
        response_builder=_serialize_maintenance,
        request_id=request_id,
    )


def complete_maintenance(
    *, actor, maintenance_id, notes="", idempotency_key, request_id=""
):
    _require_permission(actor, MACHINE_PERMISSIONS["manage"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "maintenance_id": str(maintenance_id),
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        maintenance = _get_or_not_found(
            MachineMaintenance, maintenance_id, "maintenance"
        )
        acquire_transaction_lock(machine_scope(maintenance.machine_id))
        maintenance = MachineMaintenance.objects.select_for_update().get(
            pk=maintenance.pk
        )
        machine = Machine.objects.select_for_update().get(pk=maintenance.machine_id)
        if maintenance.status != MaintenanceStatus.IN_PROGRESS:
            raise MachineStateError("Only in-progress maintenance can be completed.")
        now = database_now()
        before = _serialize_maintenance(maintenance)
        machine_before = _serialize_machine(machine)
        maintenance.status = MaintenanceStatus.COMPLETED
        maintenance.actual_end_at = now
        if clean_notes:
            maintenance.notes = clean_notes
        maintenance.save()
        has_active_downtime = MachineDowntime.objects.filter(
            machine=machine, ended_at__isnull=True
        ).exists()
        has_other_maintenance = (
            MachineMaintenance.objects.filter(
                machine=machine, status=MaintenanceStatus.IN_PROGRESS
            )
            .exclude(pk=maintenance.pk)
            .exists()
        )
        if not has_active_downtime and not has_other_maintenance:
            machine.status = MachineStatus.READY
        elif has_active_downtime:
            active = MachineDowntime.objects.filter(
                machine=machine, ended_at__isnull=True
            ).first()
            machine.status = (
                MachineStatus.BROKEN
                if active and active.downtime_type == DowntimeType.BREAKDOWN
                else MachineStatus.REPAIR
            )
        machine.save()
        _audit(
            action="machines.maintenance.completed",
            entity_type="MachineMaintenance",
            entity_id=maintenance.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_maintenance(maintenance),
        )
        _audit(
            action="machines.machine.status_changed",
            entity_type="Machine",
            entity_id=machine.pk,
            actor=actor,
            request_id=request_id,
            before=machine_before,
            after=_serialize_machine(machine),
        )
        return maintenance

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_MAINTENANCE_COMPLETE,
        key=key,
        request_hash=request_hash,
        result_type="MachineMaintenance",
        model=MachineMaintenance,
        handler=handler,
        response_builder=_serialize_maintenance,
        request_id=request_id,
    )


def start_downtime(
    *,
    actor,
    machine_id,
    downtime_type,
    reason,
    notes="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, MACHINE_PERMISSIONS["log_downtime"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if downtime_type not in DowntimeType.values:
        raise InvalidMachineInput("downtime_type is invalid.", field="downtime_type")
    clean_reason = _clean_text(reason, "reason", max_length=MAX_REASON_LENGTH)
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "machine_id": str(machine_id),
            "downtime_type": downtime_type,
            "reason": clean_reason,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        machine = _get_or_not_found(Machine, machine_id, "machine")
        acquire_transaction_lock(machine_scope(machine.pk))
        machine = Machine.objects.select_for_update().get(pk=machine.pk)
        if not machine.is_active:
            raise MachineUnavailable("The machine is not active.")
        if MachineDowntime.objects.filter(
            machine=machine, ended_at__isnull=True
        ).exists():
            raise MachineConflict("The machine already has active downtime.")
        if MachineMaintenance.objects.filter(
            machine=machine, status=MaintenanceStatus.IN_PROGRESS
        ).exists():
            raise MachineConflict(
                "The machine has maintenance in progress; complete it first."
            )
        now = database_now()
        downtime = MachineDowntime.objects.create(
            machine=machine,
            downtime_type=downtime_type,
            reason=clean_reason,
            started_at=now,
            notes=clean_notes,
            created_by=actor,
            request_id=request_id,
        )
        machine_before = _serialize_machine(machine)
        if downtime_type == DowntimeType.BREAKDOWN:
            machine.status = MachineStatus.BROKEN
        elif downtime_type == DowntimeType.MAINTENANCE:
            machine.status = MachineStatus.REPAIR
        if machine.status != machine_before["status"]:
            machine.save()
            _audit(
                action="machines.machine.status_changed",
                entity_type="Machine",
                entity_id=machine.pk,
                actor=actor,
                request_id=request_id,
                before=machine_before,
                after=_serialize_machine(machine),
            )
        _audit(
            action="machines.downtime.started",
            entity_type="MachineDowntime",
            entity_id=downtime.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            after=_serialize_downtime(downtime),
        )
        return downtime

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_DOWNTIME_START,
        key=key,
        request_hash=request_hash,
        result_type="MachineDowntime",
        model=MachineDowntime,
        handler=handler,
        response_builder=_serialize_downtime,
        request_id=request_id,
    )


def end_downtime(*, actor, downtime_id, notes="", idempotency_key, request_id=""):
    _require_permission(actor, MACHINE_PERMISSIONS["log_downtime"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "downtime_id": str(downtime_id),
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        downtime = _get_or_not_found(MachineDowntime, downtime_id, "downtime")
        acquire_transaction_lock(machine_scope(downtime.machine_id))
        downtime = MachineDowntime.objects.select_for_update().get(pk=downtime.pk)
        machine = Machine.objects.select_for_update().get(pk=downtime.machine_id)
        if downtime.ended_at is not None:
            raise MachineStateError("The downtime has already ended.")
        now = database_now()
        before = _serialize_downtime(downtime)
        machine_before = _serialize_machine(machine)
        downtime.ended_at = now
        downtime.resolved_by = actor
        if clean_notes:
            downtime.notes = clean_notes
        downtime.save()
        has_maintenance = MachineMaintenance.objects.filter(
            machine=machine, status=MaintenanceStatus.IN_PROGRESS
        ).exists()
        if has_maintenance:
            machine.status = MachineStatus.REPAIR
        else:
            machine.status = MachineStatus.READY
        machine.save()
        _audit(
            action="machines.downtime.ended",
            entity_type="MachineDowntime",
            entity_id=downtime.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_downtime(downtime),
        )
        _audit(
            action="machines.machine.status_changed",
            entity_type="Machine",
            entity_id=machine.pk,
            actor=actor,
            request_id=request_id,
            before=machine_before,
            after=_serialize_machine(machine),
        )
        return downtime

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_DOWNTIME_END,
        key=key,
        request_hash=request_hash,
        result_type="MachineDowntime",
        model=MachineDowntime,
        handler=handler,
        response_builder=_serialize_downtime,
        request_id=request_id,
    )


# --- Internal helpers for the production app --------------------------------


def get_machine(machine_id) -> Machine:
    return _get_or_not_found(Machine, machine_id, "machine")


def ensure_machine_available(machine: Machine) -> None:
    if not machine.is_active:
        raise MachineUnavailable("The machine is not active.")
    if machine.status != MachineStatus.READY:
        raise MachineUnavailable("The machine is not in ready status.")
    if MachineDowntime.objects.filter(
        machine=machine, ended_at__isnull=True
    ).exists():
        raise MachineUnavailable("The machine has active downtime.")
    if MachineMaintenance.objects.filter(
        machine=machine, status=MaintenanceStatus.IN_PROGRESS
    ).exists():
        raise MachineUnavailable("The machine has maintenance in progress.")


def ensure_machine_supports_methods(machine: Machine, method_ids) -> None:
    method_ids = [method_id for method_id in method_ids if method_id]
    if not method_ids:
        return
    if not MachineCapability.objects.filter(
        machine=machine, production_method_id__in=method_ids
    ).exists():
        raise MachineNotCompatible(
            "The machine does not support a production method for this product."
        )


def ensure_machine_material_compatible(machine: Machine, material_id) -> None:
    if not MachineMaterialCompatibility.objects.filter(
        machine=machine, material_id=material_id
    ).exists():
        raise MachineNotCompatible(
            "The machine is not configured as compatible with this material."
        )


def is_operator_authorized(machine_id, operator_id) -> bool:
    return MachineOperatorAssignment.objects.filter(
        machine_id=machine_id, operator_id=operator_id, is_active=True
    ).exists()


def ensure_operator_authorized(machine_id, operator_id) -> None:
    if not is_operator_authorized(machine_id, operator_id):
        raise OperatorNotAuthorized(
            "The operator is not authorized for the assigned machine."
        )


def open_stage_log(
    *,
    actor,
    machine: Machine,
    production_job_id,
    production_stage_id,
    operator=None,
    request_id="",
) -> MachineProductionLog:
    _require_staff(actor)
    acquire_transaction_lock(machine_scope(machine.pk))
    now = database_now()
    log = MachineProductionLog.objects.create(
        machine=machine,
        production_job_id=production_job_id,
        production_stage_id=production_stage_id,
        operator=operator,
        started_at=now,
        created_by=actor,
        request_id=_clean_request_id(request_id),
    )
    _audit(
        action="machines.production_log.opened",
        entity_type="MachineProductionLog",
        entity_id=log.pk,
        actor=actor,
        request_id=_clean_request_id(request_id),
        after=_serialize_log(log),
    )
    return log


def close_stage_log(
    *,
    actor,
    production_stage_id,
    good_quantity=0,
    defective_quantity=0,
    notes="",
    request_id="",
) -> MachineProductionLog:
    _require_staff(actor)
    log = MachineProductionLog.objects.select_for_update().filter(
        production_stage_id=production_stage_id, ended_at__isnull=True
    ).first()
    if log is None:
        raise MachineStateError("No active machine production log for this stage.")
    for field, value in (
        ("good_quantity", good_quantity),
        ("defective_quantity", defective_quantity),
    ):
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise InvalidMachineInput(
                f"{field} must be a non-negative integer.", field=field
            )
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    before = _serialize_log(log)
    log.ended_at = database_now()
    log.good_quantity = good_quantity
    log.defective_quantity = defective_quantity
    if clean_notes:
        log.notes = clean_notes
    log.save()
    after = _serialize_log(log)
    _audit(
        action="machines.production_log.closed",
        entity_type="MachineProductionLog",
        entity_id=log.pk,
        actor=actor,
        request_id=_clean_request_id(request_id),
        before=before,
        after=after,
    )
    return log


def active_log_for_stage(production_stage_id):
    return MachineProductionLog.objects.filter(
        production_stage_id=production_stage_id, ended_at__isnull=True
    ).first()
