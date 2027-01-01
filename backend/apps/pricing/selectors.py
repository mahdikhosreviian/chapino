"""Read-only pricing selectors: effective rule resolution and overlap checks."""

from __future__ import annotations

from django.db.models import Q

from apps.pricing.errors import (
    AmbiguousPricingRule,
    InvalidPricingTarget,
    PricingRuleNotFound,
)
from apps.pricing.locking import database_now
from apps.pricing.models import PricingRuleVersion, RuleVersionStatus


def effective_versions(at):
    return PricingRuleVersion.objects.filter(
        Q(effective_to__isnull=True) | Q(effective_to__gt=at),
        status=RuleVersionStatus.PUBLISHED,
        effective_from__lte=at,
    )


def resolve_published_version(
    *,
    product=None,
    service_code=None,
    customer_group=None,
    at=None,
) -> PricingRuleVersion:
    """Resolve one published version at an instant with group precedence.

    Group-specific rules take precedence over general rules. Multiple matching
    candidates at the winning specificity fail closed instead of using row
    order or UUID tie-breaking.
    """

    if (product is None) == (service_code is None):
        raise InvalidPricingTarget(
            "A pricing target must be exactly one of product or service_code."
        )
    if customer_group is not None and not customer_group.is_active:
        raise InvalidPricingTarget("The customer group is inactive.")
    at = at or database_now()

    versions = effective_versions(at).select_related(
        "rule",
        "rule__product",
        "rule__service_code",
        "rule__customer_group",
    )
    if product is not None:
        versions = versions.filter(
            rule__product=product,
            rule__service_code__isnull=True,
        )
    else:
        versions = versions.filter(
            rule__service_code=service_code,
            rule__product__isnull=True,
        )

    group_candidates = []
    if customer_group is not None:
        group_candidates = list(
            versions.filter(rule__customer_group=customer_group)
        )
        if len(group_candidates) > 1:
            raise AmbiguousPricingRule(
                "Multiple group-specific published versions match this instant."
            )
        if group_candidates:
            return group_candidates[0]

    general_candidates = list(versions.filter(rule__customer_group__isnull=True))
    if len(general_candidates) > 1:
        raise AmbiguousPricingRule(
            "Multiple general published versions match this instant."
        )
    if general_candidates:
        return general_candidates[0]

    raise PricingRuleNotFound(
        "No published pricing version is effective for this target and group."
    )


def published_window_overlap_exists(
    version: PricingRuleVersion,
    *,
    exclude_pk=None,
) -> bool:
    """Return whether another published version overlaps for the same scope."""

    rule = version.rule
    queryset = PricingRuleVersion.objects.filter(
        status=RuleVersionStatus.PUBLISHED,
        rule__product_id=rule.product_id,
        rule__service_code_id=rule.service_code_id,
        rule__customer_group_id=rule.customer_group_id,
    )
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    if version.effective_to is not None:
        queryset = queryset.filter(effective_from__lt=version.effective_to)
    queryset = queryset.filter(
        Q(effective_to__isnull=True) | Q(effective_to__gt=version.effective_from)
    )
    return queryset.exists()
