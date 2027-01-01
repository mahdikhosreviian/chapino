import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


def normalize_postal_code(raw: str) -> str:
    """Normalise Iranian postal codes to ten digits.

    The MVP is an Iranian printing house; the ten-digit format is the standard
    local postal code. No external address validation is performed.
    """

    if not isinstance(raw, str):
        raise ValidationError(
            _("Postal code must be text."), code="invalid_postal_code"
        )
    value = re.sub(r"[\s-]", "", raw.strip())
    if not re.fullmatch(r"\d{10}", value):
        raise ValidationError(
            _("Enter a valid 10-digit postal code."),
            code="invalid_postal_code",
        )
    return value
