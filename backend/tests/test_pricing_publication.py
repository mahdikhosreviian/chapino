from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.pricing.errors import (
    InvalidPricingTarget,
    PricingError,
    PricingPermissionDenied,
    PricingVersionNotPublishable,
    PricingVersionNotPublished,
    TierValidationError,
)
from apps.pricing.models import (
    PricingCondition,
    PricingRuleVersion,
    RuleVersionStatus,
)
from apps.pricing.services import (
    create_draft_version,
    publish_version as publish_version_service,
    retire_version,
)
from tests.catalog_helpers import make_product
from tests.pricing_helpers import (
    grant_publisher,
    make_actor,
    make_attribute,
    make_component,
    make_formula,
    make_rule,
    make_service_code,
    make_tier,
    make_version,
)

pytestmark = pytest.mark.django_db


def _drafts(rule, *, count=1):
    return [
        make_version(
            rule,
            version_number=index,
            effective_from=timezone.now() - timedelta(days=1),
        )
        for index in range(1, count + 1)
    ]


def test_publish_requires_permission_and_persists_schema_fingerprints():
    product = make_product()
    attribute = make_attribute(product, "pages", "integer")
    actor = make_actor()
    rule = make_rule(product=product)
    version = _drafts(rule)[0]
    component = make_component(
        version, "pages-component", pricing_basis="fixed", rate_amount=Decimal("10")
    )
    PricingCondition.objects.create(
        version=version,
        component=component,
        condition_type="attribute_comparison",
        attribute_code="pages",
        operator="greater_than_or_equal",
        value_json=10,
    )
    make_component(version, "base", pricing_basis="fixed", rate_amount=Decimal("5"))

    with pytest.raises(PricingPermissionDenied):
        publish_version_service(version.id, actor=actor)

    grant_publisher(actor)
    published = publish_version_service(version.id, actor=actor)
    assert published.status == RuleVersionStatus.PUBLISHED
    assert published.published_by_id == actor.id
    assert published.published_at is not None
    assert "pages" in published.attribute_schema_fingerprints
    assert len(published.attribute_schema_fingerprints["pages"]) == 64
    assert AuditLog.objects.filter(
        action="pricing.version.published",
        entity_id=str(published.id),
    ).exists()
    assert attribute.is_active


def test_publish_rejects_unbound_conditions_and_inactive_targets():
    actor = grant_publisher(make_actor())
    product = make_product()
    rule = make_rule(product=product)
    version = _drafts(rule)[0]
    PricingCondition.objects.create(
        version=version,
        condition_type="quantity_range",
        operator="between",
        min_value=Decimal("1"),
        max_value=Decimal("10"),
    )

    with pytest.raises(PricingVersionNotPublishable):
        publish_version_service(version.id, actor=actor)

    PricingCondition.objects.all().delete()
    product.is_active = False
    product.save(update_fields=["is_active", "updated_at"])
    with pytest.raises(InvalidPricingTarget):
        publish_version_service(version.id, actor=actor)


def test_publish_rejects_unauthorized_formula_variables():
    actor = grant_publisher(make_actor())
    rule = make_rule(product=make_product())
    version = _drafts(rule)[0]
    make_formula(
        version,
        "bad-formula",
        "secret * quantity",
        allowed_variables={"quantity", "secret"},
    )
    with pytest.raises(PricingError):
        publish_version_service(version.id, actor=actor)
    assert PricingRuleVersion.objects.get(pk=version.pk).status == RuleVersionStatus.DRAFT


def test_formula_quantity_output_requires_rate_and_toman_output_rejects_rate():
    actor = grant_publisher(make_actor())
    rule = make_rule(product=make_product())

    version = _drafts(rule, count=2)
    quantity_version = version[0]
    quantity_formula = make_formula(
        quantity_version, "quantity-formula", "quantity * 2", output_basis="quantity"
    )
    make_component(
        quantity_version,
        "formula-component",
        pricing_basis="formula",
        formula=quantity_formula,
    )
    with pytest.raises(PricingError):
        publish_version_service(quantity_version.id, actor=actor)

    toman_version = version[1]
    toman_formula = make_formula(
        toman_version, "toman-formula", "quantity * 2", output_basis="toman"
    )
    make_component(
        toman_version,
        "formula-component",
        pricing_basis="formula",
        formula=toman_formula,
        rate_amount=Decimal("1"),
    )
    with pytest.raises(PricingError):
        publish_version_service(toman_version.id, actor=actor)


def test_quantity_formula_component_with_rate_and_tier_only_component_publish():
    actor = grant_publisher(make_actor())
    rule = make_rule(product=make_product())
    version = _drafts(rule)[0]
    formula = make_formula(
        version, "quantity-formula", "quantity * 2", output_basis="quantity"
    )
    make_component(
        version,
        "formula-component",
        pricing_basis="formula",
        formula=formula,
        rate_amount=Decimal("0.5"),
    )
    tier_component = make_component(
        version, "tier-only", component_type="per_unit", pricing_basis="per_unit"
    )
    make_tier(tier_component, "all", min_quantity=1, unit_rate=Decimal("2"))

    published = publish_version_service(version.id, actor=actor)
    assert published.status == RuleVersionStatus.PUBLISHED


def test_tier_gaps_are_rejected_without_a_component_default():
    actor = grant_publisher(make_actor())
    rule = make_rule(product=make_product())
    version = _drafts(rule)[0]
    component = make_component(
        version, "tier-only", component_type="per_unit", pricing_basis="per_unit"
    )
    make_tier(component, "first", min_quantity=1, max_quantity=10, unit_rate=Decimal("1"))
    make_tier(component, "gap", min_quantity=20, unit_rate=Decimal("1"))
    with pytest.raises(TierValidationError):
        publish_version_service(version.id, actor=actor)


def test_inactive_service_and_group_targets_are_rejected():
    actor = grant_publisher(make_actor())
    service_code = make_service_code(is_active=False)
    rule = make_rule(service_code=service_code)
    version = _drafts(rule)[0]
    with pytest.raises(InvalidPricingTarget):
        publish_version_service(version.id, actor=actor)


def test_retire_requires_permission_and_is_audited():
    actor = grant_publisher(make_actor())
    rule = make_rule(product=make_product())
    version = _drafts(rule)[0]
    published = publish_version_service(version.id, actor=actor)

    with pytest.raises(PricingPermissionDenied):
        retire_version(published.id, actor=make_actor())

    retired = retire_version(published.id, actor=actor, reason="synthetic retirement")
    assert retired.status == RuleVersionStatus.RETIRED
    assert retired.retired_by_id == actor.id
    assert retired.retired_at is not None
    assert AuditLog.objects.filter(
        action="pricing.version.retired", entity_id=str(retired.id)
    ).exists()
    with pytest.raises(PricingVersionNotPublished):
        retire_version(retired.id, actor=actor)


def test_create_draft_version_serializes_version_numbers():
    actor = make_actor()
    rule = make_rule(product=make_product())
    first = create_draft_version(
        rule,
        actor=actor,
        effective_from=timezone.now() - timedelta(days=1),
    )
    second = create_draft_version(
        rule,
        actor=actor,
        effective_from=timezone.now() - timedelta(days=1),
    )
    assert first.version_number == 1
    assert second.version_number == 2
    assert first.status == RuleVersionStatus.DRAFT
    assert AuditLog.objects.filter(action="pricing.version.created").count() == 2
