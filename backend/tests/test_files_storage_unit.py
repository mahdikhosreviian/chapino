"""Unit tests for Sprint 5 storage helpers, serializers and error mapping."""

from __future__ import annotations

import hashlib
import uuid

import pytest
from rest_framework import serializers

from apps.files import errors as file_errors
from apps.files import storage
from apps.files.api.exceptions import map_file_exception
from apps.files.api.serializers import (
    DownloadGrantCreateSerializer,
    UploadSessionCreateSerializer,
)
from apps.prepress import errors as prepress_errors
from apps.prepress.api.exceptions import map_prepress_exception
from apps.prepress.api.serializers import (
    ManualInspectionCreateSerializer,
    ProfileCreateSerializer,
    ProfileUpdateSerializer,
)
from tests.files_helpers import jpeg_bytes, pdf_bytes, png_bytes, tiff_bytes


def test_sanitize_original_filename_strips_paths_controls_and_long_names():
    assert storage.sanitize_original_filename("C:\\Users\\x\\artwork.png") == (
        "artwork.png"
    )
    assert storage.sanitize_original_filename("../../evil.png") == "evil.png"
    assert storage.sanitize_original_filename("bad\x00\nname.pdf") == (
        "badname.pdf"
    )
    assert storage.sanitize_original_filename("  .hidden.  ") == "hidden"
    assert storage.sanitize_original_filename("...") == "file"
    assert storage.sanitize_original_filename("") == "file"
    assert storage.sanitize_original_filename(None) == "file"
    long_name = "a" * 400 + ".pdf"
    sanitized = storage.sanitize_original_filename(long_name)
    assert len(sanitized) == 255
    assert sanitized.endswith(".pdf")
    no_ext_long = "b" * 400
    assert len(storage.sanitize_original_filename(no_ext_long)) == 255


def test_detect_format_and_extension_handling():
    assert storage.detect_format(b"%PDF-1.7") == "pdf"
    assert storage.detect_format(png_bytes()[:16]) == "png"
    assert storage.detect_format(b"\xff\xd8\xff\xe0") == "jpeg"
    assert storage.detect_format(b"II*\x00rest") == "tiff"
    assert storage.detect_format(b"MM\x00*rest") == "tiff"
    assert storage.detect_format(b"plain bytes") is None
    assert storage.detect_format(None) is None
    assert storage.detect_format("not bytes") is None
    assert storage.format_extension("pdf") == "pdf"
    assert storage.format_extension("jpeg") == "jpg"
    assert storage.format_extension("tiff") == "tif"
    with pytest.raises(file_errors.InvalidFileInput):
        storage.format_extension("svg")


def test_generate_storage_key_and_path_validation(tmp_path, settings):
    order_id = uuid.uuid4()
    version_id = uuid.uuid4()
    key = storage.generate_storage_key(
        order_id=order_id,
        version_id=version_id,
        detected_format="jpeg",
    )
    assert key == f"files/{order_id}/{version_id.hex}.jpg"
    assert ".." not in key
    with pytest.raises(file_errors.InvalidFileInput):
        storage.generate_storage_key(
            order_id=order_id, version_id=version_id, detected_format="gif"
        )

    for bad in ("", "../escape", "files/../escape", "/absolute", "files//x", "A/B"):
        with pytest.raises(file_errors.FileIntegrityError):
            storage.validate_storage_key(bad)
    with pytest.raises(file_errors.FileIntegrityError):
        storage.validate_storage_key("a" * 501)

    path = storage.resolve_storage_path(key)
    assert str(path).startswith(str(settings.PRIVATE_MEDIA_ROOT))
    assert not path.exists()


