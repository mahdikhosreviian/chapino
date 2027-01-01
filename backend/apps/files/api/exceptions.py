"""Translate file-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.files import errors


class FileAPIException(APIException):
    def __init__(
        self,
        *,
        code: str,
        message: str,
        status_code: int,
        field: str | None = None,
    ):
        self.status_code = status_code
        self.default_code = code
        detail = {field: [message]} if field else message
        super().__init__(detail=detail)


_PERMISSION_MESSAGE = "You do not have permission for this file operation."
_NOT_FOUND_MESSAGE = "The requested file does not exist."
_INTEGRITY_MESSAGE = "The file record failed an integrity check."
_GENERIC_MESSAGE = "The file operation could not be completed."
_DOWNLOAD_INVALID_MESSAGE = "The download link is invalid, expired or already used."


def _build(code, message, status_code, field=None):
    return FileAPIException(
        code=code, message=message, status_code=status_code, field=field
    )


def map_file_exception(exc: Exception) -> FileAPIException | None:
    if not isinstance(exc, errors.FileError):
        return None
    if isinstance(exc, errors.FilePermissionDenied):
        return _build(
            exc.code, _PERMISSION_MESSAGE, status.HTTP_403_FORBIDDEN
        )
    if isinstance(exc, errors.UploadSessionNotFound):
        return _build(
            exc.code, _NOT_FOUND_MESSAGE, status.HTTP_404_NOT_FOUND
        )
    if isinstance(exc, errors.FileOwnershipError):
        return _build(
            "file_not_found", _NOT_FOUND_MESSAGE, status.HTTP_404_NOT_FOUND
        )
    if isinstance(exc, errors.DownloadGrantInvalid):
        return _build(
            exc.code,
            _DOWNLOAD_INVALID_MESSAGE,
            status.HTTP_404_NOT_FOUND,
        )
    if isinstance(exc, errors.InvalidIdempotencyKey):
        return _build(exc.code, exc.message, status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, errors.InvalidFileInput):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, (errors.UploadChunkInvalid, errors.FileChecksumMismatch)):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.FileTooLarge):
        return _build(
            exc.code, exc.message, status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
        )
    if isinstance(exc, errors.FileTypeNotAllowed):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )
    if isinstance(exc, errors.FileIntegrityError):
        return _build(
            exc.code, _INTEGRITY_MESSAGE, status.HTTP_409_CONFLICT
        )
    if isinstance(
        exc,
        (
            errors.IdempotencyConflict,
            errors.FileConflict,
            errors.FileCountLimitExceeded,
            errors.UploadSessionExpired,
            errors.UploadSessionNotActive,
            errors.UploadIncomplete,
            errors.FileOrderNotUploadable,
        ),
    ):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.FileError):
        return _build("file_error", _GENERIC_MESSAGE, status.HTTP_409_CONFLICT)
    return None


def raise_file_exception(exc: Exception):
    mapped = map_file_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_file_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.FileError as exc:
        raise_file_exception(exc)
