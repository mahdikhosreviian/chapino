from decimal import Decimal

import pytest
from django.contrib import admin
from django.db import DatabaseError, transaction
from django.test import RequestFactory

from apps.audit.errors import InvalidAuditPayload
from apps.audit.models import AuditLog
from apps.audit.services import record_audit
from apps.pricing.models import (
    DiscountRule,
    PriceAdjustment,
    PriceQuote,
    PriceQuoteItem,
    PriceQuoteItemRuleVersion,
    PriceQuoteRequest,
    PricingComponent,
    PricingCondition,
    PricingFormula,
    PricingIdempotencyRecord,
    PricingRule,
    PricingRuleVersion,
    PricingServiceCode,
    PricingTier,
    SurchargeRule,
)
from tests.pricing_helpers import make_actor

pytestmark = pytest.mark.django_db


def assert_db_rejects(function):
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            function()


def test_record_audit_persists_safe_payload_and_decimal_strings():
    actor = make_actor()
    log = record_audit(
        actor=actor,
        action="pricing.rule.publish",
        entity_type="PricingRuleVersion",
        entity_id="version-id",
        reason="Owner-approved synthetic test event",
        request_id="req-audit-1",
        before={"status": "draft", "rate": Decimal("1.2500")},
        after={
            "status": "published",
            "components": [
                {"code": "c1", "rate": Decimal("2.0"), "visible": True}
            ],
        },
    )

    assert log.actor == actor
    assert log.action == "pricing.rule.publish"
    assert log.before_state == {"status": "draft", "rate": "1.25"}
    assert log.after_state["components"][0]["rate"] == "2"
    assert log.request_id == "req-audit-1"
    assert AuditLog.objects.filter(pk=log.pk).exists()


def test_record_audit_accepts_explicit_system_actor_and_rejects_anonymous():
    log = record_audit(
        system_actor="pricing-scheduler",
        action="pricing.quote.expire",
        entity_type="PriceQuote",
        entity_id="quote-id",
    )
    assert log.actor is None
    assert log.system_actor == "pricing-scheduler"

    with pytest.raises(InvalidAuditPayload):
        record_audit(
            action="pricing.quote.expire",
            entity_type="PriceQuote",
            entity_id="quote-id",
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"rate": 1.5},
        {"password": "secret"},
        {"nested": {"access_token": "value"}},
        {"rate": Decimal("NaN")},
        {"rate": Decimal("Infinity")},
    ],
)
def test_record_audit_rejects_floats_sensitive_keys_and_non_finite(payload):
    with pytest.raises(InvalidAuditPayload):
        record_audit(
            system_actor="pricing-test",
            action="pricing.test",
            entity_type="Synthetic",
            entity_id="entity-id",
            before=payload,
        )


def test_record_audit_rejects_non_object_payloads_and_oversized_strings():
    with pytest.raises(InvalidAuditPayload):
        record_audit(
            system_actor="pricing-test",
            action="pricing.test",
            entity_type="Synthetic",
            entity_id="entity-id",
            before=["not", "an", "object"],
        )

    with pytest.raises(InvalidAuditPayload):
        record_audit(
            system_actor="pricing-test",
            action="pricing.test",
            entity_type="Synthetic",
            entity_id="entity-id",
            before={"note": "x" * 5000},
        )


def test_audit_entries_are_append_only_in_postgresql():
    log = record_audit(
        system_actor="pricing-test",
        action="pricing.test",
        entity_type="Synthetic",
        entity_id="entity-id",
    )

    assert_db_rejects(
        lambda: AuditLog.objects.filter(pk=log.pk).update(action="changed")
    )
    assert_db_rejects(lambda: log.delete())


def test_audit_rolls_back_with_the_surrounding_transaction():
    with pytest.raises(RuntimeError):
        with transaction.atomic():
            record_audit(
                system_actor="pricing-test",
                action="pricing.rollback",
                entity_type="Synthetic",
                entity_id="entity-id",
            )
            raise RuntimeError("force rollback")

    assert not AuditLog.objects.filter(action="pricing.rollback").exists()


def test_audit_database_requires_actor_or_system_actor():
    assert_db_rejects(
        lambda: AuditLog.objects.create(
            action="pricing.test",
            entity_type="Synthetic",
            entity_id="entity-id",
        )
    )


def test_all_pricing_and_audit_admins_are_read_only():
    models = [
        PricingServiceCode,
        PricingRule,
        PricingRuleVersion,
        PricingFormula,
        PricingComponent,
        PricingTier,
        PricingCondition,
        DiscountRule,
        SurchargeRule,
        PriceQuote,
        PriceQuoteItem,
        PriceQuoteItemRuleVersion,
        PriceAdjustment,
        PriceQuoteRequest,
        PricingIdempotencyRecord,
        AuditLog,
    ]
    request = RequestFactory().get("/admin/")

    for model in models:
        model_admin = admin.site._registry[model]
        assert not model_admin.has_add_permission(request), model
        assert not model_admin.has_change_permission(request), model
        assert not model_admin.has_delete_permission(request), model