def test_private_storage_read_write_hash_remove_and_missing():
    key = "files/test/object.bin"
    data = png_bytes() + b"extra"
    assert storage.save_bytes(key, data) == key
    assert storage.storage_key_exists(key)
    assert storage.storage_size(key) == len(data)
    assert storage.read_prefix(key, limit=8) == data[:8]
    size, digest, prefix = storage.compute_stored_sha256(key)
    assert size == len(data)
    assert digest == hashlib.sha256(data).hexdigest()
    assert prefix == data[:32]
    with storage.open_stored_file(key) as handle:
        assert handle.read() == data
    storage.remove_storage_key(key)
    assert not storage.storage_key_exists(key)
    # Removing a missing or invalid key is a safe no-op.
    storage.remove_storage_key(key)
    storage.remove_storage_key("../bad")
    with pytest.raises(file_errors.FileIntegrityError):
        storage.open_stored_file(key)
    with pytest.raises(file_errors.FileIntegrityError):
        storage.storage_size(key)


def test_chunk_lifecycle_overwrite_listing_and_cleanup():
    session_id = uuid.uuid4()
    assert storage.list_chunk_indexes(session_id) == []
    with pytest.raises(file_errors.InvalidFileInput):
        storage.chunk_path(session_id, -1)
    with pytest.raises(file_errors.InvalidFileInput):
        storage.chunk_path(session_id, True)
    storage.write_chunk(session_id, 0, b"first")
    storage.write_chunk(session_id, 0, b"again")
    storage.write_chunk(session_id, 1, b"second")
    # Non-part files in the upload directory are ignored.
    directory = storage.chunk_directory(session_id)
    (directory / "note.txt").write_text("ignored", encoding="utf-8")
    assert storage.chunk_exists(session_id, 0)
    assert not storage.chunk_exists(session_id, 9)
    assert storage.read_chunk(session_id, 0) == b"again"
    assert storage.list_chunk_indexes(session_id) == [0, 1]
    storage.delete_session_chunks(session_id)
    assert storage.list_chunk_indexes(session_id) == []
    storage.delete_session_chunks(session_id)
    with pytest.raises(file_errors.FileIntegrityError):
        storage.read_chunk(session_id, 0)


def test_assemble_chunks_verifies_sizes_and_missing_parts():
    session_id = uuid.uuid4()
    key = "files/test/assembled.bin"
    storage.write_chunk(session_id, 0, b"abc")
    storage.write_chunk(session_id, 1, b"defg")
    total, digest, prefix = storage.assemble_chunks(
        session_id=session_id,
        total_chunks=2,
        destination_key=key,
        expected_size=7,
        expected_chunk_size=3,
    )
    assert total == 7
    assert digest == hashlib.sha256(b"abcdefg").hexdigest()
    assert prefix == b"abcdefg"
    assert storage.read_prefix(key) == b"abcdefg"

    # Missing chunk.
    storage.delete_session_chunks(session_id)
    storage.write_chunk(session_id, 0, b"abc")
    with pytest.raises(file_errors.FileIntegrityError):
        storage.assemble_chunks(
            session_id=session_id,
            total_chunks=2,
            destination_key="files/test/missing.bin",
            expected_size=7,
            expected_chunk_size=3,
        )

    # Wrong chunk size.
    storage.write_chunk(session_id, 1, b"de")
    with pytest.raises(file_errors.FileIntegrityError):
        storage.assemble_chunks(
            session_id=session_id,
            total_chunks=2,
            destination_key="files/test/bad-size.bin",
            expected_size=7,
            expected_chunk_size=3,
        )

    # Invalid metadata.
    with pytest.raises(file_errors.FileIntegrityError):
        storage.assemble_chunks(
            session_id=session_id,
            total_chunks=0,
            destination_key="files/test/invalid.bin",
            expected_size=7,
            expected_chunk_size=3,
        )


