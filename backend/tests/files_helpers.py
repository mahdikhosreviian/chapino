"""Synthetic fixtures and helpers for Sprint 5 Files & Prepress tests.

All file bytes, checksums, names and identifiers here are arbitrary engineering
test values. No real customer data, prices or operational policies are encoded.
"""

from __future__ import annotations

import hashlib
import struct
import uuid
from datetime import timedelta

from django.contrib.auth.models import Permission
from django.db import transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.files import services as file_services
from apps.orders.models import Order, OrderStatusHistory
from apps.orders.constants import OrderStatus
from tests.catalog_helpers import unique_suffix
from tests.utils import authenticate, create_customer, create_staff

FILES_PERMISSION_CODENAMES = (
    "view_designfile",
    "upload_designfile",
    "download_designfile",
)

PREPRESS_PERMISSION_CODENAMES = (
    "view_prepressinspection",
    "inspect_file",
    "manage_prepressissue",
    "request_file_revision",
    "view_prepressprofile",
    "manage_prepressprofile",
)


def _clear_perm_cache(user) -> None:
    for attr in ("_perm_cache", "_user_perm_cache", "_group_perm_cache"):
        if hasattr(user, attr):
            delattr(user, attr)


def _grant_permissions(user, app_label: str, codenames):
    permissions = Permission.objects.filter(
        content_type__app_label=app_label,
        codename__in=list(codenames),
    )
    found = set(permissions.values_list("codename", flat=True))
    missing = sorted(set(codenames) - found)
    assert not missing, f"Missing {app_label} permissions: {missing}"
    user.user_permissions.add(*permissions)
    _clear_perm_cache(user)
    return user


def grant_files_permissions(user, *codenames: str):
    return _grant_permissions(user, "files", codenames)


def grant_prepress_permissions(user, *codenames: str):
    return _grant_permissions(user, "prepress", codenames)


def make_files_staff(*codenames: str, **overrides):
    staff = create_staff(
        username=f"files-staff-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
        **overrides,
    )
    if codenames:
        grant_files_permissions(staff, *codenames)
    return staff


def make_prepress_staff(*codenames: str, **overrides):
    staff = create_staff(
        username=f"prepress-staff-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
        **overrides,
    )
    if codenames:
        grant_prepress_permissions(staff, *codenames)
    return staff


def make_api_client(user) -> APIClient:
    client = APIClient()
    if user is not None:
        authenticate(client, user)
    return client


def make_customer(*, phone: str | None = None):
    phone = phone or f"0914{uuid.uuid4().int % 10_000_000:07d}"
    return create_customer(phone)


def make_raw_order(
    customer=None,
    *,
    status: str = OrderStatus.AWAITING_PAYMENT,
    actor=None,
):
    """Create a valid minimal Order with status history for file/prepress tests."""

    customer = customer or make_customer()
    actor = actor or make_files_staff()
    now = timezone.now()
    values = {
        "order_number": f"ORD-{uuid.uuid4().hex.upper()}",
        "customer": customer,
        "created_by": actor,
        "status": status,
        "currency": "TOM",
        "subtotal_toman": 1000,
        "adjustments_total_toman": 0,
        "grand_total_toman": 1000,
        "current_revision_number": 1,
        "request_id": "",
    }
    if status == OrderStatus.CANCELLED:
        values.update(
            cancelled_at=now,
            cancelled_by=actor,
            cancellation_reason="Synthetic test cancellation",
        )
    with transaction.atomic():
        order = Order.objects.create(**values)
        OrderStatusHistory.objects.create(
            order=order,
            sequence=1,
            from_status=None,
            to_status=status,
            actor=actor,
            reason="Synthetic test order history",
        )
    return order


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def png_bytes(width: int = 640, height: int = 480) -> bytes:
    """Minimal PNG-like bytes accepted by the safe magic/metadata parser."""

    ihdr = struct.pack(">II", width, height)
    return (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\x0dIHDR"
        + ihdr
        + b"\x08\x06\x00\x00\x00"
        + b"\x00\x00\x00\x00"
        + b"IEND\xaeB`\x82"
    )


