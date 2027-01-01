"""Translate pricing-domain failures into safe DRF API errors.

The mapping deliberately uses stable, non-sensitive messages. Internal costs,
database errors and stack traces are never placed in an API response.
"""

from __future__ import annotations

from django.db import DatabaseError, IntegrityError
from django.db.models.deletion import ProtectedError
from rest_framework import status
from rest_framework.exceptions import APIException
from apps.pricing import errors


class PricingAPIException(APIException):
    """A controlled pricing error with a stable code and optional field."""

    def __init__(
        self,
        *,
        code: str,
        message: str,
        status_code: int,
        field: str | None = None,
    ):
        self.status_code = status_code
        self.default_code = code
        detail = {field: [message]} if field else message
        super().__init__(detail=detail)


_PERMISSION_MESSAGE = (
    "You do not have permission for this pricing operation."
)
_OWNERSHIP_MESSAGE = "The requested pricing resource does not exist."
_INTEGRITY_MESSAGE = "The pricing record failed an integrity check."
_GENERIC_MESSAGE = "The pricing operation could not be completed."


def _build(
    code: str,
    message: str,
    status_code: int,
    field: str | None = None,
) -> PricingAPIException:
    return PricingAPIException(
        code=code,
        message=message,
        status_code=status_code,
        field=field,
    )


def map_pricing_exception(exc: Exception) -> PricingAPIException | None:
    """Return a safe DRF exception for a pricing-domain error, else ``None``."""

    if not isinstance(exc, errors.PricingError):
        return None

    if isinstance(
        exc, (errors.OverridePermissionDenied, errors.PricingPermissionDenied)
    ):
        return _build(
            exc.code,
            _PERMISSION_MESSAGE,
            status.HTTP_403_FORBIDDEN,
        )
    if isinstance(exc, errors.QuoteOwnershipError):
        return _build(
            "quote_not_found",
            _OWNERSHIP_MESSAGE,
            status.HTTP_404_NOT_FOUND,
        )
    if isinstance(exc, errors.QuoteIntegrityError):
        return _build(
            "quote_integrity_error",
            _INTEGRITY_MESSAGE,
            status.HTTP_409_CONFLICT,
        )
    if isinstance(exc, errors.TierOverlapError):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.TierValidationError):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.InvalidPricingTarget):
        return _build(
            "invalid_pricing_target",
            "The pricing target is invalid or inactive.",
            status.HTTP_400_BAD_REQUEST,
        )
    if isinstance(exc, errors.PricingInputMismatch):
        return _build(
            "pricing_input_mismatch",
            "Pricing inputs do not match the published rule contract.",
            status.HTTP_400_BAD_REQUEST,
        )
    if isinstance(
        exc, (errors.MinimumQuantityNotMet, errors.MinimumChargeNotMet)
    ):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
        )
    if isinstance(
        exc,
        (
            errors.QuoteNotAcceptable,
            errors.QuoteExpired,
            errors.OverrideSnapshotMismatch,
            errors.OverrideBelowMinimum,
            errors.IdempotencyConflict,
            errors.PricingWindowOverlap,
            errors.PricingVersionNotDraft,
            errors.PricingVersionNotPublished,
            errors.PricingVersionNotPublishable,
            errors.PricingRuleNotFound,
            errors.AmbiguousPricingRule,
            errors.PricingSchemaChanged,
            errors.UnsupportedPricingCalculation,
            errors.FormulaEvaluationError,
        ),
    ):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.InvalidPricingInput):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.FormulaError):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.PricingError):
        return _build(
            "pricing_error",
            _GENERIC_MESSAGE,
            status.HTTP_409_CONFLICT,
        )
    return None


def raise_pricing_exception(exc: Exception):
    mapped = map_pricing_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_pricing_service(func, /, *args, **kwargs):
    """Call one Phase 3 service and translate every controlled failure."""

    try:
        return func(*args, **kwargs)
    except errors.PricingError as exc:
        raise_pricing_exception(exc)


def config_write(callback):
    """Run a configuration write and hide database internals on failure."""

    try:
        return callback()
    except ProtectedError as exc:
        raise _build(
            "pricing_item_in_use",
            "This pricing record is referenced and cannot be deleted.",
            status.HTTP_409_CONFLICT,
        ) from exc
    except IntegrityError as exc:
        raise _build(
            "pricing_configuration_conflict",
            "The pricing configuration violates a database constraint.",
            status.HTTP_409_CONFLICT,
        ) from exc
    except DatabaseError as exc:
        raise _build(
            "pricing_configuration_error",
            "The pricing configuration could not be saved.",
            status.HTTP_409_CONFLICT,
        ) from exc
