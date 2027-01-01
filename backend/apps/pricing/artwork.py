"""Stage customer artwork before acquiring pricing locks."""

from contextlib import contextmanager
from pathlib import Path

from django.conf import settings

from apps.files import storage
from apps.files.errors import FileTooLarge, FileTypeNotAllowed
from apps.pricing.errors import InvalidPricingInput
from apps.pricing.models import QuoteArtwork


# The entire quote is one multipart request. Leave room under the 50 MiB proxy limit.
MAX_ARTWORK_BYTES = 40 * 1024 * 1024


@contextmanager
def stage_artwork(mode, brief, upload):
    if not mode and not brief and upload is None:
        # Older clients submit specification-only requests.
        yield None
        return

    if mode == QuoteArtwork.Mode.STUDIO:
        if upload is not None or not isinstance(brief, str) or len(brief) > 1000:
            raise InvalidPricingInput("توضیحات طراحی را بررسی کنید.", field="design_brief")
        yield QuoteArtwork(mode=mode, brief=brief.strip())
        return

    if mode != QuoteArtwork.Mode.UPLOAD or upload is None or brief:
        raise InvalidPricingInput("روش آماده‌سازی طرح و فایل را بررسی کنید.", field="design_mode")
    if not upload.size:
        raise InvalidPricingInput("فایل طرح خالی است.", field="design_file")
    if upload.size > min(MAX_ARTWORK_BYTES, settings.FILES_MAX_UPLOAD_BYTES):
        raise FileTooLarge()

    detected = storage.detect_format(upload.read(32))
    upload.seek(0)
    name = storage.sanitize_original_filename(upload.name)
    extension = Path(name).suffix.lower().lstrip(".")
    if detected not in settings.FILES_ALLOWED_FORMATS or extension not in {
        detected, storage.format_extension(detected)
    }:
        raise FileTypeNotAllowed()

    artwork = QuoteArtwork(
        mode=mode, filename=name, size_bytes=upload.size, detected_format=detected
    )
    with storage.new_private_file(artwork.storage_key, upload.chunks(), upload.size) as digest:
        artwork.checksum_sha256 = digest
        yield artwork
        if artwork.quote_request_id is None:  # Replay used the original attachment.
            storage.remove_storage_key(artwork.storage_key)
