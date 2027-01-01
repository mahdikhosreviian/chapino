"""Typed domain errors for the Files application."""

from __future__ import annotations


class FileError(Exception):
    code = "file_error"
    default_message = "File operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class FilePermissionDenied(FileError):
    code = "file_permission_denied"
    default_message = "You do not have permission for this file operation."


class FileOwnershipError(FileError):
    code = "file_not_found"
    default_message = "The requested file does not exist."


class FileNotFound(FileOwnershipError):
    pass


class UploadSessionNotFound(FileNotFound):
    code = "upload_session_not_found"
    default_message = "The requested upload session does not exist."


class InvalidFileInput(FileError):
    code = "invalid_file_input"
    default_message = "File input is invalid."


class InvalidIdempotencyKey(FileError):
    code = "invalid_idempotency_key"
    default_message = "An Idempotency-Key header is required."


class IdempotencyConflict(FileError):
    code = "idempotency_conflict"
    default_message = "The idempotency key was reused with a different request."


class FileIntegrityError(FileError):
    code = "file_integrity_error"
    default_message = "The file record failed an integrity check."


class FileConflict(FileError):
    code = "file_conflict"
    default_message = "The file operation conflicts with the current state."


class FileTooLarge(FileError):
    code = "file_too_large"
    default_message = "The file exceeds the configured size limit."


class FileCountLimitExceeded(FileError):
    code = "file_count_limit_exceeded"
    default_message = "The order has reached the configured file count limit."


class FileTypeNotAllowed(FileError):
    code = "file_type_not_allowed"
    default_message = "The file type is not allowed."


class UploadSessionExpired(FileError):
    code = "upload_session_expired"
    default_message = "The upload session has expired."


class UploadSessionNotActive(FileError):
    code = "upload_session_not_active"
    default_message = "The upload session is not accepting uploads."


class UploadChunkInvalid(FileError):
    code = "upload_chunk_invalid"
    default_message = "The upload chunk is invalid."


class UploadIncomplete(FileError):
    code = "upload_incomplete"
    default_message = "The upload session is missing required chunks."


class FileChecksumMismatch(FileError):
    code = "file_checksum_mismatch"
    default_message = "The uploaded file checksum does not match."


class DownloadGrantInvalid(FileError):
    code = "download_grant_invalid"
    default_message = "The download grant is invalid or expired."


class FileOrderNotUploadable(FileError):
    code = "file_order_not_uploadable"
    default_message = "Files cannot be uploaded for this order state."
