"""Shared API helpers for orders: idempotency header and tag constants."""

from __future__ import annotations

from drf_spectacular.utils import OpenApiParameter

from apps.orders.api.exceptions import raise_order_exception
from apps.orders.errors import InvalidIdempotencyKey

IDEMPOTENCY_KEY_PARAMETER = OpenApiParameter(
    name="Idempotency-Key",
    type=str,
    location=OpenApiParameter.HEADER,
    required=True,
    description=(
        "Stable 8-128 character key. Replaying the same actor/key/payload "
        "returns the original result; changing the payload is rejected."
    ),
)

ORDERS_TAG = "Orders"


def require_idempotency_key(request) -> str:
    key = request.headers.get("Idempotency-Key")
    if not key or not key.strip():
        raise_order_exception(
            InvalidIdempotencyKey("An Idempotency-Key header is required.")
        )
    return key.strip()


def body_request_id(validated_data) -> str:
    return str(validated_data.get("request_id") or "")


def request_id_for(request) -> str:
    return str(getattr(request, "request_id", "") or "")
