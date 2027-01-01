"""Normalized, versioned pricing data model and immutable quote snapshots.

Phase 2 persists pricing configuration and frozen quote records only. Rule
resolution, calculation services, APIs and permissions intentionally remain in
later authorized phases. PostgreSQL triggers created by the companion
migration enforce publication/quote immutability and overlap safety.

No real tariff, price, discount, formula or service-code data is seeded.
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel
from apps.pricing.constants import (
    CURRENCY_TOMAN,
    FORMULA_EVALUATOR_VERSION,
    FORMULA_PARSER_VERSION,
    MAX_CODE_LENGTH,
    MAX_HASH_LENGTH,
    MAX_LABEL_LENGTH,
    MAX_PERCENT_DECIMAL_PLACES,
    MAX_PERCENT_DIGITS,
    MAX_QUANTITY_DECIMAL_PLACES,
    MAX_QUANTITY_DIGITS,
    MAX_RATE_DECIMAL_PLACES,
    MAX_RATE_DIGITS,
    MAX_REFERENCE_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    PRICING_POLICY_VERSION,
    ROUNDING_POLICY,
)

HASH_REGEX = r"^[0-9a-f]{64}$"
IDENTIFIER_REGEX = r"^[A-Za-z][A-Za-z0-9_]*$"
UNIT_REGEX = r"^[a-z][a-z0-9_]*$"
MINIMUM_QUANTITY = Decimal("1")
ZERO_PERCENT = Decimal("0")
HUNDRED_PERCENT = Decimal("100")


class RuleVersionStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    PUBLISHED = "published", _("Published")
    RETIRED = "retired", _("Retired")


class FormulaOutputBasis(models.TextChoices):
    TOMAN = "toman", _("Toman")
    QUANTITY = "quantity", _("Quantity")
    OTHER = "other", _("Other")


class PricingBasis(models.TextChoices):
    FIXED = "fixed", _("Fixed")
    PER_UNIT = "per_unit", _("Per unit")
    PER_AREA_M2 = "per_area_m2", _("Per square metre")
    PER_QUANTITY = "per_quantity", _("Per quantity")
    PER_THOUSAND = "per_thousand", _("Per thousand")
    PER_HOUR = "per_hour", _("Per hour")
    PER_KILOGRAM = "per_kilogram", _("Per kilogram")
    PERCENTAGE = "percentage", _("Percentage")
    FORMULA = "formula", _("Formula")
    OTHER = "other", _("Other")


class ComponentType(models.TextChoices):
    BASE = "base", _("Base price")
    SETUP = "setup", _("Setup")
    FIXED = "fixed", _("Fixed fee")
    PER_UNIT = "per_unit", _("Per unit")
    PER_AREA = "per_area", _("Per area")
    PER_QUANTITY = "per_quantity", _("Per quantity")
    PRODUCTION_METHOD = "production_method", _("Production method")
    MACHINE_COST = "machine_cost", _("Machine cost")
    MATERIAL_CONSUMPTION = "material_consumption", _("Material consumption")
    DESIGN = "design", _("Design")
    PREPRESS_PLATE = "prepress_plate", _("Prepress / plate")
    POST_PROCESSING = "post_processing", _("Post-processing")
    PACKAGING = "packaging", _("Packaging")
    URGENCY = "urgency", _("Urgency")
    WASTE = "waste", _("Waste")
    OUTSOURCED_SUPPLIER = "outsourced_supplier", _("Outsourced / supplier")
    SHIPPING = "shipping", _("Shipping")
    OTHER = "other", _("Other")


class AdjustmentType(models.TextChoices):
    PERCENTAGE = "percentage", _("Percentage")
    FIXED_AMOUNT = "fixed_amount", _("Fixed amount")
    GROUP_PRICE_ADJUSTMENT = "group_price_adjustment", _("Group price adjustment")
    TIER_AMOUNT = "tier_amount", _("Tier amount")


class StackingBehavior(models.TextChoices):
    EXCLUSIVE = "exclusive", _("Exclusive")
    STACKABLE = "stackable", _("Stackable")


class ConditionType(models.TextChoices):
    ATTRIBUTE_COMPARISON = "attribute_comparison", _("Attribute comparison")
    ATTRIBUTE_MEMBERSHIP = "attribute_membership", _("Attribute membership")
    QUANTITY_RANGE = "quantity_range", _("Quantity range")
    COLOR_COUNT_RANGE = "color_count_range", _("Color-count range")
    PRODUCTION_METHOD = "production_method", _("Production method")
    BOOLEAN_FLAG = "boolean_flag", _("Boolean flag")
    APPROVED_INPUT = "approved_input", _("Approved input")


class ConditionOperator(models.TextChoices):
    EQUALS = "equals", _("Equals")
    NOT_EQUALS = "not_equals", _("Not equals")
    LESS_THAN = "less_than", _("Less than")
    LESS_THAN_OR_EQUAL = "less_than_or_equal", _("Less than or equal")
    GREATER_THAN = "greater_than", _("Greater than")
    GREATER_THAN_OR_EQUAL = "greater_than_or_equal", _("Greater than or equal")
    IN = "in", _("In")
    NOT_IN = "not_in", _("Not in")
    BETWEEN = "between", _("Between")
    IS_TRUE = "is_true", _("Is true")
    IS_FALSE = "is_false", _("Is false")


class QuoteStatus(models.TextChoices):
    ISSUED = "issued", _("Issued")
    ACCEPTED = "accepted", _("Accepted")
    CANCELLED = "cancelled", _("Cancelled")
    SUPERSEDED = "superseded", _("Superseded")


class QuoteItemKind(models.TextChoices):
    PRODUCT = "product", _("Product")
    SERVICE = "service", _("Service")


class AdjustmentKind(models.TextChoices):
    DISCOUNT = "discount", _("Discount")
    SURCHARGE = "surcharge", _("Surcharge")
    MINIMUM_CHARGE = "minimum_charge", _("Minimum charge")
    MANUAL_OVERRIDE = "manual_override", _("Manual override")


class QuoteRequestStatus(models.TextChoices):
    SUBMITTED = "submitted", _("Submitted")
    REVIEWING = "reviewing", _("Reviewing")
    ISSUED = "issued", _("Issued")
    REJECTED = "rejected", _("Rejected")
    CANCELLED = "cancelled", _("Cancelled")


def _choice_values(choices) -> list[str]:
    return [value for value, _label in choices]


def _enum_constraint(field_name: str, choices, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__in": _choice_values(choices)}),
        name=name,
    )


def _nonblank_constraint(field_name: str, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=~Q(**{field_name: ""}),
        name=name,
    )


def _hash_constraint(field_name: str, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__regex": HASH_REGEX}),
        name=name,
    )


def _optional_hash_constraint(
    field_name: str, name: str
) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=(
            Q(**{f"{field_name}__isnull": True})
            | Q(**{f"{field_name}__regex": HASH_REGEX})
        ),
        name=name,
    )


def _unit_constraint(field_name: str, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=(
            Q(**{field_name: ""})
            | Q(**{f"{field_name}__regex": UNIT_REGEX})
        ),
        name=name,
    )


def _identifier_or_blank_constraint(
    field_name: str, name: str
) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=(
            Q(**{field_name: ""})
            | Q(**{f"{field_name}__regex": IDENTIFIER_REGEX})
        ),
        name=name,
    )


class PricingServiceCode(BaseModel):
    """Owner-approved allow-list of service codes; intentionally not seeded."""

    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    label = models.CharField(max_length=MAX_LABEL_LENGTH)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            _nonblank_constraint("code", "pricing_service_code_code_not_blank"),
            _nonblank_constraint(
                "label", "pricing_service_code_label_not_blank"
            ),
        ]

    def __str__(self) -> str:
        return self.code


class PricingRule(BaseModel):
    """Stable identity of a product- or service-specific price list."""

    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    name = models.CharField(max_length=MAX_LABEL_LENGTH)
    description = models.TextField(blank=True, default="")
    product = models.ForeignKey(
        "catalog.Product",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="pricing_rules",
    )
    service_code = models.ForeignKey(
        "pricing.PricingServiceCode",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="pricing_rules",
    )
    customer_group = models.ForeignKey(
        "customers.CustomerGroup",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="pricing_rules",
    )

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(product__isnull=False, service_code__isnull=True)
                    | Q(product__isnull=True, service_code__isnull=False)
                ),
                name="pricing_rule_exactly_one_target",
            ),
            _nonblank_constraint("code", "pricing_rule_code_not_blank"),
            _nonblank_constraint("name", "pricing_rule_name_not_blank"),
        ]

    def __str__(self) -> str:
        return self.code


class PricingRuleVersion(BaseModel):
    """Versioned tariff window; content freezes when published."""

    rule = models.ForeignKey(
        PricingRule,
        on_delete=models.PROTECT,
        related_name="versions",
    )
    version_number = models.PositiveIntegerField()
    status = models.CharField(
        max_length=16,
        choices=RuleVersionStatus.choices,
        default=RuleVersionStatus.DRAFT,
        db_index=True,
    )
    effective_from = models.DateTimeField()
    effective_to = models.DateTimeField(null=True, blank=True)
    base_price_toman = models.BigIntegerField(default=0)
    minimum_quantity = models.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        default=MINIMUM_QUANTITY,
        validators=[MinValueValidator(MINIMUM_QUANTITY)],
    )
    minimum_charge_toman = models.BigIntegerField(null=True, blank=True)
    currency = models.CharField(max_length=3, default=CURRENCY_TOMAN)
    pricing_policy_version = models.CharField(
        max_length=16, default=PRICING_POLICY_VERSION
    )
    rounding_policy = models.CharField(
        max_length=32, default=ROUNDING_POLICY
    )
    change_summary = models.TextField(blank=True, default="")
    attribute_schema_fingerprints = models.JSONField(
        default=dict, blank=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    published_at = models.DateTimeField(null=True, blank=True)
    retired_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["rule", "version_number"]
        permissions = [
            (
                "publish_pricingruleversion",
                "Can publish pricing rule versions",
            ),
            (
                "retire_pricingruleversion",
                "Can retire pricing rule versions",
            ),
        ]
        indexes = [
            models.Index(
                fields=["rule", "status", "effective_from"],
                name="pricing_ver_rule_status_idx",
            ),
            models.Index(
                fields=["status", "effective_from", "effective_to"],
                name="pricing_ver_window_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["rule", "version_number"],
                name="uniq_version_number_per_rule",
            ),
            _enum_constraint(
                "status", RuleVersionStatus.choices, "pricing_version_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(version_number__gte=1),
                name="pricing_version_number_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(effective_to__isnull=True)
                    | Q(effective_to__gt=F("effective_from"))
                ),
                name="pricing_version_effective_window_valid",
            ),
            models.CheckConstraint(
                condition=Q(base_price_toman__gte=0),
                name="pricing_version_base_price_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(minimum_quantity__gte=MINIMUM_QUANTITY),
                name="pricing_version_minimum_quantity_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(minimum_charge_toman__isnull=True)
                    | Q(minimum_charge_toman__gte=0)
                ),
                name="pricing_version_minimum_charge_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(currency=CURRENCY_TOMAN),
                name="pricing_version_currency_toman",
            ),
            _nonblank_constraint(
                "pricing_policy_version",
                "pricing_version_policy_not_blank",
            ),
            _nonblank_constraint(
                "rounding_policy",
                "pricing_version_rounding_not_blank",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=RuleVersionStatus.DRAFT,
                        published_at__isnull=True,
                        published_by__isnull=True,
                        retired_at__isnull=True,
                        retired_by__isnull=True,
                    )
                    | Q(
                        status=RuleVersionStatus.PUBLISHED,
                        published_at__isnull=False,
                        published_by__isnull=False,
                        retired_at__isnull=True,
                        retired_by__isnull=True,
                    )
                    | Q(
                        status=RuleVersionStatus.RETIRED,
                        published_at__isnull=False,
                        published_by__isnull=False,
                        retired_at__isnull=False,
                        retired_by__isnull=False,
                    )
                ),
                name="pricing_version_lifecycle_metadata",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.rule.code} v{self.version_number}"


class PricingFormula(BaseModel):
    """Version-owned canonical DSL formula (AST only, never source code)."""

    version = models.ForeignKey(
        PricingRuleVersion,
        on_delete=models.CASCADE,
        related_name="formulas",
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    label = models.CharField(max_length=MAX_LABEL_LENGTH)
    output_basis = models.CharField(
        max_length=32, choices=FormulaOutputBasis.choices
    )
    output_unit = models.CharField(max_length=32, blank=True, default="")
    ast_json = models.JSONField()
    ast_checksum = models.CharField(max_length=MAX_HASH_LENGTH)
    parser_version = models.CharField(
        max_length=16, default=FORMULA_PARSER_VERSION
    )
    evaluator_version = models.CharField(
        max_length=16, default=FORMULA_EVALUATOR_VERSION
    )
    referenced_variables = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["version", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["version", "code"],
                name="uniq_formula_code_per_version",
            ),
            _nonblank_constraint("code", "pricing_formula_code_not_blank"),
            _nonblank_constraint("label", "pricing_formula_label_not_blank"),
            _enum_constraint(
                "output_basis",
                FormulaOutputBasis.choices,
                "pricing_formula_output_basis_valid",
            ),
            _unit_constraint(
                "output_unit", "pricing_formula_output_unit_valid"
            ),
            _hash_constraint(
                "ast_checksum", "pricing_formula_checksum_valid"
            ),
            _nonblank_constraint(
                "parser_version", "pricing_formula_parser_not_blank"
            ),
            _nonblank_constraint(
                "evaluator_version", "pricing_formula_evaluator_not_blank"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.version} - {self.code}"


class PricingComponent(BaseModel):
    """A version-owned price/cost line definition."""

    version = models.ForeignKey(
        PricingRuleVersion,
        on_delete=models.CASCADE,
        related_name="components",
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    label = models.CharField(max_length=MAX_LABEL_LENGTH)
    component_type = models.CharField(
        max_length=32, choices=ComponentType.choices
    )
    pricing_basis = models.CharField(
        max_length=32, choices=PricingBasis.choices
    )
    unit = models.CharField(max_length=32, blank=True, default="")
    rate_amount = models.DecimalField(
        max_digits=MAX_RATE_DIGITS,
        decimal_places=MAX_RATE_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    percentage_rate = models.DecimalField(
        max_digits=MAX_PERCENT_DIGITS,
        decimal_places=MAX_PERCENT_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    formula = models.ForeignKey(
        PricingFormula,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="components",
    )
    production_method = models.ForeignKey(
        "catalog.ProductionMethod",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="pricing_components",
    )
    is_customer_visible = models.BooleanField(default=False, db_index=True)
    internal_notes = models.TextField(blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "code"]
        indexes = [
            models.Index(
                fields=["version", "component_type"],
                name="pricing_comp_version_type_idx",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["version", "code"],
                name="uniq_component_code_per_version",
            ),
            _nonblank_constraint("code", "pricing_component_code_not_blank"),
            _nonblank_constraint(
                "label", "pricing_component_label_not_blank"
            ),
            _enum_constraint(
                "component_type",
                ComponentType.choices,
                "pricing_component_type_valid",
            ),
            _enum_constraint(
                "pricing_basis",
                PricingBasis.choices,
                "pricing_component_basis_valid",
            ),
            _unit_constraint(
                "unit", "pricing_component_unit_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(rate_amount__isnull=True) | Q(rate_amount__gte=0)
                ),
                name="pricing_component_rate_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(percentage_rate__isnull=True)
                    | (
                        Q(percentage_rate__gte=ZERO_PERCENT)
                        & Q(percentage_rate__lte=HUNDRED_PERCENT)
                    )
                ),
                name="pricing_component_percentage_bounded",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.version} - {self.code}"


class PricingTier(BaseModel):
    """Half-open integer quantity tier. Ranges are checked by trigger."""

    component = models.ForeignKey(
        PricingComponent,
        on_delete=models.CASCADE,
        related_name="tiers",
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    min_quantity = models.PositiveIntegerField()
    max_quantity = models.PositiveIntegerField(null=True, blank=True)
    unit_rate = models.DecimalField(
        max_digits=MAX_RATE_DIGITS,
        decimal_places=MAX_RATE_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    percentage_rate = models.DecimalField(
        max_digits=MAX_PERCENT_DIGITS,
        decimal_places=MAX_PERCENT_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    formula = models.ForeignKey(
        PricingFormula,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="tiers",
    )

    class Meta:
        ordering = ["component", "min_quantity"]
        constraints = [
            models.UniqueConstraint(
                fields=["component", "code"],
                name="uniq_tier_code_per_component",
            ),
            _nonblank_constraint("code", "pricing_tier_code_not_blank"),
            models.CheckConstraint(
                condition=(
                    Q(max_quantity__isnull=True)
                    | Q(max_quantity__gt=F("min_quantity"))
                ),
                name="pricing_tier_max_greater_than_min",
            ),
            models.CheckConstraint(
                condition=(
                    Q(unit_rate__isnull=True) | Q(unit_rate__gte=0)
                ),
                name="pricing_tier_unit_rate_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(percentage_rate__isnull=True)
                    | (
                        Q(percentage_rate__gte=ZERO_PERCENT)
                        & Q(percentage_rate__lte=HUNDRED_PERCENT)
                    )
                ),
                name="pricing_tier_percentage_bounded",
            ),
            models.CheckConstraint(
                condition=(
                    Q(unit_rate__isnull=False)
                    | Q(percentage_rate__isnull=False)
                    | Q(formula__isnull=False)
                ),
                name="pricing_tier_has_rate_or_formula",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.component} - {self.code}"


class DiscountRule(BaseModel):
    """Version-owned structured discount with deterministic priority."""

    version = models.ForeignKey(
        PricingRuleVersion,
        on_delete=models.CASCADE,
        related_name="discount_rules",
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    label = models.CharField(max_length=MAX_LABEL_LENGTH)
    discount_type = models.CharField(
        max_length=32, choices=AdjustmentType.choices
    )
    percentage = models.DecimalField(
        max_digits=MAX_PERCENT_DIGITS,
        decimal_places=MAX_PERCENT_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    amount_toman = models.BigIntegerField(null=True, blank=True)
    cap_toman = models.BigIntegerField(null=True, blank=True)
    floor_toman = models.BigIntegerField(null=True, blank=True)
    min_quantity = models.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    max_quantity = models.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    priority = models.PositiveIntegerField(default=0)
    stacking_behavior = models.CharField(
        max_length=16,
        choices=StackingBehavior.choices,
        default=StackingBehavior.EXCLUSIVE,
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["version", "priority", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["version", "code"],
                name="uniq_discount_code_per_version",
            ),
            _nonblank_constraint("code", "pricing_discount_code_not_blank"),
            _nonblank_constraint(
                "label", "pricing_discount_label_not_blank"
            ),
            _enum_constraint(
                "discount_type",
                AdjustmentType.choices,
                "pricing_discount_type_valid",
            ),
            _enum_constraint(
                "stacking_behavior",
                StackingBehavior.choices,
                "pricing_discount_stacking_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(percentage__isnull=True)
                    | (
                        Q(percentage__gte=ZERO_PERCENT)
                        & Q(percentage__lte=HUNDRED_PERCENT)
                    )
                ),
                name="pricing_discount_percentage_bounded",
            ),
            models.CheckConstraint(
                condition=(
                    Q(amount_toman__isnull=True)
                    | Q(amount_toman__gte=0)
                ),
                name="pricing_discount_amount_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(cap_toman__isnull=True) | Q(cap_toman__gte=0)
                ),
                name="pricing_discount_cap_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(floor_toman__isnull=True) | Q(floor_toman__gte=0)
                ),
                name="pricing_discount_floor_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(percentage__isnull=False)
                    | Q(amount_toman__isnull=False)
                ),
                name="pricing_discount_has_rate_or_amount",
            ),
            models.CheckConstraint(
                condition=(
                    Q(percentage__isnull=True)
                    | Q(amount_toman__isnull=True)
                ),
                name="pricing_discount_not_both_rate_and_amount",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(discount_type=AdjustmentType.PERCENTAGE)
                    | Q(percentage__isnull=False)
                ),
                name="pricing_discount_percentage_type_has_rate",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(
                        discount_type__in=[
                            AdjustmentType.FIXED_AMOUNT,
                            AdjustmentType.TIER_AMOUNT,
                        ]
                    )
                    | Q(amount_toman__isnull=False)
                ),
                name="pricing_discount_amount_type_has_amount",
            ),
            models.CheckConstraint(
                condition=(
                    Q(min_quantity__isnull=True)
                    | Q(min_quantity__gte=MINIMUM_QUANTITY)
                ),
                name="pricing_discount_min_quantity_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(max_quantity__isnull=True)
                    | Q(max_quantity__gte=MINIMUM_QUANTITY)
                ),
                name="pricing_discount_max_quantity_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(min_quantity__isnull=True)
                    | Q(max_quantity__isnull=True)
                    | Q(max_quantity__gt=F("min_quantity"))
                ),
                name="pricing_discount_quantity_bounds_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.version} - {self.code}"


class SurchargeRule(BaseModel):
    """Version-owned structured surcharge with deterministic priority."""

    version = models.ForeignKey(
        PricingRuleVersion,
        on_delete=models.CASCADE,
        related_name="surcharge_rules",
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    label = models.CharField(max_length=MAX_LABEL_LENGTH)
    surcharge_type = models.CharField(
        max_length=32, choices=AdjustmentType.choices
    )
    percentage = models.DecimalField(
        max_digits=MAX_PERCENT_DIGITS,
        decimal_places=MAX_PERCENT_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    amount_toman = models.BigIntegerField(null=True, blank=True)
    cap_toman = models.BigIntegerField(null=True, blank=True)
    floor_toman = models.BigIntegerField(null=True, blank=True)
    min_quantity = models.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    max_quantity = models.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    priority = models.PositiveIntegerField(default=0)
    stacking_behavior = models.CharField(
        max_length=16,
        choices=StackingBehavior.choices,
        default=StackingBehavior.EXCLUSIVE,
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["version", "priority", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["version", "code"],
                name="uniq_surcharge_code_per_version",
            ),
            _nonblank_constraint("code", "pricing_surcharge_code_not_blank"),
            _nonblank_constraint(
                "label", "pricing_surcharge_label_not_blank"
            ),
            _enum_constraint(
                "surcharge_type",
                AdjustmentType.choices,
                "pricing_surcharge_type_valid",
            ),
            _enum_constraint(
                "stacking_behavior",
                StackingBehavior.choices,
                "pricing_surcharge_stacking_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(percentage__isnull=True)
                    | (
                        Q(percentage__gte=ZERO_PERCENT)
                        & Q(percentage__lte=HUNDRED_PERCENT)
                    )
                ),
                name="pricing_surcharge_percentage_bounded",
            ),
            models.CheckConstraint(
                condition=(
                    Q(amount_toman__isnull=True)
                    | Q(amount_toman__gte=0)
                ),
                name="pricing_surcharge_amount_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(cap_toman__isnull=True) | Q(cap_toman__gte=0)
                ),
                name="pricing_surcharge_cap_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(floor_toman__isnull=True) | Q(floor_toman__gte=0)
                ),
                name="pricing_surcharge_floor_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(percentage__isnull=False)
                    | Q(amount_toman__isnull=False)
                ),
                name="pricing_surcharge_has_rate_or_amount",
            ),
            models.CheckConstraint(
                condition=(
                    Q(percentage__isnull=True)
                    | Q(amount_toman__isnull=True)
                ),
                name="pricing_surcharge_not_both_rate_and_amount",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(surcharge_type=AdjustmentType.PERCENTAGE)
                    | Q(percentage__isnull=False)
                ),
                name="pricing_surcharge_percentage_type_has_rate",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(
                        surcharge_type__in=[
                            AdjustmentType.FIXED_AMOUNT,
                            AdjustmentType.TIER_AMOUNT,
                        ]
                    )
                    | Q(amount_toman__isnull=False)
                ),
                name="pricing_surcharge_amount_type_has_amount",
            ),
            models.CheckConstraint(
                condition=(
                    Q(min_quantity__isnull=True)
                    | Q(min_quantity__gte=MINIMUM_QUANTITY)
                ),
                name="pricing_surcharge_min_quantity_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(max_quantity__isnull=True)
                    | Q(max_quantity__gte=MINIMUM_QUANTITY)
                ),
                name="pricing_surcharge_max_quantity_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(min_quantity__isnull=True)
                    | Q(max_quantity__isnull=True)
                    | Q(max_quantity__gt=F("min_quantity"))
                ),
                name="pricing_surcharge_quantity_bounds_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.version} - {self.code}"


class PricingCondition(BaseModel):
    """Structured predicate owned by a version and at most one child target."""

    version = models.ForeignKey(
        PricingRuleVersion,
        on_delete=models.CASCADE,
        related_name="conditions",
    )
    component = models.ForeignKey(
        PricingComponent,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="conditions",
    )
    discount_rule = models.ForeignKey(
        DiscountRule,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="conditions",
    )
    surcharge_rule = models.ForeignKey(
        SurchargeRule,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="conditions",
    )
    condition_type = models.CharField(
        max_length=32, choices=ConditionType.choices
    )
    attribute_code = models.CharField(
        max_length=MAX_CODE_LENGTH, blank=True, default=""
    )
    operator = models.CharField(
        max_length=32,
        choices=ConditionOperator.choices,
        default=ConditionOperator.EQUALS,
    )
    value_json = models.JSONField(null=True, blank=True)
    min_value = models.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    max_value = models.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    production_method = models.ForeignKey(
        "catalog.ProductionMethod",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="pricing_conditions",
    )
    expected_boolean = models.BooleanField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["version", "sort_order", "created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        component__isnull=False,
                        discount_rule__isnull=True,
                        surcharge_rule__isnull=True,
                    )
                    | Q(
                        component__isnull=True,
                        discount_rule__isnull=False,
                        surcharge_rule__isnull=True,
                    )
                    | Q(
                        component__isnull=True,
                        discount_rule__isnull=True,
                        surcharge_rule__isnull=False,
                    )
                    | Q(
                        component__isnull=True,
                        discount_rule__isnull=True,
                        surcharge_rule__isnull=True,
                    )
                ),
                name="pricing_condition_at_most_one_target",
            ),
            _enum_constraint(
                "condition_type",
                ConditionType.choices,
                "pricing_condition_type_valid",
            ),
            _enum_constraint(
                "operator",
                ConditionOperator.choices,
                "pricing_condition_operator_valid",
            ),
            _identifier_or_blank_constraint(
                "attribute_code",
                "pricing_condition_attribute_code_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(min_value__isnull=True) | Q(min_value__gte=0)
                ),
                name="pricing_condition_min_value_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(max_value__isnull=True) | Q(max_value__gte=0)
                ),
                name="pricing_condition_max_value_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(min_value__isnull=True)
                    | Q(max_value__isnull=True)
                    | Q(min_value__lte=F("max_value"))
                ),
                name="pricing_condition_range_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.version} - {self.condition_type}"


class PriceQuote(BaseModel):
    """Immutable persisted quote header; only lifecycle fields may change."""

    quote_number = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        related_name="price_quotes",
    )
    customer_group = models.ForeignKey(
        "customers.CustomerGroup",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="price_quotes",
    )
    status = models.CharField(
        max_length=16,
        choices=QuoteStatus.choices,
        default=QuoteStatus.ISSUED,
        db_index=True,
    )
    valid_from = models.DateTimeField()
    valid_until = models.DateTimeField()
    currency = models.CharField(max_length=3, default=CURRENCY_TOMAN)
    subtotal_toman = models.BigIntegerField(default=0)
    adjustments_total_toman = models.BigIntegerField(default=0)
    grand_total_toman = models.BigIntegerField(default=0)
    pricing_policy_version = models.CharField(
        max_length=16, default=PRICING_POLICY_VERSION
    )
    rounding_policy = models.CharField(
        max_length=32, default=ROUNDING_POLICY
    )
    snapshot = models.JSONField()
    snapshot_hash = models.CharField(max_length=MAX_HASH_LENGTH)
    supersedes = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="superseded_by",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_price_quotes",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="accepted_price_quotes",
    )
    accepted_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="cancelled_price_quotes",
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            (
                "manual_override_pricequote",
                "Can manually override a price quote",
            ),
        ]
        indexes = [
            models.Index(
                fields=["customer", "status", "created_at"],
                name="pricing_quote_cust_status_idx",
            ),
            models.Index(
                fields=["status", "valid_until"],
                name="pricing_quote_validity_idx",
            ),
        ]
        constraints = [
            _nonblank_constraint(
                "quote_number", "pricing_quote_number_not_blank"
            ),
            _enum_constraint(
                "status", QuoteStatus.choices, "pricing_quote_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(valid_until__gt=F("valid_from")),
                name="pricing_quote_validity_window_valid",
            ),
            models.CheckConstraint(
                condition=Q(subtotal_toman__gte=0),
                name="pricing_quote_subtotal_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(grand_total_toman__gte=0),
                name="pricing_quote_grand_total_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(
                    grand_total_toman=(
                        F("subtotal_toman") + F("adjustments_total_toman")
                    )
                ),
                name="pricing_quote_total_invariant",
            ),
            models.CheckConstraint(
                condition=Q(currency=CURRENCY_TOMAN),
                name="pricing_quote_currency_toman",
            ),
            _nonblank_constraint(
                "pricing_policy_version",
                "pricing_quote_policy_not_blank",
            ),
            _nonblank_constraint(
                "rounding_policy",
                "pricing_quote_rounding_not_blank",
            ),
            _hash_constraint(
                "snapshot_hash", "pricing_quote_snapshot_hash_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(supersedes__isnull=True)
                    | ~Q(id=F("supersedes_id"))
                ),
                name="pricing_quote_not_self_superseding",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=QuoteStatus.ISSUED,
                        accepted_at__isnull=True,
                        accepted_by__isnull=True,
                        cancelled_at__isnull=True,
                        cancelled_by__isnull=True,
                        cancellation_reason="",
                    )
                    | Q(
                        status=QuoteStatus.ACCEPTED,
                        accepted_at__isnull=False,
                        accepted_by__isnull=False,
                        cancelled_at__isnull=True,
                        cancelled_by__isnull=True,
                        cancellation_reason="",
                    )
                    | Q(
                        status=QuoteStatus.CANCELLED,
                        accepted_at__isnull=True,
                        accepted_by__isnull=True,
                        cancelled_at__isnull=False,
                        cancelled_by__isnull=False,
                    )
                    | Q(
                        status=QuoteStatus.SUPERSEDED,
                        accepted_at__isnull=True,
                        accepted_by__isnull=True,
                        cancelled_at__isnull=True,
                        cancelled_by__isnull=True,
                        cancellation_reason="",
                    )
                ),
                name="pricing_quote_lifecycle_metadata",
            ),
            models.UniqueConstraint(
                fields=["supersedes"],
                condition=Q(supersedes__isnull=False),
                name="uniq_quote_supersedes",
            ),
        ]

    @property
    def original_request(self):
        """Price overrides retain the intake and artwork of the original quote."""
        quote = self
        seen = set()
        while quote and quote.customer_id == self.customer_id and quote.pk not in seen:
            seen.add(quote.pk)
            request = getattr(quote, "source_request", None)
            if request:
                return request if request.customer_id == self.customer_id else None
            quote = quote.supersedes
        return None

    def __str__(self) -> str:
        return self.quote_number


class PriceQuoteItem(BaseModel):
    """Immutable calculated line; all pricing/rule data is snapshotted."""

    quote = models.ForeignKey(
        PriceQuote,
        on_delete=models.PROTECT,
        related_name="items",
    )
    line_number = models.PositiveIntegerField()
    item_kind = models.CharField(
        max_length=16, choices=QuoteItemKind.choices
    )
    product = models.ForeignKey(
        "catalog.Product",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="price_quote_items",
    )
    service_code = models.ForeignKey(
        "pricing.PricingServiceCode",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="price_quote_items",
    )
    quantity = models.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        validators=[MinValueValidator(MINIMUM_QUANTITY)],
    )
    selected_production_method = models.ForeignKey(
        "catalog.ProductionMethod",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="price_quote_items",
    )
    attribute_values = models.JSONField(default=dict, blank=True)
    attribute_schema_snapshot = models.JSONField(default=dict, blank=True)
    input_snapshot = models.JSONField(default=dict, blank=True)
    rate_formula_snapshot = models.JSONField(default=dict, blank=True)
    internal_breakdown = models.JSONField(default=dict, blank=True)
    customer_visible_breakdown = models.JSONField(default=dict, blank=True)
    line_total_toman = models.BigIntegerField(default=0)
    currency = models.CharField(max_length=3, default=CURRENCY_TOMAN)
    applied_rule_versions = models.ManyToManyField(
        PricingRuleVersion,
        through="PriceQuoteItemRuleVersion",
        related_name="quote_items",
        blank=True,
    )

    class Meta:
        ordering = ["quote", "line_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["quote", "line_number"],
                name="uniq_quote_item_line_number",
            ),
            models.CheckConstraint(
                condition=Q(line_number__gte=1),
                name="pricing_quote_item_line_number_positive",
            ),
            _enum_constraint(
                "item_kind",
                QuoteItemKind.choices,
                "pricing_quote_item_kind_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        item_kind=QuoteItemKind.PRODUCT,
                        product__isnull=False,
                        service_code__isnull=True,
                    )
                    | Q(
                        item_kind=QuoteItemKind.SERVICE,
                        product__isnull=True,
                        service_code__isnull=False,
                    )
                ),
                name="pricing_quote_item_target_matches_kind",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=MINIMUM_QUANTITY),
                name="pricing_quote_item_quantity_minimum",
            ),
            models.CheckConstraint(
                condition=Q(line_total_toman__gte=0),
                name="pricing_quote_item_total_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(currency=CURRENCY_TOMAN),
                name="pricing_quote_item_currency_toman",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.quote.quote_number} line {self.line_number}"


class PriceQuoteItemRuleVersion(BaseModel):
    """Explicit PROTECT/immutable link from a quote item to applied versions."""

    quote_item = models.ForeignKey(
        PriceQuoteItem,
        on_delete=models.PROTECT,
        related_name="applied_rule_version_links",
    )
    rule_version = models.ForeignKey(
        PricingRuleVersion,
        on_delete=models.PROTECT,
        related_name="quote_item_links",
    )

    class Meta:
        ordering = ["quote_item", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["quote_item", "rule_version"],
                name="uniq_applied_rule_version_per_item",
            )
        ]

    def __str__(self) -> str:
        return f"{self.quote_item} - {self.rule_version}"


class PriceAdjustment(BaseModel):
    """Immutable signed adjustment; manual overrides carry full metadata."""

    quote = models.ForeignKey(
        PriceQuote,
        on_delete=models.PROTECT,
        related_name="adjustments",
    )
    item = models.ForeignKey(
        PriceQuoteItem,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="adjustments",
    )
    kind = models.CharField(max_length=16, choices=AdjustmentKind.choices)
    source_reference = models.CharField(
        max_length=MAX_REFERENCE_LENGTH, blank=True, default=""
    )
    label = models.CharField(max_length=MAX_LABEL_LENGTH)
    snapshot = models.JSONField(default=dict, blank=True)
    amount_toman = models.BigIntegerField()
    sequence = models.PositiveIntegerField(default=0)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )
    reason = models.TextField(blank=True, default="")
    before_total_toman = models.BigIntegerField(null=True, blank=True)
    after_total_toman = models.BigIntegerField(null=True, blank=True)
    expected_snapshot_hash = models.CharField(
        max_length=MAX_HASH_LENGTH, null=True, blank=True
    )

    class Meta:
        ordering = ["quote", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["quote", "sequence"],
                name="uniq_adjustment_sequence_per_quote",
            ),
            _nonblank_constraint(
                "label", "pricing_adjustment_label_not_blank"
            ),
            _enum_constraint(
                "kind", AdjustmentKind.choices, "pricing_adjustment_kind_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind=AdjustmentKind.DISCOUNT, amount_toman__lte=0)
                    | Q(
                        kind=AdjustmentKind.SURCHARGE,
                        amount_toman__gte=0,
                    )
                    | Q(
                        kind=AdjustmentKind.MINIMUM_CHARGE,
                        amount_toman__gte=0,
                    )
                    | Q(kind=AdjustmentKind.MANUAL_OVERRIDE)
                ),
                name="pricing_adjustment_sign_valid",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(kind=AdjustmentKind.MANUAL_OVERRIDE)
                    | (
                        Q(actor__isnull=False)
                        & Q(before_total_toman__isnull=False)
                        & Q(after_total_toman__isnull=False)
                        & Q(expected_snapshot_hash__isnull=False)
                        & ~Q(request_id="")
                        & Q(reason__regex=r"\S")
                    )
                ),
                name="pricing_adjustment_override_required_fields",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind=AdjustmentKind.MANUAL_OVERRIDE)
                    | Q(
                        before_total_toman__isnull=True,
                        after_total_toman__isnull=True,
                        expected_snapshot_hash__isnull=True,
                    )
                ),
                name="pricing_adjustment_override_fields_only_for_override",
            ),
            models.CheckConstraint(
                condition=(
                    Q(before_total_toman__isnull=True)
                    | Q(before_total_toman__gte=0)
                ),
                name="pricing_adjustment_before_total_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(after_total_toman__isnull=True)
                    | Q(after_total_toman__gte=0)
                ),
                name="pricing_adjustment_after_total_non_negative",
            ),
            _optional_hash_constraint(
                "expected_snapshot_hash",
                "pricing_adjustment_expected_hash_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.quote.quote_number} - {self.kind}"


class PriceQuoteRequest(BaseModel):
    """Thin customer intake for quote-required/custom requirements."""

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        related_name="price_quote_requests",
    )
    product = models.ForeignKey(
        "catalog.Product",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="price_quote_requests",
    )
    service_code = models.ForeignKey(
        "pricing.PricingServiceCode",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="price_quote_requests",
    )
    requested_attributes = models.JSONField(default=dict, blank=True)
    attribute_schema_snapshot = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=QuoteRequestStatus.choices,
        default=QuoteRequestStatus.SUBMITTED,
        db_index=True,
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    decision_reason = models.TextField(blank=True, default="")
    resulting_quote = models.OneToOneField(
        PriceQuote,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="source_request",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(product__isnull=False, service_code__isnull=True)
                    | Q(product__isnull=True, service_code__isnull=False)
                ),
                name="pricing_quote_request_exactly_one_target",
            ),
            _enum_constraint(
                "status",
                QuoteRequestStatus.choices,
                "pricing_quote_request_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=QuoteRequestStatus.ISSUED,
                        resulting_quote__isnull=False,
                    )
                    | (
                        ~Q(status=QuoteRequestStatus.ISSUED)
                        & Q(resulting_quote__isnull=True)
                    )
                ),
                name="pricing_quote_request_result_matches_status",
            ),
        ]

    def __str__(self) -> str:
        return f"Quote request {self.pk}"


class QuoteArtworkMode(models.TextChoices):
    UPLOAD = "upload", _("طرح مشتری")
    STUDIO = "studio", _("طراحی توسط چاپینو")


class QuoteArtwork(BaseModel):
    """A customer's design instructions or the original submitted for review."""

    Mode = QuoteArtworkMode

    quote_request = models.OneToOneField(
        PriceQuoteRequest, on_delete=models.PROTECT, related_name="artwork"
    )
    mode = models.CharField(max_length=8, choices=Mode.choices)
    brief = models.CharField(max_length=1000, blank=True)
    filename = models.CharField(max_length=255, blank=True)
    size_bytes = models.PositiveBigIntegerField(default=0)
    detected_format = models.CharField(max_length=8, blank=True)
    checksum_sha256 = models.CharField(max_length=64, blank=True)

    @property
    def storage_key(self):
        from apps.files.storage import format_extension

        return f"quote-artwork/{self.pk.hex}.{format_extension(self.detected_format)}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(mode="studio", filename="", size_bytes=0, detected_format="", checksum_sha256="")
                    | Q(
                        mode="upload", brief="", filename__regex=r"\S", size_bytes__gt=0,
                        detected_format__in=["pdf", "png", "jpeg", "tiff"],
                        checksum_sha256__regex=HASH_REGEX,
                    )
                ),
                name="pricing_quote_artwork_matches_mode",
            )
        ]