def pdf_bytes(pages: int = 1) -> bytes:
    body = b"%PDF-1.4\n"
    for index in range(pages):
        body += f"{index + 1} 0 obj << /Type /Page >> endobj\n".encode(
            "ascii"
        )
    body += b"%%EOF\n"
    return body


def jpeg_bytes(width: int = 800, height: int = 600) -> bytes:
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, height, width, 3)
    return b"\xff\xd8" + sof + b"\x00" * 8 + b"\xff\xd9"


def tiff_bytes() -> bytes:
    return b"II*\x00" + b"\x08\x00\x00\x00" + b"\x00" * 16


def create_session(
    order,
    *,
    data: bytes,
    filename: str = "artwork.png",
    actor=None,
    customer=None,
    staff: bool = False,
    design_file_id=None,
    order_item_id=None,
    expected_checksum_sha256: str = "",
    key: str | None = None,
    request_id: str = "",
):
    actor = actor or order.customer.user
    if not staff:
        customer = customer or order.customer
    return file_services.create_upload_session(
        actor=actor,
        order_id=order.id,
        order_item_id=order_item_id,
        design_file_id=design_file_id,
        filename=filename,
        total_size_bytes=len(data),
        expected_checksum_sha256=expected_checksum_sha256,
        customer=None if staff else customer,
        idempotency_key=key or f"file-session-{unique_suffix()}",
        request_id=request_id,
    )


def upload_all_chunks(
    session,
    data: bytes,
    *,
    actor=None,
    customer=None,
    staff: bool = False,
):
    actor = actor or session.created_by
    if not staff and customer is None:
        customer = session.order.customer
    for index in range(session.total_chunks):
        start = index * session.chunk_size_bytes
        end = min(len(data), start + session.chunk_size_bytes)
        file_services.upload_chunk(
            actor=actor,
            session_id=session.id,
            index=index,
            data=data[start:end],
            chunk_sha256=sha256_hex(data[start:end]),
            customer=None if staff else customer,
        )
    return session


def upload_file(
    order,
    *,
    data: bytes | None = None,
    filename: str = "artwork.png",
    actor=None,
    customer=None,
    staff: bool = False,
    design_file_id=None,
    order_item_id=None,
    expected_checksum_sha256: str = "",
    session_key: str | None = None,
    complete_key: str | None = None,
    request_id: str = "",
    process: bool = True,
    inspect: bool = True,
):
    """Run the full service upload flow and optionally processing/inspection."""

    data = data if data is not None else png_bytes()
    session = create_session(
        order,
        data=data,
        filename=filename,
        actor=actor,
        customer=customer,
        staff=staff,
        design_file_id=design_file_id,
        order_item_id=order_item_id,
        expected_checksum_sha256=expected_checksum_sha256,
        key=session_key,
        request_id=request_id,
    )
    upload_all_chunks(
        session, data, actor=actor, customer=customer, staff=staff
    )
    session = file_services.complete_upload_session(
        actor=actor or order.customer.user,
        session_id=session.id,
        customer=None if staff else (customer or order.customer),
        idempotency_key=complete_key or f"file-complete-{unique_suffix()}",
        request_id=request_id,
    )
    version = session.completed_version
    if process:
        from apps.files.services import run_file_processing

        run_file_processing(version.id)
    if inspect:
        from apps.prepress.services import run_automatic_inspection

        run_automatic_inspection(version.id)
    return session, version


def upload_new_version(
    design_file,
    *,
    data: bytes | None = None,
    filename: str | None = None,
    actor=None,
    customer=None,
    staff: bool = False,
    process: bool = True,
    inspect: bool = True,
):
    order = design_file.order
    return upload_file(
        order,
        data=data,
        filename=filename or design_file.display_name,
        actor=actor,
        customer=customer,
        staff=staff,
        design_file_id=design_file.id,
        process=process,
        inspect=inspect,
    )