def test_metadata_parsers_handle_valid_and_malformed_inputs():
    assert storage.png_dimensions(png_bytes(123, 45)) == (123, 45)
    assert storage.png_dimensions(b"short") is None
    assert storage.png_dimensions(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16) is None
    bad_ihdr = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dNOPE" + b"\x00" * 8
    assert storage.png_dimensions(bad_ihdr) is None
    zero_png = (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\x0dIHDR"
        + (0).to_bytes(4, "big")
        + (10).to_bytes(4, "big")
        + b"\x00" * 8
    )
    assert storage.png_dimensions(zero_png) is None

    assert storage.jpeg_dimensions(jpeg_bytes(640, 480)) == (640, 480)
    assert storage.jpeg_dimensions(b"not-jpeg") is None
    assert storage.jpeg_dimensions(b"\xff\xd8\xff") is None
    # SOF segment too short.
    assert storage.jpeg_dimensions(b"\xff\xd8\xff\xc0\x00\x02\x00\x00") is None
    # Segment length extends past input.
    assert storage.jpeg_dimensions(b"\xff\xd8\xff\xc0\x00\x20\x00\x00") is None
    # Invalid segment length.
    assert storage.jpeg_dimensions(b"\xff\xd8\xff\xc0\x00\x01\x00\x00") is None

    assert storage.pdf_page_count(pdf_bytes(pages=2)) == 2
    assert storage.pdf_page_count(b"%PDF-1.4\n/Type /Pages\n") is None
    assert storage.pdf_page_count(b"not a pdf") is None

    png_key = "files/test/meta.png"
    jpeg_key = "files/test/meta.jpg"
    pdf_key = "files/test/meta.pdf"
    tiff_key = "files/test/meta.tif"
    storage.save_bytes(png_key, png_bytes(33, 44))
    storage.save_bytes(jpeg_key, jpeg_bytes(55, 66))
    storage.save_bytes(pdf_key, pdf_bytes(pages=3))
    storage.save_bytes(tiff_key, tiff_bytes())
    assert storage.extract_basic_metadata(png_key, "png") == {
        "width_px": 33,
        "height_px": 44,
    }
    assert storage.extract_basic_metadata(jpeg_key, "jpeg") == {
        "width_px": 55,
        "height_px": 66,
    }
    assert storage.extract_basic_metadata(pdf_key, "pdf") == {"page_count": 3}
    assert storage.extract_basic_metadata(tiff_key, "tiff") == {}


