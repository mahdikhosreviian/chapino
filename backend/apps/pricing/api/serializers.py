"""API serializers for pricing configuration, quotes and quote requests.

Customer-facing serializers are intentionally explicit: they never expose raw
snapshots, internal breakdowns, internal notes, formula ASTs or other customers'
data. Staff configuration serializers are permission-gated separately.
"""

from __future__ import annotations

from decimal import Decimal

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.catalog.models import Product, ProductionMethod
from apps.customers.models import Customer, CustomerGroup
from apps.pricing import services
from apps.pricing.constants import FORMULA_EVALUATOR_VERSION
from apps.pricing.dsl import parse_formula, serialize_formula
from apps.pricing.errors import FormulaError
from apps.pricing.models import (
    AdjustmentType,
    ConditionOperator,
    ConditionType,
    DiscountRule,
    FormulaOutputBasis,
    PriceAdjustment,
    PriceQuote,
    PriceQuoteItem,
    PriceQuoteRequest,
    PricingBasis,
    PricingComponent,
    PricingCondition,
    PricingFormula,
    PricingRule,
    PricingRuleVersion,
    PricingServiceCode,
    PricingTier,
    QuoteArtwork,
    SurchargeRule,
    QuoteRequestStatus,
    StackingBehavior,
)
from apps.pricing.validation import (
    attribute_map_for_product,
    formula_allowed_variables,
)

MAX_QUOTE_ITEMS = 100


def reject_floats(value, *, field: str = "value"):
    """Reject JSON floats recursively; pricing inputs never accept floats."""

    if isinstance(value, float):
        raise serializers.ValidationError(
            "Floating-point values are not accepted; use strings."
        )
    if isinstance(value, dict):
        for item in value.values():
            reject_floats(item, field=field)
    elif isinstance(value, (list, tuple)):
        for item in value:
            reject_floats(item, field=field)
    return value


