"""Shared Decimal unit conversion helpers for pricing inputs."""

from __future__ import annotations

from decimal import Decimal, DecimalException

from apps.pricing.errors import UnitConversionError
from apps.pricing.money import (
    bounded_decimal_result,
    decimal_context,
    parse_decimal,
)

LENGTH_UNITS = ("mm", "cm", "m")
SUPPORTED_DIMENSION_UNITS = frozenset(LENGTH_UNITS)
_LENGTH_TO_METRES = {
    "mm": Decimal("0.001"),
    "cm": Decimal("0.01"),
    "m": Decimal("1"),
}
_LENGTH_TO_MILLIMETRES = {
    "mm": Decimal("1"),
    "cm": Decimal("10"),
    "m": Decimal("1000"),
}
_HUNDRED = Decimal("100")
_THOUSAND = Decimal("1000")


def _validate_unit(unit) -> str:
    if not isinstance(unit, str) or unit not in _LENGTH_TO_METRES:
        raise UnitConversionError(
            "Unsupported length unit; expected one of: mm, cm, m."
        )
    return unit


def _parse_positive_decimal(value, *, field: str) -> Decimal:
    return parse_decimal(value, field=field, min_value=0, allow_negative=False)


def _require_positive(value: Decimal, *, field: str) -> Decimal:
    if value <= 0:
        raise UnitConversionError(f"{field} must be greater than zero.")
    return value


def convert_length_to_metres(value, unit: str, *, field: str = "length") -> Decimal:
    """Convert a positive length in mm/cm/m to metres."""

    normalized_unit = _validate_unit(unit)
    amount = _require_positive(
        _parse_positive_decimal(value, field=field), field=field
    )
    try:
        with decimal_context():
            result = amount * _LENGTH_TO_METRES[normalized_unit]
    except DecimalException as exc:
        raise UnitConversionError(f"{field} conversion failed safely.") from exc
    return bounded_decimal_result(result, field=field, allow_negative=False)


def convert_length_to_millimetres(
    value, unit: str, *, field: str = "length"
) -> Decimal:
    """Convert a positive length in mm/cm/m to millimetres."""

    normalized_unit = _validate_unit(unit)
    amount = _require_positive(
        _parse_positive_decimal(value, field=field), field=field
    )
    try:
        with decimal_context():
            result = amount * _LENGTH_TO_MILLIMETRES[normalized_unit]
    except DecimalException as exc:
        raise UnitConversionError(f"{field} conversion failed safely.") from exc
    return bounded_decimal_result(result, field=field, allow_negative=False)


def area_square_metres(width, height, *, unit: str = "mm") -> Decimal:
    """Calculate positive rectangular area in square metres from one unit."""

    _validate_unit(unit)
    width_m = convert_length_to_metres(width, unit, field="width")
    height_m = convert_length_to_metres(height, unit, field="height")
    try:
        with decimal_context():
            result = width_m * height_m
    except DecimalException as exc:
        raise UnitConversionError("Area calculation failed safely.") from exc
    return bounded_decimal_result(result, field="area_m2", allow_negative=False)


def mass_grams_from_area_gsm(area_m2, weight_gsm) -> Decimal:
    """Return estimated mass in grams from area in m2 and weight in gsm."""

    area = _require_positive(
        _parse_positive_decimal(area_m2, field="area_m2"), field="area_m2"
    )
    gsm = _require_positive(
        _parse_positive_decimal(weight_gsm, field="weight_gsm"), field="weight_gsm"
    )
    try:
        with decimal_context():
            result = area * gsm
    except DecimalException as exc:
        raise UnitConversionError("Mass calculation failed safely.") from exc
    return bounded_decimal_result(result, field="mass_g", allow_negative=False)


def mass_kilograms_from_area_gsm(area_m2, weight_gsm) -> Decimal:
    """Return estimated mass in kilograms from area in m2 and weight in gsm."""

    grams = mass_grams_from_area_gsm(area_m2, weight_gsm)
    try:
        with decimal_context():
            result = grams / _THOUSAND
    except DecimalException as exc:
        raise UnitConversionError("Mass calculation failed safely.") from exc
    return bounded_decimal_result(result, field="mass_kg", allow_negative=False)


def percent_to_fraction(percent, *, field: str = "percent") -> Decimal:
    """Convert a bounded percentage 0..100 into a Decimal fraction."""

    value = parse_decimal(
        percent,
        field=field,
        min_value=0,
        max_value=100,
        allow_negative=False,
    )
    try:
        with decimal_context():
            result = value / _HUNDRED
    except DecimalException as exc:
        raise UnitConversionError(f"{field} conversion failed safely.") from exc
    return bounded_decimal_result(result, field=field, allow_negative=False)


def apply_waste_allowance(net_quantity, waste_percent) -> Decimal:
    """Return net quantity multiplied by (1 + waste percentage / 100)."""

    net = parse_decimal(
        net_quantity,
        field="net_quantity",
        min_value=0,
        allow_negative=False,
    )
    fraction = percent_to_fraction(waste_percent, field="waste_percent")
    try:
        with decimal_context():
            result = net * (Decimal("1") + fraction)
    except DecimalException as exc:
        raise UnitConversionError("Waste calculation failed safely.") from exc
    return bounded_decimal_result(result, field="gross_quantity", allow_negative=False)
