"""Raw/multipart chunk extraction shared by customer and staff upload views."""

from __future__ import annotations

from django.conf import settings

from apps.files.api.exceptions import raise_file_exception
from apps.files.constants import ALLOWED_CHUNK_CONTENT_TYPES
from apps.files.errors import FileTooLarge, InvalidFileInput


def extract_chunk_payload(request) -> tuple[bytes, str | None]:
    content_type = (request.content_type or "").lower()
    if content_type.startswith("multipart/form-data"):
        upload = request.FILES.get("chunk")
        if upload is None:
            raise_file_exception(
                InvalidFileInput(
                    "A chunk file part named 'chunk' is required.",
                    field="chunk",
                )
            )
        if upload.size > settings.FILES_MAX_CHUNK_BYTES:
            raise_file_exception(
                FileTooLarge("The chunk exceeds the configured chunk size limit.")
            )
        data = upload.read()
    else:
        base = content_type.split(";")[0].strip()
        if base and base not in ALLOWED_CHUNK_CONTENT_TYPES:
            raise_file_exception(
                InvalidFileInput("Unsupported chunk content type.")
            )
        data = request.body
    if len(data) > settings.FILES_MAX_CHUNK_BYTES:
        raise_file_exception(
            FileTooLarge("The chunk exceeds the configured chunk size limit.")
        )
    return data, request.headers.get("X-Chunk-SHA256")