def test_input_serializers_reject_unknown_readonly_and_float_fields():
    with pytest.raises(serializers.ValidationError) as exc:
        UploadSessionCreateSerializer(
            data={
                "order": str(uuid.uuid4()),
                "filename": "a.png",
                "total_size_bytes": 10,
                "storage_key": "files/evil",
            }
        ).is_valid(raise_exception=True)
    assert "storage_key" in exc.value.detail

    with pytest.raises(serializers.ValidationError):
        UploadSessionCreateSerializer(
            data={
                "order": str(uuid.uuid4()),
                "filename": "a.png",
                "total_size_bytes": 10.5,
            }
        ).is_valid(raise_exception=True)
    with pytest.raises(serializers.ValidationError):
        UploadSessionCreateSerializer(
            data={
                "order": str(uuid.uuid4()),
                "filename": "a.png",
                "total_size_bytes": True,
            }
        ).is_valid(raise_exception=True)
    with pytest.raises(serializers.ValidationError):
        UploadSessionCreateSerializer(
            data={
                "order": str(uuid.uuid4()),
                "filename": "a.png",
                "total_size_bytes": 10,
                "expected_checksum_sha256": "not-a-hash",
            }
        ).is_valid(raise_exception=True)

    assert DownloadGrantCreateSerializer(data={"request_id": "req-1"}).is_valid()
    with pytest.raises(serializers.ValidationError):
        DownloadGrantCreateSerializer(data={"unknown": 1}).is_valid(
            raise_exception=True
        )

    with pytest.raises(serializers.ValidationError):
        ProfileCreateSerializer(
            data={
                "name": "Profile",
                "checklist_items": [
                    {
                        "code": "bleed",
                        "label": "Bleed",
                        "check_type": "bleed",
                        "sequence": 1,
                        "unexpected": True,
                    }
                ],
            }
        ).is_valid(raise_exception=True)
    with pytest.raises(serializers.ValidationError):
        ProfileUpdateSerializer(data={"request_id": "only-request"}).is_valid(
            raise_exception=True
        )
    with pytest.raises(serializers.ValidationError):
        ManualInspectionCreateSerializer(
            data={
                "file_version": str(uuid.uuid4()),
                "status": "requires_revision",
                "summary": "not allowed here",
            }
        ).is_valid(raise_exception=True)


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_code"),
    [
        (file_errors.FilePermissionDenied(), 403, "file_permission_denied"),
        (file_errors.UploadSessionNotFound(), 404, "upload_session_not_found"),
        (file_errors.FileOwnershipError(), 404, "file_not_found"),
        (file_errors.DownloadGrantInvalid(), 404, "download_grant_invalid"),
        (file_errors.InvalidIdempotencyKey(), 400, "invalid_idempotency_key"),
        (file_errors.InvalidFileInput("bad", field="x"), 400, "invalid_file_input"),
        (file_errors.UploadChunkInvalid(), 400, "upload_chunk_invalid"),
        (file_errors.FileChecksumMismatch(), 400, "file_checksum_mismatch"),
        (file_errors.FileTooLarge(), 413, "file_too_large"),
        (file_errors.FileTypeNotAllowed(), 415, "file_type_not_allowed"),
        (file_errors.FileIntegrityError(), 409, "file_integrity_error"),
        (file_errors.IdempotencyConflict(), 409, "idempotency_conflict"),
        (file_errors.FileConflict(), 409, "file_conflict"),
        (file_errors.FileCountLimitExceeded(), 409, "file_count_limit_exceeded"),
        (file_errors.UploadSessionExpired(), 409, "upload_session_expired"),
        (file_errors.UploadSessionNotActive(), 409, "upload_session_not_active"),
        (file_errors.UploadIncomplete(), 409, "upload_incomplete"),
        (file_errors.FileOrderNotUploadable(), 409, "file_order_not_uploadable"),
        (file_errors.FileError(), 409, "file_error"),
    ],
)
def test_file_error_mapping(error, expected_status, expected_code):
    mapped = map_file_exception(error)
    assert mapped is not None
    assert mapped.status_code == expected_status
    assert mapped.default_code == expected_code
    assert map_file_exception(ValueError("other")) is None


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_code"),
    [
        (
            prepress_errors.PrepressPermissionDenied(),
            403,
            "prepress_permission_denied",
        ),
        (prepress_errors.PrepressNotFound(), 404, "prepress_not_found"),
        (
            prepress_errors.InvalidIdempotencyKey(),
            400,
            "invalid_idempotency_key",
        ),
        (
            prepress_errors.InvalidPrepressInput("bad", field="x"),
            400,
            "invalid_prepress_input",
        ),
        (
            prepress_errors.PrepressIntegrityError(),
            409,
            "prepress_integrity_error",
        ),
        (prepress_errors.IdempotencyConflict(), 409, "idempotency_conflict"),
        (prepress_errors.PrepressConflict(), 409, "prepress_conflict"),
        (
            prepress_errors.ApprovalVersionNotCurrent(),
            409,
            "approval_version_not_current",
        ),
        (prepress_errors.ApprovalAlreadyActive(), 409, "approval_already_active"),
        (
            prepress_errors.ApprovalBlockedByInspection(),
            409,
            "approval_blocked_by_inspection",
        ),
        (prepress_errors.ProcessingNotReady(), 409, "processing_not_ready"),
        (prepress_errors.ProductionNotReady(), 409, "production_not_ready"),
        (prepress_errors.PrepressError(), 409, "prepress_error"),
    ],
)
def test_prepress_error_mapping(error, expected_status, expected_code):
    mapped = map_prepress_exception(error)
    assert mapped is not None
    assert mapped.status_code == expected_status
    assert mapped.default_code == expected_code
    assert map_prepress_exception(ValueError("other")) is None
