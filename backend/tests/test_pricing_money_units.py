from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP, getcontext, setcontext

import pytest

from apps.pricing.errors import (
    InvalidDecimalError,
    InvalidMoneyError,
    NumericLimitError,
    PricingError,
    UnitConversionError,
)
from apps.pricing.money import (
    DECIMAL_PRECISION,
    MAX_ABS_DECIMAL,
    PG_BIGINT_MAX,
    canonical_decimal_string,
    decimal_context,
    ensure_decimal,
    parse_decimal,
    quantize_toman,
    sum_toman,
    validate_toman_int,
)
from apps.pricing.units import (
    apply_waste_allowance,
    area_square_metres,
    convert_length_to_millimetres,
    convert_length_to_metres,
    mass_grams_from_area_gsm,
    mass_kilograms_from_area_gsm,
    percent_to_fraction,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", Decimal("0")),
        ("001.50", Decimal("1.50")),
        ("+12.3400", Decimal("12.34")),
        ("-0.5", Decimal("-0.5")),
        (42, Decimal("42")),
        (Decimal("1.250"), Decimal("1.250")),
    ],
)
def test_parse_decimal_accepts_strict_decimal_inputs(raw, expected):
    assert parse_decimal(raw) == expected


@pytest.mark.parametrize(
    "value",
    [
        1.0,
        0.1,
        True,
        False,
        None,
        [],
        b"12",
        "",
        " 1",
        "1 ",
        "1e3",
        "1,000",
        "NaN",
        "Infinity",
        "-Infinity",
        "1_000",
        ".5",
        "1.",
        "١٢",
    ],
)
def test_parse_decimal_rejects_floats_bools_and_non_plain_strings(value):
    with pytest.raises(InvalidDecimalError) as exc_info:
        parse_decimal(value)
    assert exc_info.value.code == "invalid_decimal"


def test_parse_decimal_enforces_digits_places_magnitude_and_bounds():
    with pytest.raises(NumericLimitError):
        parse_decimal("1234567890123456789")
    with pytest.raises(NumericLimitError):
        parse_decimal("0.1234567")
    with pytest.raises(NumericLimitError):
        parse_decimal(str(MAX_ABS_DECIMAL + 1), max_digits=25, decimal_places=0)
    with pytest.raises(InvalidDecimalError):
        parse_decimal("-1", allow_negative=False)
    with pytest.raises(InvalidDecimalError):
        parse_decimal("4.999", min_value=5)
    with pytest.raises(InvalidDecimalError):
        parse_decimal("10.001", max_value=10)
    with pytest.raises(ValueError):
        parse_decimal("1", min_value=5, max_value=4)
    assert parse_decimal("5.000", min_value=5, max_value=10) == Decimal("5")
    assert parse_decimal("-2.5", allow_negative=True) == Decimal("-2.5")


def test_ensure_decimal_rejects_non_decimal_and_limits():
    assert ensure_decimal(7) == Decimal(7)
    with pytest.raises(InvalidDecimalError):
        ensure_decimal(1.0)
    with pytest.raises(InvalidDecimalError):
        ensure_decimal(Decimal("NaN"))
    with pytest.raises(NumericLimitError):
        ensure_decimal(MAX_ABS_DECIMAL + 1)
    with pytest.raises(InvalidDecimalError):
        ensure_decimal(-1, allow_negative=False)


def test_decimal_context_is_local_and_deterministic():
    original = getcontext().copy()
    try:
        getcontext().prec = 9
        getcontext().rounding = ROUND_DOWN
        with decimal_context():
            assert getcontext().prec == DECIMAL_PRECISION
            assert getcontext().rounding == ROUND_HALF_UP
            assert Decimal("1") / Decimal("3") == (
                Decimal("0.3333333333333333333333333333")
            )
        assert getcontext().prec == 9
        assert getcontext().rounding == ROUND_DOWN
    finally:
        setcontext(original)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (Decimal("0"), 0),
        (Decimal("0.4"), 0),
        (Decimal("0.5"), 1),
        (Decimal("1.49"), 1),
        (Decimal("1.5"), 2),
        (Decimal("2.5"), 3),
        (Decimal("12.500"), 13),
        (7, 7),
    ],
)
def test_quantize_toman_uses_round_half_up(amount, expected):
    assert quantize_toman(amount) == expected


