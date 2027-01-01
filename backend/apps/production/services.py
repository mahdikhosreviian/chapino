"""Transactional services for the Sprint 6 Production domain.

Production jobs are created only after the prepress readiness guard passes and
snapshot the exact approved file version ids/checksums. Start re-runs the guard
and fails closed if the approved set changed. Stage execution requires ready
machines, authorized operators and no open blocking issues. Material usage and
waste call the inventory consumption service atomically and idempotently.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from decimal import InvalidOperation as DecimalInvalidOperation

from django.db import transaction
from django.utils import timezone as django_timezone
from django.utils.dateparse import parse_datetime

from apps.audit.services import record_audit

from .constants import (
    HASH_REGEX,
    IDEMPOTENCY_KEY_REGEX,
    ISSUE_TYPE_REGEX,
    MAX_CHECKLIST_ITEMS,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_EXTERNAL_REFERENCE_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_JSON_BYTES,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_SUPPLIER_NAME_LENGTH,
    MAX_TITLE_LENGTH,
    OPERATION_ASSIGN_MACHINE,
    OPERATION_ASSIGN_OPERATOR,
    OPERATION_ISSUE_CREATE,
    OPERATION_ISSUE_RESOLVE,
    OPERATION_JOB_COMPLETE,
    OPERATION_JOB_COST,
    OPERATION_JOB_CREATE,
    OPERATION_JOB_PAUSE,
    OPERATION_JOB_RESUME,
    OPERATION_JOB_START,
    OPERATION_OUTSOURCING_COMPLETE,
    OPERATION_OUTSOURCING_CREATE,
    OPERATION_OUTSOURCING_START,
    OPERATION_QC_CREATE,
    OPERATION_QC_DECIDE,
    OPERATION_STAGE_COMPLETE,
    OPERATION_STAGE_PAUSE,
    OPERATION_STAGE_RESUME,
    OPERATION_STAGE_START,
    OPERATION_TEMPLATE_CREATE,
    OPERATION_TEMPLATE_UPDATE,
    OPERATION_USAGE_RECORD,
    OPERATION_WASTE_RECORD,
    PRODUCTION_PERMISSIONS,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
    STAGE_CODE_REGEX,
    IssueStatus,
    JobStatus,
    OutsourcingStatus,
    QualityCheckStatus,
    StageStatus,
)
from .errors import (
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidProductionInput,
    InvalidProductionState,
    ProductionConflict,
    ProductionError,
    ProductionIntegrityError,
    ProductionNotFound,
    ProductionNotReady,
    ProductionPermissionDenied,
    ProductionReadinessChanged,
    ProductionStageBlocked,
    QualityCheckRequired,
)
from .locking import (
    acquire_transaction_lock,
    acquire_transaction_locks,
    database_now,
    idempotency_scope,
    job_scope,
    order_scope,
    stage_scope,
)
from .models import (
    OperatorAssignment,
    OutsourcedProduction,
    ProductionAssignment,
    ProductionIdempotencyRecord,
    ProductionIssue,
    ProductionJob,
    ProductionMaterialUsage,
    ProductionQualityCheck,
    ProductionStage,
    ProductionStageTemplate,
    ProductionWaste,
)

_IDEMPOTENCY_KEY_RE = re.compile(IDEMPOTENCY_KEY_REGEX)
_STAGE_CODE_RE = re.compile(STAGE_CODE_REGEX)
_ISSUE_TYPE_RE = re.compile(ISSUE_TYPE_REGEX)
_HASH_RE = re.compile(HASH_REGEX)
_BIGINT_MAX = 9_223_372_036_854_775_807
INVENTORY_CONSUME_PERMISSION = "inventory.consume_stock"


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
        raise ProductionPermissionDenied("A saved authenticated actor is required.")
    if not getattr(actor, "is_active", False):
        raise ProductionPermissionDenied("The actor account is not active.")
    return actor


def _require_staff(actor):
    _require_active_actor(actor)
    if not getattr(actor, "is_staff", False):
        raise ProductionPermissionDenied("A staff actor is required.")
    return actor


def _require_permission(actor, permission: str):
    _require_staff(actor)
    if not actor.has_perm(permission):
        raise ProductionPermissionDenied(f"Missing permission: {permission}")
    return actor


def _require_permissions(actor, permissions):
    _require_staff(actor)
    for permission in permissions:
        if not actor.has_perm(permission):
            raise ProductionPermissionDenied(f"Missing permission: {permission}")
    return actor


def _clean_request_id(request_id) -> str:
    if request_id is None:
        return ""
    if not isinstance(request_id, str):
        raise InvalidProductionInput(
            "request_id must be a string.", field="request_id"
        )
    request_id = request_id.strip()
    if len(request_id) > MAX_REQUEST_ID_LENGTH:
        raise InvalidProductionInput("request_id is too long.", field="request_id")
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
        raise InvalidProductionInput(f"{field} must be a string.", field=field)
    value = value.strip()
    if required and not value:
        raise InvalidProductionInput(f"{field} is required.", field=field)
    if len(value) > max_length:
        raise InvalidProductionInput(f"{field} is too long.", field=field)
    return value


def _clean_code(value, field: str = "code") -> str:
    if not isinstance(value, str):
        raise InvalidProductionInput(f"{field} must be a string.", field=field)
    value = value.strip()
    if len(value) > MAX_CODE_LENGTH:
        raise InvalidProductionInput(f"{field} is too long.", field=field)
    return value


def _clean_stage_code(value) -> str:
    value = _clean_code(value, "code")
    if not _STAGE_CODE_RE.fullmatch(value):
        raise InvalidProductionInput(
            "code must be 1-64 lowercase letters, digits or '_'.", field="code"
        )
    return value


def _clean_issue_type(value) -> str:
    value = _clean_code(value, "issue_type")
    if not _ISSUE_TYPE_RE.fullmatch(value):
        raise InvalidProductionInput(
            "issue_type must be 1-64 letters, digits, '.', '_' or '-'.",
            field="issue_type",
        )
    return value


def _clean_bool(value, field: str) -> bool:
    if not isinstance(value, bool):
        raise InvalidProductionInput(f"{field} must be a boolean.", field=field)
    return value


def _clean_int(
    value,
    field: str,
    *,
    minimum: int = 0,
    maximum: int | None = None,
    allow_none: bool = False,
) -> int | None:
    if value is None or value == "":
        if allow_none:
            return None
        raise InvalidProductionInput(f"{field} is required.", field=field)
    if isinstance(value, bool) or isinstance(value, float):
        raise InvalidProductionInput(f"{field} must be an integer.", field=field)
    if isinstance(value, int):
        number = value
    elif isinstance(value, str):
        text = value.strip()
        if not re.fullmatch(r"-?[0-9]+", text):
            raise InvalidProductionInput(
                f"{field} must be an integer.", field=field
            )
        number = int(text)
    else:
        raise InvalidProductionInput(f"{field} must be an integer.", field=field)
    if number < minimum:
        raise InvalidProductionInput(
            f"{field} must be at least {minimum}.", field=field
        )
    if maximum is not None and number > maximum:
        raise InvalidProductionInput(f"{field} is too large.", field=field)
    return number


def _clean_toman(value, field: str, *, allow_none: bool = True) -> int | None:
    return _clean_int(
        value, field, minimum=0, maximum=_BIGINT_MAX, allow_none=allow_none
    )


def _clean_quantity(value, field: str) -> Decimal:
    if value is None or value == "":
        raise InvalidProductionInput(f"{field} is required.", field=field)
    if isinstance(value, bool) or isinstance(value, float):
        raise InvalidProductionInput(
            f"{field} must be a decimal value.", field=field
        )
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, (int, str)):
        try:
            number = Decimal(str(value))
        except DecimalInvalidOperation as exc:
            raise InvalidProductionInput(
                f"{field} must be a decimal value.", field=field
            ) from exc
    else:
        raise InvalidProductionInput(
            f"{field} must be a decimal value.", field=field
        )
    if not number.is_finite():
        raise InvalidProductionInput(f"{field} must be finite.", field=field)
    if number <= 0:
        raise InvalidProductionInput(f"{field} must be positive.", field=field)
    step = Decimal(1).scaleb(-QUANTITY_DECIMAL_PLACES)
    if number >= Decimal(10) ** (QUANTITY_MAX_DIGITS - QUANTITY_DECIMAL_PLACES):
        raise InvalidProductionInput(f"{field} is too large.", field=field)
    try:
        quantized = number.quantize(step)
    except DecimalInvalidOperation as exc:
        raise InvalidProductionInput(
            f"{field} has too many decimal places.", field=field
        ) from exc
    if quantized != number:
        raise InvalidProductionInput(
            f"{field} supports at most {QUANTITY_DECIMAL_PLACES} decimal places.",
            field=field,
        )
    return quantized


def _clean_datetime(value, field: str) -> datetime:
    if isinstance(value, str):
        value = parse_datetime(value)
    if not isinstance(value, datetime):
        raise InvalidProductionInput(f"{field} must be a datetime.", field=field)
    if django_timezone.is_naive(value):
        raise InvalidProductionInput(
            f"{field} must include a timezone offset.", field=field
        )
    return value


def _get_or_not_found(model, pk, label: str):
    try:
        return model.objects.get(pk=pk)
    except (ValueError, TypeError, model.DoesNotExist) as exc:
        raise ProductionNotFound(f"The requested {label} does not exist.") from exc


def _existing_idempotency(
    *, actor_scope: str, operation: str, key: str, request_hash: str
):
    record = ProductionIdempotencyRecord.objects.filter(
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
    return ProductionIdempotencyRecord.objects.create(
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
        raise ProductionIntegrityError("The stored idempotency result type is invalid.")
    try:
        return model.objects.get(pk=record.result_id)
    except (ValueError, TypeError, model.DoesNotExist) as exc:
        raise ProductionIntegrityError(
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


def _iso(value):
    return value.isoformat() if value else None


def _serialize_template(template: ProductionStageTemplate) -> dict:
    return {
        "id": str(template.pk),
        "product_id": str(template.product_id) if template.product_id else None,
        "code": template.code,
        "name": template.name,
        "description": template.description,
        "sequence": template.sequence,
        "requires_quality_check": template.requires_quality_check,
        "planned_duration_minutes": template.planned_duration_minutes,
        "is_active": template.is_active,
    }


def _serialize_job(job: ProductionJob) -> dict:
    return {
        "id": str(job.pk),
        "order_id": str(job.order_id),
        "order_item_id": str(job.order_item_id) if job.order_item_id else None,
        "job_number": job.job_number,
        "status": job.status,
        "approved_versions": job.approved_versions,
        "readiness_snapshot_hash": job.readiness_snapshot_hash,
        "pause_reason": job.pause_reason,
        "planned_start_at": _iso(job.planned_start_at),
        "actual_start_at": _iso(job.actual_start_at),
        "actual_end_at": _iso(job.actual_end_at),
        "actual_cost_toman": job.actual_cost_toman,
        "cost_reason": job.cost_reason,
    }


def _serialize_stage(stage: ProductionStage) -> dict:
    return {
        "id": str(stage.pk),
        "job_id": str(stage.job_id),
        "template_id": str(stage.template_id) if stage.template_id else None,
        "code": stage.code,
        "name": stage.name,
        "sequence": stage.sequence,
        "status": stage.status,
        "requires_quality_check": stage.requires_quality_check,
        "planned_duration_minutes": stage.planned_duration_minutes,
        "pause_reason": stage.pause_reason,
        "actual_start_at": _iso(stage.actual_start_at),
        "actual_end_at": _iso(stage.actual_end_at),
        "good_quantity": stage.good_quantity,
        "defective_quantity": stage.defective_quantity,
        "notes": stage.notes,
    }


def _serialize_machine_assignment(assignment: ProductionAssignment) -> dict:
    return {
        "id": str(assignment.pk),
        "stage_id": str(assignment.stage_id),
        "machine_id": str(assignment.machine_id),
        "is_active": assignment.is_active,
        "assigned_at": _iso(assignment.assigned_at),
        "ended_at": _iso(assignment.ended_at),
        "notes": assignment.notes,
    }


def _serialize_operator_assignment(assignment: OperatorAssignment) -> dict:
    return {
        "id": str(assignment.pk),
        "stage_id": str(assignment.stage_id),
        "operator_id": str(assignment.operator_id),
        "machine_id": str(assignment.machine_id) if assignment.machine_id else None,
        "is_active": assignment.is_active,
        "assigned_at": _iso(assignment.assigned_at),
        "ended_at": _iso(assignment.ended_at),
        "notes": assignment.notes,
    }


def _serialize_material_usage(usage: ProductionMaterialUsage) -> dict:
    return {
        "id": str(usage.pk),
        "job_id": str(usage.job_id),
        "stage_id": str(usage.stage_id) if usage.stage_id else None,
        "material_id": str(usage.material_id),
        "location_id": str(usage.location_id),
        "lot_id": str(usage.lot_id) if usage.lot_id else None,
        "reservation_id": str(usage.reservation_id) if usage.reservation_id else None,
        "quantity": str(usage.quantity),
        "unit": usage.unit,
        "inventory_usage_id": str(usage.inventory_usage_id),
    }


def _serialize_waste(waste: ProductionWaste) -> dict:
    return {
        "id": str(waste.pk),
        "job_id": str(waste.job_id),
        "stage_id": str(waste.stage_id) if waste.stage_id else None,
        "material_id": str(waste.material_id) if waste.material_id else None,
        "location_id": str(waste.location_id) if waste.location_id else None,
        "lot_id": str(waste.lot_id) if waste.lot_id else None,
        "inventory_usage_id": str(waste.inventory_usage_id)
        if waste.inventory_usage_id
        else None,
        "quantity": str(waste.quantity),
        "unit": waste.unit,
        "reason": waste.reason,
    }


def _serialize_issue(issue: ProductionIssue) -> dict:
    return {
        "id": str(issue.pk),
        "job_id": str(issue.job_id),
        "stage_id": str(issue.stage_id) if issue.stage_id else None,
        "issue_type": issue.issue_type,
        "title": issue.title,
        "description": issue.description,
        "is_blocking": issue.is_blocking,
        "status": issue.status,
        "resolution_note": issue.resolution_note,
        "resolved_at": _iso(issue.resolved_at),
    }


def _serialize_quality_check(check: ProductionQualityCheck) -> dict:
    return {
        "id": str(check.pk),
        "job_id": str(check.job_id),
        "stage_id": str(check.stage_id) if check.stage_id else None,
        "status": check.status,
        "checklist": check.checklist,
        "notes": check.notes,
        "checked_at": _iso(check.checked_at),
    }


def _serialize_outsourcing(record: OutsourcedProduction) -> dict:
    return {
        "id": str(record.pk),
        "job_id": str(record.job_id),
        "stage_id": str(record.stage_id) if record.stage_id else None,
        "supplier_name": record.supplier_name,
        "description": record.description,
        "status": record.status,
        "cost_toman": record.cost_toman,
        "actual_start_at": _iso(record.actual_start_at),
        "actual_end_at": _iso(record.actual_end_at),
        "external_reference": record.external_reference,
    }


# --- Machine integration helpers --------------------------------------------


def _translate_machine_error(exc) -> ProductionConflict:
    from apps.machines.errors import (
        MachineNotCompatible,
        MachineUnavailable,
        OperatorNotAuthorized,
    )

    if isinstance(exc, (MachineUnavailable, MachineNotCompatible, OperatorNotAuthorized)):
        return ProductionStageBlocked(exc.message, field=exc.field)
    return ProductionConflict(exc.message, field=exc.field)


def _call_machine(func, *args, **kwargs):
    from apps.machines.errors import MachineError

    try:
        return func(*args, **kwargs)
    except MachineError as exc:
        raise _translate_machine_error(exc) from exc


def _required_method_ids(job: ProductionJob) -> list:
    if not job.order_item_id:
        return []
    item = job.order_item
    if item.selected_production_method_id:
        return [item.selected_production_method_id]
    if not item.product_id:
        return []
    from apps.catalog.models import ProductProductionMethod

    return list(
        ProductProductionMethod.objects.filter(
            product_id=item.product_id, is_available=True
        ).values_list("production_method_id", flat=True)
    )


def _ensure_machine_capability(machine, job: ProductionJob) -> None:
    from apps.machines.services import ensure_machine_supports_methods

    method_ids = _required_method_ids(job)
    if not method_ids:
        return
    _call_machine(ensure_machine_supports_methods, machine, method_ids)


def _validate_stage_ready_to_run(job: ProductionJob, stage: ProductionStage):
    from apps.machines.models import MachineProductionLog
    from apps.machines.services import (
        ensure_machine_available,
        is_operator_authorized,
    )

    if ProductionIssue.objects.filter(
        job=job, status=IssueStatus.OPEN, is_blocking=True
    ).exists():
        raise ProductionStageBlocked(
            "The production job has an open blocking issue."
        )
    if ProductionIssue.objects.filter(
        job=job, stage=stage, status=IssueStatus.OPEN, is_blocking=True
    ).exists():
        raise ProductionStageBlocked("The production stage has an open blocking issue.")
    assignment = (
        ProductionAssignment.objects.filter(stage=stage, is_active=True)
        .select_related("machine")
        .first()
    )
    if assignment is None:
        raise ProductionStageBlocked(
            "The production stage has no active machine assignment."
        )
    machine = assignment.machine
    _call_machine(ensure_machine_available, machine)
    _ensure_machine_capability(machine, job)
    operator_assignments = list(
        OperatorAssignment.objects.filter(stage=stage, is_active=True).select_related(
            "operator"
        )
    )
    if not operator_assignments:
        raise ProductionStageBlocked(
            "The production stage has no active operator assignment."
        )
    authorized = []
    for op_assignment in operator_assignments:
        if op_assignment.machine_id and op_assignment.machine_id != machine.id:
            continue
        operator = op_assignment.operator
        if not operator.is_active or not operator.is_staff:
            continue
        if is_operator_authorized(machine.id, operator.id):
            authorized.append(op_assignment)
    if not authorized:
        raise ProductionStageBlocked(
            "No active operator is authorized for the assigned machine."
        )
    other_stage_busy = (
        ProductionAssignment.objects.filter(
            machine=machine,
            is_active=True,
            stage__status=StageStatus.IN_PROGRESS,
        )
        .exclude(stage=stage)
        .exists()
    )
    if other_stage_busy:
        raise ProductionStageBlocked(
            "The assigned machine is running another production stage."
        )
    other_log_busy = (
        MachineProductionLog.objects.filter(machine=machine, ended_at__isnull=True)
        .exclude(production_stage_id=stage.id)
        .exists()
    )
    if other_log_busy:
        raise ProductionStageBlocked(
            "The assigned machine has an active production log."
        )
    return machine, authorized[0].operator


def _open_stage_log(*, actor, machine, job, stage, operator, request_id):
    from apps.machines.services import open_stage_log

    return _call_machine(
        open_stage_log,
        actor=actor,
        machine=machine,
        production_job_id=job.id,
        production_stage_id=stage.id,
        operator=operator,
        request_id=request_id,
    )


def _close_stage_log(
    *, actor, stage, good_quantity=0, defective_quantity=0, notes="", request_id=""
):
    from apps.machines.services import close_stage_log

    try:
        return close_stage_log(
            actor=actor,
            production_stage_id=stage.id,
            good_quantity=good_quantity,
            defective_quantity=defective_quantity,
            notes=notes,
            request_id=request_id,
        )
    except Exception as exc:
        from apps.machines.errors import MachineStateError

        if isinstance(exc, MachineStateError):
            return None
        from apps.machines.errors import MachineError

        if isinstance(exc, MachineError):
            raise _translate_machine_error(exc) from exc
        raise


def _snapshot_approved_versions(order_id) -> tuple[list, str]:
    from apps.files.models import FileVersion
    from apps.prepress.errors import ProductionNotReady as PrepressNotReady
    from apps.prepress.services import ensure_order_ready_for_production

    try:
        readiness = ensure_order_ready_for_production(order_id=order_id)
    except PrepressNotReady as exc:
        raise ProductionNotReady(
            blockers=exc.blockers, message=exc.message
        ) from exc
    version_ids = list(readiness.get("approved_version_ids") or [])
    versions = list(
        FileVersion.objects.filter(pk__in=version_ids)
        .select_related("design_file")
        .order_by("design_file_id", "version_number", "id")
    )
    if len(versions) != len(set(version_ids)):
        raise ProductionReadinessChanged(
            "The approved file version snapshot could not be resolved."
        )
    snapshot = [
        {
            "design_file_id": str(version.design_file_id),
            "version_id": str(version.id),
            "version_number": version.version_number,
            "checksum_sha256": version.checksum_sha256,
            "size_bytes": version.size_bytes,
        }
        for version in versions
    ]
    snapshot_hash = _hash_payload(
        {
            "order_id": str(order_id),
            "approved_versions": snapshot,
        }
    )
    return snapshot, snapshot_hash


def _current_snapshot_matches(job: ProductionJob) -> bool:
    snapshot, snapshot_hash = _snapshot_approved_versions(job.order_id)
    if not hmac.compare_digest(snapshot_hash, job.readiness_snapshot_hash):
        return False
    if not isinstance(job.approved_versions, list):
        return False
    return _hash_payload(job.approved_versions) == _hash_payload(snapshot)


# --- Stage templates ---------------------------------------------------------


def create_stage_template(
    *,
    actor,
    product_id=None,
    code,
    name,
    description="",
    sequence,
    requires_quality_check=False,
    planned_duration_minutes=None,
    is_active=True,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_template"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_code = _clean_stage_code(code)
    clean_name = _clean_text(name, "name", max_length=MAX_NAME_LENGTH)
    clean_description = _clean_text(
        description, "description", max_length=MAX_DESCRIPTION_LENGTH, required=False
    )
    clean_sequence = _clean_int(sequence, "sequence", minimum=1, maximum=1_000_000)
    clean_rqc = _clean_bool(requires_quality_check, "requires_quality_check")
    clean_duration = _clean_int(
        planned_duration_minutes,
        "planned_duration_minutes",
        minimum=1,
        maximum=1_000_000,
        allow_none=True,
    )
    clean_active = _clean_bool(is_active, "is_active")
    request_hash = _hash_payload(
        {
            "product_id": str(product_id) if product_id else None,
            "code": clean_code,
            "name": clean_name,
            "description": clean_description,
            "sequence": clean_sequence,
            "requires_quality_check": clean_rqc,
            "planned_duration_minutes": clean_duration,
            "is_active": clean_active,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.catalog.models import Product

        product = None
        if product_id:
            product = _get_or_not_found(Product, product_id, "product")
        duplicate = ProductionStageTemplate.objects.filter(code=clean_code)
        if product is None:
            duplicate = duplicate.filter(product__isnull=True)
        else:
            duplicate = duplicate.filter(product=product)
        if duplicate.exists():
            raise ProductionConflict(
                "A stage template with this code already exists for this product."
            )
        duplicate_seq = ProductionStageTemplate.objects.filter(
            sequence=clean_sequence
        )
        if product is None:
            duplicate_seq = duplicate_seq.filter(product__isnull=True)
        else:
            duplicate_seq = duplicate_seq.filter(product=product)
        if duplicate_seq.exists():
            raise ProductionConflict(
                "A stage template with this sequence already exists for this product."
            )
        template = ProductionStageTemplate.objects.create(
            product=product,
            code=clean_code,
            name=clean_name,
            description=clean_description,
            sequence=clean_sequence,
            requires_quality_check=clean_rqc,
            planned_duration_minutes=clean_duration,
            is_active=clean_active,
            created_by=actor,
        )
        _audit(
            action="production.stage_template.created",
            entity_type="ProductionStageTemplate",
            entity_id=template.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_template(template),
        )
        return template

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_TEMPLATE_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionStageTemplate",
        model=ProductionStageTemplate,
        handler=handler,
        response_builder=_serialize_template,
        request_id=request_id,
    )


def update_stage_template(
    *, actor, template_id, updates, idempotency_key, request_id=""
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_template"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidProductionInput("At least one field must be updated.")
    allowed = {
        "name",
        "description",
        "requires_quality_check",
        "planned_duration_minutes",
        "is_active",
    }
    if set(updates) - allowed:
        raise InvalidProductionInput("Unknown stage template fields.", field="updates")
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
    if "requires_quality_check" in updates:
        normalized["requires_quality_check"] = _clean_bool(
            updates["requires_quality_check"], "requires_quality_check"
        )
    if "planned_duration_minutes" in updates:
        normalized["planned_duration_minutes"] = _clean_int(
            updates["planned_duration_minutes"],
            "planned_duration_minutes",
            minimum=1,
            maximum=1_000_000,
            allow_none=True,
        )
    if "is_active" in updates:
        normalized["is_active"] = _clean_bool(updates["is_active"], "is_active")
    request_hash = _hash_payload(
        {
            "template_id": str(template_id),
            "updates": normalized,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        template = _get_or_not_found(
            ProductionStageTemplate, template_id, "stage template"
        )
        before = _serialize_template(template)
        for field, value in normalized.items():
            setattr(template, field, value)
        template.save()
        _audit(
            action="production.stage_template.updated",
            entity_type="ProductionStageTemplate",
            entity_id=template.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_template(template),
        )
        return template

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_TEMPLATE_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionStageTemplate",
        model=ProductionStageTemplate,
        handler=handler,
        response_builder=_serialize_template,
        request_id=request_id,
    )


# --- Production jobs ---------------------------------------------------------


def _resolve_order_and_item(order_id, order_item_id):
    from apps.orders.models import Order, OrderItem

    order = _get_or_not_found(Order, order_id, "order")
    order_item = None
    if order_item_id:
        order_item = _get_or_not_found(OrderItem, order_item_id, "order item")
        if order_item.order_id != order.id:
            raise InvalidProductionInput(
                "The order item does not belong to the selected order.",
                field="order_item_id",
            )
    return order, order_item


def _resolve_stage_templates(order_item):
    templates = ProductionStageTemplate.objects.filter(is_active=True)
    if order_item is not None and order_item.product_id:
        product_templates = list(
            templates.filter(product_id=order_item.product_id).order_by("sequence", "id")
        )
        if product_templates:
            return product_templates
    return list(
        templates.filter(product__isnull=True).order_by("sequence", "id")
    )


def create_production_job(
    *,
    actor,
    order_id,
    order_item_id=None,
    planned_start_at=None,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_job"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_planned_start = None
    if planned_start_at is not None:
        clean_planned_start = _clean_datetime(planned_start_at, "planned_start_at")
    request_hash = _hash_payload(
        {
            "order_id": str(order_id),
            "order_item_id": str(order_item_id) if order_item_id else None,
            "planned_start_at": _iso(clean_planned_start),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        order, order_item = _resolve_order_and_item(order_id, order_item_id)
        acquire_transaction_lock(order_scope(order.id))
        duplicate = ProductionJob.objects.filter(order=order)
        if order_item is None:
            duplicate = duplicate.filter(order_item__isnull=True)
        else:
            duplicate = duplicate.filter(order_item=order_item)
        if duplicate.exists():
            raise ProductionConflict(
                "A production job already exists for this order line."
            )
        snapshot, snapshot_hash = _snapshot_approved_versions(order.id)
        job = ProductionJob.objects.create(
            order=order,
            order_item=order_item,
            job_number=f"PRD-{uuid.uuid4().hex.upper()}",
            status=JobStatus.PLANNED,
            approved_versions=snapshot,
            readiness_snapshot_hash=snapshot_hash,
            planned_start_at=clean_planned_start,
            created_by=actor,
            request_id=request_id,
        )
        templates = _resolve_stage_templates(order_item)
        for template in templates:
            ProductionStage.objects.create(
                job=job,
                template=template,
                code=template.code,
                name=template.name,
                sequence=template.sequence,
                status=StageStatus.PENDING,
                requires_quality_check=template.requires_quality_check,
                planned_duration_minutes=template.planned_duration_minutes,
            )
        _audit(
            action="production.job.created",
            entity_type="ProductionJob",
            entity_id=job.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_job(job),
        )
        return job

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_JOB_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionJob",
        model=ProductionJob,
        handler=handler,
        response_builder=_serialize_job,
        request_id=request_id,
    )


def _lock_job(job_id) -> ProductionJob:
    job = _get_or_not_found(ProductionJob, job_id, "production job")
    acquire_transaction_lock(job_scope(job.id))
    return ProductionJob.objects.select_for_update().get(pk=job.pk)


def _lock_stage_and_job(stage_id):
    stage = _get_or_not_found(ProductionStage, stage_id, "production stage")
    acquire_transaction_locks([job_scope(stage.job_id), stage_scope(stage.id)])
    stage = ProductionStage.objects.select_for_update().get(pk=stage.pk)
    job = ProductionJob.objects.select_for_update().get(pk=stage.job_id)
    return job, stage


def start_production_job(*, actor, job_id, idempotency_key, request_id=""):
    _require_permission(actor, PRODUCTION_PERMISSIONS["execute"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    request_hash = _hash_payload(
        {
            "job_id": str(job_id),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job = _lock_job(job_id)
        if job.status != JobStatus.PLANNED:
            raise InvalidProductionState("Only planned production jobs can be started.")
        stages = list(ProductionStage.objects.filter(job=job).order_by("sequence", "id"))
        if not stages:
            raise ProductionConflict(
                "The production job has no stages configured and cannot start."
            )
        if any(stage.status != StageStatus.PENDING for stage in stages):
            raise InvalidProductionState(
                "All production stages must be pending before the job starts."
            )
        if ProductionIssue.objects.filter(
            job=job, status=IssueStatus.OPEN, is_blocking=True
        ).exists():
            raise ProductionStageBlocked(
                "The production job has an open blocking issue."
            )
        try:
            snapshot, snapshot_hash = _snapshot_approved_versions(job.order_id)
        except ProductionNotReady:
            raise
        if not hmac.compare_digest(snapshot_hash, job.readiness_snapshot_hash) or (
            _hash_payload(job.approved_versions) != _hash_payload(snapshot)
        ):
            raise ProductionReadinessChanged(
                "The approved file versions changed after the production job was created."
            )
        before = _serialize_job(job)
        job.status = JobStatus.IN_PROGRESS
        job.actual_start_at = database_now()
        job.pause_reason = ""
        job.updated_by = actor
        job.save()
        _audit(
            action="production.job.started",
            entity_type="ProductionJob",
            entity_id=job.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_job(job),
        )
        from apps.notifications.services import safe_dispatch_event

        order = job.order
        safe_dispatch_event(
            recipient=order.customer.user,
            event_type="production_started",
            context={"order_number": order.order_number},
            idempotency_key=f"production-started:{order.id}",
            customer=order.customer,
            source_type="ProductionJob",
            source_id=str(job.id),
            request_id=request_id,
            actor=actor,
        )
        return job

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_JOB_START,
        key=key,
        request_hash=request_hash,
        result_type="ProductionJob",
        model=ProductionJob,
        handler=handler,
        response_builder=_serialize_job,
        request_id=request_id,
    )


def pause_production_job(
    *, actor, job_id, reason, idempotency_key, request_id=""
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["execute"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_reason = _clean_text(reason, "reason", max_length=MAX_REASON_LENGTH)
    request_hash = _hash_payload(
        {
            "job_id": str(job_id),
            "reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job = _lock_job(job_id)
        if job.status != JobStatus.IN_PROGRESS:
            raise InvalidProductionState(
                "Only in-progress production jobs can be paused."
            )
        before = _serialize_job(job)
        now = database_now()
        stages = list(
            ProductionStage.objects.select_for_update()
            .filter(job=job, status=StageStatus.IN_PROGRESS)
            .order_by("sequence", "id")
        )
        for stage in stages:
            _close_stage_log(
                actor=actor,
                stage=stage,
                good_quantity=stage.good_quantity,
                defective_quantity=stage.defective_quantity,
                notes=clean_reason,
                request_id=request_id,
            )
            stage_before = _serialize_stage(stage)
            stage.status = StageStatus.PAUSED
            stage.pause_reason = clean_reason
            stage.save()
            _audit(
                action="production.stage.paused",
                entity_type="ProductionStage",
                entity_id=stage.pk,
                actor=actor,
                request_id=request_id,
                reason=clean_reason,
                before=stage_before,
                after=_serialize_stage(stage),
            )
        job.status = JobStatus.PAUSED
        job.pause_reason = clean_reason
        job.updated_by = actor
        job.save()
        _audit(
            action="production.job.paused",
            entity_type="ProductionJob",
            entity_id=job.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            before=before,
            after=_serialize_job(job),
        )
        return job

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_JOB_PAUSE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionJob",
        model=ProductionJob,
        handler=handler,
        response_builder=_serialize_job,
        request_id=request_id,
    )


def resume_production_job(*, actor, job_id, idempotency_key, request_id=""):
    _require_permission(actor, PRODUCTION_PERMISSIONS["execute"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    request_hash = _hash_payload(
        {
            "job_id": str(job_id),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job = _lock_job(job_id)
        if job.status != JobStatus.PAUSED:
            raise InvalidProductionState(
                "Only paused production jobs can be resumed."
            )
        before = _serialize_job(job)
        job.status = JobStatus.IN_PROGRESS
        job.pause_reason = ""
        job.updated_by = actor
        job.save()
        _audit(
            action="production.job.resumed",
            entity_type="ProductionJob",
            entity_id=job.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_job(job),
        )
        return job

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_JOB_RESUME,
        key=key,
        request_hash=request_hash,
        result_type="ProductionJob",
        model=ProductionJob,
        handler=handler,
        response_builder=_serialize_job,
        request_id=request_id,
    )


def complete_production_job(*, actor, job_id, idempotency_key, request_id=""):
    _require_permission(actor, PRODUCTION_PERMISSIONS["execute"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    request_hash = _hash_payload(
        {
            "job_id": str(job_id),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job = _lock_job(job_id)
        if job.status != JobStatus.IN_PROGRESS:
            raise InvalidProductionState(
                "Only in-progress production jobs can be completed."
            )
        stages = list(ProductionStage.objects.filter(job=job).order_by("sequence", "id"))
        if not stages:
            raise ProductionConflict(
                "The production job has no stages and cannot be completed."
            )
        if any(stage.status != StageStatus.COMPLETED for stage in stages):
            raise InvalidProductionState(
                "All production stages must be completed before the job completes."
            )
        if ProductionIssue.objects.filter(
            job=job, status=IssueStatus.OPEN, is_blocking=True
        ).exists():
            raise ProductionStageBlocked(
                "The production job has an open blocking issue."
            )
        for stage in stages:
            if not stage.requires_quality_check:
                continue
            latest = (
                ProductionQualityCheck.objects.filter(job=job, stage=stage)
                .order_by("-created_at", "-id")
                .first()
            )
            if latest is None or latest.status != QualityCheckStatus.PASSED:
                raise QualityCheckRequired(
                    f"Stage '{stage.code}' requires a passed latest quality check."
                )
        before = _serialize_job(job)
        job.status = JobStatus.COMPLETED
        job.actual_end_at = database_now()
        job.pause_reason = ""
        job.updated_by = actor
        job.save()
        _audit(
            action="production.job.completed",
            entity_type="ProductionJob",
            entity_id=job.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_job(job),
        )
        if evaluate_order_delivery_readiness(job.order_id).get("ready"):
            from apps.notifications.services import safe_dispatch_event

            order = job.order
            safe_dispatch_event(
                recipient=order.customer.user,
                event_type="ready_for_delivery",
                context={"order_number": order.order_number},
                idempotency_key=f"ready-for-delivery:{order.id}",
                customer=order.customer,
                source_type="ProductionJob",
                source_id=str(job.id),
                request_id=request_id,
                actor=actor,
            )
        return job

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_JOB_COMPLETE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionJob",
        model=ProductionJob,
        handler=handler,
        response_builder=_serialize_job,
        request_id=request_id,
    )


def estimate_production_job(*, actor, job_id) -> dict:
    _require_permission(actor, PRODUCTION_PERMISSIONS["view"])
    job = _get_or_not_found(ProductionJob, job_id, "production job")
    stages = list(ProductionStage.objects.filter(job=job).order_by("sequence", "id"))
    if job.status == JobStatus.COMPLETED:
        return {
            "job_id": str(job.id),
            "available": True,
            "reason": None,
            "estimated_completion_at": _iso(job.actual_end_at),
            "estimated_remaining_minutes": 0,
            "missing_durations": [],
            "stage_estimates": [
                {
                    "stage_id": str(stage.id),
                    "code": stage.code,
                    "status": stage.status,
                    "planned_duration_minutes": stage.planned_duration_minutes,
                    "estimated_minutes": 0,
                }
                for stage in stages
            ],
        }
    if not stages:
        return {
            "job_id": str(job.id),
            "available": False,
            "reason": "no_stages",
            "estimated_completion_at": None,
            "estimated_remaining_minutes": None,
            "missing_durations": [],
            "stage_estimates": [],
        }
    missing = [
        stage.code
        for stage in stages
        if stage.planned_duration_minutes is None
        and stage.status != StageStatus.COMPLETED
    ]
    if missing:
        return {
            "job_id": str(job.id),
            "available": False,
            "reason": "planned_durations_missing",
            "estimated_completion_at": None,
            "estimated_remaining_minutes": None,
            "missing_durations": missing,
            "stage_estimates": [
                {
                    "stage_id": str(stage.id),
                    "code": stage.code,
                    "status": stage.status,
                    "planned_duration_minutes": stage.planned_duration_minutes,
                    "estimated_minutes": None,
                }
                for stage in stages
            ],
        }
    now = database_now()
    base = now
    if (
        job.status == JobStatus.PLANNED
        and job.planned_start_at is not None
        and job.planned_start_at > now
    ):
        base = job.planned_start_at
    remaining_minutes = 0
    stage_estimates = []
    for stage in stages:
        planned = stage.planned_duration_minutes or 0
        if stage.status == StageStatus.COMPLETED:
            estimated = 0
        elif (
            stage.status == StageStatus.IN_PROGRESS
            and stage.actual_start_at is not None
        ):
            elapsed = max(0, int((now - stage.actual_start_at).total_seconds() // 60))
            estimated = max(planned - elapsed, 0)
        else:
            estimated = planned
        remaining_minutes += estimated
        stage_estimates.append(
            {
                "stage_id": str(stage.id),
                "code": stage.code,
                "status": stage.status,
                "planned_duration_minutes": planned,
                "estimated_minutes": estimated,
            }
        )
    estimated_completion = base + timedelta(minutes=remaining_minutes)
    return {
        "job_id": str(job.id),
        "available": True,
        "reason": None,
        "estimated_completion_at": _iso(estimated_completion),
        "estimated_remaining_minutes": remaining_minutes,
        "missing_durations": [],
        "stage_estimates": stage_estimates,
    }


def record_actual_cost(
    *,
    actor,
    job_id,
    actual_cost_toman,
    reason,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["record_cost"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_cost = _clean_toman(actual_cost_toman, "actual_cost_toman", allow_none=False)
    clean_reason = _clean_text(reason, "reason", max_length=MAX_REASON_LENGTH)
    request_hash = _hash_payload(
        {
            "job_id": str(job_id),
            "actual_cost_toman": clean_cost,
            "reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job = _lock_job(job_id)
        if job.status == JobStatus.PLANNED:
            raise InvalidProductionState(
                "Actual cost can only be recorded after production starts."
            )
        before = _serialize_job(job)
        job.actual_cost_toman = clean_cost
        job.cost_reason = clean_reason
        job.updated_by = actor
        job.save()
        _audit(
            action="production.job.actual_cost_recorded",
            entity_type="ProductionJob",
            entity_id=job.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            before=before,
            after=_serialize_job(job),
        )
        return job

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_JOB_COST,
        key=key,
        request_hash=request_hash,
        result_type="ProductionJob",
        model=ProductionJob,
        handler=handler,
        response_builder=_serialize_job,
        request_id=request_id,
    )


# --- Stage assignments and execution ----------------------------------------


def _resolve_job_stage(job_id, stage_id):
    job = _get_or_not_found(ProductionJob, job_id, "production job")
    stage = _get_or_not_found(ProductionStage, stage_id, "production stage")
    if stage.job_id != job.id:
        raise InvalidProductionInput(
            "The production stage does not belong to the selected job.",
            field="stage_id",
        )
    return job, stage


def assign_machine(
    *,
    actor,
    job_id,
    stage_id,
    machine_id,
    notes="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_job"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "job_id": str(job_id),
            "stage_id": str(stage_id),
            "machine_id": str(machine_id),
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.machines.models import Machine
        from apps.machines.services import ensure_machine_available

        job, stage = _resolve_job_stage(job_id, stage_id)
        acquire_transaction_locks(
            [job_scope(job.id), stage_scope(stage.id), f"machines:machine:{machine_id}"]
        )
        job = ProductionJob.objects.select_for_update().get(pk=job.pk)
        stage = ProductionStage.objects.select_for_update().get(pk=stage.pk)
        machine = _get_or_not_found(Machine, machine_id, "machine")
        if job.status == JobStatus.COMPLETED:
            raise InvalidProductionState(
                "Cannot assign a machine to a completed production job."
            )
        if stage.status == StageStatus.COMPLETED:
            raise InvalidProductionState(
                "Cannot assign a machine to a completed production stage."
            )
        if stage.status == StageStatus.IN_PROGRESS:
            raise InvalidProductionState(
                "Cannot replace the machine while the stage is in progress."
            )
        if ProductionAssignment.objects.filter(stage=stage, is_active=True).exists():
            raise ProductionConflict(
                "The stage already has an active machine assignment."
            )
        _call_machine(ensure_machine_available, machine)
        _ensure_machine_capability(machine, job)
        assignment = ProductionAssignment.objects.create(
            stage=stage,
            machine=machine,
            is_active=True,
            assigned_by=actor,
            assigned_at=database_now(),
            notes=clean_notes,
            request_id=request_id,
        )
        _audit(
            action="production.stage.machine_assigned",
            entity_type="ProductionAssignment",
            entity_id=assignment.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_machine_assignment(assignment),
        )
        return assignment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_ASSIGN_MACHINE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionAssignment",
        model=ProductionAssignment,
        handler=handler,
        response_builder=_serialize_machine_assignment,
        request_id=request_id,
    )


def assign_operator(
    *,
    actor,
    job_id,
    stage_id,
    operator_id,
    notes="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_job"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "job_id": str(job_id),
            "stage_id": str(stage_id),
            "operator_id": str(operator_id),
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from django.contrib.auth import get_user_model
        from apps.machines.models import MachineOperatorAssignment
        from apps.machines.services import is_operator_authorized

        User = get_user_model()
        job, stage = _resolve_job_stage(job_id, stage_id)
        acquire_transaction_locks([job_scope(job.id), stage_scope(stage.id)])
        job = ProductionJob.objects.select_for_update().get(pk=job.pk)
        stage = ProductionStage.objects.select_for_update().get(pk=stage.pk)
        operator = _get_or_not_found(User, operator_id, "operator")
        if not operator.is_active or not operator.is_staff:
            raise InvalidProductionInput(
                "The operator must be an active staff user.", field="operator_id"
            )
        if job.status == JobStatus.COMPLETED:
            raise InvalidProductionState(
                "Cannot assign an operator to a completed production job."
            )
        if stage.status == StageStatus.COMPLETED:
            raise InvalidProductionState(
                "Cannot assign an operator to a completed production stage."
            )
        if OperatorAssignment.objects.filter(
            stage=stage, operator=operator, is_active=True
        ).exists():
            raise ProductionConflict(
                "The operator is already actively assigned to this stage."
            )
        active_machine = (
            ProductionAssignment.objects.filter(stage=stage, is_active=True)
            .select_related("machine")
            .first()
        )
        if active_machine is not None:
            if not is_operator_authorized(active_machine.machine_id, operator.id):
                raise ProductionStageBlocked(
                    "The operator is not authorized for the assigned machine."
                )
            machine = active_machine.machine
        else:
            if not MachineOperatorAssignment.objects.filter(
                operator=operator, is_active=True
            ).exists():
                raise ProductionStageBlocked(
                    "The operator is not authorized for any machine."
                )
            machine = None
        assignment = OperatorAssignment.objects.create(
            stage=stage,
            operator=operator,
            machine=machine,
            is_active=True,
            assigned_by=actor,
            assigned_at=database_now(),
            notes=clean_notes,
            request_id=request_id,
        )
        _audit(
            action="production.stage.operator_assigned",
            entity_type="OperatorAssignment",
            entity_id=assignment.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_operator_assignment(assignment),
        )
        return assignment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_ASSIGN_OPERATOR,
        key=key,
        request_hash=request_hash,
        result_type="OperatorAssignment",
        model=OperatorAssignment,
        handler=handler,
        response_builder=_serialize_operator_assignment,
        request_id=request_id,
    )


def start_stage(*, actor, stage_id, idempotency_key, request_id=""):
    _require_permission(actor, PRODUCTION_PERMISSIONS["execute"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    request_hash = _hash_payload(
        {
            "stage_id": str(stage_id),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job, stage = _lock_stage_and_job(stage_id)
        if job.status != JobStatus.IN_PROGRESS:
            raise InvalidProductionState(
                "The production job must be in progress to start a stage."
            )
        if stage.status != StageStatus.PENDING:
            raise InvalidProductionState("Only pending stages can be started.")
        machine, operator = _validate_stage_ready_to_run(job, stage)
        _open_stage_log(
            actor=actor,
            machine=machine,
            job=job,
            stage=stage,
            operator=operator,
            request_id=request_id,
        )
        before = _serialize_stage(stage)
        stage.status = StageStatus.IN_PROGRESS
        stage.actual_start_at = database_now()
        stage.pause_reason = ""
        stage.save()
        _audit(
            action="production.stage.started",
            entity_type="ProductionStage",
            entity_id=stage.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_stage(stage),
        )
        return stage

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_STAGE_START,
        key=key,
        request_hash=request_hash,
        result_type="ProductionStage",
        model=ProductionStage,
        handler=handler,
        response_builder=_serialize_stage,
        request_id=request_id,
    )


def pause_stage(
    *, actor, stage_id, reason, idempotency_key, request_id=""
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["execute"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_reason = _clean_text(reason, "reason", max_length=MAX_REASON_LENGTH)
    request_hash = _hash_payload(
        {
            "stage_id": str(stage_id),
            "reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job, stage = _lock_stage_and_job(stage_id)
        if job.status != JobStatus.IN_PROGRESS:
            raise InvalidProductionState(
                "The production job must be in progress to pause a stage."
            )
        if stage.status != StageStatus.IN_PROGRESS:
            raise InvalidProductionState("Only in-progress stages can be paused.")
        _close_stage_log(
            actor=actor,
            stage=stage,
            good_quantity=stage.good_quantity,
            defective_quantity=stage.defective_quantity,
            notes=clean_reason,
            request_id=request_id,
        )
        before = _serialize_stage(stage)
        stage.status = StageStatus.PAUSED
        stage.pause_reason = clean_reason
        stage.save()
        _audit(
            action="production.stage.paused",
            entity_type="ProductionStage",
            entity_id=stage.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            before=before,
            after=_serialize_stage(stage),
        )
        return stage

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_STAGE_PAUSE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionStage",
        model=ProductionStage,
        handler=handler,
        response_builder=_serialize_stage,
        request_id=request_id,
    )


def resume_stage(*, actor, stage_id, idempotency_key, request_id=""):
    _require_permission(actor, PRODUCTION_PERMISSIONS["execute"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    request_hash = _hash_payload(
        {
            "stage_id": str(stage_id),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job, stage = _lock_stage_and_job(stage_id)
        if job.status != JobStatus.IN_PROGRESS:
            raise InvalidProductionState(
                "The production job must be in progress to resume a stage."
            )
        if stage.status != StageStatus.PAUSED:
            raise InvalidProductionState("Only paused stages can be resumed.")
        machine, operator = _validate_stage_ready_to_run(job, stage)
        _open_stage_log(
            actor=actor,
            machine=machine,
            job=job,
            stage=stage,
            operator=operator,
            request_id=request_id,
        )
        before = _serialize_stage(stage)
        stage.status = StageStatus.IN_PROGRESS
        stage.pause_reason = ""
        stage.save()
        _audit(
            action="production.stage.resumed",
            entity_type="ProductionStage",
            entity_id=stage.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_stage(stage),
        )
        return stage

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_STAGE_RESUME,
        key=key,
        request_hash=request_hash,
        result_type="ProductionStage",
        model=ProductionStage,
        handler=handler,
        response_builder=_serialize_stage,
        request_id=request_id,
    )


def complete_stage(
    *,
    actor,
    stage_id,
    good_quantity,
    defective_quantity,
    notes="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["execute"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_good = _clean_int(
        good_quantity, "good_quantity", minimum=0, maximum=2_147_483_647
    )
    clean_defective = _clean_int(
        defective_quantity, "defective_quantity", minimum=0, maximum=2_147_483_647
    )
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "stage_id": str(stage_id),
            "good_quantity": clean_good,
            "defective_quantity": clean_defective,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job, stage = _lock_stage_and_job(stage_id)
        if job.status != JobStatus.IN_PROGRESS:
            raise InvalidProductionState(
                "The production job must be in progress to complete a stage."
            )
        if stage.status != StageStatus.IN_PROGRESS:
            raise InvalidProductionState("Only in-progress stages can be completed.")
        if ProductionIssue.objects.filter(
            job=job, status=IssueStatus.OPEN, is_blocking=True
        ).exists():
            raise ProductionStageBlocked(
                "The production job has an open blocking issue."
            )
        _close_stage_log(
            actor=actor,
            stage=stage,
            good_quantity=clean_good,
            defective_quantity=clean_defective,
            notes=clean_notes,
            request_id=request_id,
        )
        before = _serialize_stage(stage)
        stage.status = StageStatus.COMPLETED
        stage.actual_end_at = database_now()
        stage.pause_reason = ""
        stage.good_quantity = clean_good
        stage.defective_quantity = clean_defective
        if clean_notes:
            stage.notes = clean_notes
        stage.save()
        _audit(
            action="production.stage.completed",
            entity_type="ProductionStage",
            entity_id=stage.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_stage(stage),
        )
        return stage

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_STAGE_COMPLETE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionStage",
        model=ProductionStage,
        handler=handler,
        response_builder=_serialize_stage,
        request_id=request_id,
    )


# --- Material usage and waste ------------------------------------------------


def _require_stage_in_progress_for_consumption(job, stage):
    if job.status != JobStatus.IN_PROGRESS:
        raise InvalidProductionState(
            "The production job must be in progress to record consumption."
        )
    if stage.status != StageStatus.IN_PROGRESS:
        raise InvalidProductionState(
            "The production stage must be in progress to record consumption."
        )


def record_material_usage(
    *,
    actor,
    stage_id,
    material_id,
    location_id,
    quantity,
    reason,
    lot_id=None,
    reservation_id=None,
    idempotency_key,
    request_id="",
):
    _require_permissions(
        actor,
        [
            PRODUCTION_PERMISSIONS["record_usage"],
            INVENTORY_CONSUME_PERMISSION,
        ],
    )
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_quantity = _clean_quantity(quantity, "quantity")
    clean_reason = _clean_text(reason, "reason", max_length=MAX_REASON_LENGTH)
    request_hash = _hash_payload(
        {
            "stage_id": str(stage_id),
            "material_id": str(material_id),
            "location_id": str(location_id),
            "quantity": str(clean_quantity),
            "reason": clean_reason,
            "lot_id": str(lot_id) if lot_id else None,
            "reservation_id": str(reservation_id) if reservation_id else None,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.inventory import services as inventory_services
        from apps.inventory.models import Material

        job, stage = _lock_stage_and_job(stage_id)
        _require_stage_in_progress_for_consumption(job, stage)
        material = _get_or_not_found(Material, material_id, "material")
        usage_id = uuid.uuid4()
        inventory_usage = inventory_services.consume_stock(
            actor=actor,
            material_id=material.id,
            location_id=location_id,
            quantity=clean_quantity,
            unit=material.unit,
            reason=clean_reason,
            lot_id=lot_id,
            reservation_id=reservation_id,
            reference_type="production_job",
            reference_id=job.id,
            idempotency_key=key,
            request_id=request_id,
        )
        usage = ProductionMaterialUsage.objects.create(
            id=usage_id,
            job=job,
            stage=stage,
            material=material,
            location_id=location_id,
            lot_id=lot_id,
            reservation_id=reservation_id,
            quantity=inventory_usage.quantity,
            unit=inventory_usage.unit,
            inventory_usage=inventory_usage,
            recorded_by=actor,
            request_id=request_id,
        )
        _audit(
            action="production.material_usage.recorded",
            entity_type="ProductionMaterialUsage",
            entity_id=usage.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            after=_serialize_material_usage(usage),
        )
        return usage

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_USAGE_RECORD,
        key=key,
        request_hash=request_hash,
        result_type="ProductionMaterialUsage",
        model=ProductionMaterialUsage,
        handler=handler,
        response_builder=_serialize_material_usage,
        request_id=request_id,
    )


def record_production_waste(
    *,
    actor,
    stage_id,
    quantity,
    reason,
    unit=None,
    material_id=None,
    location_id=None,
    lot_id=None,
    reservation_id=None,
    idempotency_key,
    request_id="",
):
    _require_permissions(
        actor,
        [
            PRODUCTION_PERMISSIONS["record_usage"],
            INVENTORY_CONSUME_PERMISSION,
        ],
    )
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_quantity = _clean_quantity(quantity, "quantity")
    clean_reason = _clean_text(reason, "reason", max_length=MAX_REASON_LENGTH)
    if bool(material_id) != bool(location_id):
        raise InvalidProductionInput(
            "material_id and location_id must be provided together.",
            field="material_id",
        )
    if reservation_id and not material_id:
        raise InvalidProductionInput(
            "A reservation requires a material and location.",
            field="reservation_id",
        )
    if lot_id and not material_id:
        raise InvalidProductionInput(
            "A lot requires a material and location.", field="lot_id"
        )
    clean_unit = None
    if unit is not None:
        clean_unit = _clean_text(unit, "unit", max_length=32)
    if not material_id and not clean_unit:
        raise InvalidProductionInput(
            "unit is required for non-material waste.", field="unit"
        )
    request_hash = _hash_payload(
        {
            "stage_id": str(stage_id),
            "material_id": str(material_id) if material_id else None,
            "location_id": str(location_id) if location_id else None,
            "lot_id": str(lot_id) if lot_id else None,
            "reservation_id": str(reservation_id) if reservation_id else None,
            "quantity": str(clean_quantity),
            "unit": clean_unit,
            "reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.inventory import services as inventory_services
        from apps.inventory.models import Material

        job, stage = _lock_stage_and_job(stage_id)
        _require_stage_in_progress_for_consumption(job, stage)
        waste_id = uuid.uuid4()
        material = None
        inventory_usage = None
        if material_id:
            material = _get_or_not_found(Material, material_id, "material")
            if clean_unit is not None and clean_unit != material.unit:
                raise InvalidProductionInput(
                    "The waste unit must match the material unit.", field="unit"
                )
            effective_unit = material.unit
            inventory_usage = inventory_services.consume_stock(
                actor=actor,
                material_id=material.id,
                location_id=location_id,
                quantity=clean_quantity,
                unit=effective_unit,
                reason=clean_reason,
                lot_id=lot_id,
                reservation_id=reservation_id,
                reference_type="production_waste",
                reference_id=waste_id,
                idempotency_key=key,
                request_id=request_id,
            )
            stored_quantity = inventory_usage.quantity
        else:
            effective_unit = clean_unit
            stored_quantity = clean_quantity
        waste = ProductionWaste.objects.create(
            id=waste_id,
            job=job,
            stage=stage,
            material=material,
            location_id=location_id if material_id else None,
            lot_id=lot_id if material_id else None,
            inventory_usage=inventory_usage,
            quantity=stored_quantity,
            unit=effective_unit,
            reason=clean_reason,
            recorded_by=actor,
            request_id=request_id,
        )
        _audit(
            action="production.waste.recorded",
            entity_type="ProductionWaste",
            entity_id=waste.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            after=_serialize_waste(waste),
        )
        return waste

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_WASTE_RECORD,
        key=key,
        request_hash=request_hash,
        result_type="ProductionWaste",
        model=ProductionWaste,
        handler=handler,
        response_builder=_serialize_waste,
        request_id=request_id,
    )


# --- Issues ------------------------------------------------------------------


def create_production_issue(
    *,
    actor,
    job_id,
    issue_type,
    title,
    stage_id=None,
    description="",
    is_blocking=False,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_job"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_type = _clean_issue_type(issue_type)
    clean_title = _clean_text(title, "title", max_length=MAX_TITLE_LENGTH)
    clean_description = _clean_text(
        description, "description", max_length=MAX_DESCRIPTION_LENGTH, required=False
    )
    clean_blocking = _clean_bool(is_blocking, "is_blocking")
    request_hash = _hash_payload(
        {
            "job_id": str(job_id),
            "stage_id": str(stage_id) if stage_id else None,
            "issue_type": clean_type,
            "title": clean_title,
            "description": clean_description,
            "is_blocking": clean_blocking,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job, stage = (
            _resolve_job_stage(job_id, stage_id)
            if stage_id
            else (_get_or_not_found(ProductionJob, job_id, "production job"), None)
        )
        issue = ProductionIssue.objects.create(
            job=job,
            stage=stage,
            issue_type=clean_type,
            title=clean_title,
            description=clean_description,
            is_blocking=clean_blocking,
            status=IssueStatus.OPEN,
            created_by=actor,
            request_id=request_id,
        )
        _audit(
            action="production.issue.created",
            entity_type="ProductionIssue",
            entity_id=issue.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_issue(issue),
        )
        return issue

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_ISSUE_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionIssue",
        model=ProductionIssue,
        handler=handler,
        response_builder=_serialize_issue,
        request_id=request_id,
    )


def resolve_production_issue(
    *, actor, issue_id, resolution_note, idempotency_key, request_id=""
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_job"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_note = _clean_text(
        resolution_note, "resolution_note", max_length=MAX_REASON_LENGTH
    )
    request_hash = _hash_payload(
        {
            "issue_id": str(issue_id),
            "resolution_note": clean_note,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        issue = _get_or_not_found(ProductionIssue, issue_id, "production issue")
        acquire_transaction_lock(job_scope(issue.job_id))
        issue = ProductionIssue.objects.select_for_update().get(pk=issue.pk)
        if issue.status != IssueStatus.OPEN:
            raise InvalidProductionState("Only open production issues can be resolved.")
        before = _serialize_issue(issue)
        issue.status = IssueStatus.RESOLVED
        issue.resolution_note = clean_note
        issue.resolved_by = actor
        issue.resolved_at = database_now()
        issue.save()
        _audit(
            action="production.issue.resolved",
            entity_type="ProductionIssue",
            entity_id=issue.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_note,
            before=before,
            after=_serialize_issue(issue),
        )
        return issue

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_ISSUE_RESOLVE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionIssue",
        model=ProductionIssue,
        handler=handler,
        response_builder=_serialize_issue,
        request_id=request_id,
    )


# --- Quality checks ----------------------------------------------------------


def _clean_checklist(checklist) -> list:
    if checklist is None:
        return []
    if not isinstance(checklist, list):
        raise InvalidProductionInput("checklist must be a list.", field="checklist")
    if len(checklist) > MAX_CHECKLIST_ITEMS:
        raise InvalidProductionInput(
            "checklist contains too many items.", field="checklist"
        )
    try:
        encoded = json.dumps(checklist, ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise InvalidProductionInput(
            "checklist must be JSON serializable.", field="checklist"
        ) from exc
    if len(encoded.encode("ascii")) > MAX_JSON_BYTES:
        raise InvalidProductionInput("checklist is too large.", field="checklist")
    return checklist


def create_quality_check(
    *,
    actor,
    job_id,
    checklist=None,
    stage_id=None,
    notes="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_qc"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_checklist = _clean_checklist(checklist)
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "job_id": str(job_id),
            "stage_id": str(stage_id) if stage_id else None,
            "checklist": clean_checklist,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job, stage = (
            _resolve_job_stage(job_id, stage_id)
            if stage_id
            else (_get_or_not_found(ProductionJob, job_id, "production job"), None)
        )
        check = ProductionQualityCheck.objects.create(
            job=job,
            stage=stage,
            status=QualityCheckStatus.PENDING,
            checklist=clean_checklist,
            notes=clean_notes,
            created_by=actor,
            request_id=request_id,
        )
        _audit(
            action="production.quality_check.created",
            entity_type="ProductionQualityCheck",
            entity_id=check.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_quality_check(check),
        )
        return check

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_QC_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionQualityCheck",
        model=ProductionQualityCheck,
        handler=handler,
        response_builder=_serialize_quality_check,
        request_id=request_id,
    )


def decide_quality_check(
    *, actor, check_id, status, notes="", idempotency_key, request_id=""
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_qc"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if status not in {QualityCheckStatus.PASSED, QualityCheckStatus.FAILED}:
        raise InvalidProductionInput(
            "status must be passed or failed.", field="status"
        )
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "check_id": str(check_id),
            "status": status,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        check = _get_or_not_found(
            ProductionQualityCheck, check_id, "quality check"
        )
        acquire_transaction_lock(job_scope(check.job_id))
        check = ProductionQualityCheck.objects.select_for_update().get(pk=check.pk)
        if check.status != QualityCheckStatus.PENDING:
            raise InvalidProductionState(
                "Only pending quality checks can be decided."
            )
        before = _serialize_quality_check(check)
        check.status = status
        if clean_notes:
            check.notes = clean_notes
        check.checked_by = actor
        check.checked_at = database_now()
        check.save()
        _audit(
            action="production.quality_check.decided",
            entity_type="ProductionQualityCheck",
            entity_id=check.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_quality_check(check),
        )
        return check

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_QC_DECIDE,
        key=key,
        request_hash=request_hash,
        result_type="ProductionQualityCheck",
        model=ProductionQualityCheck,
        handler=handler,
        response_builder=_serialize_quality_check,
        request_id=request_id,
    )


# --- Outsourcing -------------------------------------------------------------


def create_outsourced_production(
    *,
    actor,
    job_id,
    supplier_name,
    stage_id=None,
    description="",
    cost_toman=None,
    external_reference="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_outsourcing"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_supplier = _clean_text(
        supplier_name, "supplier_name", max_length=MAX_SUPPLIER_NAME_LENGTH
    )
    clean_description = _clean_text(
        description, "description", max_length=MAX_DESCRIPTION_LENGTH, required=False
    )
    clean_cost = _clean_toman(cost_toman, "cost_toman", allow_none=True)
    clean_reference = _clean_text(
        external_reference,
        "external_reference",
        max_length=MAX_EXTERNAL_REFERENCE_LENGTH,
        required=False,
    )
    request_hash = _hash_payload(
        {
            "job_id": str(job_id),
            "stage_id": str(stage_id) if stage_id else None,
            "supplier_name": clean_supplier,
            "description": clean_description,
            "cost_toman": clean_cost,
            "external_reference": clean_reference,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        job, stage = (
            _resolve_job_stage(job_id, stage_id)
            if stage_id
            else (_get_or_not_found(ProductionJob, job_id, "production job"), None)
        )
        record = OutsourcedProduction.objects.create(
            job=job,
            stage=stage,
            supplier_name=clean_supplier,
            description=clean_description,
            status=OutsourcingStatus.PLANNED,
            cost_toman=clean_cost,
            external_reference=clean_reference,
            created_by=actor,
            request_id=request_id,
        )
        _audit(
            action="production.outsourcing.created",
            entity_type="OutsourcedProduction",
            entity_id=record.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_outsourcing(record),
        )
        return record

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_OUTSOURCING_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="OutsourcedProduction",
        model=OutsourcedProduction,
        handler=handler,
        response_builder=_serialize_outsourcing,
        request_id=request_id,
    )


def start_outsourced_production(
    *, actor, outsourcing_id, idempotency_key, request_id=""
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_outsourcing"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    request_hash = _hash_payload(
        {
            "outsourcing_id": str(outsourcing_id),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        record = _get_or_not_found(
            OutsourcedProduction, outsourcing_id, "outsourced production"
        )
        acquire_transaction_lock(job_scope(record.job_id))
        record = OutsourcedProduction.objects.select_for_update().get(pk=record.pk)
        if record.status != OutsourcingStatus.PLANNED:
            raise InvalidProductionState(
                "Only planned outsourced production can be started."
            )
        before = _serialize_outsourcing(record)
        record.status = OutsourcingStatus.IN_PROGRESS
        record.actual_start_at = database_now()
        record.save()
        _audit(
            action="production.outsourcing.started",
            entity_type="OutsourcedProduction",
            entity_id=record.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_outsourcing(record),
        )
        return record

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_OUTSOURCING_START,
        key=key,
        request_hash=request_hash,
        result_type="OutsourcedProduction",
        model=OutsourcedProduction,
        handler=handler,
        response_builder=_serialize_outsourcing,
        request_id=request_id,
    )


def complete_outsourced_production(
    *,
    actor,
    outsourcing_id,
    cost_toman=None,
    external_reference="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, PRODUCTION_PERMISSIONS["manage_outsourcing"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_cost = _clean_toman(cost_toman, "cost_toman", allow_none=True)
    clean_reference = _clean_text(
        external_reference,
        "external_reference",
        max_length=MAX_EXTERNAL_REFERENCE_LENGTH,
        required=False,
    )
    request_hash = _hash_payload(
        {
            "outsourcing_id": str(outsourcing_id),
            "cost_toman": clean_cost,
            "external_reference": clean_reference,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        record = _get_or_not_found(
            OutsourcedProduction, outsourcing_id, "outsourced production"
        )
        acquire_transaction_lock(job_scope(record.job_id))
        record = OutsourcedProduction.objects.select_for_update().get(pk=record.pk)
        if record.status != OutsourcingStatus.IN_PROGRESS:
            raise InvalidProductionState(
                "Only in-progress outsourced production can be completed."
            )
        before = _serialize_outsourcing(record)
        record.status = OutsourcingStatus.COMPLETED
        record.actual_end_at = database_now()
        if clean_cost is not None:
            record.cost_toman = clean_cost
        if clean_reference:
            record.external_reference = clean_reference
        record.save()
        _audit(
            action="production.outsourcing.completed",
            entity_type="OutsourcedProduction",
            entity_id=record.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_serialize_outsourcing(record),
        )
        return record

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_OUTSOURCING_COMPLETE,
        key=key,
        request_hash=request_hash,
        result_type="OutsourcedProduction",
        model=OutsourcedProduction,
        handler=handler,
        response_builder=_serialize_outsourcing,
        request_id=request_id,
    )


# --- Delivery readiness guard (Sprint 7) ------------------------------------


def evaluate_order_delivery_readiness(order_id) -> dict:
    """Evaluate whether an order's production/QC state permits dispatch.

    Requires at least one production job, every job completed, no open
    blocking production issue, and the latest quality check for every stage
    that requires one to be passed. Fails closed with explicit blockers.
    """
    from apps.orders.models import Order

    order = _get_or_not_found(Order, order_id, "order")
    jobs = list(
        ProductionJob.objects.filter(order=order).order_by("created_at", "id")
    )
    blockers = []
    if not jobs:
        blockers.append(
            {
                "code": "no_production_jobs",
                "message": "The order has no production jobs.",
            }
        )
    incomplete = [
        str(job.pk) for job in jobs if job.status != JobStatus.COMPLETED
    ]
    if incomplete:
        blockers.append(
            {
                "code": "incomplete_production_jobs",
                "message": "All production jobs for the order must be completed.",
                "job_ids": incomplete,
            }
        )
    open_issues = list(
        ProductionIssue.objects.filter(
            job__order=order, status=IssueStatus.OPEN, is_blocking=True
        )
        .order_by("created_at", "id")
        .values_list("pk", flat=True)
    )
    if open_issues:
        blockers.append(
            {
                "code": "open_blocking_issues",
                "message": "The order has open blocking production issues.",
                "issue_ids": [str(issue_id) for issue_id in open_issues],
            }
        )
    failed_quality_checks = []
    for job in jobs:
        stages = ProductionStage.objects.filter(
            job=job, requires_quality_check=True
        ).order_by("sequence", "id")
        for stage in stages:
            latest = (
                ProductionQualityCheck.objects.filter(job=job, stage=stage)
                .order_by("-created_at", "-id")
                .first()
            )
            if latest is None or latest.status != QualityCheckStatus.PASSED:
                failed_quality_checks.append(
                    {
                        "job_id": str(job.pk),
                        "stage_id": str(stage.pk),
                        "stage_code": stage.code,
                        "quality_check_status": latest.status if latest else None,
                    }
                )
    if failed_quality_checks:
        blockers.append(
            {
                "code": "required_quality_check_not_passed",
                "message": (
                    "Every required stage quality check must have a passed "
                    "latest result."
                ),
                "stages": failed_quality_checks,
            }
        )
    return {
        "ready": not blockers,
        "order_id": str(order.pk),
        "job_count": len(jobs),
        "blockers": blockers,
    }


def ensure_order_ready_for_delivery(*, order_id) -> dict:
    result = evaluate_order_delivery_readiness(order_id)
    if not result["ready"]:
        raise ProductionNotReady(blockers=result["blockers"])
    return result
