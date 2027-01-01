"""Read-side query helpers for the Delivery domain."""

from __future__ import annotations

from .models import (
    Delivery,
    DeliveryConfirmation,
    Shipment,
    ShippingProvider,
    ShippingRate,
)


def _parse_bool(value):
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return value
    lowered = str(value).strip().lower()
    if lowered in {"1", "true", "yes"}:
        return True
    if lowered in {"0", "false", "no"}:
        return False
    return None


def provider_queryset(params=None):
    qs = ShippingProvider.objects.all().order_by("code")
    if params:
        if params.get("provider_type"):
            qs = qs.filter(provider_type=params["provider_type"])
        is_active = _parse_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
        if params.get("search"):
            search = str(params["search"]).strip()
            if search:
                qs = qs.filter(code__icontains=search) | qs.filter(
                    name__icontains=search
                )
    return qs


def rate_queryset(params=None):
    qs = ShippingRate.objects.select_related("provider").order_by(
        "provider_id", "code"
    )
    if params:
        if params.get("provider"):
            qs = qs.filter(provider_id=params["provider"])
        is_active = _parse_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
        if params.get("search"):
            search = str(params["search"]).strip()
            if search:
                qs = qs.filter(code__icontains=search) | qs.filter(
                    name__icontains=search
                )
    return qs


def shipment_queryset(params=None):
    qs = (
        Shipment.objects.select_related("order", "provider", "rate", "created_by")
        .prefetch_related("items")
        .order_by("-created_at")
    )
    if params:
        if params.get("order"):
            qs = qs.filter(order_id=params["order"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("delivery_method"):
            qs = qs.filter(delivery_method=params["delivery_method"])
        if params.get("provider"):
            qs = qs.filter(provider_id=params["provider"])
    return qs


def delivery_queryset(params=None):
    qs = Delivery.objects.select_related(
        "shipment", "shipment__order", "dispatched_by"
    ).order_by("-dispatched_at", "-created_at")
    if params:
        if params.get("shipment"):
            qs = qs.filter(shipment_id=params["shipment"])
        if params.get("order"):
            qs = qs.filter(shipment__order_id=params["order"])
    return qs


def confirmation_queryset(params=None):
    qs = DeliveryConfirmation.objects.select_related(
        "delivery",
        "delivery__shipment",
        "delivery__shipment__order",
        "confirmed_by",
    ).order_by("-confirmed_at", "-created_at")
    if params:
        if params.get("delivery"):
            qs = qs.filter(delivery_id=params["delivery"])
        if params.get("shipment"):
            qs = qs.filter(delivery__shipment_id=params["shipment"])
        if params.get("order"):
            qs = qs.filter(delivery__shipment__order_id=params["order"])
    return qs
