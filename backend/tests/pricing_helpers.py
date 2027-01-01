"""Synthetic, non-operational fixtures for Phase 2 pricing tests.

These helpers intentionally use arbitrary engineering values only. They are
not real tariffs, prices, discounts or approved service codes.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.pricing.constants import (
    CURRENCY_TOMAN,
    PRICING_POLICY_VERSION,
    ROUNDING_POLICY,
)
from apps.pricing.dsl import parse_formula, serialize_formula
from apps.pricing.models import (
    PriceQuote,
    PriceQuoteItem,
    PricingComponent,
    PricingFormula,
    PricingRule,
    PricingRuleVersion,
    PricingServiceCode,
    PricingTier,
    RuleVersionStatus,
)
from apps.pricing.validation import STANDARD_FORMULA_VARIABLES
from tests.catalog_helpers import make_product, unique_suffix
from tests.utils import create_customer, create_staff

HASH_A = "a" * 64
HASH_B = "b" * 64
HASH_C = "c" * 64


def make_actor(username: str | None = None):
    return create_staff(
        username=username or f"pricing-staff-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
    )


def make_customer():
    phone = f"0912{uuid.uuid4().int % 10_000_000:07d}"
    return create_customer(phone)


def make_service_code(code: str | None = None, **overrides) -> PricingServiceCode:
    code = code or f"svc-{unique_suffix()}"
    defaults = {
        "label": f"Service {code}",
        "description": "",
        "is_active": True,
    }
    defaults.update(overrides)
    return PricingServiceCode.objects.create(code=code, **defaults)


def make_rule(
    *,
    product=None,
    service_code=None,
    customer_group=None,
    code: str | None = None,
    **overrides,
) -> PricingRule:
    if product is None and service_code is None:
        product = make_product()
    if product is not None and service_code is not None:
        raise ValueError("A pricing rule needs exactly one target kind.")
    code = code or f"rule-{unique_suffix()}"
    defaults = {
        "name": f"Rule {code}",
        "description": "",
        "customer_group": customer_group,
    }
    defaults.update(overrides)
    return PricingRule.objects.create(
        code=code,
        product=product,
        service_code=service_code,
        **defaults,
    )


def make_version(
    rule: PricingRule,
    *,
    version_number: int | None = None,
    status: str = RuleVersionStatus.DRAFT,
    effective_from=None,
    effective_to=None,
    actor=None,
    **overrides,
) -> PricingRuleVersion:
    if version_number is None:
        version_number = rule.versions.count() + 1
    effective_from = effective_from or timezone.now()
    defaults = {
        "effective_from": effective_from,
        "effective_to": effective_to,
        "base_price_toman": 0,
        "minimum_quantity": Decimal("1"),
        "minimum_charge_toman": None,
        "currency": CURRENCY_TOMAN,
        "pricing_policy_version": PRICING_POLICY_VERSION,
        "rounding_policy": ROUNDING_POLICY,
        "status": status,
        "created_by": actor,
    }
    defaults.update(overrides)
    if status == RuleVersionStatus.PUBLISHED:
        actor = actor or make_actor()
        defaults["published_by"] = defaults.get("published_by") or actor
        defaults["published_at"] = defaults.get("published_at") or timezone.now()
    return PricingRuleVersion.objects.create(
        rule=rule,
        version_number=version_number,
        **defaults,
    )


def publish_version(version: PricingRuleVersion, actor=None) -> PricingRuleVersion:
    actor = actor or version.published_by or make_actor()
    version.status = RuleVersionStatus.PUBLISHED
    version.published_by = actor
    version.published_at = version.published_at or timezone.now()
    version.save()
    return version


def make_published_version(
    rule: PricingRule | None = None,
    *,
    actor=None,
    **overrides,
) -> PricingRuleVersion:
    actor = actor or make_actor()
    rule = rule or make_rule()
    version = make_version(rule, actor=actor, **overrides)
    return publish_version(version, actor=actor)


def make_quote(customer=None, *, actor=None, **overrides) -> PriceQuote:
    customer = customer or make_customer()
    actor = actor or make_actor()
    valid_from = timezone.now()
    defaults = {
        "customer_group": customer.group,
        "status": "issued",
        "valid_from": valid_from,
        "valid_until": valid_from + timedelta(days=1),
        "currency": CURRENCY_TOMAN,
        "subtotal_toman": 0,
        "adjustments_total_toman": 0,
        "grand_total_toman": 0,
        "pricing_policy_version": PRICING_POLICY_VERSION,
        "rounding_policy": ROUNDING_POLICY,
        "snapshot": {"items": [], "currency": CURRENCY_TOMAN},
        "snapshot_hash": HASH_A,
        "created_by": actor,
        "request_id": f"req-{unique_suffix()}",
    }
    defaults.update(overrides)
    return PriceQuote.objects.create(
        quote_number=f"Q-{unique_suffix()}",
        customer=customer,
        **defaults,
    )


def make_quote_item(quote: PriceQuote, *, product=None, service_code=None, **overrides):
    if product is None and service_code is None:
        product = make_product()
    if product is not None and service_code is not None:
        raise ValueError("A quote item needs exactly one target kind.")
    defaults = {
        "line_number": quote.items.count() + 1,
        "item_kind": "service" if service_code is not None else "product",
        "product": product,
        "service_code": service_code,
        "quantity": Decimal("1"),
        "line_total_toman": 0,
        "currency": CURRENCY_TOMAN,
    }
    defaults.update(overrides)
    return PriceQuoteItem.objects.create(quote=quote, **defaults)


# --- Phase 3 synthetic helpers -------------------------------------------------


def make_attribute(
    product,
    code: str,
    data_type: str = "decimal",
    *,
    label: str | None = None,
    unit: str = "",
    required: bool = False,
    options=None,
    validation_rules=None,
    is_active: bool = True,
    sort_order: int = 0,
):
    from apps.catalog.models import ProductAttribute

    return ProductAttribute.objects.create(
        product=product,
        code=code,
        label=label or f"Attribute {code}",
        data_type=data_type,
        unit=unit,
        is_required=required,
        options=list(options or []),
        validation_rules=dict(validation_rules or {}),
        is_active=is_active,
        sort_order=sort_order,
    )


def make_attribute_preset(attribute, value):
    from apps.catalog.models import ProductAttributeValue

    return ProductAttributeValue.objects.create(attribute=attribute, value=value)


def make_formula(
    version: PricingRuleVersion,
    code: str,
    source: str,
    *,
    output_basis: str = "toman",
    output_unit: str = "",
    allowed_variables=None,
    label: str | None = None,
) -> PricingFormula:
    parsed = parse_formula(
        source,
        allowed_variables=(
            STANDARD_FORMULA_VARIABLES
            if allowed_variables is None
            else allowed_variables
        ),
    )
    serialized = serialize_formula(parsed)
    return PricingFormula.objects.create(
        version=version,
        code=code,
        label=label or f"Formula {code}",
        output_basis=output_basis,
        output_unit=output_unit,
        ast_json=serialized["ast"],
        ast_checksum=serialized["checksum"],
        parser_version=serialized["parser_version"],
        referenced_variables=serialized["variables"],
    )


def make_component(
    version: PricingRuleVersion,
    code: str,
    *,
    label: str | None = None,
    component_type: str = "base",
    pricing_basis: str = "fixed",
    unit: str = "",
    rate_amount=None,
    percentage_rate=None,
    formula=None,
    production_method=None,
    is_customer_visible: bool = False,
    internal_notes: str = "",
    sort_order: int = 0,
) -> PricingComponent:
    return PricingComponent.objects.create(
        version=version,
        code=code,
        label=label or f"Component {code}",
        component_type=component_type,
        pricing_basis=pricing_basis,
        unit=unit,
        rate_amount=rate_amount,
        percentage_rate=percentage_rate,
        formula=formula,
        production_method=production_method,
        is_customer_visible=is_customer_visible,
        internal_notes=internal_notes,
        sort_order=sort_order,
    )


def make_tier(
    component: PricingComponent,
    code: str,
    *,
    min_quantity: int = 1,
    max_quantity: int | None = None,
    unit_rate=None,
    percentage_rate=None,
    formula=None,
) -> PricingTier:
    return PricingTier.objects.create(
        component=component,
        code=code,
        min_quantity=min_quantity,
        max_quantity=max_quantity,
        unit_rate=unit_rate,
        percentage_rate=percentage_rate,
        formula=formula,
    )


def grant_pricing_permissions(actor, *codenames):
    from django.contrib.auth.models import Permission

    for codename in codenames:
        permission = Permission.objects.get(
            content_type__app_label="pricing", codename=codename
        )
        actor.user_permissions.add(permission)
    # The Django permission backend caches results per user instance.
    for cache_name in ("_perm_cache", "_user_perm_cache", "_group_perm_cache"):
        if hasattr(actor, cache_name):
            delattr(actor, cache_name)
    return actor


def grant_publisher(actor):
    return grant_pricing_permissions(
        actor,
        "publish_pricingruleversion",
        "retire_pricingruleversion",
    )


def grant_overrider(actor):
    return grant_pricing_permissions(
        actor,
        "manual_override_pricequote",
        "change_pricequote",
    )
