"""Shared API helpers: idempotency headers, redacted querysets and auditing."""

from __future__ import annotations

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import ValidationError

from apps.audit.services import record_audit
from apps.pricing.api.exceptions import raise_pricing_exception
from apps.pricing.errors import InvalidIdempotencyKey, PricingVersionNotDraft
from apps.pricing.models import (
    PriceAdjustment,
    PriceQuote,
    PriceQuoteItem,
    PriceQuoteItemRuleVersion,
    PricingRuleVersion,
    RuleVersionStatus,
)

IDEMPOTENCY_KEY_PARAMETER = OpenApiParameter(
    name="Idempotency-Key",
    type=str,
    location=OpenApiParameter.HEADER,
    required=True,
    description=(
        "Stable 8-128 character key. Replaying the same actor/key/payload "
        "returns the original result; changing the payload is rejected."
    ),
)

PRICING_TAG = "Pricing"


def require_idempotency_key(request) -> str:
    key = request.headers.get("Idempotency-Key")
    if not key or not key.strip():
        raise_pricing_exception(
            InvalidIdempotencyKey("An Idempotency-Key header is required.")
        )
    return key.strip()


def body_request_id(validated_data) -> str:
    return str(validated_data.get("request_id") or "")


def quote_detail_queryset():
    """Quote detail queryset with redaction-friendly prefetches only."""

    return (
        PriceQuote.objects.select_related(
            "customer",
            "customer_group",
            "created_by",
            "accepted_by",
            "supersedes",
            "source_request__artwork",
            "order_source",
        )
        .prefetch_related(
            Prefetch(
                "items",
                queryset=PriceQuoteItem.objects.order_by("line_number").prefetch_related(
                    Prefetch(
                        "applied_rule_version_links",
                        queryset=PriceQuoteItemRuleVersion.objects.select_related(
                            "rule_version__rule"
                        ),
                    )
                ),
            ),
            Prefetch(
                "adjustments",
                queryset=PriceAdjustment.objects.order_by("sequence").select_related(
                    "item", "actor"
                ),
            ),
        )
    )


def customer_quote_or_404(request, pk):
    return get_object_or_404(
        quote_detail_queryset(),
        pk=pk,
        customer__user=request.user,
    )


def locked_draft_version(version_id) -> PricingRuleVersion:
    version = (
        PricingRuleVersion.objects.select_for_update(of=("self",))
        .select_related("rule__product")
        .get(pk=version_id)
    )
    if version.status != RuleVersionStatus.DRAFT:
        raise_pricing_exception(
            PricingVersionNotDraft(
                "Only draft pricing versions can be edited."
            )
        )
    return version


def audit_config_change(
    *,
    request,
    action: str,
    entity_type: str,
    entity_id,
    before=None,
    after=None,
):
    record_audit(
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        actor=request.user,
        request_id=getattr(request, "request_id", ""),
        before=before,
        after=after,
    )


def service_code_state(instance) -> dict:
    return {
        "code": instance.code,
        "label": instance.label,
        "is_active": instance.is_active,
    }


def rule_state(instance) -> dict:
    return {
        "code": instance.code,
        "name": instance.name,
        "product_id": str(instance.product_id) if instance.product_id else None,
        "service_code_id": (
            str(instance.service_code_id) if instance.service_code_id else None
        ),
        "customer_group_id": (
            str(instance.customer_group_id) if instance.customer_group_id else None
        ),
    }


def formula_state(instance) -> dict:
    return {
        "version_id": str(instance.version_id),
        "code": instance.code,
        "label": instance.label,
        "output_basis": instance.output_basis,
        "output_unit": instance.output_unit,
        "ast_checksum": instance.ast_checksum,
        "referenced_variables": list(instance.referenced_variables or []),
    }


def component_state(instance) -> dict:
    return {
        "version_id": str(instance.version_id),
        "code": instance.code,
        "label": instance.label,
        "component_type": instance.component_type,
        "pricing_basis": instance.pricing_basis,
        "unit": instance.unit,
        "rate_amount": instance.rate_amount,
        "percentage_rate": instance.percentage_rate,
        "formula_id": str(instance.formula_id) if instance.formula_id else None,
        "production_method_id": (
            str(instance.production_method_id)
            if instance.production_method_id
            else None
        ),
        "is_customer_visible": instance.is_customer_visible,
        "sort_order": instance.sort_order,
    }


def adjustment_rule_state(instance) -> dict:
    return {
        "version_id": str(instance.version_id),
        "code": instance.code,
        "label": instance.label,
        "percentage": instance.percentage,
        "amount_toman": instance.amount_toman,
        "cap_toman": instance.cap_toman,
        "floor_toman": instance.floor_toman,
        "priority": instance.priority,
        "stacking_behavior": instance.stacking_behavior,
        "is_active": instance.is_active,
    }


def condition_state(instance) -> dict:
    return {
        "version_id": str(instance.version_id),
        "component_id": (
            str(instance.component_id) if instance.component_id else None
        ),
        "discount_rule_id": (
            str(instance.discount_rule_id) if instance.discount_rule_id else None
        ),
        "surcharge_rule_id": (
            str(instance.surcharge_rule_id) if instance.surcharge_rule_id else None
        ),
        "condition_type": instance.condition_type,
        "attribute_code": instance.attribute_code,
        "operator": instance.operator,
        "min_value": instance.min_value,
        "max_value": instance.max_value,
        "production_method_id": (
            str(instance.production_method_id)
            if instance.production_method_id
            else None
        ),
        "expected_boolean": instance.expected_boolean,
        "sort_order": instance.sort_order,
    }


def validate_immutable_target(value, current, field: str) -> None:
    if value is not None and current is not None and value != current:
        raise ValidationError({field: ["This field is immutable."]})