class StrictSerializerMixin:
    """Reject unknown and read-only input fields instead of ignoring them."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError(
                    {name: ["Unknown field."] for name in unknown}
                )
            read_only = sorted(
                name for name in data if self.fields[name].read_only
            )
            if read_only:
                raise serializers.ValidationError(
                    {name: ["This field is read-only."] for name in read_only}
                )
        return super().to_internal_value(data)


class StrictSerializer(StrictSerializerMixin, serializers.Serializer):
    pass


class StrictModelSerializer(StrictSerializerMixin, serializers.ModelSerializer):
    pass


class StrictIntegerField(serializers.IntegerField):
    """Integer input that rejects JSON booleans and floating-point numbers."""

    def to_internal_value(self, data):
        if isinstance(data, bool) or isinstance(data, float):
            raise serializers.ValidationError(
                "An integer value is required; floats are not accepted."
            )
        return super().to_internal_value(data)


class TomanField(StrictIntegerField):
    """Whole-Toman integer input; booleans and floats are rejected."""

    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", 0)
        super().__init__(**kwargs)


class DecimalRateField(serializers.DecimalField):
    """Bounded decimal configuration rate; floats are rejected."""

    def __init__(self, **kwargs):
        kwargs.setdefault("max_digits", 18)
        kwargs.setdefault("decimal_places", 6)
        kwargs.setdefault("coerce_to_string", True)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, bool) or isinstance(data, float):
            raise serializers.ValidationError(
                "A decimal string is required; floats are not accepted."
            )
        return super().to_internal_value(data)


class QuantityField(serializers.DecimalField):
    def __init__(self, **kwargs):
        kwargs.setdefault("max_digits", 18)
        kwargs.setdefault("decimal_places", 6)
        kwargs.setdefault("min_value", Decimal("1"))
        kwargs.setdefault("coerce_to_string", True)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, bool) or isinstance(data, float):
            raise serializers.ValidationError(
                "A decimal string is required; floats are not accepted."
            )
        return super().to_internal_value(data)


def _require_actor(serializer):
    request = serializer.context.get("request")
    if request is None or not getattr(request.user, "pk", None):
        raise serializers.ValidationError({"detail": ["An authenticated actor is required."]})
    return request.user


def _safe_visible_amount(entry) -> int:
    if not isinstance(entry, dict):
        return 0
    value = entry.get("amount_toman", 0)
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value


class VisibleAmountSerializer(serializers.Serializer):
    label = serializers.CharField(read_only=True)
    amount_toman = serializers.IntegerField(read_only=True)


class StaffVisibleBreakdownSerializer(serializers.Serializer):
    components = VisibleAmountSerializer(many=True, read_only=True)
    adjustments = VisibleAmountSerializer(many=True, read_only=True)


class CustomerQuoteLineSerializer(serializers.Serializer):
    line_number = serializers.IntegerField(read_only=True)
    kind = serializers.CharField(source="item_kind", read_only=True)
    target_name = serializers.SerializerMethodField()
    quantity = serializers.DecimalField(
        max_digits=18, decimal_places=6, read_only=True
    )
    components = serializers.SerializerMethodField()
    adjustments = serializers.SerializerMethodField()
    line_total_toman = serializers.IntegerField(read_only=True)

    def get_target_name(self, obj) -> str:
        # Display the name at issue time, even if the catalog has changed.
        for line in obj.quote.snapshot.get("items", []):
            if line.get("line_number") == obj.line_number:
                target = line.get("target") or {}
                return target.get("name") or target.get("label") or ""
        return ""

    @extend_schema_field(VisibleAmountSerializer(many=True))
    def get_components(self, obj):
        entries = (obj.customer_visible_breakdown or {}).get("components", [])
        return [
            {"label": entry.get("label", ""), "amount_toman": _safe_visible_amount(entry)}
            for entry in entries
            if isinstance(entry, dict)
        ]

    @extend_schema_field(VisibleAmountSerializer(many=True))
    def get_adjustments(self, obj):
        entries = (obj.customer_visible_breakdown or {}).get("adjustments", [])
        return [
            {"label": entry.get("label", ""), "amount_toman": _safe_visible_amount(entry)}
            for entry in entries
            if isinstance(entry, dict)
        ]


class CustomerQuoteSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = PriceQuote
        fields = [
            "id",
            "quote_number",
            "status",
            "currency",
            "valid_from",
            "valid_until",
            "subtotal_toman",
            "adjustments_total_toman",
            "grand_total_toman",
            "accepted_at",
            "created_at",
        ]
        read_only_fields = fields


class QuoteArtworkSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuoteArtwork
        fields = ["mode", "brief", "filename", "size_bytes"]
        read_only_fields = fields


class CustomerQuoteDetailSerializer(CustomerQuoteSummarySerializer):
    items = CustomerQuoteLineSerializer(many=True, read_only=True)
    artwork = QuoteArtworkSerializer(source="original_request.artwork", read_only=True, allow_null=True)
    order_id = serializers.UUIDField(source="order_source.order_id", read_only=True, allow_null=True)

    class Meta(CustomerQuoteSummarySerializer.Meta):
        fields = [*CustomerQuoteSummarySerializer.Meta.fields, "items", "artwork", "order_id"]
        read_only_fields = fields


class AppliedRuleVersionSerializer(serializers.Serializer):
    version_id = serializers.UUIDField(read_only=True)
    version_number = serializers.IntegerField(read_only=True)
    rule_code = serializers.CharField(read_only=True)


class StaffQuoteLineSerializer(serializers.ModelSerializer):
    product_id = serializers.UUIDField(read_only=True, allow_null=True)
    service_code_id = serializers.UUIDField(read_only=True, allow_null=True)
    selected_production_method_id = serializers.UUIDField(
        read_only=True, allow_null=True
    )
    visible_breakdown = serializers.SerializerMethodField()
    applied_rule_versions = serializers.SerializerMethodField()

    class Meta:
        model = PriceQuoteItem
        fields = [
            "id",
            "line_number",
            "item_kind",
            "product_id",
            "service_code_id",
            "selected_production_method_id",
            "quantity",
            "line_total_toman",
            "visible_breakdown",
            "applied_rule_versions",
        ]
        read_only_fields = fields

    @extend_schema_field(StaffVisibleBreakdownSerializer)
    def get_visible_breakdown(self, obj):
        breakdown = obj.customer_visible_breakdown or {}
        return {
            "components": [
                {
                    "label": entry.get("label", ""),
                    "amount_toman": _safe_visible_amount(entry),
                }
                for entry in breakdown.get("components", [])
                if isinstance(entry, dict)
            ],
            "adjustments": [
                {
                    "label": entry.get("label", ""),
                    "amount_toman": _safe_visible_amount(entry),
                }
                for entry in breakdown.get("adjustments", [])
                if isinstance(entry, dict)
            ],
        }

    @extend_schema_field(AppliedRuleVersionSerializer(many=True))
    def get_applied_rule_versions(self, obj):
        links = getattr(obj, "applied_rule_version_links", None)
        if links is None:
            links = obj.applied_rule_version_links.all()
        return [
            {
                "version_id": str(link.rule_version_id),
                "version_number": link.rule_version.version_number,
                "rule_code": link.rule_version.rule.code,
            }
            for link in links.all()
        ]


class StaffQuoteAdjustmentSerializer(serializers.ModelSerializer):
    item_line_number = serializers.IntegerField(
        source="item.line_number", read_only=True, allow_null=True
    )
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = PriceAdjustment
        fields = [
            "id",
            "kind",
            "label",
            "source_reference",
            "amount_toman",
            "sequence",
            "item_line_number",
            "actor_id",
            "request_id",
            "reason",
            "before_total_toman",
            "after_total_toman",
            "expected_snapshot_hash",
        ]
        read_only_fields = fields


class StaffQuoteSummarySerializer(serializers.ModelSerializer):
    customer_id = serializers.UUIDField(read_only=True)
    supersedes_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = PriceQuote
        fields = [
            "id",
            "quote_number",
            "customer_id",
            "status",
            "currency",
            "subtotal_toman",
            "adjustments_total_toman",
            "grand_total_toman",
            "valid_from",
            "valid_until",
            "supersedes_id",
            "created_at",
        ]
        read_only_fields = fields


class StaffQuoteDetailSerializer(StaffQuoteSummarySerializer):
    items = StaffQuoteLineSerializer(many=True, read_only=True)
    artwork = QuoteArtworkSerializer(source="original_request.artwork", read_only=True, allow_null=True)
    adjustments = StaffQuoteAdjustmentSerializer(many=True, read_only=True)
    snapshot_hash = serializers.CharField(read_only=True)
    minimum_floor_toman = serializers.SerializerMethodField()
    created_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    accepted_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    accepted_at = serializers.DateTimeField(read_only=True, allow_null=True)

    class Meta(StaffQuoteSummarySerializer.Meta):
        fields = [
            *StaffQuoteSummarySerializer.Meta.fields,
            "artwork",
            "snapshot_hash",
            "minimum_floor_toman",
            "created_by_id",
            "accepted_by_id",
            "accepted_at",
            "items",
            "adjustments",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_minimum_floor_toman(self, obj):
        header = (obj.snapshot or {}).get("quote", {})
        value = header.get("minimum_floor_toman")
        return value if isinstance(value, int) and not isinstance(value, bool) else None


class RequestIdSerializer(StrictSerializer):
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class QuoteRequestCreateSerializer(StrictSerializer):
    product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(), required=False, allow_null=True
    )
    service_code = serializers.PrimaryKeyRelatedField(
        queryset=PricingServiceCode.objects.filter(is_active=True),
        required=False,
        allow_null=True,
    )
    requested_attributes = serializers.JSONField(required=False, default=dict)
    notes = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )

    def validate_requested_attributes(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Attributes must be an object.")
        return reject_floats(value, field="requested_attributes")

    def validate(self, attrs):
        product = attrs.get("product")
        service_code = attrs.get("service_code")
        if (product is None) == (service_code is None):
            raise serializers.ValidationError(
                "Exactly one of product or service_code is required."
            )
        return attrs


class CustomerQuoteRequestCreateSerializer(QuoteRequestCreateSerializer):
    design_mode = serializers.ChoiceField(choices=QuoteArtwork.Mode.choices, required=False)
    design_brief = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    design_file = serializers.FileField(required=False, write_only=True)

    def validate(self, attrs):
        if hasattr(self.initial_data, "getlist") and len(self.initial_data.getlist("design_file")) > 1:
            raise serializers.ValidationError({"design_file": "فقط یک فایل طرح بفرستید."})
        return super().validate(attrs)


class StaffQuoteRequestCreateSerializer(QuoteRequestCreateSerializer):
    customer = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all())


class CustomerQuoteRequestSerializer(serializers.ModelSerializer):
    artwork = QuoteArtworkSerializer(read_only=True, allow_null=True)
    product_id = serializers.UUIDField(read_only=True, allow_null=True)
    service_code_id = serializers.UUIDField(read_only=True, allow_null=True)
    resulting_quote_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = PriceQuoteRequest
        fields = [
            "id",
            "status",
            "product_id",
            "service_code_id",
            "requested_attributes",
            "artwork",
            "notes",
            "created_at",
            "updated_at",
            "reviewed_at",
            "resulting_quote_id",
        ]
        read_only_fields = fields


class StaffQuoteRequestSerializer(CustomerQuoteRequestSerializer):
    customer_id = serializers.UUIDField(read_only=True)
    reviewer_id = serializers.UUIDField(read_only=True, allow_null=True)
    decision_reason = serializers.CharField(read_only=True)

    class Meta(CustomerQuoteRequestSerializer.Meta):
        fields = [
            "id",
            "customer_id",
            "status",
            "product_id",
            "service_code_id",
            "requested_attributes",
            "artwork",
            "notes",
            "created_at",
            "updated_at",
            "reviewed_at",
            "reviewer_id",
            "decision_reason",
            "resulting_quote_id",
        ]
        read_only_fields = fields


class StaffQuoteIssueItemSerializer(StrictSerializer):
    product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(), required=False, allow_null=True
    )
    service_code = serializers.PrimaryKeyRelatedField(
        queryset=PricingServiceCode.objects.all(), required=False, allow_null=True
    )
    quantity = QuantityField(required=False, default=Decimal("1"))
    attributes = serializers.JSONField(required=False, default=dict)
    selected_production_method = serializers.PrimaryKeyRelatedField(
        queryset=ProductionMethod.objects.all(),
        required=False,
        allow_null=True,
    )

    def validate_attributes(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Attributes must be an object.")
        return reject_floats(value, field="attributes")

    def validate(self, attrs):
        if (attrs.get("product") is None) == (attrs.get("service_code") is None):
            raise serializers.ValidationError(
                "Exactly one of product or service_code is required."
            )
        return attrs


class StaffQuoteIssueSerializer(StrictSerializer):
    customer = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all())
    items = StaffQuoteIssueItemSerializer(many=True, allow_empty=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )

    def validate_items(self, value):
        if len(value) > MAX_QUOTE_ITEMS:
            raise serializers.ValidationError(
                f"A quote cannot contain more than {MAX_QUOTE_ITEMS} items."
            )
        return value


class ManualOverrideSerializer(StrictSerializer):
    new_grand_total_toman = TomanField(required=True)
    reason = serializers.CharField(max_length=2000, required=True)
    expected_snapshot_hash = serializers.RegexField(
        regex=r"^[0-9a-f]{64}$", required=True
    )
    request_id = serializers.CharField(max_length=64, required=True)

    def validate_reason(self, value):
        if not value.strip():
            raise serializers.ValidationError("A non-blank reason is required.")
        return value.strip()

    def validate_request_id(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("A non-blank request_id is required.")
        return value


class StaffQuoteRequestRejectSerializer(StrictSerializer):
    reason = serializers.CharField(max_length=2000, required=True)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )

    def validate_reason(self, value):
        if not value.strip():
            raise serializers.ValidationError("A non-blank reason is required.")
        return value.strip()


class StaffQuoteRequestIssueSerializer(StrictSerializer):
    quantity = QuantityField(required=False)
    decision_reason = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class VersionActionSerializer(StrictSerializer):
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    reason = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )


# ---------------------------------------------------------------------------
# Staff configuration
# ---------------------------------------------------------------------------


class StaffPricingServiceCodeSerializer(StrictModelSerializer):
    class Meta:
        model = PricingServiceCode
        fields = [
            "id",
            "code",
            "label",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            fields["code"].read_only = True
        return fields

    def validate_code(self, value):
        if self.instance is not None and value != self.instance.code:
            raise serializers.ValidationError("Service-code codes are immutable.")
        return value


class StaffPricingRuleSerializer(StrictModelSerializer):
    class Meta:
        model = PricingRule
        fields = [
            "id",
            "code",
            "name",
            "description",
            "product",
            "service_code",
            "customer_group",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            for name in (
                "code",
                "name",
                "product",
                "service_code",
                "customer_group",
            ):
                fields[name].read_only = True
        return fields

    def validate(self, attrs):
        product = attrs.get("product", getattr(self.instance, "product", None))
        service_code = attrs.get(
            "service_code", getattr(self.instance, "service_code", None)
        )
        if (product is None) == (service_code is None):
            raise serializers.ValidationError(
                "Exactly one of product or service_code is required."
            )
        if self.instance is not None:
            for name in ("code", "name", "product", "service_code", "customer_group"):
                if name in attrs and attrs[name] != getattr(self.instance, name):
                    raise serializers.ValidationError(
                        {name: ["This pricing-rule identity field is immutable."]}
                    )
        return attrs


class StaffPricingRuleVersionSerializer(StrictModelSerializer):
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, write_only=True
    )
    base_price_toman = TomanField(required=False)
    minimum_quantity = QuantityField(required=False)
    minimum_charge_toman = TomanField(required=False, allow_null=True)

    class Meta:
        model = PricingRuleVersion
        fields = [
            "id",
            "rule",
            "version_number",
            "status",
            "effective_from",
            "effective_to",
            "base_price_toman",
            "minimum_quantity",
            "minimum_charge_toman",
            "currency",
            "pricing_policy_version",
            "rounding_policy",
            "change_summary",
            "attribute_schema_fingerprints",
            "created_by",
            "published_by",
            "published_at",
            "retired_by",
            "retired_at",
            "created_at",
            "updated_at",
            "request_id",
        ]
        read_only_fields = [
            "id",
            "version_number",
            "status",
            "currency",
            "pricing_policy_version",
            "rounding_policy",
            "attribute_schema_fingerprints",
            "created_by",
            "published_by",
            "published_at",
            "retired_by",
            "retired_at",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {
            "change_summary": {"required": False, "allow_blank": True},
        }

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            fields["rule"].read_only = True
        return fields

    def validate(self, attrs):
        effective_from = attrs.get(
            "effective_from", getattr(self.instance, "effective_from", None)
        )
        effective_to = attrs.get(
            "effective_to", getattr(self.instance, "effective_to", None)
        )
        if effective_from and effective_to and effective_to <= effective_from:
            raise serializers.ValidationError(
                {"effective_to": ["Must be later than effective_from."]}
            )
        return attrs

    def create(self, validated_data):
        actor = _require_actor(self)
        rule = validated_data.pop("rule")
        request_id = validated_data.pop("request_id", "")
        return services.create_draft_version(
            rule,
            actor=actor,
            request_id=request_id,
            **validated_data,
        )

    def update(self, instance, validated_data):
        actor = _require_actor(self)
        request_id = validated_data.pop("request_id", "")
        return services.update_draft_version(
            instance,
            actor=actor,
            data=validated_data,
            request_id=request_id,
        )


class StaffPricingFormulaSerializer(StrictModelSerializer):
    source = serializers.CharField(write_only=True, required=False, allow_blank=False)
    output_unit = serializers.RegexField(
        regex=r"^$|^[a-z][a-z0-9_]*$", required=False, allow_blank=True
    )

    class Meta:
        model = PricingFormula
        fields = [
            "id",
            "version",
            "code",
            "label",
            "output_basis",
            "output_unit",
            "source",
            "ast_checksum",
            "parser_version",
            "evaluator_version",
            "referenced_variables",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "ast_checksum",
            "parser_version",
            "evaluator_version",
            "referenced_variables",
            "created_at",
            "updated_at",
        ]

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            fields["version"].read_only = True
        return fields

    def validate(self, attrs):
        if self.instance is None and not attrs.get("source"):
            raise serializers.ValidationError(
                {"source": ["A formula source is required."]}
            )
        return attrs

    def _serialized_formula(self, version, source):
        product = version.rule.product
        attribute_map = attribute_map_for_product(product)
        allowed = formula_allowed_variables(
            version, product=product, attribute_map=attribute_map
        )
        try:
            parsed = parse_formula(source, allowed_variables=allowed)
            return serialize_formula(parsed)
        except FormulaError as exc:
            raise serializers.ValidationError({"source": [exc.message]}) from exc

    def create(self, validated_data):
        version = validated_data.pop("version")
        source = validated_data.pop("source")
        serialized = self._serialized_formula(version, source)
        return PricingFormula.objects.create(
            version=version,
            ast_json=serialized["ast"],
            ast_checksum=serialized["checksum"],
            parser_version=serialized["parser_version"],
            evaluator_version=FORMULA_EVALUATOR_VERSION,
            referenced_variables=serialized["variables"],
            **validated_data,
        )

    def update(self, instance, validated_data):
        source = validated_data.pop("source", None)
        if source is not None:
            serialized = self._serialized_formula(instance.version, source)
            instance.ast_json = serialized["ast"]
            instance.ast_checksum = serialized["checksum"]
            instance.parser_version = serialized["parser_version"]
            instance.evaluator_version = FORMULA_EVALUATOR_VERSION
            instance.referenced_variables = serialized["variables"]
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        return instance


class StaffPricingComponentSerializer(StrictModelSerializer):
    unit = serializers.RegexField(
        regex=r"^$|^[a-z][a-z0-9_]*$", required=False, allow_blank=True
    )
    rate_amount = DecimalRateField(required=False, allow_null=True, min_value=0)
    percentage_rate = DecimalRateField(
        max_digits=7,
        decimal_places=4,
        min_value=0,
        max_value=100,
        required=False,
        allow_null=True,
    )

    class Meta:
        model = PricingComponent
        fields = [
            "id",
            "version",
            "code",
            "label",
            "component_type",
            "pricing_basis",
            "unit",
            "rate_amount",
            "percentage_rate",
            "formula",
            "production_method",
            "is_customer_visible",
            "internal_notes",
            "sort_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            fields["version"].read_only = True
        return fields

    def validate(self, attrs):
        version = attrs.get("version", getattr(self.instance, "version", None))
        formula = attrs.get("formula", getattr(self.instance, "formula", None))
        if formula is not None and version is not None and formula.version_id != version.id:
            raise serializers.ValidationError(
                {"formula": ["The formula must belong to the same version."]}
            )
        return attrs


class StaffPricingTierSerializer(StrictModelSerializer):
    min_quantity = StrictIntegerField(min_value=1)
    max_quantity = StrictIntegerField(
        min_value=2, required=False, allow_null=True
    )
    unit_rate = DecimalRateField(required=False, allow_null=True, min_value=0)
    percentage_rate = DecimalRateField(
        max_digits=7,
        decimal_places=4,
        min_value=0,
        max_value=100,
        required=False,
        allow_null=True,
    )
    version_id = serializers.UUIDField(
        source="component.version_id", read_only=True
    )

    class Meta:
        model = PricingTier
        fields = [
            "id",
            "component",
            "version_id",
            "code",
            "min_quantity",
            "max_quantity",
            "unit_rate",
            "percentage_rate",
            "formula",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "version_id", "created_at", "updated_at"]

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            fields["component"].read_only = True
        return fields

    def validate(self, attrs):
        component = attrs.get(
            "component", getattr(self.instance, "component", None)
        )
        if component is None:
            raise serializers.ValidationError(
                {"component": ["A pricing component is required."]}
            )
        min_quantity = attrs.get(
            "min_quantity", getattr(self.instance, "min_quantity", None)
        )
        max_quantity = attrs.get(
            "max_quantity", getattr(self.instance, "max_quantity", None)
        )
        if (
            min_quantity is not None
            and max_quantity is not None
            and max_quantity <= min_quantity
        ):
            raise serializers.ValidationError(
                {"max_quantity": ["Must be greater than min_quantity."]}
            )
        formula = attrs.get("formula", getattr(self.instance, "formula", None))
        if formula is not None and formula.version_id != component.version_id:
            raise serializers.ValidationError(
                {"formula": ["The formula must belong to the same version."]}
            )
        unit_rate = attrs.get(
            "unit_rate", getattr(self.instance, "unit_rate", None)
        )
        percentage_rate = attrs.get(
            "percentage_rate", getattr(self.instance, "percentage_rate", None)
        )
        if unit_rate is None and percentage_rate is None and formula is None:
            raise serializers.ValidationError(
                "A tier requires unit_rate, percentage_rate or formula."
            )
        return attrs


class _AdjustmentConfigSerializer(StrictModelSerializer):
    amount_toman = TomanField(required=False, allow_null=True)
    cap_toman = TomanField(required=False, allow_null=True)
    floor_toman = TomanField(required=False, allow_null=True)
    percentage = DecimalRateField(
        max_digits=7,
        decimal_places=4,
        min_value=0,
        max_value=100,
        required=False,
        allow_null=True,
    )
    min_quantity = QuantityField(required=False, allow_null=True)
    max_quantity = QuantityField(required=False, allow_null=True)

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            fields["version"].read_only = True
        return fields

    adjustment_type_field = "discount_type"

    def validate(self, attrs):
        version = attrs.get("version", getattr(self.instance, "version", None))
        percentage = attrs.get(
            "percentage", getattr(self.instance, "percentage", None)
        )
        amount = attrs.get("amount_toman", getattr(self.instance, "amount_toman", None))
        if percentage is not None and amount is not None:
            raise serializers.ValidationError(
                "percentage and amount_toman cannot both be supplied."
            )
        if percentage is None and amount is None:
            raise serializers.ValidationError(
                "One of percentage or amount_toman is required."
            )
        adjustment_type = attrs.get(
            self.adjustment_type_field,
            getattr(self.instance, self.adjustment_type_field, None),
        )
        if adjustment_type == AdjustmentType.PERCENTAGE and percentage is None:
            raise serializers.ValidationError(
                {self.adjustment_type_field: ["A percentage rate is required."]}
            )
        if (
            adjustment_type
            in {AdjustmentType.FIXED_AMOUNT, AdjustmentType.TIER_AMOUNT}
            and amount is None
        ):
            raise serializers.ValidationError(
                {self.adjustment_type_field: ["An amount_toman is required."]}
            )
        min_quantity = attrs.get(
            "min_quantity", getattr(self.instance, "min_quantity", None)
        )
        max_quantity = attrs.get(
            "max_quantity", getattr(self.instance, "max_quantity", None)
        )
        if (
            min_quantity is not None
            and max_quantity is not None
            and max_quantity <= min_quantity
        ):
            raise serializers.ValidationError(
                {"max_quantity": ["Must be greater than min_quantity."]}
            )
        return attrs


class StaffDiscountRuleSerializer(_AdjustmentConfigSerializer):
    class Meta:
        model = DiscountRule
        fields = [
            "id",
            "version",
            "code",
            "label",
            "discount_type",
            "percentage",
            "amount_toman",
            "cap_toman",
            "floor_toman",
            "min_quantity",
            "max_quantity",
            "priority",
            "stacking_behavior",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class StaffSurchargeRuleSerializer(_AdjustmentConfigSerializer):
    adjustment_type_field = "surcharge_type"

    class Meta:
        model = SurchargeRule
        fields = [
            "id",
            "version",
            "code",
            "label",
            "surcharge_type",
            "percentage",
            "amount_toman",
            "cap_toman",
            "floor_toman",
            "min_quantity",
            "max_quantity",
            "priority",
            "stacking_behavior",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class StaffPricingConditionSerializer(StrictModelSerializer):
    min_value = DecimalRateField(
        max_digits=18,
        decimal_places=6,
        min_value=0,
        required=False,
        allow_null=True,
    )
    max_value = DecimalRateField(
        max_digits=18,
        decimal_places=6,
        min_value=0,
        required=False,
        allow_null=True,
    )

    class Meta:
        model = PricingCondition
        fields = [
            "id",
            "version",
            "component",
            "discount_rule",
            "surcharge_rule",
            "condition_type",
            "attribute_code",
            "operator",
            "value_json",
            "min_value",
            "max_value",
            "production_method",
            "expected_boolean",
            "sort_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            fields["version"].read_only = True
        return fields

    def validate_value_json(self, value):
        return reject_floats(value, field="value_json")

    def validate(self, attrs):
        version = attrs.get("version", getattr(self.instance, "version", None))
        targets = [
            attrs.get("component", getattr(self.instance, "component", None)),
            attrs.get(
                "discount_rule", getattr(self.instance, "discount_rule", None)
            ),
            attrs.get(
                "surcharge_rule", getattr(self.instance, "surcharge_rule", None)
            ),
        ]
        if sum(target is not None for target in targets) != 1:
            raise serializers.ValidationError(
                "A condition must target exactly one component, discount or surcharge."
            )
        for target in targets:
            if target is not None and target.version_id != version.id:
                raise serializers.ValidationError(
                    "Condition targets must belong to the same version."
                )
        min_value = attrs.get(
            "min_value", getattr(self.instance, "min_value", None)
        )
        max_value = attrs.get(
            "max_value", getattr(self.instance, "max_value", None)
        )
        if min_value is not None and max_value is not None and min_value > max_value:
            raise serializers.ValidationError(
                {"max_value": ["Must be greater than or equal to min_value."]}
            )
        return attrs
