"""Transactional services for the Sprint 5 Prepress domain.

Approval records are bound to exact immutable FileVersion rows. Any new file
version revokes prior active approvals (service and PostgreSQL trigger backstop),
and production readiness fails closed unless every current file version has an
active approval, successful processing and no open blocking inspection issue.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import timezone as dt_timezone

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction

from apps.audit.services import record_audit
from apps.files.constants import (
    FILE_PROCESSING_MAX_ATTEMPTS,
    MALWARE_SCAN_STATUS,
    ProcessingJobStatus,
    ProcessingJobType,
    SUPPORTED_FORMATS,
)
from apps.files.errors import FileIntegrityError
from apps.files.models import (
    DesignFile,
    FileChecksum,
    FileProcessingJob,
    FileVersion,
)
from apps.files.storage import (
    compute_stored_sha256,
    detect_format,
    extract_basic_metadata,
)
from apps.files.selectors import current_version_for

from .constants import (
    APPROVAL_FORBIDDEN_ORDER_STATUSES,
    CHECK_STATUS_FAILED,
    CHECK_STATUS_NOT_AVAILABLE,
    CHECK_STATUS_PASSED,
    CODE_REGEX,
    HASH_REGEX,
    IDEMPOTENCY_KEY_REGEX,
    MAX_APPROVAL_TEXT_LENGTH,
    MAX_CHECK_ENTRIES,
    MAX_CHECKS_BYTES,
    MAX_CODE_LENGTH,
    MAX_CONFIG_BYTES,
    MAX_DESCRIPTION_LENGTH,
    MAX_LABEL_LENGTH,
    MAX_PROFILE_NAME_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_SUMMARY_LENGTH,
    MAX_TITLE_LENGTH,
    OPERATION_APPROVAL_CREATE,
    OPERATION_INSPECTION_CREATE,
    OPERATION_ISSUE_CREATE,
    OPERATION_ISSUE_RESOLVE,
    OPERATION_PROFILE_CREATE,
    OPERATION_PROFILE_UPDATE,
    OPERATION_REVISION_REQUEST,
    PREPRESS_PERMISSIONS,
    ApprovalEventType,
    ApprovalStatus,
    CheckType,
    InspectionSource,
    InspectionStatus,
    IssueSeverity,
    IssueStatus,
)
from .errors import (
    ApprovalAlreadyActive,
    ApprovalBlockedByInspection,
    ApprovalVersionNotCurrent,
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidPrepressInput,
    PrepressConflict,
    PrepressError,
    PrepressIntegrityError,
    PrepressNotFound,
    PrepressPermissionDenied,
    ProcessingNotReady,
    ProductionNotReady,
)
from .locking import (
    acquire_transaction_lock,
    database_now,
    prepress_order_scope,
    prepress_version_scope,
)
from .models import (
    ApprovalEvent,
    FileApproval,
    PrepressChecklist,
    PrepressIdempotencyRecord,
    PrepressInspection,
    PrepressIssue,
    PrepressProfile,
)

_IDEMPOTENCY_KEY_RE = re.compile(IDEMPOTENCY_KEY_REGEX)
_HASH_RE = re.compile(HASH_REGEX)
_CODE_RE = re.compile(CODE_REGEX)

_READINESS_BLOCKED_STATUSES = APPROVAL_FORBIDDEN_ORDER_STATUSES | {"on_hold"}
_DEEP_CHECK_CODES = (
    "bleed",
    "safe_margin",
    "embedded_fonts",
    "color_profile",
    "out_of_bounds",
    "image_quality",
    "blank_pages",
    "order_match",
)
_AVAILABLE_CHECK_TYPES = {
    CheckType.INTEGRITY: "integrity",
    CheckType.CHECKSUM: "checksum",
    CheckType.SIZE: "size",
    CheckType.FORMAT: "format",
    CheckType.METADATA: "metadata",
}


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
        raise PrepressPermissionDenied("A saved authenticated actor is required.")
    if not getattr(actor, "is_active", False):
        raise PrepressPermissionDenied("The actor account is not active.")
    return actor


def _require_staff(actor):
    _require_active_actor(actor)
    if not getattr(actor, "is_staff", False):
        raise PrepressPermissionDenied("A staff actor is required.")
    return actor


def _require_permission(actor, permission: str):
    _require_staff(actor)
    if not actor.has_perm(permission):
        raise PrepressPermissionDenied(f"Missing permission: {permission}")
    return actor


def _clean_request_id(request_id) -> str:
    if request_id is None:
        return ""
    if not isinstance(request_id, str):
        raise InvalidPrepressInput(
            "request_id must be a string.", field="request_id"
        )
    request_id = request_id.strip()
    if len(request_id) > MAX_REQUEST_ID_LENGTH:
        raise InvalidPrepressInput("request_id is too long.", field="request_id")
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
        f"prepress:idempotency:{actor_scope}:{operation}:{key}"
    )


def _existing_idempotency(
    *, actor_scope: str, operation: str, key: str, request_hash: str
):
    record = PrepressIdempotencyRecord.objects.filter(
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
    return PrepressIdempotencyRecord.objects.create(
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
        raise PrepressIntegrityError(
            "The idempotency record points to the wrong result type."
        )
    try:
        return model.objects.get(pk=record.result_id)
    except (model.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise PrepressIntegrityError(
            "The idempotent prepress result no longer exists."
        ) from exc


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
        raise InvalidPrepressInput(f"{field} must be text.", field=field)
    value = value.strip()
    if required and not value:
        raise InvalidPrepressInput(f"{field} is required.", field=field)
    if len(value) > max_length:
        raise InvalidPrepressInput(f"{field} is too long.", field=field)
    return value


def _validate_code(value, *, field: str = "code") -> str:
    value = _clean_text(value, field, max_length=MAX_CODE_LENGTH)
    if not _CODE_RE.fullmatch(value):
        raise InvalidPrepressInput(
            "code must be lowercase letters, digits and underscores.",
            field=field,
        )
    return value


def _json_safe(value, *, depth: int = 0):
    if depth > 6:
        raise InvalidPrepressInput("JSON payload is too deeply nested.")
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        raise InvalidPrepressInput("Floating-point values are not accepted.")
    if isinstance(value, (list, tuple)):
        if len(value) > MAX_CHECK_ENTRIES:
            raise InvalidPrepressInput("JSON list is too long.")
        return [_json_safe(item, depth=depth + 1) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str) or not key or len(key) > 100:
                raise InvalidPrepressInput("JSON keys must be bounded strings.")
            result[key] = _json_safe(item, depth=depth + 1)
        return result
    raise InvalidPrepressInput("Unsupported JSON value type.")


def _validate_checks(checks) -> list[dict]:
    if checks is None:
        return []
    if not isinstance(checks, list):
        raise InvalidPrepressInput("checks must be a list.", field="checks")
    if len(checks) > MAX_CHECK_ENTRIES:
        raise InvalidPrepressInput("checks contains too many entries.", field="checks")
    normalized = []
    for index, entry in enumerate(checks):
        if not isinstance(entry, dict):
            raise InvalidPrepressInput(
                "Each check must be an object.", field="checks"
            )
        unknown = set(entry) - {"code", "label", "status", "detail"}
        if unknown:
            raise InvalidPrepressInput(
                "A check contains unknown fields.", field="checks"
            )
        code = _validate_code(entry.get("code"), field=f"checks[{index}].code")
        label = entry.get("label", "")
        if not isinstance(label, str) or len(label) > MAX_LABEL_LENGTH:
            raise InvalidPrepressInput("Check label is invalid.", field="checks")
        status_value = entry.get("status")
        if status_value not in {
            CHECK_STATUS_PASSED,
            CHECK_STATUS_FAILED,
            CHECK_STATUS_NOT_AVAILABLE,
        }:
            raise InvalidPrepressInput(
                "Check status is invalid.", field="checks"
            )
        detail = entry.get("detail", "")
        if not isinstance(detail, str) or len(detail) > 1000:
            raise InvalidPrepressInput("Check detail is invalid.", field="checks")
        normalized.append(
            {
                "code": code,
                "label": label.strip(),
                "status": status_value,
                "detail": detail.strip(),
            }
        )
    encoded = json.dumps(normalized, ensure_ascii=True, sort_keys=True).encode(
        "ascii"
    )
    if len(encoded) > MAX_CHECKS_BYTES:
        raise InvalidPrepressInput("checks payload is too large.", field="checks")
    return normalized


def _validate_config(config) -> dict:
    if config is None:
        return {}
    if not isinstance(config, dict):
        raise InvalidPrepressInput("config must be an object.", field="config")
    safe = _json_safe(config)
    encoded = json.dumps(safe, ensure_ascii=True, sort_keys=True).encode("ascii")
    if len(encoded) > MAX_CONFIG_BYTES:
        raise InvalidPrepressInput("config is too large.", field="config")
    return safe


def _validate_profile_items(items) -> list[dict]:
    if items is None:
        return []
    if not isinstance(items, list):
        raise InvalidPrepressInput(
            "checklist_items must be a list.", field="checklist_items"
        )
    if len(items) > MAX_CHECK_ENTRIES:
        raise InvalidPrepressInput(
            "checklist_items contains too many entries.",
            field="checklist_items",
        )
    normalized = []
    seen_codes: set[str] = set()
    seen_sequences: set[int] = set()
    for index, entry in enumerate(items):
        if not isinstance(entry, dict):
            raise InvalidPrepressInput(
                "Each checklist item must be an object.", field="checklist_items"
            )
        unknown = set(entry) - {
            "code",
            "label",
            "check_type",
            "severity_on_fail",
            "is_required",
            "sequence",
            "config",
        }
        if unknown:
            raise InvalidPrepressInput(
                "A checklist item contains unknown fields.",
                field="checklist_items",
            )
        code = _validate_code(
            entry.get("code"), field=f"checklist_items[{index}].code"
        )
        if code in seen_codes:
            raise InvalidPrepressInput(
                "Checklist item codes must be unique.", field="checklist_items"
            )
        seen_codes.add(code)
        label = _clean_text(
            entry.get("label"),
            f"checklist_items[{index}].label",
            max_length=MAX_LABEL_LENGTH,
        )
        check_type = entry.get("check_type")
        if check_type not in CheckType.values:
            raise InvalidPrepressInput(
                "check_type is invalid.", field="checklist_items"
            )
        severity = entry.get("severity_on_fail", IssueSeverity.WARNING)
        if severity not in IssueSeverity.values:
            raise InvalidPrepressInput(
                "severity_on_fail is invalid.", field="checklist_items"
            )
        is_required = entry.get("is_required", True)
        if not isinstance(is_required, bool):
            raise InvalidPrepressInput(
                "is_required must be a boolean.", field="checklist_items"
            )
        sequence = entry.get("sequence")
        if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
            raise InvalidPrepressInput(
                "sequence must be a positive integer.", field="checklist_items"
            )
        if sequence in seen_sequences:
            raise InvalidPrepressInput(
                "Checklist item sequences must be unique.",
                field="checklist_items",
            )
        seen_sequences.add(sequence)
        normalized.append(
            {
                "code": code,
                "label": label,
                "check_type": check_type,
                "severity_on_fail": severity,
                "is_required": is_required,
                "sequence": sequence,
                "config": _validate_config(entry.get("config")),
            }
        )
    normalized.sort(key=lambda item: item["sequence"])
    return normalized


def _require_order(order_id, *, for_update: bool = False):
    from apps.orders.models import Order

    queryset = Order.objects.select_related("customer__user")
    if for_update:
        queryset = queryset.select_for_update(of=("self",))
    try:
        return queryset.get(pk=order_id)
    except (Order.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise PrepressNotFound() from exc


def _require_version(version_id, *, for_update: bool = False):
    queryset = FileVersion.objects.select_related(
        "design_file__order__customer__user", "uploaded_by"
    )
    if for_update:
        queryset = queryset.select_for_update(of=("self",))
    try:
        return queryset.get(pk=version_id)
    except (FileVersion.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise PrepressNotFound() from exc


# --- Baseline evaluation and approval revocation ----------------------------


def _baseline_evaluation(version: FileVersion) -> dict:
    """Evaluate storage/checksum/size/format using safe local helpers only."""

    checks: list[dict] = []
    failures: list[tuple[str, str, str]] = []
    metadata: dict = {}
    try:
        size, digest_hex, prefix = compute_stored_sha256(version.storage_key)
        storage_ok = True
    except FileIntegrityError:
        storage_ok = False
        checks.append(
            {
                "code": "integrity",
                "label": "Stored file integrity",
                "status": CHECK_STATUS_FAILED,
                "detail": "The stored file is missing or unreadable.",
            }
        )
        failures.append(
            (
                "file_missing",
                "Stored file is missing",
                "The stored file is missing or unreadable.",
            )
        )

    if storage_ok:
        checks.append(
            {
                "code": "integrity",
                "label": "Stored file integrity",
                "status": CHECK_STATUS_PASSED,
                "detail": "The stored file is readable.",
            }
        )
        checksum_ok = hmac.compare_digest(digest_hex, version.checksum_sha256)
        checksum_record = FileChecksum.objects.filter(file_version=version).first()
        if checksum_record is None:
            checksum_ok = False
        elif not hmac.compare_digest(checksum_record.value, version.checksum_sha256):
            checksum_ok = False
        if checksum_ok:
            checks.append(
                {
                    "code": "checksum",
                    "label": "SHA-256 checksum",
                    "status": CHECK_STATUS_PASSED,
                    "detail": "Stored bytes match the recorded checksum.",
                }
            )
        else:
            detail = "Stored bytes do not match the recorded checksum."
            checks.append(
                {
                    "code": "checksum",
                    "label": "SHA-256 checksum",
                    "status": CHECK_STATUS_FAILED,
                    "detail": detail,
                }
            )
            failures.append(("checksum_mismatch", "Checksum mismatch", detail))

        size_ok = size == version.size_bytes and (
            checksum_record is None or checksum_record.size_bytes == version.size_bytes
        )
        if size_ok:
            checks.append(
                {
                    "code": "size",
                    "label": "File size",
                    "status": CHECK_STATUS_PASSED,
                    "detail": "Stored size matches the recorded size.",
                }
            )
        else:
            detail = "Stored size does not match the recorded size."
            checks.append(
                {
                    "code": "size",
                    "label": "File size",
                    "status": CHECK_STATUS_FAILED,
                    "detail": detail,
                }
            )
            failures.append(("size_mismatch", "Size mismatch", detail))

        detected = detect_format(prefix)
        allowed = frozenset(
            item
            for item in getattr(settings, "FILES_ALLOWED_FORMATS", [])
            if item in SUPPORTED_FORMATS
        )
        format_ok = detected == version.detected_format and detected in allowed
        if format_ok:
            checks.append(
                {
                    "code": "format",
                    "label": "Detected file format",
                    "status": CHECK_STATUS_PASSED,
                    "detail": "Stored bytes match the recorded allowed format.",
                }
            )
        else:
            detail = "Stored content does not match an allowed recorded format."
            checks.append(
                {
                    "code": "format",
                    "label": "Detected file format",
                    "status": CHECK_STATUS_FAILED,
                    "detail": detail,
                }
            )
            failures.append(("format_mismatch", "Format mismatch", detail))

        if format_ok and size_ok:
            try:
                metadata = extract_basic_metadata(
                    version.storage_key, version.detected_format
                )
            except FileIntegrityError:
                metadata = {}
            except OSError:
                metadata = {}
        if metadata:
            checks.append(
                {
                    "code": "metadata",
                    "label": "Basic file metadata",
                    "status": CHECK_STATUS_PASSED,
                    "detail": "Basic metadata was extracted safely.",
                }
            )
        else:
            checks.append(
                {
                    "code": "metadata",
                    "label": "Basic file metadata",
                    "status": CHECK_STATUS_NOT_AVAILABLE,
                    "detail": "No basic metadata could be extracted for this file.",
                }
            )

    checks.append(
        {
            "code": "malware_scan",
            "label": "Malware scan",
            "status": CHECK_STATUS_NOT_AVAILABLE,
            "detail": (
                "No malware scanner is configured; scanning was not performed."
            ),
        }
    )
    for code in _DEEP_CHECK_CODES:
        checks.append(
            {
                "code": code,
                "label": code.replace("_", " ").title(),
                "status": CHECK_STATUS_NOT_AVAILABLE,
                "detail": "No approved parser or threshold is configured for this check.",
            }
        )
    return {
        "checks": checks,
        "failures": failures,
        "metadata": metadata,
        "storage_ok": storage_ok,
        "by_code": {check["code"]: check for check in checks},
    }


def revoke_approvals_for_file_change(
    *,
    design_file: DesignFile,
    actor,
    new_version_number: int,
    request_id: str = "",
    reason: str | None = None,
) -> int:
    """Revoke every active approval of a file when a new version is created."""

    with transaction.atomic():
        now = database_now()
        revocation_reason = reason or (
            f"A new file version ({new_version_number}) invalidated this approval."
        )
        approvals = list(
            FileApproval.objects.select_for_update(of=("self",))
            .select_related("order", "design_file", "file_version")
            .filter(design_file=design_file, status=ApprovalStatus.ACTIVE)
            .order_by("approved_at")
        )
        if not approvals:
            return 0
        actor_user = actor if actor is not None and getattr(actor, "pk", None) else None
        for approval in approvals:
            approval.status = ApprovalStatus.REVOKED
            approval.revoked_at = now
            approval.revoked_by = actor_user
            approval.revocation_reason = revocation_reason
            approval.save(
                update_fields=[
                    "status",
                    "revoked_at",
                    "revoked_by",
                    "revocation_reason",
                    "updated_at",
                ]
            )
            ApprovalEvent.objects.create(
                order=approval.order,
                file_approval=approval,
                design_file=design_file,
                file_version=approval.file_version,
                event_type=ApprovalEventType.REVOKED,
                actor=actor_user,
                system_actor="" if actor_user else "system:file_version_change",
                reason=revocation_reason,
                occurred_at=now,
            )
            record_audit(
                action="prepress.file_approval.revoked",
                entity_type="FileApproval",
                entity_id=str(approval.id),
                actor=actor_user,
                system_actor="" if actor_user else "system:file_version_change",
                request_id=request_id,
                before={
                    "status": ApprovalStatus.ACTIVE,
                    "file_version_id": str(approval.file_version_id),
                },
                after={
                    "status": ApprovalStatus.REVOKED,
                    "new_version_number": new_version_number,
                    "reason": revocation_reason,
                },
            )
        return len(approvals)


# --- Profiles ----------------------------------------------------------------


def create_prepress_profile(
    *,
    actor,
    name,
    idempotency_key: str,
    description: str = "",
    checklist_items=None,
    request_id: str = "",
) -> PrepressProfile:
    actor = _require_active_actor(actor)
    _require_permission(actor, PREPRESS_PERMISSIONS["manage_profile"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_name = _clean_text(
        name, "name", max_length=MAX_PROFILE_NAME_LENGTH
    )
    clean_description = _clean_text(
        description,
        "description",
        max_length=MAX_DESCRIPTION_LENGTH,
        required=False,
    )
    items = _validate_profile_items(checklist_items)

    scope = _actor_scope(actor)
    operation = OPERATION_PROFILE_CREATE
    request_hash = _hash_payload(
        {
            "name": clean_name,
            "description": clean_description,
            "checklist_items": items,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )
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
                expected_type="PrepressProfile",
                model=PrepressProfile,
            )
        try:
            with transaction.atomic():
                profile = PrepressProfile.objects.create(
                    name=clean_name,
                    description=clean_description,
                    is_active=True,
                    created_by=actor,
                )
        except IntegrityError as exc:
            raise PrepressConflict("A prepress profile with this name exists.") from exc
        for item in items:
            PrepressChecklist.objects.create(profile=profile, **item)
        record_audit(
            action="prepress.profile.created",
            entity_type="PrepressProfile",
            entity_id=str(profile.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "name": profile.name,
                "description": profile.description,
                "is_active": profile.is_active,
                "checklist_count": len(items),
            },
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PrepressProfile",
            result_id=profile.id,
            response_hash=_hash_payload(
                {
                    "id": str(profile.id),
                    "name": profile.name,
                    "is_active": profile.is_active,
                }
            ),
        )
        return profile


def update_prepress_profile(
    *,
    actor,
    profile_id,
    updates: dict,
    idempotency_key: str,
    request_id: str = "",
) -> PrepressProfile:
    actor = _require_active_actor(actor)
    _require_permission(actor, PREPRESS_PERMISSIONS["manage_profile"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidPrepressInput("At least one field must be updated.")
    unknown = set(updates) - {"name", "description", "is_active"}
    if unknown:
        raise InvalidPrepressInput("Unknown profile fields.", field="updates")
    normalized: dict = {}
    if "name" in updates:
        normalized["name"] = _clean_text(
            updates["name"], "name", max_length=MAX_PROFILE_NAME_LENGTH
        )
    if "description" in updates:
        normalized["description"] = _clean_text(
            updates["description"],
            "description",
            max_length=MAX_DESCRIPTION_LENGTH,
            required=False,
        )
    if "is_active" in updates:
        if not isinstance(updates["is_active"], bool):
            raise InvalidPrepressInput(
                "is_active must be a boolean.", field="is_active"
            )
        normalized["is_active"] = updates["is_active"]

    scope = _actor_scope(actor)
    operation = OPERATION_PROFILE_UPDATE
    request_hash = _hash_payload(
        {
            "profile_id": str(profile_id),
            "updates": normalized,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )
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
                expected_type="PrepressProfile",
                model=PrepressProfile,
            )
        try:
            profile = PrepressProfile.objects.select_for_update(of=("self",)).get(
                pk=profile_id
            )
        except (PrepressProfile.DoesNotExist, ValueError, DjangoValidationError) as exc:
            raise PrepressNotFound() from exc
        before = {
            "name": profile.name,
            "description": profile.description,
            "is_active": profile.is_active,
        }
        for field, value in normalized.items():
            setattr(profile, field, value)
        try:
            with transaction.atomic():
                profile.save()
        except IntegrityError as exc:
            raise PrepressConflict("A prepress profile with this name exists.") from exc
        record_audit(
            action="prepress.profile.updated",
            entity_type="PrepressProfile",
            entity_id=str(profile.id),
            actor=actor,
            request_id=request_id,
            before=before,
            after={
                "name": profile.name,
                "description": profile.description,
                "is_active": profile.is_active,
            },
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PrepressProfile",
            result_id=profile.id,
            response_hash=_hash_payload(
                {
                    "id": str(profile.id),
                    "name": profile.name,
                    "is_active": profile.is_active,
                }
            ),
        )
        return profile


# --- Automatic and manual inspections ---------------------------------------


def run_automatic_inspection(version_id, request_id: str = "") -> PrepressInspection:
    """Run the idempotent safe baseline inspection for one file version."""

    request_id = _clean_request_id(request_id)
    with transaction.atomic():
        acquire_transaction_lock(prepress_version_scope(version_id))
        version = _require_version(version_id)
        existing = (
            PrepressInspection.objects.filter(
                file_version=version, source=InspectionSource.AUTOMATIC
            )
            .order_by("created_at")
            .first()
        )
        if existing is not None:
            return existing

        evaluation = _baseline_evaluation(version)
        checks = evaluation["checks"]
        failures = evaluation["failures"]
        inspection = PrepressInspection.objects.create(
            order=version.design_file.order,
            file_version=version,
            profile=None,
            source=InspectionSource.AUTOMATIC,
            status=(
                InspectionStatus.ISSUES_FOUND
                if failures
                else InspectionStatus.PASSED
            ),
            inspector=None,
            summary=(
                f"Automatic baseline inspection found {len(failures)} issue(s)."
                if failures
                else "Automatic baseline inspection passed."
            ),
            checks=checks,
            request_id=request_id,
        )
        for code, title, description in failures:
            PrepressIssue.objects.create(
                inspection=inspection,
                file_version=version,
                code=code,
                severity=IssueSeverity.BLOCKING,
                title=title,
                description=description,
                status=IssueStatus.OPEN,
            )
        record_audit(
            action="prepress.inspection.automatic_completed",
            entity_type="PrepressInspection",
            entity_id=str(inspection.id),
            actor=None,
            system_actor="system:prepress_auto",
            request_id=request_id,
            before={},
            after={
                "order_id": str(inspection.order_id),
                "file_version_id": str(version.id),
                "status": inspection.status,
                "issue_count": len(failures),
                "malware_scan": MALWARE_SCAN_STATUS,
            },
        )
        return inspection


def _evaluate_profile(
    profile: PrepressProfile, version: FileVersion, evaluation: dict
) -> tuple[list[dict], list[dict]]:
    """Evaluate a profile checklist, recording unavailable checks honestly."""

    checks: list[dict] = []
    planned_issues: list[dict] = []
    by_code = evaluation["by_code"]
    for item in profile.checklist_items.all().order_by("sequence"):
        mapped_code = _AVAILABLE_CHECK_TYPES.get(item.check_type)
        if mapped_code is not None and mapped_code in by_code:
            base = by_code[mapped_code]
            check_status = base["status"]
            detail = base["detail"]
        else:
            check_status = CHECK_STATUS_NOT_AVAILABLE
            detail = "No approved parser or threshold is configured for this check."
        checks.append(
            {
                "code": item.code,
                "label": item.label,
                "check_type": item.check_type,
                "status": check_status,
                "detail": detail,
                "is_required": item.is_required,
                "severity_on_fail": item.severity_on_fail,
            }
        )
        if check_status == CHECK_STATUS_FAILED:
            planned_issues.append(
                {
                    "code": item.code,
                    "severity": item.severity_on_fail,
                    "title": f"{item.label} failed",
                    "description": detail,
                }
            )
        elif check_status == CHECK_STATUS_NOT_AVAILABLE and item.is_required:
            planned_issues.append(
                {
                    "code": f"{item.code}_unavailable"[:MAX_CODE_LENGTH],
                    "severity": IssueSeverity.BLOCKING,
                    "title": f"Required check unavailable: {item.label}",
                    "description": detail,
                }
            )
    return checks, planned_issues


def create_manual_inspection(
    *,
    actor,
    order_id,
    version_id,
    status: str,
    summary,
    idempotency_key: str,
    checks=None,
    profile_id=None,
    request_id: str = "",
) -> PrepressInspection:
    actor = _require_active_actor(actor)
    _require_permission(actor, PREPRESS_PERMISSIONS["inspect"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if status not in {InspectionStatus.PASSED, InspectionStatus.ISSUES_FOUND}:
        raise InvalidPrepressInput(
            "Manual inspection status must be passed or issues_found.",
            field="status",
        )
    clean_summary = _clean_text(
        summary, "summary", max_length=MAX_SUMMARY_LENGTH
    )
    normalized_checks = _validate_checks(checks)

    scope = _actor_scope(actor)
    operation = OPERATION_INSPECTION_CREATE
    request_hash = _hash_payload(
        {
            "order_id": str(order_id),
            "version_id": str(version_id),
            "status": status,
            "summary": clean_summary,
            "checks": normalized_checks,
            "profile_id": str(profile_id) if profile_id else None,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )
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
                expected_type="PrepressInspection",
                model=PrepressInspection,
            )
        acquire_transaction_lock(prepress_version_scope(version_id))
        order = _require_order(order_id, for_update=True)
        version = _require_version(version_id)
        if version.design_file.order_id != order.id:
            raise PrepressNotFound()
        try:
            DesignFile.objects.select_for_update(of=("self",)).get(
                pk=version.design_file_id
            )
        except DesignFile.DoesNotExist as exc:
            raise PrepressNotFound() from exc
        version = _require_version(version.id)
        if version.version_number != version.design_file.current_version_number:
            raise PrepressConflict("Only the current file version can be inspected.")
        profile = None
        if profile_id is not None:
            try:
                profile = PrepressProfile.objects.get(pk=profile_id)
            except (
                PrepressProfile.DoesNotExist,
                ValueError,
                DjangoValidationError,
            ) as exc:
                raise PrepressNotFound() from exc
            if not profile.is_active:
                raise InvalidPrepressInput(
                    "The prepress profile is inactive.", field="profile"
                )
        if status == InspectionStatus.PASSED:
            if any(
                check["status"] == CHECK_STATUS_FAILED
                for check in normalized_checks
            ):
                raise PrepressConflict(
                    "An inspection with failed checks cannot be marked passed."
                )
            if PrepressIssue.objects.filter(
                file_version=version,
                status=IssueStatus.OPEN,
                severity=IssueSeverity.BLOCKING,
            ).exists():
                raise PrepressConflict(
                    "Open blocking issues prevent a passed inspection."
                )
        planned_checks = list(normalized_checks)
        planned_issues: list[dict] = []
        if profile is not None:
            evaluation = _baseline_evaluation(version)
            profile_checks, planned_issues = _evaluate_profile(
                profile, version, evaluation
            )
            planned_checks.extend(profile_checks)
            if status == InspectionStatus.PASSED and planned_issues:
                raise PrepressConflict(
                    "Profile checks produced issues; the inspection cannot be passed."
                )
            encoded = json.dumps(
                planned_checks, ensure_ascii=True, sort_keys=True
            ).encode("ascii")
            if len(encoded) > MAX_CHECKS_BYTES or len(planned_checks) > MAX_CHECK_ENTRIES:
                raise InvalidPrepressInput(
                    "Combined inspection checks exceed safe limits.",
                    field="checks",
                )
        inspection = PrepressInspection.objects.create(
            order=order,
            file_version=version,
            profile=profile,
            source=InspectionSource.MANUAL,
            status=status,
            inspector=actor,
            summary=clean_summary,
            checks=planned_checks,
            request_id=request_id,
        )
        for issue in planned_issues:
            PrepressIssue.objects.create(
                inspection=inspection,
                file_version=version,
                code=issue["code"],
                severity=issue["severity"],
                title=issue["title"],
                description=issue["description"],
                status=IssueStatus.OPEN,
            )
        record_audit(
            action="prepress.inspection.manual_created",
            entity_type="PrepressInspection",
            entity_id=str(inspection.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "order_id": str(order.id),
                "file_version_id": str(version.id),
                "status": inspection.status,
                "profile_id": str(profile.id) if profile else None,
                "check_count": len(planned_checks),
                "issue_count": len(planned_issues),
            },
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PrepressInspection",
            result_id=inspection.id,
            response_hash=_hash_payload(
                {
                    "id": str(inspection.id),
                    "status": inspection.status,
                    "file_version_id": str(version.id),
                }
            ),
        )
        return inspection


def create_prepress_issue(
    *,
    actor,
    inspection_id,
    code,
    severity: str,
    title,
    idempotency_key: str,
    description: str = "",
    request_id: str = "",
) -> PrepressIssue:
    actor = _require_active_actor(actor)
    _require_permission(actor, PREPRESS_PERMISSIONS["inspect"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_code = _validate_code(code)
    if severity not in IssueSeverity.values:
        raise InvalidPrepressInput("severity is invalid.", field="severity")
    clean_title = _clean_text(title, "title", max_length=MAX_TITLE_LENGTH)
    clean_description = _clean_text(
        description,
        "description",
        max_length=MAX_DESCRIPTION_LENGTH,
        required=False,
    )
    scope = _actor_scope(actor)
    operation = OPERATION_ISSUE_CREATE
    request_hash = _hash_payload(
        {
            "inspection_id": str(inspection_id),
            "code": clean_code,
            "severity": severity,
            "title": clean_title,
            "description": clean_description,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )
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
                expected_type="PrepressIssue",
                model=PrepressIssue,
            )
        try:
            inspection = (
                PrepressInspection.objects.select_for_update(of=("self",))
                .select_related("file_version")
                .get(pk=inspection_id)
            )
        except (
            PrepressInspection.DoesNotExist,
            ValueError,
            DjangoValidationError,
        ) as exc:
            raise PrepressNotFound() from exc
        if inspection.source != InspectionSource.MANUAL:
            raise PrepressConflict(
                "Issues can only be added to manual inspections."
            )
        if inspection.status == InspectionStatus.PASSED:
            raise PrepressConflict("Issues cannot be added to a passed inspection.")
        issue = PrepressIssue.objects.create(
            inspection=inspection,
            file_version=inspection.file_version,
            code=clean_code,
            severity=severity,
            title=clean_title,
            description=clean_description,
            status=IssueStatus.OPEN,
        )
        record_audit(
            action="prepress.issue.created",
            entity_type="PrepressIssue",
            entity_id=str(issue.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "inspection_id": str(inspection.id),
                "file_version_id": str(issue.file_version_id),
                "code": issue.code,
                "severity": issue.severity,
                "title": issue.title,
            },
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PrepressIssue",
            result_id=issue.id,
            response_hash=_hash_payload(
                {
                    "id": str(issue.id),
                    "status": issue.status,
                    "severity": issue.severity,
                }
            ),
        )
        return issue


def resolve_prepress_issue(
    *,
    actor,
    issue_id,
    status: str,
    resolution_note,
    idempotency_key: str,
    request_id: str = "",
) -> PrepressIssue:
    actor = _require_active_actor(actor)
    _require_permission(actor, PREPRESS_PERMISSIONS["manage_issue"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if status not in {IssueStatus.RESOLVED, IssueStatus.WAIVED}:
        raise InvalidPrepressInput(
            "status must be resolved or waived.", field="status"
        )
    clean_note = _clean_text(
        resolution_note, "resolution_note", max_length=MAX_REASON_LENGTH
    )
    scope = _actor_scope(actor)
    operation = OPERATION_ISSUE_RESOLVE
    request_hash = _hash_payload(
        {
            "issue_id": str(issue_id),
            "status": status,
            "resolution_note": clean_note,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )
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
                expected_type="PrepressIssue",
                model=PrepressIssue,
            )
        try:
            issue = PrepressIssue.objects.select_for_update(of=("self",)).get(
                pk=issue_id
            )
        except (PrepressIssue.DoesNotExist, ValueError, DjangoValidationError) as exc:
            raise PrepressNotFound() from exc
        if issue.status != IssueStatus.OPEN:
            raise PrepressConflict("Only open issues can be resolved or waived.")
        now = database_now()
        issue.status = status
        issue.resolution_note = clean_note
        issue.resolved_by = actor
        issue.resolved_at = now
        issue.save(
            update_fields=[
                "status",
                "resolution_note",
                "resolved_by",
                "resolved_at",
                "updated_at",
            ]
        )
        record_audit(
            action="prepress.issue.resolved",
            entity_type="PrepressIssue",
            entity_id=str(issue.id),
            actor=actor,
            request_id=request_id,
            before={"status": IssueStatus.OPEN},
            after={
                "status": issue.status,
                "file_version_id": str(issue.file_version_id),
                "severity": issue.severity,
            },
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PrepressIssue",
            result_id=issue.id,
            response_hash=_hash_payload(
                {
                    "id": str(issue.id),
                    "status": issue.status,
                    "resolved_at": issue.resolved_at.isoformat(),
                }
            ),
        )
        return issue


def request_file_revision(
    *,
    actor,
    order_id,
    version_id,
    reason,
    idempotency_key: str,
    request_id: str = "",
) -> PrepressInspection:
    actor = _require_active_actor(actor)
    _require_permission(actor, PREPRESS_PERMISSIONS["request_revision"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_reason = _clean_text(
        reason, "reason", max_length=MAX_REASON_LENGTH
    )
    scope = _actor_scope(actor)
    operation = OPERATION_REVISION_REQUEST
    request_hash = _hash_payload(
        {
            "order_id": str(order_id),
            "version_id": str(version_id),
            "reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )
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
                expected_type="PrepressInspection",
                model=PrepressInspection,
            )
        acquire_transaction_lock(prepress_version_scope(version_id))
        order = _require_order(order_id, for_update=True)
        version = _require_version(version_id)
        if version.design_file.order_id != order.id:
            raise PrepressNotFound()
        try:
            DesignFile.objects.select_for_update(of=("self",)).get(
                pk=version.design_file_id
            )
        except DesignFile.DoesNotExist as exc:
            raise PrepressNotFound() from exc
        version = _require_version(version.id)
        if order.status in APPROVAL_FORBIDDEN_ORDER_STATUSES:
            raise PrepressConflict(
                "The order state does not allow revision requests."
            )
        if version.version_number != version.design_file.current_version_number:
            raise PrepressConflict(
                "Only the current file version can require a revision."
            )
        latest = (
            PrepressInspection.objects.filter(file_version=version)
            .order_by("-created_at", "-id")
            .first()
        )
        if latest is not None and latest.status == InspectionStatus.REQUIRES_REVISION:
            raise PrepressConflict(
                "A revision request is already open for this file version."
            )
        inspection = PrepressInspection.objects.create(
            order=order,
            file_version=version,
            profile=None,
            source=InspectionSource.MANUAL,
            status=InspectionStatus.REQUIRES_REVISION,
            inspector=actor,
            summary=clean_reason,
            checks=[],
            request_id=request_id,
        )
        PrepressIssue.objects.create(
            inspection=inspection,
            file_version=version,
            code="revision_requested",
            severity=IssueSeverity.BLOCKING,
            title="File revision requested",
            description=clean_reason,
            status=IssueStatus.OPEN,
        )
        record_audit(
            action="prepress.revision.requested",
            entity_type="PrepressInspection",
            entity_id=str(inspection.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "order_id": str(order.id),
                "file_version_id": str(version.id),
                "status": inspection.status,
            },
        )
        from apps.notifications.services import safe_dispatch_event

        safe_dispatch_event(
            recipient=order.customer.user,
            event_type="file_revision_requested",
            context={
                "order_number": order.order_number,
                "file_name": version.original_filename[:1000],
                "reason": clean_reason[:1000],
            },
            idempotency_key=f"file-revision-requested:{inspection.id}",
            customer=order.customer,
            source_type="PrepressInspection",
            source_id=str(inspection.id),
            request_id=request_id,
            actor=actor,
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PrepressInspection",
            result_id=inspection.id,
            response_hash=_hash_payload(
                {
                    "id": str(inspection.id),
                    "status": inspection.status,
                    "file_version_id": str(version.id),
                }
            ),
        )
        return inspection


# --- Customer approval -------------------------------------------------------


def approve_file_version(
    *,
    actor,
    customer,
    order_id,
    version_id,
    approval_text,
    idempotency_key: str,
    request_id: str = "",
) -> FileApproval:
    actor = _require_active_actor(actor)
    if customer is None or not getattr(customer, "pk", None):
        raise PrepressPermissionDenied("A customer profile is required.")
    if customer.user_id != actor.pk:
        raise PrepressPermissionDenied()
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_text = _clean_text(
        approval_text,
        "approval_text",
        max_length=MAX_APPROVAL_TEXT_LENGTH,
    )
    scope = _actor_scope(actor)
    operation = OPERATION_APPROVAL_CREATE
    request_hash = _hash_payload(
        {
            "order_id": str(order_id),
            "version_id": str(version_id),
            "approval_text": clean_text,
            "customer_id": str(customer.pk),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )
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
                expected_type="FileApproval",
                model=FileApproval,
            )
        version = _require_version(version_id)
        if version.design_file.order_id != order_id:
            raise PrepressNotFound()
        order = _require_order(order_id)
        if order.customer_id != customer.pk:
            raise PrepressNotFound()
        acquire_transaction_lock(prepress_order_scope(order.id))
        order = _require_order(order.id, for_update=True)
        if order.customer_id != customer.pk:
            raise PrepressNotFound()
        try:
            design_file = DesignFile.objects.select_for_update(of=("self",)).get(
                pk=version.design_file_id
            )
        except DesignFile.DoesNotExist as exc:
            raise PrepressNotFound() from exc
        if (
            design_file.order_id != order.id
            or design_file.owner_id != order.customer_id
        ):
            raise PrepressIntegrityError(
                "The design file does not match the order/customer."
            )
        version = _require_version(version.id)
        if order.status in APPROVAL_FORBIDDEN_ORDER_STATUSES:
            raise PrepressConflict("The order state does not allow approvals.")
        if version.version_number != design_file.current_version_number:
            raise ApprovalVersionNotCurrent()
        if not FileProcessingJob.objects.filter(
            file_version=version,
            job_type=ProcessingJobType.BASIC_PROCESSING,
            status=ProcessingJobStatus.SUCCEEDED,
        ).exists():
            raise ProcessingNotReady()
        if FileApproval.objects.filter(
            file_version=version, status=ApprovalStatus.ACTIVE
        ).exists():
            raise ApprovalAlreadyActive()
        latest = (
            PrepressInspection.objects.filter(file_version=version)
            .order_by("-created_at", "-id")
            .first()
        )
        if latest is None:
            raise ApprovalBlockedByInspection(
                "The file version requires an inspection before approval."
            )
        if latest.status == InspectionStatus.REQUIRES_REVISION:
            raise ApprovalBlockedByInspection()
        if PrepressIssue.objects.filter(
            file_version=version,
            status=IssueStatus.OPEN,
            severity=IssueSeverity.BLOCKING,
        ).exists():
            raise ApprovalBlockedByInspection()
        checksum_record = FileChecksum.objects.filter(file_version=version).first()
        if (
            checksum_record is None
            or not hmac.compare_digest(
                checksum_record.value, version.checksum_sha256
            )
            or checksum_record.size_bytes != version.size_bytes
        ):
            raise PrepressIntegrityError(
                "The file version checksum record is inconsistent."
            )
        now = database_now()
        approval = FileApproval.objects.create(
            order=order,
            design_file=design_file,
            file_version=version,
            approving_user=actor,
            approval_text=clean_text,
            approved_at=now,
            status=ApprovalStatus.ACTIVE,
        )
        ApprovalEvent.objects.create(
            order=order,
            file_approval=approval,
            design_file=design_file,
            file_version=version,
            event_type=ApprovalEventType.APPROVED,
            actor=actor,
            system_actor="",
            reason="",
            occurred_at=now,
        )
        record_audit(
            action="prepress.file_approval.granted",
            entity_type="FileApproval",
            entity_id=str(approval.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "order_id": str(order.id),
                "design_file_id": str(design_file.id),
                "file_version_id": str(version.id),
                "version_number": version.version_number,
                "checksum_sha256": version.checksum_sha256,
                "approving_user_id": str(actor.pk),
            },
        )
        from apps.notifications.services import safe_dispatch_event

        safe_dispatch_event(
            recipient=customer.user,
            event_type="file_approved",
            context={
                "order_number": order.order_number,
                "file_name": version.original_filename[:1000],
            },
            idempotency_key=f"file-approved:{approval.id}",
            customer=customer,
            source_type="FileApproval",
            source_id=str(approval.id),
            request_id=request_id,
            actor=actor,
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="FileApproval",
            result_id=approval.id,
            response_hash=_hash_payload(
                {
                    "id": str(approval.id),
                    "status": approval.status,
                    "file_version_id": str(version.id),
                }
            ),
        )
        return approval


# --- Production readiness guard ---------------------------------------------


def evaluate_production_readiness(order) -> dict:
    blockers: list[dict] = []
    approved_version_ids: list[str] = []

    if order.status in _READINESS_BLOCKED_STATUSES:
        blockers.append(
            {
                "code": "order_status_blocked",
                "message": "The order is cancelled, closed, on hold or under cancellation.",
            }
        )
    design_files = list(
        DesignFile.objects.filter(order=order).order_by("created_at")
    )
    if not design_files:
        blockers.append(
            {
                "code": "no_design_files",
                "message": "The order has no design files.",
            }
        )
    for design_file in design_files:
        file_ref = {"design_file_id": str(design_file.id)}
        version = FileVersion.objects.filter(
            design_file=design_file,
            version_number=design_file.current_version_number,
        ).first()
        if version is None:
            blockers.append(
                {
                    "code": "missing_current_version",
                    "message": "The design file has no current version row.",
                    **file_ref,
                }
            )
            continue
        version_ref = {**file_ref, "version_id": str(version.id)}
        processing_ok = FileProcessingJob.objects.filter(
            file_version=version,
            job_type=ProcessingJobType.BASIC_PROCESSING,
            status=ProcessingJobStatus.SUCCEEDED,
        ).exists()
        if not processing_ok:
            blockers.append(
                {
                    "code": "processing_incomplete",
                    "message": "The current file version has not completed processing.",
                    **version_ref,
                }
            )
        checksum_record = FileChecksum.objects.filter(file_version=version).first()
        if (
            checksum_record is None
            or not hmac.compare_digest(
                checksum_record.value, version.checksum_sha256
            )
            or checksum_record.size_bytes != version.size_bytes
        ):
            blockers.append(
                {
                    "code": "checksum_integrity_failed",
                    "message": "The current file version checksum record is inconsistent.",
                    **version_ref,
                }
            )
        latest = (
            PrepressInspection.objects.filter(file_version=version)
            .order_by("-created_at", "-id")
            .first()
        )
        if latest is None:
            blockers.append(
                {
                    "code": "inspection_missing",
                    "message": "The current file version has no inspection.",
                    **version_ref,
                }
            )
        elif latest.status == InspectionStatus.REQUIRES_REVISION:
            blockers.append(
                {
                    "code": "revision_required",
                    "message": "The current file version requires a revision.",
                    **version_ref,
                }
            )
        if PrepressIssue.objects.filter(
            file_version=version,
            status=IssueStatus.OPEN,
            severity=IssueSeverity.BLOCKING,
        ).exists():
            blockers.append(
                {
                    "code": "blocking_issues_open",
                    "message": "The current file version has open blocking issues.",
                    **version_ref,
                }
            )
        approval = FileApproval.objects.filter(
            order=order,
            design_file=design_file,
            file_version=version,
            status=ApprovalStatus.ACTIVE,
        ).first()
        if approval is None:
            blockers.append(
                {
                    "code": "approval_missing",
                    "message": "The current file version has no active approval.",
                    **version_ref,
                }
            )
        elif approval.approving_user_id != order.customer.user_id:
            blockers.append(
                {
                    "code": "approval_invalid",
                    "message": "The active approval is not bound to the order customer.",
                    **version_ref,
                }
            )
        else:
            approved_version_ids.append(str(version.id))

    return {
        "order_id": str(order.id),
        "ready": len(blockers) == 0,
        "blockers": blockers,
        "approved_version_ids": approved_version_ids,
    }


def ensure_order_ready_for_production(*, order_id) -> dict:
    order = _require_order(order_id)
    result = evaluate_production_readiness(order)
    if not result["ready"]:
        raise ProductionNotReady(blockers=result["blockers"])
    return result


def production_readiness_for_staff(*, actor, order_id) -> dict:
    actor = _require_active_actor(actor)
    _require_permission(actor, PREPRESS_PERMISSIONS["view_inspection"])
    order = _require_order(order_id)
    return evaluate_production_readiness(order)
