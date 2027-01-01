"""Transactional services for the Sprint 5 Files domain.

All sensitive writes go through this module. Correctness relies on PostgreSQL
transactions, row/advisory locks, constraints and triggers. Uploaded bytes are
never executed, parsed by an external process, or exposed through a public URL.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import uuid
from contextlib import contextmanager
from datetime import timedelta, timezone as dt_timezone

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction

from apps.audit.services import record_audit, record_data_access

from .constants import (
    FILE_PERMISSIONS,
    FILE_PROCESSING_MAX_ATTEMPTS,
    FILE_UPLOAD_FORBIDDEN_ORDER_STATUSES,
    FORMAT_EXTENSIONS,
    HASH_REGEX,
    IDEMPOTENCY_KEY_REGEX,
    MALWARE_SCAN_STATUS,
    MAX_ERROR_CODE_LENGTH,
    MAX_ERROR_MESSAGE_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    OPERATION_DOWNLOAD_GRANT_CREATE,
    OPERATION_UPLOAD_SESSION_COMPLETE,
    OPERATION_UPLOAD_SESSION_CREATE,
    ProcessingJobStatus,
    ProcessingJobType,
    SUPPORTED_FORMATS,
    UploadSessionStatus,
)
from .errors import (
    DownloadGrantInvalid,
    FileChecksumMismatch,
    FileConflict,
    FileCountLimitExceeded,
    FileError,
    FileIntegrityError,
    FileNotFound,
    FileOrderNotUploadable,
    FileOwnershipError,
    FilePermissionDenied,
    FileTooLarge,
    FileTypeNotAllowed,
    IdempotencyConflict,
    InvalidFileInput,
    InvalidIdempotencyKey,
    UploadChunkInvalid,
    UploadIncomplete,
    UploadSessionExpired,
    UploadSessionNotActive,
    UploadSessionNotFound,
)
from .locking import (
    acquire_transaction_lock,
    database_now,
    file_scope_for_file,
    upload_scope_for_session,
)
from .models import (
    DesignFile,
    FileAccessGrant,
    FileChecksum,
    FileIdempotencyRecord,
    FileProcessingJob,
    FileUploadSession,
    FileVersion,
)
from .storage import (
    assemble_chunks,
    chunk_directory,
    compute_stored_sha256,
    delete_session_chunks,
    detect_format,
    extract_basic_metadata,
    generate_storage_key,
    list_chunk_indexes,
    new_private_file,
    open_stored_file,
    read_chunk,
    remove_storage_key,
    sanitize_original_filename,
    storage_key_exists,
    write_chunk,
)

_IDEMPOTENCY_KEY_RE = re.compile(IDEMPOTENCY_KEY_REGEX)
_HASH_RE = re.compile(HASH_REGEX)
_CHUNK_SNIFF_BYTES = 32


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
        raise FilePermissionDenied("A saved authenticated actor is required.")
    if not getattr(actor, "is_active", False):
        raise FilePermissionDenied("The actor account is not active.")
    return actor


def _require_staff(actor):
    _require_active_actor(actor)
    if not getattr(actor, "is_staff", False):
        raise FilePermissionDenied("A staff actor is required.")
    return actor


def _require_permission(actor, permission: str):
    _require_staff(actor)
    if not actor.has_perm(permission):
        raise FilePermissionDenied(f"Missing permission: {permission}")
    return actor


def _clean_request_id(request_id) -> str:
    if request_id is None:
        return ""
    if not isinstance(request_id, str):
        raise InvalidFileInput("request_id must be a string.", field="request_id")
    request_id = request_id.strip()
    if len(request_id) > MAX_REQUEST_ID_LENGTH:
        raise InvalidFileInput("request_id is too long.", field="request_id")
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
        f"files:idempotency:{actor_scope}:{operation}:{key}"
    )


def _existing_idempotency(
    *, actor_scope: str, operation: str, key: str, request_hash: str
):
    record = FileIdempotencyRecord.objects.filter(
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
    return FileIdempotencyRecord.objects.create(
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
        raise FileIntegrityError(
            "The idempotency record points to the wrong result type."
        )
    try:
        return model.objects.get(pk=record.result_id)
    except (model.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise FileIntegrityError(
            "The idempotent file result no longer exists."
        ) from exc


def _validate_checksum(value, *, field: str, allow_blank: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise InvalidFileInput(f"{field} must be text.", field=field)
    value = value.strip().lower()
    if not value and allow_blank:
        return ""
    if not _HASH_RE.fullmatch(value):
        raise InvalidFileInput(
            f"{field} must be a 64-character lowercase hex SHA-256 digest.",
            field=field,
        )
    return value


def _validate_positive_int(value, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidFileInput(f"{field} must be an integer.", field=field)
    if value <= 0:
        raise InvalidFileInput(f"{field} must be positive.", field=field)
    return value


def _allowed_formats() -> frozenset[str]:
    configured = getattr(settings, "FILES_ALLOWED_FORMATS", [])
    return frozenset(
        item for item in configured if item in SUPPORTED_FORMATS
    )


def _ensure_order_uploadable(order) -> None:
    if order.status in FILE_UPLOAD_FORBIDDEN_ORDER_STATUSES:
        raise FileOrderNotUploadable()


def _require_customer_owner(actor, customer, order) -> None:
    if customer is None or not getattr(customer, "pk", None):
        raise FilePermissionDenied("A customer profile is required.")
    if customer.user_id != actor.pk:
        raise FileOwnershipError()
    if order.customer_id != customer.pk:
        raise FileNotFound()


def _lock_order_for_upload(order_id):
    from apps.orders.models import Order

    try:
        return (
            Order.objects.select_for_update(of=("self",))
            .select_related("customer__user")
            .get(pk=order_id)
        )
    except (Order.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise FileNotFound() from exc


def _get_order_item(order, order_item_id):
    from apps.orders.models import OrderItem

    if order_item_id is None:
        return None
    try:
        item = OrderItem.objects.get(pk=order_item_id)
    except (OrderItem.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise FileNotFound("The order item does not exist.") from exc
    if item.order_id != order.id:
        raise FileNotFound("The order item does not belong to the order.")
    return item


def _get_design_file(order, design_file_id, *, for_update: bool = False):
    if design_file_id is None:
        return None
    queryset = DesignFile.objects
    if for_update:
        queryset = queryset.select_for_update(of=("self",))
    try:
        design_file = queryset.get(pk=design_file_id)
    except (DesignFile.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise FileNotFound("The design file does not exist.") from exc
    if design_file.order_id != order.id:
        raise FileNotFound("The design file does not belong to the order.")
    if design_file.owner_id != order.customer_id:
        raise FileIntegrityError("The design file owner does not match the order.")
    return design_file


def _authorize_session(actor, session, *, customer=None, for_update: bool = False):
    if customer is not None:
        _require_active_actor(actor)
        if customer.user_id != actor.pk:
            raise FileOwnershipError()
        if session.order.customer_id != customer.pk:
            raise UploadSessionNotFound()
        return
    _require_permission(actor, FILE_PERMISSIONS["upload"])


# --- Upload session lifecycle ------------------------------------------------


def create_upload_session(
    *,
    actor,
    order_id,
    filename,
    total_size_bytes,
    idempotency_key: str,
    order_item_id=None,
    design_file_id=None,
    expected_checksum_sha256: str = "",
    customer=None,
    request_id: str = "",
) -> FileUploadSession:
    """Create a resumable upload session for an own/staff-managed order."""

    actor = _require_active_actor(actor)
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if customer is not None:
        if customer.user_id != actor.pk:
            raise FileOwnershipError()
    else:
        _require_permission(actor, FILE_PERMISSIONS["upload"])

    if not isinstance(filename, str) or not filename.strip():
        raise InvalidFileInput("filename is required.", field="filename")
    display_name = sanitize_original_filename(filename)
    if not display_name:
        raise InvalidFileInput("filename is required.", field="filename")
    if len(display_name) > 255:
        raise InvalidFileInput("filename is too long.", field="filename")
    size = _validate_positive_int(total_size_bytes, field="total_size_bytes")
    if size > settings.FILES_MAX_UPLOAD_BYTES:
        raise FileTooLarge(
            "The file exceeds the configured upload size limit."
        )
    expected_checksum = _validate_checksum(
        expected_checksum_sha256,
        field="expected_checksum_sha256",
        allow_blank=True,
    )
    chunk_size = settings.FILES_MAX_CHUNK_BYTES
    total_chunks = max(1, math.ceil(size / chunk_size))
    if total_chunks > settings.FILES_MAX_CHUNKS:
        raise FileTooLarge(
            "The file requires more upload chunks than configured."
        )

    scope = _actor_scope(actor)
    operation = OPERATION_UPLOAD_SESSION_CREATE
    request_payload = {
        "order_id": str(order_id),
        "order_item_id": str(order_item_id) if order_item_id else None,
        "design_file_id": str(design_file_id) if design_file_id else None,
        "filename": display_name,
        "total_size_bytes": size,
        "expected_checksum_sha256": expected_checksum,
        "customer_id": str(customer.pk) if customer is not None else None,
        "actor_id": str(actor.pk),
        "request_id": request_id,
    }
    request_hash = _hash_payload(request_payload)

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
                expected_type="FileUploadSession",
                model=FileUploadSession,
            )

        acquire_transaction_lock(file_scope_for_file(order_id))
        order = _lock_order_for_upload(order_id)
        if customer is not None:
            _require_customer_owner(actor, customer, order)
        _ensure_order_uploadable(order)

        item = _get_order_item(order, order_item_id)
        design_file = _get_design_file(order, design_file_id, for_update=True)
        if design_file is not None:
            if item is None:
                item = design_file.order_item
            elif (
                design_file.order_item_id is not None
                and design_file.order_item_id != item.id
            ):
                raise InvalidFileInput(
                    "The design file belongs to a different order item.",
                    field="order_item",
                )
        elif item is None and order_item_id is not None:
            raise InvalidFileInput("order_item is invalid.", field="order_item")

        if design_file is None:
            active_files = DesignFile.objects.filter(order=order).count()
            pending_new = FileUploadSession.objects.filter(
                order=order,
                design_file__isnull=True,
                status=UploadSessionStatus.IN_PROGRESS,
                expires_at__gt=database_now(),
            ).count()
            if (
                active_files + pending_new
                >= settings.FILES_MAX_ACTIVE_FILES_PER_ORDER
            ):
                raise FileCountLimitExceeded()

        now = database_now()
        expires_at = now + timedelta(
            seconds=settings.FILES_UPLOAD_SESSION_TTL_SECONDS
        )
        session = FileUploadSession.objects.create(
            order=order,
            order_item=item,
            design_file=design_file,
            created_by=actor,
            original_filename=display_name,
            total_size_bytes=size,
            chunk_size_bytes=chunk_size,
            total_chunks=total_chunks,
            expected_checksum_sha256=expected_checksum,
            status=UploadSessionStatus.IN_PROGRESS,
            expires_at=expires_at,
            request_id=request_id,
        )
        record_audit(
            action="files.upload_session.created",
            entity_type="FileUploadSession",
            entity_id=str(session.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "order_id": str(order.id),
                "order_item_id": str(item.id) if item else None,
                "design_file_id": str(design_file.id) if design_file else None,
                "filename": display_name,
                "total_size_bytes": size,
                "chunk_size_bytes": chunk_size,
                "total_chunks": total_chunks,
            },
        )
        response_hash = _hash_payload(
            {
                "id": str(session.id),
                "status": session.status,
                "total_chunks": session.total_chunks,
                "expires_at": session.expires_at.isoformat(),
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="FileUploadSession",
            result_id=session.id,
            response_hash=response_hash,
        )
        return session


def upload_chunk(
    *,
    actor,
    session_id,
    index,
    data: bytes,
    chunk_sha256: str | None = None,
    customer=None,
) -> FileUploadSession:
    """Store one raw chunk in an in-progress resumable upload session."""

    actor = _require_active_actor(actor)
    if isinstance(index, bool) or not isinstance(index, int):
        raise UploadChunkInvalid("Chunk index must be an integer.")
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise UploadChunkInvalid("Chunk data is required.")
    data = bytes(data)
    expected_digest = None
    if chunk_sha256 not in (None, ""):
        if not isinstance(chunk_sha256, str):
            raise UploadChunkInvalid("Chunk checksum must be text.")
        expected_digest = chunk_sha256.strip().lower()
        if not _HASH_RE.fullmatch(expected_digest):
            raise UploadChunkInvalid("Chunk checksum is malformed.")

    with transaction.atomic():
        try:
            session = (
                FileUploadSession.objects.select_for_update(of=("self",))
                .select_related("order__customer__user")
                .get(pk=session_id)
            )
        except (
            FileUploadSession.DoesNotExist,
            ValueError,
            DjangoValidationError,
        ) as exc:
            raise UploadSessionNotFound() from exc
        _authorize_session(actor, session, customer=customer)
        if session.status != UploadSessionStatus.IN_PROGRESS:
            raise UploadSessionNotActive()
        now = database_now()
        if session.expires_at <= now:
            raise UploadSessionExpired()
        if index < 0 or index >= session.total_chunks:
            raise UploadChunkInvalid("Chunk index is out of range.")
        if index < session.total_chunks - 1:
            expected_length = session.chunk_size_bytes
        else:
            expected_length = session.total_size_bytes - (
                session.chunk_size_bytes * (session.total_chunks - 1)
            )
        if len(data) != expected_length:
            raise UploadChunkInvalid(
                "Chunk size does not match the expected size."
            )
        if expected_digest is not None:
            actual = hashlib.sha256(data).hexdigest()
            if not hmac.compare_digest(actual, expected_digest):
                raise FileChecksumMismatch("The chunk checksum does not match.")
        acquire_transaction_lock(upload_scope_for_session(session.id))
        try:
            write_chunk(session.id, index, data)
        except OSError as exc:
            raise FileIntegrityError(
                "The upload chunk could not be stored."
            ) from exc
        return session


def _register_version(*, order, actor, filename, version_id, storage_key, detected,
                      size, digest, request_id, design_file=None, order_item=None):
    """Record verified bytes in the same pipeline for both upload entry points."""
    if design_file is None:
        design_file = DesignFile.objects.create(
            order=order, order_item=order_item, owner=order.customer,
            display_name=filename, created_by=actor, request_id=request_id,
        )
        version_number = 1
    else:
        version_number = design_file.current_version_number + 1

    version = FileVersion.objects.create(
        id=version_id, design_file=design_file, version_number=version_number,
        uploaded_by=actor, original_filename=filename, storage_key=storage_key,
        detected_format=detected, size_bytes=size, checksum_sha256=digest,
        request_id=request_id,
    )
    FileChecksum.objects.create(file_version=version, value=digest, size_bytes=size)
    FileProcessingJob.objects.create(
        file_version=version, job_type=ProcessingJobType.BASIC_PROCESSING,
        status=ProcessingJobStatus.PENDING,
    )
    record_audit(
        action="files.version.created", entity_type="FileVersion",
        entity_id=str(version.id), actor=actor, request_id=request_id, before={},
        after={
            "design_file_id": str(design_file.id), "order_id": str(order.id),
            "version_number": version_number, "detected_format": detected,
            "size_bytes": size, "checksum_sha256": digest, "original_filename": filename,
        },
    )
    return version


@contextmanager
def import_quote_artwork(order, request_id):
    """Attach the original once, inside the new order's transaction."""
    source = order.source.quote_request
    artwork = getattr(source, "artwork", None)
    if not artwork or artwork.mode != artwork.Mode.UPLOAD:
        yield
        return
    if source.customer_id != order.customer_id:
        raise FileOwnershipError()
    if artwork.detected_format not in _allowed_formats():
        raise FileTypeNotAllowed()
    if artwork.size_bytes > settings.FILES_MAX_UPLOAD_BYTES:
        raise FileTooLarge()

    version_id = uuid.uuid4()
    key = generate_storage_key(
        order_id=order.pk, version_id=version_id, detected_format=artwork.detected_format
    )
    with open_stored_file(artwork.storage_key) as original:
        chunks = iter(lambda: original.read(1024 * 1024), b"")
        with new_private_file(key, chunks, artwork.size_bytes) as digest:
            if not hmac.compare_digest(digest, artwork.checksum_sha256):
                raise FileIntegrityError("The artwork does not match the quote request.")
            _register_version(
                order=order, actor=order.customer.user, filename=artwork.filename,
                version_id=version_id, storage_key=key, detected=artwork.detected_format,
                size=artwork.size_bytes, digest=digest, request_id=request_id,
            )
            transaction.on_commit(lambda: _enqueue_processing(version_id), robust=True)
            yield