class PricingIdempotencyRecord(BaseModel):
    """Append-only idempotency/replay record for sensitive pricing actions."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="pricing_idempotency_records",
    )
    actor_scope = models.CharField(max_length=128)
    operation = models.CharField(max_length=100)
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=MAX_HASH_LENGTH)
    result_type = models.CharField(max_length=100)
    result_id = models.CharField(max_length=MAX_REFERENCE_LENGTH)
    response_hash = models.CharField(max_length=MAX_HASH_LENGTH)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor_scope", "operation", "idempotency_key"],
                name="uniq_idempotency_scope_operation_key",
            ),
            _nonblank_constraint(
                "actor_scope", "pricing_idempotency_scope_not_blank"
            ),
            _nonblank_constraint(
                "operation", "pricing_idempotency_operation_not_blank"
            ),
            _nonblank_constraint(
                "idempotency_key",
                "pricing_idempotency_key_not_blank",
            ),
            _nonblank_constraint(
                "result_type", "pricing_idempotency_result_type_not_blank"
            ),
            _nonblank_constraint(
                "result_id", "pricing_idempotency_result_id_not_blank"
            ),
            _hash_constraint(
                "request_hash", "pricing_idempotency_request_hash_valid"
            ),
            _hash_constraint(
                "response_hash", "pricing_idempotency_response_hash_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.actor_scope}:{self.operation}:{self.idempotency_key}"
