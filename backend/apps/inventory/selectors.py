"""Read-side query helpers for the Inventory domain."""

from __future__ import annotations

from decimal import Decimal

from .constants import ReservationStatus
from .models import (
    Material,
    MaterialCategory,
    MaterialLot,
    MaterialUsage,
    StockAdjustment,
    StockCount,
    StockLocation,
    StockMovement,
    StockReservation,
    Warehouse,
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


def material_category_queryset():
    return MaterialCategory.objects.all().order_by("code")


def material_queryset():
    return Material.objects.select_related("category").order_by("code")


def warehouse_queryset():
    return Warehouse.objects.all().order_by("code")


def location_queryset():
    return StockLocation.objects.select_related("warehouse").order_by(
        "warehouse__code", "code"
    )


def lot_queryset():
    return MaterialLot.objects.select_related("material").order_by(
        "material__code", "code"
    )


def movement_queryset(params=None):
    qs = StockMovement.objects.select_related(
        "material", "location__warehouse", "lot", "created_by"
    ).order_by("-created_at", "-sequence_number")
    if params:
        if params.get("material"):
            qs = qs.filter(material_id=params["material"])
        if params.get("location"):
            qs = qs.filter(location_id=params["location"])
        if params.get("movement_type"):
            qs = qs.filter(movement_type=params["movement_type"])
        if params.get("reference_type"):
            qs = qs.filter(reference_type=params["reference_type"])
        if params.get("reference_id"):
            qs = qs.filter(reference_id=params["reference_id"])
    return qs


def reservation_queryset(params=None):
    qs = StockReservation.objects.select_related(
        "material", "location__warehouse", "order", "lot", "reserved_by"
    ).order_by("-created_at")
    if params:
        if params.get("material"):
            qs = qs.filter(material_id=params["material"])
        if params.get("location"):
            qs = qs.filter(location_id=params["location"])
        if params.get("order"):
            qs = qs.filter(order_id=params["order"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
    return qs


def stock_count_queryset(params=None):
    qs = StockCount.objects.select_related(
        "material", "location__warehouse", "lot", "counted_by", "confirmed_by"
    ).order_by("-created_at")
    if params:
        if params.get("material"):
            qs = qs.filter(material_id=params["material"])
        if params.get("location"):
            qs = qs.filter(location_id=params["location"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
    return qs


def adjustment_queryset(params=None):
    qs = StockAdjustment.objects.select_related(
        "material", "location__warehouse", "lot", "adjusted_by", "stock_movement"
    ).order_by("-created_at")
    if params:
        if params.get("material"):
            qs = qs.filter(material_id=params["material"])
        if params.get("location"):
            qs = qs.filter(location_id=params["location"])
    return qs


def usage_queryset(params=None):
    qs = MaterialUsage.objects.select_related(
        "material", "location__warehouse", "lot", "reservation", "recorded_by"
    ).order_by("-created_at")
    if params:
        if params.get("material"):
            qs = qs.filter(material_id=params["material"])
        if params.get("location"):
            qs = qs.filter(location_id=params["location"])
        if params.get("reference_type"):
            qs = qs.filter(reference_type=params["reference_type"])
        if params.get("reference_id"):
            qs = qs.filter(reference_id=params["reference_id"])
    return qs


def stock_balances(params=None):
    """Return per material/location balances derived from the movement ledger."""

    params = params or {}
    latest = list(
        StockMovement.objects.order_by(
            "material_id", "location_id", "-sequence_number"
        )
        .distinct("material_id", "location_id")
        .select_related("material", "location__warehouse")
    )
    reservations = (
        StockReservation.objects.filter(
            status__in=[
                ReservationStatus.ACTIVE,
                ReservationStatus.PARTIALLY_CONSUMED,
            ]
        )
        .values_list(
            "material_id",
            "location_id",
            "quantity",
            "quantity_consumed",
            "quantity_released",
        )
    )
    reserved: dict[tuple, Decimal] = {}
    for material_id, location_id, quantity, consumed, released in reservations:
        key = (material_id, location_id)
        remaining = quantity - consumed - released
        if remaining > 0:
            reserved[key] = reserved.get(key, Decimal("0.000")) + remaining

    warehouse_filter = params.get("warehouse")
    material_filter = params.get("material")
    location_filter = params.get("location")
    low_stock_filter = _parse_bool(params.get("low_stock"))

    rows = []
    for movement in latest:
        material = movement.material
        location = movement.location
        if material_filter and str(material.id) != str(material_filter):
            continue
        if location_filter and str(location.id) != str(location_filter):
            continue
        if warehouse_filter and str(location.warehouse_id) != str(warehouse_filter):
            continue
        physical = movement.balance_after
        reserved_qty = reserved.get((material.id, location.id), Decimal("0.000"))
        available = physical - reserved_qty
        minimum = material.minimum_stock_quantity
        low_stock = bool(minimum is not None and physical <= minimum)
        if low_stock_filter is not None and low_stock is not low_stock_filter:
            continue
        rows.append(
            {
                "material_id": str(material.id),
                "material_code": material.code,
                "material_name": material.name,
                "unit": material.unit,
                "location_id": str(location.id),
                "location_code": location.code,
                "warehouse_id": str(location.warehouse_id),
                "warehouse_code": location.warehouse.code,
                "physical_quantity": str(physical),
                "reserved_quantity": str(reserved_qty),
                "available_quantity": str(available),
                "minimum_stock_quantity": (
                    str(minimum) if minimum is not None else None
                ),
                "low_stock": low_stock,
                "last_sequence_number": movement.sequence_number,
            }
        )
    return rows