def complete_upload_session(
    *,
    actor,
    session_id,
    idempotency_key: str,
    customer=None,
    request_id: str = "",
) -> FileUploadSession:
    """Assemble all chunks, verify integrity and create a new immutable version."""

    actor = _require_active_actor(actor)
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if customer is not None:
        if customer.user_id != actor.pk:
            raise FileOwnershipError()
    else:
        _require_permission(actor, FILE_PERMISSIONS["upload"])

    scope = _actor_scope(actor)
    operation = OPERATION_UPLOAD_SESSION_COMPLETE
    request_payload = {
        "session_id": str(session_id),
        "customer_id": str(customer.pk) if customer is not None else None,
        "actor_id": str(actor.pk),
        "request_id": request_id,
    }
    request_hash = _hash_payload(request_payload)
    written_key = None
    try:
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
                    expected_type="FileUploadSession",
                    model=FileUploadSession,
                )

            try:
                session = (
                    FileUploadSession.objects.select_for_update(of=("self",))
                    .select_related(
                        "order__customer__user",
                        "order_item",
                        "design_file",
                        "created_by",
                    )
                    .get(pk=session_id)
                )
            except (
                FileUploadSession.DoesNotExist,
                ValueError,
                DjangoValidationError,
            ) as exc:
                raise UploadSessionNotFound() from exc
            _authorize_session(actor, session, customer=customer)
            if session.status != UploadSessionStatus.IN_PROGRESS:
                raise UploadSessionNotActive()
            now = database_now()
            if session.expires_at <= now:
                raise UploadSessionExpired()

            acquire_transaction_lock(file_scope_for_file(session.order_id))
            indexes = list_chunk_indexes(session.id)
            expected_indexes = list(range(session.total_chunks))
            if indexes != expected_indexes:
                raise UploadIncomplete()

            first_chunk = read_chunk(session.id, 0)
            detected = detect_format(first_chunk[:_CHUNK_SNIFF_BYTES])
            if detected is None:
                raise FileTypeNotAllowed(
                    "The uploaded content does not match an allowed file type."
                )
            if detected not in _allowed_formats():
                raise FileTypeNotAllowed()

            version_id = uuid.uuid4()
            destination_key = generate_storage_key(
                order_id=session.order_id,
                version_id=version_id,
                detected_format=detected,
            )
            try:
                total, digest_hex, prefix = assemble_chunks(
                    session_id=session.id,
                    total_chunks=session.total_chunks,
                    destination_key=destination_key,
                    expected_size=session.total_size_bytes,
                    expected_chunk_size=session.chunk_size_bytes,
                )
            except FileIntegrityError:
                remove_storage_key(destination_key)
                raise
            written_key = destination_key
            if total != session.total_size_bytes:
                remove_storage_key(written_key)
                written_key = None
                raise FileIntegrityError("Assembled size does not match.")
            if detect_format(prefix) != detected:
                remove_storage_key(written_key)
                written_key = None
                raise FileIntegrityError("Detected format changed on assembly.")
            if (
                session.expected_checksum_sha256
                and not hmac.compare_digest(
                    digest_hex, session.expected_checksum_sha256
                )
            ):
                remove_storage_key(written_key)
                written_key = None
                raise FileChecksumMismatch()

            order = _lock_order_for_upload(session.order_id)
            if customer is not None:
                _require_customer_owner(actor, customer, order)
            _ensure_order_uploadable(order)

            design_file = _get_design_file(
                order, session.design_file_id, for_update=True
            )
            version = _register_version(
                order=order, actor=actor, filename=session.original_filename,
                version_id=version_id, storage_key=destination_key, detected=detected,
                size=total, digest=digest_hex, request_id=request_id,
                design_file=design_file, order_item=session.order_item,
            )
            version_number = version.version_number
            if version_number > 1:
                from apps.prepress.services import (
                    revoke_approvals_for_file_change,
                )

                revoke_approvals_for_file_change(
                    design_file=design_file,
                    actor=actor,
                    new_version_number=version_number,
                    request_id=request_id,
                )
                DesignFile.objects.filter(pk=design_file.pk).update(
                    current_version_number=version_number,
                    updated_at=database_now(),
                )
                design_file.refresh_from_db()

            session.status = UploadSessionStatus.COMPLETED
            session.completed_version = version
            session.completed_at = database_now()
            session.failure_code = ""
            session.save(
                update_fields=[
                    "status",
                    "completed_version",
                    "completed_at",
                    "failure_code",
                    "updated_at",
                ]
            )
            response_hash = _hash_payload(
                {
                    "id": str(session.id),
                    "status": session.status,
                    "completed_version_id": str(version.id),
                }
            )
            _record_idempotency(
                actor=actor,
                actor_scope=scope,
                operation=operation,
                key=key,
                request_hash=request_hash,
                result_type="FileUploadSession",
                result_id=session.id,
                response_hash=response_hash,
            )
            session._created_version = version
            transaction.on_commit(
                lambda session_id=session.id: delete_session_chunks(session_id)
            )
            transaction.on_commit(
                lambda version_id=version.id: _enqueue_processing(version_id)
            )
            return session
    except Exception:
        if written_key:
            remove_storage_key(written_key)
        raise


