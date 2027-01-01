"""Typed domain errors for the pricing foundation.

These errors are internal domain exceptions for Phase 1 helpers. API error
mapping is intentionally deferred to a later authorized phase.
"""


class PricingError(Exception):
    """Base class for controlled pricing failures."""

    code = "pricing_error"
    default_message = "Pricing operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class InvalidPricingInput(PricingError):
    code = "invalid_pricing_input"
    default_message = "Pricing input is invalid."


class InvalidDecimalError(InvalidPricingInput):
    code = "invalid_decimal"
    default_message = "Value must be a finite decimal number."


class NumericLimitError(InvalidPricingInput):
    code = "numeric_limit_exceeded"
    default_message = "Numeric value exceeds the supported limits."


class NumericOperationError(InvalidPricingInput):
    code = "numeric_operation_failed"
    default_message = "Numeric operation could not be completed safely."


class InvalidMoneyError(InvalidPricingInput):
    code = "invalid_money"
    default_message = "Money value is invalid."


class UnitConversionError(InvalidPricingInput):
    code = "invalid_unit_conversion"
    default_message = "Unit conversion is invalid."


class InvalidAttributeSchemaError(InvalidPricingInput):
    code = "invalid_attribute_schema"
    default_message = "Attribute schema is invalid for pricing."


class UnsupportedPricingAttributeError(InvalidPricingInput):
    code = "unsupported_pricing_attribute"
    default_message = "Attribute type is not supported for pricing."


class FormulaError(PricingError):
    code = "invalid_formula"
    default_message = "Pricing formula is invalid."


class FormulaSyntaxError(FormulaError):
    code = "invalid_formula_syntax"
    default_message = "Pricing formula syntax is invalid."


class FormulaValidationError(FormulaError):
    code = "invalid_formula"
    default_message = "Pricing formula failed validation."


class FormulaEvaluationError(FormulaError):
    code = "formula_evaluation_failed"
    default_message = "Pricing formula could not be evaluated."


class PricingRuleNotFound(PricingError):
    code = "pricing_rule_not_found"
    default_message = "No effective published pricing rule was found."


class AmbiguousPricingRule(PricingError):
    code = "pricing_ambiguous_rule"
    default_message = "Pricing rule resolution is ambiguous; refusing to guess."


class InvalidPricingTarget(PricingError):
    code = "invalid_pricing_target"
    default_message = "The pricing target is invalid or inactive."


class PricingVersionNotPublishable(PricingError):
    code = "pricing_version_not_publishable"
    default_message = "The pricing version is not publishable."


class PricingVersionNotDraft(PricingVersionNotPublishable):
    code = "pricing_version_not_draft"
    default_message = "Only draft pricing versions can be edited or published."


class PricingVersionNotPublished(PricingError):
    code = "pricing_version_not_published"
    default_message = "The pricing version is not published."


class PricingWindowOverlap(PricingVersionNotPublishable):
    code = "pricing_window_overlap"
    default_message = "Published pricing windows must not overlap."


class TierValidationError(PricingVersionNotPublishable):
    code = "invalid_pricing_tier"
    default_message = "Pricing tier configuration is invalid."


class TierOverlapError(TierValidationError):
    code = "pricing_tier_overlap"
    default_message = "Pricing tier ranges must not overlap."


class MinimumQuantityNotMet(PricingError):
    code = "minimum_quantity_not_met"
    default_message = "The requested quantity is below the pricing minimum."


class MinimumChargeNotMet(PricingError):
    code = "minimum_charge_not_met"
    default_message = "The result is below the applicable minimum charge."


class PricingSchemaChanged(PricingError):
    code = "pricing_schema_changed"
    default_message = "A referenced catalog attribute schema has changed."


class PricingInputMismatch(PricingError):
    code = "pricing_input_mismatch"
    default_message = "Pricing inputs do not match the published rule contract."


class PricingPermissionDenied(PricingError):
    code = "pricing_permission_denied"
    default_message = "You do not have permission for this pricing operation."


class OverridePermissionDenied(PricingPermissionDenied):
    code = "override_permission_denied"
    default_message = "Manual pricing override permission is required."


class OverrideReasonRequired(InvalidPricingInput):
    code = "override_reason_required"
    default_message = "A non-blank manual override reason is required."


class OverrideSnapshotMismatch(PricingError):
    code = "override_snapshot_mismatch"
    default_message = "The expected quote snapshot hash does not match."


class OverrideBelowMinimum(PricingError):
    code = "override_below_minimum"
    default_message = "Manual override cannot go below the quote minimum."


class QuoteOwnershipError(PricingError):
    code = "quote_ownership_denied"
    default_message = "This quote does not belong to the requesting customer."


class QuoteNotAcceptable(PricingError):
    code = "quote_not_acceptable"
    default_message = "The quote lifecycle state does not allow this action."


class QuoteExpired(PricingError):
    code = "quote_expired"
    default_message = "The quote has expired."


class QuoteIntegrityError(PricingError):
    code = "quote_integrity_error"
    default_message = "The quote snapshot or totals failed integrity verification."


class IdempotencyConflict(PricingError):
    code = "idempotency_conflict"
    default_message = "The idempotency key was reused with a different request."


class InvalidIdempotencyKey(InvalidPricingInput):
    code = "invalid_idempotency_key"
    default_message = "The idempotency key is missing or invalid."


class UnsupportedPricingCalculation(PricingError):
    code = "unsupported_pricing_calculation"
    default_message = "The pricing configuration cannot be calculated safely."


class EmptyQuoteError(InvalidPricingInput):
    code = "empty_quote"
    default_message = "A quote must contain at least one item."
