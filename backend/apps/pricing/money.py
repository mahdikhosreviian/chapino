"""Decimal and integer-Toman helpers for the pricing engine.

Financial values are never binary floats. Payable Toman amounts are persisted
as integers in a later phase; this module centralizes strict Decimal parsing,
bounded local contexts, canonical decimal text and ROUND_HALF_UP conversion to
whole Toman.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from decimal import (
    Decimal,
    DecimalException,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    ROUND_HALF_UP,
    Underflow,
    localcontext,
)

from apps.pricing.errors import (
    InvalidDecimalError,
    InvalidMoneyError,
    NumericLimitError,
    NumericOperationError,
)

TOMAN_ROUNDING = ROUND_HALF_UP
TOMAN_QUANTUM = Decimal("1")
DECIMAL_PRECISION = 28
MAX_ABS_DECIMAL = Decimal("1000000000000000000")
DEFAULT_MAX_DIGITS = 18
DEFAULT_DECIMAL_PLACES = 6
MAX_DECIMAL_TEXT_LENGTH = 64
PG_BIGINT_MIN = -(2**63)
PG_BIGINT_MAX = 2**63 - 1

_DECIMAL_RE = re.compile(r"^[+-]?[0-9]+(?:\.[0-9]+)?$")


@contextmanager
def decimal_context() -> Iterator[None]:
    """Run arithmetic in a deterministic, bounded local Decimal context."""

    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        ctx.rounding = TOMAN_ROUNDING
        ctx.Emax = 999999
        ctx.Emin = -999999
        ctx.traps[InvalidOperation] = True
        ctx.traps[DivisionByZero] = True
        ctx.traps[Overflow] = True
        ctx.traps[Underflow] = True
        yield


def _bound_to_decimal(value, *, field: str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise InvalidDecimalError(f"{field} bound must be a Decimal or integer.")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    else:
        raise InvalidDecimalError(f"{field} bound must be a Decimal or integer.")
    if not result.is_finite() or abs(result) > MAX_ABS_DECIMAL:
        raise InvalidDecimalError(f"{field} bound must be finite and bounded.")
    return result


def ensure_decimal(
    value,
    *,
    field: str = "value",
    allow_negative: bool = True,
) -> Decimal:
    """Accept only finite bounded Decimal/int values (never float or bool)."""

    if isinstance(value, bool) or isinstance(value, float):
        raise InvalidDecimalError(
            f"{field} must be a finite Decimal or integer, not float."
        )
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    else:
        raise InvalidDecimalError(f"{field} must be a finite Decimal or integer.")
    if not result.is_finite():
        raise InvalidDecimalError(f"{field} must be finite.")
    if abs(result) > MAX_ABS_DECIMAL:
        raise NumericLimitError(f"{field} exceeds the supported magnitude.")
    if not allow_negative and result < 0:
        raise InvalidDecimalError(f"{field} cannot be negative.")
    return result


def parse_decimal(
    value,
    *,
    field: str = "value",
    min_value: Decimal | int | None = None,
    max_value: Decimal | int | None = None,
    max_digits: int = DEFAULT_MAX_DIGITS,
    decimal_places: int = DEFAULT_DECIMAL_PLACES,
    allow_negative: bool = True,
) -> Decimal:
    """Parse and validate a strict decimal input.

    Strings may contain an optional sign, digits and at most one decimal point
    with digits after it. Scientific notation, underscores, whitespace,
    binary floats, NaN and Infinity are rejected.
    """

    if max_digits < 1 or decimal_places < 0:
        raise ValueError("max_digits must be positive and decimal_places non-negative.")
    lower = (
        _bound_to_decimal(min_value, field=field)
        if min_value is not None
        else None
    )
    upper = (
        _bound_to_decimal(max_value, field=field)
        if max_value is not None
        else None
    )
    if lower is not None and upper is not None and lower > upper:
        raise ValueError("min_value cannot be greater than max_value.")

    if isinstance(value, bool) or value is None:
        raise InvalidDecimalError(f"{field} must be a decimal value.")
    if isinstance(value, float):
        raise InvalidDecimalError(
            f"{field} must be a Decimal or decimal string, not float."
        )
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, str):
        if len(value) > MAX_DECIMAL_TEXT_LENGTH or not _DECIMAL_RE.fullmatch(value):
            raise InvalidDecimalError(f"{field} must be a plain decimal string.")
        try:
            result = Decimal(value)
        except InvalidOperation as exc:
            raise InvalidDecimalError(f"{field} must be a plain decimal string.") from exc
    else:
        raise InvalidDecimalError(f"{field} must be a decimal value.")

    if not result.is_finite():
        raise InvalidDecimalError(f"{field} must be finite.")

    sign, digits, exponent = result.as_tuple()
    del sign
    if len(digits) > max_digits:
        raise NumericLimitError(
            f"{field} cannot have more than {max_digits} digits."
        )
    if exponent < 0 and -exponent > decimal_places:
        raise NumericLimitError(
            f"{field} cannot have more than {decimal_places} decimal places."
        )
    if abs(result) > MAX_ABS_DECIMAL:
        raise NumericLimitError(f"{field} exceeds the supported magnitude.")
    if not allow_negative and result < 0:
        raise InvalidDecimalError(f"{field} cannot be negative.")

    if lower is not None and result < lower:
        raise InvalidDecimalError(f"{field} must be at least {lower}.")
    if upper is not None and result > upper:
        raise InvalidDecimalError(f"{field} must be at most {upper}.")
    return result


def bounded_decimal_result(
    value: Decimal,
    *,
    field: str = "value",
    allow_negative: bool = True,
) -> Decimal:
    """Validate an arithmetic result produced inside a safe context."""

    if not isinstance(value, Decimal):
        raise NumericOperationError(f"{field} result must be a Decimal.")
    if not value.is_finite():
        raise NumericOperationError(f"{field} result must be finite.")
    if abs(value) > MAX_ABS_DECIMAL:
        raise NumericLimitError(f"{field} result exceeds the supported magnitude.")
    if not allow_negative and value < 0:
        raise NumericOperationError(f"{field} result cannot be negative.")
    return value


def canonical_decimal_string(value: Decimal, *, field: str = "value") -> str:
    """Return an exact, non-scientific canonical decimal string."""

    if not isinstance(value, Decimal):
        raise InvalidDecimalError(f"{field} must be a Decimal.")
    if not value.is_finite():
        raise InvalidDecimalError(f"{field} must be finite.")
    if value == 0:
        return "0"
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def quantize_toman(
    amount: Decimal | int,
    *,
    field: str = "amount",
    allow_negative: bool = False,
) -> int:
    """Convert a Decimal amount to whole Toman using ROUND_HALF_UP."""

    value = ensure_decimal(amount, field=field, allow_negative=allow_negative)
    try:
        with decimal_context():
            rounded = value.quantize(TOMAN_QUANTUM, rounding=TOMAN_ROUNDING)
    except DecimalException as exc:
        raise NumericOperationError(
            f"{field} could not be rounded to Toman."
        ) from exc
    if not rounded.is_finite():
        raise NumericOperationError(f"{field} rounded value is not finite.")
    result = int(rounded)
    return validate_toman_int(result, field=field, allow_negative=allow_negative)


def validate_toman_int(
    value,
    *,
    field: str = "amount",
    allow_negative: bool = False,
) -> int:
    """Validate an already-persisted/transmitted integer Toman amount."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidMoneyError(f"{field} must be an integer Toman amount.")
    if value < PG_BIGINT_MIN or value > PG_BIGINT_MAX:
        raise InvalidMoneyError(f"{field} is outside the supported integer range.")
    if not allow_negative and value < 0:
        raise InvalidMoneyError(f"{field} cannot be negative.")
    return value


def sum_toman(
    amounts: Iterable[int],
    *,
    field: str = "total",
    allow_negative: bool = False,
) -> int:
    """Sum validated integer Toman values without float conversion."""

    total = 0
    for amount in amounts:
        total += validate_toman_int(
            amount, field=field, allow_negative=allow_negative
        )
        if total < PG_BIGINT_MIN or total > PG_BIGINT_MAX:
            raise InvalidMoneyError(f"{field} exceeds the supported integer range.")
    return total