def _enqueue_processing(version_id) -> None:
    from .tasks import process_file_version_task

    process_file_version_task.delay(str(version_id))


# --- File processing ---------------------------------------------------------


def _audit_processing(job, *, action: str, request_id: str = "") -> None:
    record_audit(
        action=action,
        entity_type="FileProcessingJob",
        entity_id=str(job.id),
        actor=None,
        system_actor="system:files_processing",
        request_id=request_id,
        before={},
        after={
            "file_version_id": str(job.file_version_id),
            "status": job.status,
            "attempts": job.attempts,
            "error_code": job.error_code,
        },
    )


def run_file_processing(version_id) -> FileProcessingJob:
    """Verify stored bytes/checksum/format and record a bounded processing job."""

    with transaction.atomic():
        acquire_transaction_lock(f"files:processing:{version_id}")
        try:
            version = FileVersion.objects.select_related(
                "design_file__order"
            ).get(pk=version_id)
        except (FileVersion.DoesNotExist, ValueError, DjangoValidationError) as exc:
            raise FileNotFound() from exc
        try:
            job = FileProcessingJob.objects.select_for_update(of=("self",)).get(
                file_version=version,
                job_type=ProcessingJobType.BASIC_PROCESSING,
            )
        except FileProcessingJob.DoesNotExist:
            job = FileProcessingJob.objects.create(
                file_version=version,
                job_type=ProcessingJobType.BASIC_PROCESSING,
                status=ProcessingJobStatus.PENDING,
            )
        if job.status == ProcessingJobStatus.SUCCEEDED:
            return job
        if (
            job.status == ProcessingJobStatus.FAILED
            and job.attempts >= FILE_PROCESSING_MAX_ATTEMPTS
        ):
            return job

        job.status = ProcessingJobStatus.RUNNING
        job.attempts += 1
        job.started_at = database_now()
        job.finished_at = None
        job.error_code = ""
        job.error_message = ""
        job.save(
            update_fields=[
                "status",
                "attempts",
                "started_at",
                "finished_at",
                "error_code",
                "error_message",
                "updated_at",
            ]
        )

        errors: list[tuple[str, str]] = []
        try:
            size, digest_hex, prefix = compute_stored_sha256(version.storage_key)
        except FileIntegrityError as exc:
            job.status = ProcessingJobStatus.FAILED
            job.error_code = "file_missing"
            job.error_message = "The stored file is missing or unreadable."
            job.result = {
                "errors": [{"code": "file_missing", "message": job.error_message}],
                "malware_scan": MALWARE_SCAN_STATUS,
            }
            job.finished_at = database_now()
            job.save(
                update_fields=[
                    "status",
                    "error_code",
                    "error_message",
                    "result",
                    "finished_at",
                    "updated_at",
                ]
            )
            _audit_processing(job, action="files.processing.failed")
            return job

        if size != version.size_bytes:
            errors.append(
                ("size_mismatch", "Stored size does not match the recorded size.")
            )
        if not hmac.compare_digest(digest_hex, version.checksum_sha256):
            errors.append(
                (
                    "checksum_mismatch",
                    "Stored checksum does not match the recorded checksum.",
                )
            )
        detected = detect_format(prefix)
        if detected != version.detected_format:
            errors.append(
                (
                    "format_mismatch",
                    "Stored content format does not match the recorded format.",
                )
            )
        elif detected not in _allowed_formats():
            errors.append(
                ("file_type_not_allowed", "The file format is not allowed.")
            )
        if errors:
            job.status = ProcessingJobStatus.FAILED
            job.error_code = errors[0][0][:MAX_ERROR_CODE_LENGTH]
            job.error_message = errors[0][1][:MAX_ERROR_MESSAGE_LENGTH]
            job.result = {
                "errors": [
                    {"code": code, "message": message}
                    for code, message in errors
                ],
                "malware_scan": MALWARE_SCAN_STATUS,
            }
            job.finished_at = database_now()
            job.save(
                update_fields=[
                    "status",
                    "error_code",
                    "error_message",
                    "result",
                    "finished_at",
                    "updated_at",
                ]
            )
            _audit_processing(job, action="files.processing.failed")
            return job

        metadata = extract_basic_metadata(version.storage_key, version.detected_format)
        job.status = ProcessingJobStatus.SUCCEEDED
        job.error_code = ""
        job.error_message = ""
        job.result = {
            "size_bytes": size,
            "checksum_sha256": digest_hex,
            "detected_format": detected,
            "metadata": metadata,
            "malware_scan": MALWARE_SCAN_STATUS,
        }
        job.finished_at = database_now()
        job.save(
            update_fields=[
                "status",
                "error_code",
                "error_message",
                "result",
                "finished_at",
                "updated_at",
            ]
        )
        _audit_processing(job, action="files.processing.succeeded")
        return job


