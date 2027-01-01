import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

_PHONE_CHARACTERS = re.compile(r"^[0-9+\-()\s]+$")
_PHONE_DIGITS = re.compile(r"^\+?\d{10,15}$")


def normalize_phone_number(raw: str) -> str:
    """Return a canonical phone number.

    Iranian numbers written as +98..., 0098... or 98... are converted to the
    local 0... form. Other international numbers keep a leading +. Separators
    (spaces, dashes, parentheses) are removed. This is a technical
    normalisation only; it does not decide which numbers the business accepts.
    """

    if not isinstance(raw, str):
        raise ValidationError(
            _("Phone number must be text."), code="invalid_phone_number"
        )

    value = raw.strip()
    if not value or not _PHONE_CHARACTERS.fullmatch(value):
        raise ValidationError(
            _("Enter a valid phone number."), code="invalid_phone_number"
        )

    digits = re.sub(r"\D", "", value)

    if value.startswith("+"):
        if digits.startswith("98") and len(digits) == 12:
            digits = "0" + digits[2:]
        else:
            digits = "+" + digits
    elif digits.startswith("0098") and len(digits) == 14:
        digits = "0" + digits[4:]
    elif digits.startswith("98") and len(digits) == 12:
        digits = "0" + digits[2:]

    if not _PHONE_DIGITS.fullmatch(digits):
        raise ValidationError(
            _("Enter a valid phone number."), code="invalid_phone_number"
        )

    return digits
