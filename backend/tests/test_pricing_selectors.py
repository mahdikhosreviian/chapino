from datetime import timedelta

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.customers.models import CustomerGroup
from apps.pricing.errors import (
    AmbiguousPricingRule,
    InvalidPricingTarget,
    PricingRuleNotFound,
)
from apps.pricing.models import RuleVersionStatus
from apps.pricing.selectors import (
    published_window_overlap_exists,
    resolve_published_version,
)
from tests.catalog_helpers import make_product
from tests.pricing_helpers import (
    make_actor,
    make_published_version,
    make_rule,
    make_service_code,
    make_version,
)

pytestmark = pytest.mark.django_db


def test_resolution_requires_exactly_one_target_and_active_group():
    product = make_product()
    service_code = make_service_code()
    active_group = CustomerGroup.objects.get(code="partner")

    with pytest.raises(InvalidPricingTarget):
        resolve_published_version()
    with pytest.raises(InvalidPricingTarget):
        resolve_published_version(product=product, service_code=service_code)

    inactive_group = CustomerGroup.objects.create(
        code="inactive-selector-group", name="Inactive", is_active=False
    )
    with pytest.raises(InvalidPricingTarget):
        resolve_published_version(product=product, customer_group=inactive_group)
    assert active_group.is_active


def test_group_specific_rule_wins_over_general_rule():
    product = make_product()
    group = CustomerGroup.objects.get(code="wholesale")
    now = timezone.now()
    general = make_published_version(
        make_rule(product=product),
        effective_from=now - timedelta(days=2),
    )
    specific = make_published_version(
        make_rule(product=product, customer_group=group),
        effective_from=now - timedelta(days=2),
    )

    assert (
        resolve_published_version(product=product, customer_group=group).id
        == specific.id
    )
    assert resolve_published_version(product=product).id == general.id


def test_service_rules_resolve_and_missing_rules_fail_closed():
    service_code = make_service_code()
    version = make_published_version(
        make_rule(service_code=service_code),
        effective_from=timezone.now() - timedelta(days=1),
    )
    assert resolve_published_version(service_code=service_code).id == version.id

    other_service = make_service_code()
    with pytest.raises(PricingRuleNotFound):
        resolve_published_version(service_code=other_service)


def test_future_expired_and_retired_versions_are_ignored():
    product = make_product()
    now = timezone.now()
    rule = make_rule(product=product)

    make_published_version(
        rule,
        version_number=1,
        effective_from=now + timedelta(days=1),
    )
    make_published_version(
        rule,
        version_number=2,
        effective_from=now - timedelta(days=2),
        effective_to=now - timedelta(days=1),
    )
    retired = make_published_version(
        rule,
        version_number=3,
        effective_from=now - timedelta(days=3),
        effective_to=now - timedelta(days=2),
    )
    retired.status = RuleVersionStatus.RETIRED
    retired.retired_by = make_actor()
    retired.retired_at = now
    retired.save(
        update_fields=["status", "retired_by", "retired_at", "updated_at"]
    )

    with pytest.raises(PricingRuleNotFound):
        resolve_published_version(product=product)


def test_ambiguous_group_and_general_versions_fail_closed():
    product = make_product()
    group = CustomerGroup.objects.get(code="organizational")
    now = timezone.now()

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL session_replication_role = replica")
        make_published_version(
            make_rule(product=product, customer_group=group),
            effective_from=now - timedelta(days=2),
        )
        make_published_version(
            make_rule(product=product, customer_group=group),
            effective_from=now - timedelta(days=1),
        )
        with pytest.raises(AmbiguousPricingRule):
            resolve_published_version(product=product, customer_group=group)

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL session_replication_role = replica")
        make_published_version(
            make_rule(product=product),
            effective_from=now - timedelta(days=2),
        )
        make_published_version(
            make_rule(product=product),
            effective_from=now - timedelta(days=1),
        )
        with pytest.raises(AmbiguousPricingRule):
            resolve_published_version(product=product)


def test_published_window_overlap_helper_respects_windows_and_exclusion():
    product = make_product()
    now = timezone.now()
    rule = make_rule(product=product)
    first = make_published_version(
        rule,
        effective_from=now - timedelta(days=2),
        effective_to=now + timedelta(days=2),
    )
    candidate = make_version(
        rule,
        version_number=2,
        effective_from=now - timedelta(days=1),
        effective_to=now + timedelta(days=1),
    )
    assert published_window_overlap_exists(candidate) is True
    assert published_window_overlap_exists(candidate, exclude_pk=first.pk) is False

    open_ended = make_version(
        rule,
        version_number=3,
        effective_from=now - timedelta(days=1),
        effective_to=None,
    )
    assert published_window_overlap_exists(open_ended) is True

    non_overlapping = make_version(
        rule,
        version_number=4,
        effective_from=now + timedelta(days=3),
        effective_to=None,
    )
    assert published_window_overlap_exists(non_overlapping) is False
    assert (
        published_window_overlap_exists(non_overlapping, exclude_pk=first.pk)
        is False
    )