def record_processing_failure(version_id, error_code: str, error_message: str):
    """Persist a terminal processing failure after retries are exhausted."""

    with transaction.atomic():
        acquire_transaction_lock(f"files:processing:{version_id}")
        try:
            job = FileProcessingJob.objects.select_for_update(of=("self",)).get(
                file_version_id=version_id,
                job_type=ProcessingJobType.BASIC_PROCESSING,
            )
        except FileProcessingJob.DoesNotExist:
            return None
        if job.status == ProcessingJobStatus.SUCCEEDED:
            return job
        job.status = ProcessingJobStatus.FAILED
        job.error_code = str(error_code or "processing_error")[
            :MAX_ERROR_CODE_LENGTH
        ]
        job.error_message = str(error_message or "File processing failed.")[
            :MAX_ERROR_MESSAGE_LENGTH
        ]
        job.attempts = max(job.attempts, 1)
        job.result = {
            "errors": [
                {"code": job.error_code, "message": job.error_message}
            ],
            "malware_scan": MALWARE_SCAN_STATUS,
        }
        job.finished_at = database_now()
        job.save(
            update_fields=[
                "status",
                "error_code",
                "error_message",
                "attempts",
                "result",
                "finished_at",
                "updated_at",
            ]
        )
        _audit_processing(job, action="files.processing.failed")
        return job