def test_quantize_toman_negative_and_validation():
    assert quantize_toman(Decimal("-1.5"), allow_negative=True) == -2
    assert quantize_toman(Decimal("-2.5"), allow_negative=True) == -3
    with pytest.raises(InvalidDecimalError):
        quantize_toman(Decimal("-1.5"))
    with pytest.raises(InvalidDecimalError):
        quantize_toman(1.5)
    with pytest.raises(InvalidDecimalError):
        quantize_toman(Decimal("NaN"), allow_negative=True)


def test_validate_toman_and_sum():
    assert validate_toman_int(PG_BIGINT_MAX) == PG_BIGINT_MAX
    assert validate_toman_int(-5, allow_negative=True) == -5
    for bad in (True, 1.0, "10", None):
        with pytest.raises(InvalidMoneyError):
            validate_toman_int(bad)
    with pytest.raises(InvalidMoneyError):
        validate_toman_int(-1)
    with pytest.raises(InvalidMoneyError):
        validate_toman_int(PG_BIGINT_MAX + 1)
    assert sum_toman([1, 2, 3]) == 6
    assert sum_toman([5, -2], allow_negative=True) == 3
    with pytest.raises(InvalidMoneyError):
        sum_toman([1, -2])
    with pytest.raises(InvalidMoneyError):
        sum_toman([PG_BIGINT_MAX, 1])


def test_canonical_decimal_string():
    assert canonical_decimal_string(Decimal("0.000")) == "0"
    assert canonical_decimal_string(Decimal("-0.00")) == "0"
    assert canonical_decimal_string(Decimal("1.2300")) == "1.23"
    assert canonical_decimal_string(Decimal("1000.00")) == "1000"
    assert canonical_decimal_string(Decimal("1E+3")) == "1000"
    assert canonical_decimal_string(Decimal("0.000100")) == "0.0001"
    assert canonical_decimal_string(Decimal("-2.50")) == "-2.5"
    with pytest.raises(InvalidDecimalError):
        canonical_decimal_string(1.5)
    with pytest.raises(InvalidDecimalError):
        canonical_decimal_string(Decimal("Infinity"))


def test_length_conversions():
    assert convert_length_to_metres("1000", "mm") == Decimal("1")
    assert convert_length_to_metres(100, "cm") == Decimal("1")
    assert convert_length_to_metres("2.5", "m") == Decimal("2.5")
    assert convert_length_to_millimetres("1.5", "cm") == Decimal("15")
    assert convert_length_to_millimetres("0.25", "m") == Decimal("250")
    assert convert_length_to_millimetres("12", "mm") == Decimal("12")


def test_area_mass_percentage_and_waste_helpers():
    assert area_square_metres(100, 200, unit="mm") == Decimal("0.02")
    assert area_square_metres(10, 20, unit="cm") == Decimal("0.02")
    assert area_square_metres("1.5", "2", unit="m") == Decimal("3")
    assert mass_grams_from_area_gsm("0.02", 80) == Decimal("1.6")
    assert mass_kilograms_from_area_gsm("0.02", 80) == Decimal("0.0016")
    assert percent_to_fraction("12.5") == Decimal("0.125")
    assert percent_to_fraction(0) == Decimal("0")
    assert percent_to_fraction(100) == Decimal("1")
    assert apply_waste_allowance(100, 10) == Decimal("110")
    assert apply_waste_allowance("2.5", "4") == Decimal("2.6")
    assert apply_waste_allowance(0, 10) == Decimal("0")


def test_unit_helpers_reject_invalid_inputs():
    with pytest.raises(UnitConversionError):
        convert_length_to_metres(10, "MM")
    with pytest.raises(UnitConversionError):
        convert_length_to_metres(10, "inch")
    with pytest.raises(UnitConversionError):
        convert_length_to_metres(0, "mm")
    with pytest.raises(UnitConversionError):
        area_square_metres(0, 10)
    with pytest.raises(PricingError):
        convert_length_to_metres(-1, "mm")
    with pytest.raises(PricingError):
        convert_length_to_metres(1.5, "mm")
    with pytest.raises(PricingError):
        percent_to_fraction("abc")
    with pytest.raises(PricingError):
        percent_to_fraction(101)
    with pytest.raises(PricingError):
        percent_to_fraction(-1)
    with pytest.raises(PricingError):
        apply_waste_allowance(-1, 10)
    with pytest.raises(PricingError):
        mass_grams_from_area_gsm(0, 80)
    with pytest.raises(PricingError):
        convert_length_to_metres("1e3", "mm")