# --- Download grants ---------------------------------------------------------


def _grant_token(grant_id, expires_at) -> str:
    normalized = expires_at.astimezone(dt_timezone.utc).isoformat()
    message = f"file-access-grant:{grant_id}:{normalized}".encode("utf-8")
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"), message, hashlib.sha256
    ).hexdigest()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def create_download_grant(
    *,
    actor,
    version_id,
    idempotency_key: str,
    customer=None,
    request_id: str = "",
) -> tuple[FileAccessGrant, str]:
    """Create a short-lived single-use download capability for a version."""

    actor = _require_active_actor(actor)
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if customer is not None:
        if customer.user_id != actor.pk:
            raise FileOwnershipError()
    else:
        _require_permission(actor, FILE_PERMISSIONS["download"])

    scope = _actor_scope(actor)
    operation = OPERATION_DOWNLOAD_GRANT_CREATE
    request_payload = {
        "version_id": str(version_id),
        "customer_id": str(customer.pk) if customer is not None else None,
        "actor_id": str(actor.pk),
        "request_id": request_id,
    }
    request_hash = _hash_payload(request_payload)

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            grant = _load_result(
                existing,
                expected_type="FileAccessGrant",
                model=FileAccessGrant,
            )
            token = _grant_token(grant.id, grant.expires_at)
            if not hmac.compare_digest(_token_hash(token), grant.token_hash):
                raise FileIntegrityError(
                    "The download grant token cannot be reconstructed."
                )
            return grant, token

        try:
            version = FileVersion.objects.select_related(
                "design_file__order__customer__user"
            ).get(pk=version_id)
        except (FileVersion.DoesNotExist, ValueError, DjangoValidationError) as exc:
            raise FileNotFound() from exc
        if customer is not None:
            if version.design_file.order.customer_id != customer.pk:
                raise FileNotFound()
            if customer.user_id != actor.pk:
                raise FileOwnershipError()
        if not storage_key_exists(version.storage_key):
            raise FileIntegrityError("The stored file is missing.")

        now = database_now()
        expires_at = now + timedelta(
            seconds=settings.FILES_DOWNLOAD_GRANT_TTL_SECONDS
        )
        grant_id = uuid.uuid4()
        token = _grant_token(grant_id, expires_at)
        grant = FileAccessGrant.objects.create(
            id=grant_id,
            file_version=version,
            user=actor,
            token_hash=_token_hash(token),
            expires_at=expires_at,
            created_by=actor,
            request_id=request_id,
        )
        record_audit(
            action="files.download_grant.created",
            entity_type="FileAccessGrant",
            entity_id=str(grant.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "file_version_id": str(version.id),
                "design_file_id": str(version.design_file_id),
                "order_id": str(version.design_file.order_id),
                "expires_at": expires_at.isoformat(),
            },
        )
        record_data_access(
            access_type="file_download_grant.create",
            entity_type="FileAccessGrant",
            entity_id=str(grant.id),
            actor=actor,
            request_id=request_id,
            metadata={
                "file_version_id": str(version.id),
                "design_file_id": str(version.design_file_id),
            },
        )
        response_hash = _hash_payload(
            {
                "id": str(grant.id),
                "expires_at": grant.expires_at.isoformat(),
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="FileAccessGrant",
            result_id=grant.id,
            response_hash=response_hash,
        )
        return grant, token


def resolve_download_grant(*, grant_id, token: str) -> FileAccessGrant:
    """Validate and consume a single-use download grant atomically."""

    if not isinstance(token, str) or not _HASH_RE.fullmatch(token):
        raise DownloadGrantInvalid()
    try:
        grant_uuid = uuid.UUID(str(grant_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise DownloadGrantInvalid() from exc

    with transaction.atomic():
        try:
            grant = (
                FileAccessGrant.objects.select_for_update(of=("self",))
                .select_related(
                    "file_version__design_file__order",
                    "user",
                )
                .get(pk=grant_uuid)
            )
        except FileAccessGrant.DoesNotExist as exc:
            raise DownloadGrantInvalid() from exc
        if not hmac.compare_digest(_token_hash(token), grant.token_hash):
            raise DownloadGrantInvalid()
        now = database_now()
        if grant.used_at is not None or grant.expires_at <= now:
            raise DownloadGrantInvalid()
        if not storage_key_exists(grant.file_version.storage_key):
            raise FileIntegrityError("The stored file is missing.")
        grant.used_at = now
        grant.save(update_fields=["used_at", "updated_at"])
        record_audit(
            action="files.download_grant.used",
            entity_type="FileAccessGrant",
            entity_id=str(grant.id),
            actor=grant.user,
            request_id="",
            before={},
            after={
                "file_version_id": str(grant.file_version_id),
                "used_at": now.isoformat(),
            },
        )
        record_data_access(
            access_type="file_download_grant.use",
            entity_type="FileAccessGrant",
            entity_id=str(grant.id),
            actor=grant.user,
            metadata={
                "file_version_id": str(grant.file_version_id),
                "design_file_id": str(
                    grant.file_version.design_file_id
                ),
            },
        )
        return grant


def open_granted_file(grant: FileAccessGrant):
    handle = open_stored_file(grant.file_version.storage_key)
    from apps.audit.services import safe_record_data_access

    safe_record_data_access(
        access_type="file_download_grant.open",
        entity_type="FileAccessGrant",
        entity_id=str(grant.id),
        actor=grant.user,
        metadata={
            "file_version_id": str(grant.file_version_id),
            "design_file_id": str(grant.file_version.design_file_id),
        },
    )
    return handle


# --- Cleanup task ------------------------------------------------------------


def cleanup_expired_upload_sessions(*, limit: int = 100) -> int:
    """Mark expired in-progress sessions failed and remove their temp chunks."""

    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        limit = 100
    now = database_now()
    candidate_ids = list(
        FileUploadSession.objects.filter(
            status=UploadSessionStatus.IN_PROGRESS,
            expires_at__lte=now,
        )
        .order_by("expires_at")
        .values_list("id", flat=True)[:limit]
    )
    cleaned = 0
    for session_id in candidate_ids:
        with transaction.atomic():
            try:
                session = (
                    FileUploadSession.objects.select_for_update(of=("self",))
                    .get(pk=session_id)
                )
            except FileUploadSession.DoesNotExist:
                continue
            current_now = database_now()
            if (
                session.status != UploadSessionStatus.IN_PROGRESS
                or session.expires_at > current_now
            ):
                continue
            session.status = UploadSessionStatus.FAILED
            session.failure_code = "upload_session_expired"
            session.save(
                update_fields=["status", "failure_code", "updated_at"]
            )
            record_audit(
                action="files.upload_session.expired",
                entity_type="FileUploadSession",
                entity_id=str(session.id),
                actor=None,
                system_actor="system:files_cleanup",
                request_id="",
                before={},
                after={"status": session.status, "failure_code": session.failure_code},
            )
            transaction.on_commit(
                lambda session_id=session.id: delete_session_chunks(session_id)
            )
            cleaned += 1
    return cleaned


def storage_metadata_for(version: FileVersion) -> dict:
    if not storage_key_exists(version.storage_key):
        raise FileIntegrityError("The stored file is missing.")
    return extract_basic_metadata(version.storage_key, version.detected_format)
