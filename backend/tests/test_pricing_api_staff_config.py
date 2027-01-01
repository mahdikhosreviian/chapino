"""Phase 4 staff pricing configuration API tests on PostgreSQL."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.pricing.models import (
    DiscountRule,
    PricingComponent,
    PricingCondition,
    PricingFormula,
    PricingRule,
    PricingRuleVersion,
    PricingServiceCode,
    PricingTier,
    RuleVersionStatus,
    SurchargeRule,
)
from tests.catalog_helpers import make_product
from tests.pricing_api_helpers import (
    make_pricing_staff,
    make_published_catalog,
)
from tests.pricing_helpers import (
    make_component,
    make_customer,
    make_formula,
    make_rule,
    make_service_code,
    make_version,
)
from tests.pricing_helpers import publish_version as publish_direct
from tests.utils import authenticate

pytestmark = pytest.mark.django_db

ADMIN = "/api/v1/pricing/admin/"
SERVICE_CODES = f"{ADMIN}service-codes/"
RULES = f"{ADMIN}rules/"
VERSIONS = f"{ADMIN}versions/"
FORMULAS = f"{ADMIN}formulas/"
COMPONENTS = f"{ADMIN}components/"
TIERS = f"{ADMIN}tiers/"
DISCOUNTS = f"{ADMIN}discounts/"
SURCHARGES = f"{ADMIN}surcharges/"
CONDITIONS = f"{ADMIN}conditions/"


def _client_for(user):
    from rest_framework.test import APIClient

    client = APIClient()
    authenticate(client, user)
    return client


def _assert_denied(response, expected=403):
    assert response.status_code == expected, response.content
    if expected == 403:
        assert response.json()["error"]["code"] == "permission_denied"


def _draft_payload(rule, **overrides):
    payload = {
        "rule": str(rule.id),
        "effective_from": (
            timezone.now() - timedelta(days=1)
        ).isoformat(),
        "base_price_toman": 1200,
        "minimum_quantity": "1",
        "change_summary": "phase four synthetic draft",
        "request_id": "req-draft-create-1",
    }
    payload.update(overrides)
    return payload


def test_staff_simple_config_permissions_audit_crud_and_immutability(api_client):
    product = make_product()
    existing_service_code = make_service_code()
    existing_rule = make_rule(product=product)

    # Anonymous, non-staff, staff without permissions and unrelated permissions.
    assert api_client.get(SERVICE_CODES).status_code == 401
    customer = make_customer()
    authenticate(api_client, customer.user)
    assert api_client.get(SERVICE_CODES).status_code == 403
    assert api_client.get(f"{SERVICE_CODES}{existing_service_code.id}/").status_code == 403

    staff_none = make_pricing_staff()
    client_none = _client_for(staff_none)
    for response in (
        client_none.get(SERVICE_CODES),
        client_none.post(
            SERVICE_CODES,
            {"code": "denied-service", "label": "Denied"},
            format="json",
        ),
        client_none.get(f"{SERVICE_CODES}{existing_service_code.id}/"),
        client_none.patch(
            f"{SERVICE_CODES}{existing_service_code.id}/",
            {"label": "Denied"},
            format="json",
        ),
        client_none.delete(f"{SERVICE_CODES}{existing_service_code.id}/"),
        client_none.get(RULES),
        client_none.post(
            RULES,
            {"code": "denied-rule", "name": "Denied", "product": str(product.id)},
            format="json",
        ),
        client_none.get(f"{RULES}{existing_rule.id}/"),
    ):
        _assert_denied(response)
    assert not PricingServiceCode.objects.filter(code="denied-service").exists()
    assert not PricingRule.objects.filter(code="denied-rule").exists()

    unrelated = make_pricing_staff("add_pricequote")
    unrelated_client = _client_for(unrelated)
    _assert_denied(unrelated_client.get(SERVICE_CODES))
    _assert_denied(unrelated_client.post(
        SERVICE_CODES, {"code": "unrelated-service", "label": "No"}, format="json"
    ))

    # View permission permits only reads.
    viewer = make_pricing_staff("view_pricingservicecode")
    viewer_client = _client_for(viewer)
    listing = viewer_client.get(SERVICE_CODES)
    assert listing.status_code == 200
    assert listing.json()["count"] >= 1
    detail = viewer_client.get(f"{SERVICE_CODES}{existing_service_code.id}/")
    assert detail.status_code == 200
    assert detail.json()["id"] == str(existing_service_code.id)
    _assert_denied(viewer_client.post(
        SERVICE_CODES, {"code": "viewer-service", "label": "No"}, format="json"
    ))
    _assert_denied(viewer_client.patch(
        f"{SERVICE_CODES}{existing_service_code.id}/",
        {"label": "No"},
        format="json",
    ))
    _assert_denied(viewer_client.delete(
        f"{SERVICE_CODES}{existing_service_code.id}/"
    ))

    # Create with exact add permission and audit.
    creator = make_pricing_staff("add_pricingservicecode")
    creator_client = _client_for(creator)
    created = creator_client.post(
        SERVICE_CODES,
        {
            "code": "api-svc-001",
            "label": "API synthetic service",
            "description": "synthetic only",
            "is_active": True,
        },
        format="json",
    )
    assert created.status_code == 201, created.content
    service_code = created.json()
    assert service_code["code"] == "api-svc-001"
    assert service_code["label"] == "API synthetic service"
    assert AuditLog.objects.filter(
        action="pricing.service_code.created",
        entity_type="PricingServiceCode",
        entity_id=service_code["id"],
        actor_id=creator.id,
    ).exists()
    duplicate = creator_client.post(
        SERVICE_CODES,
        {"code": "api-svc-001", "label": "Duplicate"},
        format="json",
    )
    assert duplicate.status_code == 400
    duplicate_body = duplicate.json()["error"]
    assert duplicate_body["code"] == "invalid"
    assert "duplicate key" not in duplicate.content.decode().lower()
    assert "traceback" not in duplicate.content.decode().lower()
    _assert_denied(creator_client.get(SERVICE_CODES))

    # Update with exact change permission; code and read-only fields are immutable.
    changer = make_pricing_staff("change_pricingservicecode")
    changer_client = _client_for(changer)
    updated = changer_client.patch(
        f"{SERVICE_CODES}{service_code['id']}/",
        {"label": "API synthetic service v2", "description": "changed"},
        format="json",
    )
    assert updated.status_code == 200, updated.content
    assert updated.json()["label"] == "API synthetic service v2"
    assert AuditLog.objects.filter(
        action="pricing.service_code.updated",
        entity_id=service_code["id"],
        actor_id=changer.id,
    ).exists()
    for payload in (
        {"code": "changed-code"},
        {"id": service_code["id"]},
        {"created_at": timezone.now().isoformat()},
        {"unknown_field": "x"},
    ):
        rejected = changer_client.patch(
            f"{SERVICE_CODES}{service_code['id']}/", payload, format="json"
        )
        assert rejected.status_code == 400, (payload, rejected.content)
        assert rejected.json()["error"]["code"] == "invalid"
    assert PricingServiceCode.objects.get(pk=service_code["id"]).code == "api-svc-001"

    # A referenced service code is protected from deletion.
    referenced_rule = make_rule(service_code=PricingServiceCode.objects.get(pk=service_code["id"]))
    deleter = make_pricing_staff("delete_pricingservicecode")
    deleter_client = _client_for(deleter)
    protected = deleter_client.delete(f"{SERVICE_CODES}{service_code['id']}/")
    assert protected.status_code == 409
    assert protected.json()["error"]["code"] == "pricing_item_in_use"
    assert PricingServiceCode.objects.filter(pk=service_code["id"]).exists()

    # Unreferenced service code can be deleted with an audit record.
    unused = make_service_code(code="api-svc-unused")
    deleted = deleter_client.delete(f"{SERVICE_CODES}{unused.id}/")
    assert deleted.status_code == 204
    assert AuditLog.objects.filter(
        action="pricing.service_code.deleted",
        entity_id=str(unused.id),
        actor_id=deleter.id,
    ).exists()
    assert not PricingServiceCode.objects.filter(pk=unused.id).exists()

    # Rule CRUD and target validation.
    rule_creator = make_pricing_staff("add_pricingrule")
    rule_creator_client = _client_for(rule_creator)
    for invalid in (
        {"code": "rule-no-target", "name": "No target"},
        {
            "code": "rule-both-targets",
            "name": "Both targets",
            "product": str(product.id),
            "service_code": str(existing_service_code.id),
        },
    ):
        rejected = rule_creator_client.post(RULES, invalid, format="json")
        assert rejected.status_code == 400, rejected.content
        assert rejected.json()["error"]["code"] == "invalid"

    rule_created = rule_creator_client.post(
        RULES,
        {
            "code": "api-rule-001",
            "name": "API synthetic rule",
            "description": "synthetic",
            "product": str(product.id),
        },
        format="json",
    )
    assert rule_created.status_code == 201, rule_created.content
    rule_body = rule_created.json()
    assert rule_body["code"] == "api-rule-001"
    assert rule_body["product"] == str(product.id)
    assert AuditLog.objects.filter(
        action="pricing.rule.created",
        entity_id=rule_body["id"],
        actor_id=rule_creator.id,
    ).exists()
    duplicate_rule = rule_creator_client.post(
        RULES,
        {"code": "api-rule-001", "name": "Duplicate", "product": str(product.id)},
        format="json",
    )
    assert duplicate_rule.status_code == 400
    assert duplicate_rule.json()["error"]["code"] == "invalid"

    rule_viewer = make_pricing_staff("view_pricingrule")
    rule_viewer_client = _client_for(rule_viewer)
    assert rule_viewer_client.get(RULES).status_code == 200
    assert rule_viewer_client.get(f"{RULES}{rule_body['id']}/").status_code == 200
    _assert_denied(rule_viewer_client.patch(
        f"{RULES}{rule_body['id']}/", {"description": "x"}, format="json"
    ))

    rule_changer = make_pricing_staff("change_pricingrule")
    rule_changer_client = _client_for(rule_changer)
    rule_updated = rule_changer_client.patch(
        f"{RULES}{rule_body['id']}/",
        {"description": "changed description"},
        format="json",
    )
    assert rule_updated.status_code == 200, rule_updated.content
    assert rule_updated.json()["description"] == "changed description"
    assert AuditLog.objects.filter(
        action="pricing.rule.updated",
        entity_id=rule_body["id"],
        actor_id=rule_changer.id,
    ).exists()
    for immutable in (
        {"code": "changed-rule"},
        {"name": "Changed name"},
        {"product": str(make_product().id)},
        {"service_code": str(existing_service_code.id)},
        {"customer_group": None},
        {"id": rule_body["id"]},
    ):
        rejected = rule_changer_client.patch(
            f"{RULES}{rule_body['id']}/", immutable, format="json"
        )
        assert rejected.status_code == 400, (immutable, rejected.content)

    rule_deleter = make_pricing_staff("delete_pricingrule")
    rule_deleter_client = _client_for(rule_deleter)
    assert rule_deleter_client.delete(f"{RULES}{rule_body['id']}/").status_code == 204
    assert AuditLog.objects.filter(
        action="pricing.rule.deleted",
        entity_id=rule_body["id"],
        actor_id=rule_deleter.id,
    ).exists()
    assert not PricingRule.objects.filter(pk=rule_body["id"]).exists()
    assert not existing_rule.customer_group


def test_staff_version_lifecycle_permissions_errors_and_audit(api_client):
    product = make_product()
    rule = make_rule(product=product)
    version_url = VERSIONS

    # Permissions: view/add/change are separate model permissions.
    viewer = make_pricing_staff("view_pricingruleversion")
    viewer_client = _client_for(viewer)
    assert viewer_client.get(version_url).status_code == 200

    creator = make_pricing_staff("add_pricingruleversion")
    creator_client = _client_for(creator)
    created = creator_client.post(
        version_url, _draft_payload(rule, request_id="req-version-create-1"), format="json"
    )
    assert created.status_code == 201, created.content
    body = created.json()
    version_id = body["id"]
    assert body["status"] == RuleVersionStatus.DRAFT
    assert body["version_number"] == 1
    assert body["base_price_toman"] == 1200
    assert body["currency"] == "TOM"
    assert body["created_by"] == str(creator.id)
    assert body["published_by"] is None
    assert "request_id" not in body
    assert AuditLog.objects.filter(
        action="pricing.version.created",
        entity_type="PricingRuleVersion",
        entity_id=version_id,
        actor_id=creator.id,
        request_id="req-version-create-1",
    ).exists()
    _assert_denied(creator_client.get(version_url))

    # Strict validation and float/boolean rejection.
    invalid_payloads = (
        {"base_price_toman": 1000.5},
        {"base_price_toman": True},
        {"base_price_toman": -1},
        {"minimum_quantity": 1.5},
        {"minimum_quantity": True},
        {"minimum_quantity": "0"},
        {"status": "published"},
        {"version_number": 9},
        {"updated_at": timezone.now().isoformat()},
        {"unknown_field": 1},
        {"effective_from": "not-a-date"},
        {
            "effective_from": timezone.now().isoformat(),
            "effective_to": (timezone.now() - timedelta(days=1)).isoformat(),
        },
        {"rule": "not-a-uuid"},
    )
    for override in invalid_payloads:
        payload = _draft_payload(rule)
        payload.update(override)
        rejected = creator_client.post(version_url, payload, format="json")
        assert rejected.status_code == 400, (override, rejected.content)
        assert rejected.json()["error"]["code"] == "invalid"
    missing_rule = creator_client.post(
        version_url,
        _draft_payload(rule) | {"rule": "00000000-0000-0000-0000-000000000000"},
        format="json",
    )
    assert missing_rule.status_code == 400

    # Update draft with change permission, validation and read-only guard.
    changer = make_pricing_staff("change_pricingruleversion")
    changer_client = _client_for(changer)
    updated = changer_client.patch(
        f"{VERSIONS}{version_id}/",
        {
            "base_price_toman": 1300,
            "change_summary": "updated synthetic draft",
            "request_id": "req-version-update-1",
        },
        format="json",
    )
    assert updated.status_code == 200, updated.content
    assert updated.json()["base_price_toman"] == 1300
    assert updated.json()["change_summary"] == "updated synthetic draft"
    assert AuditLog.objects.filter(
        action="pricing.version.updated",
        entity_id=version_id,
        actor_id=changer.id,
        request_id="req-version-update-1",
    ).exists()
    for payload in (
        {"rule": str(rule.id)},
        {"status": "draft"},
        {"version_number": 5},
        {"base_price_toman": 1200.5},
        {"minimum_quantity": 2.5},
        {"id": version_id},
        {"unknown_field": "x"},
    ):
        rejected = changer_client.patch(
            f"{VERSIONS}{version_id}/", payload, format="json"
        )
        assert rejected.status_code == 400, (payload, rejected.content)
    assert changer_client.get(f"{VERSIONS}{version_id}/").status_code == 403
    assert viewer_client.get(f"{VERSIONS}{version_id}/").status_code == 200
    filtered = viewer_client.get(f"{VERSIONS}?rule={rule.id}&status=draft")
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 1

    # Publish requires the dedicated custom permission, not just change.
    _assert_denied(changer_client.post(f"{VERSIONS}{version_id}/publish/", {}, format="json"))
    publisher = make_pricing_staff("publish_pricingruleversion")
    publisher_client = _client_for(publisher)
    published = publisher_client.post(
        f"{VERSIONS}{version_id}/publish/",
        {"request_id": "req-publish-1", "reason": "synthetic launch"},
        format="json",
    )
    assert published.status_code == 200, published.content
    published_body = published.json()
    assert published_body["status"] == RuleVersionStatus.PUBLISHED
    assert published_body["published_by"] == str(publisher.id)
    assert published_body["published_at"] is not None
    assert AuditLog.objects.filter(
        action="pricing.version.published",
        entity_id=version_id,
        actor_id=publisher.id,
        request_id="req-publish-1",
        reason="synthetic launch",
    ).exists()
    republish = publisher_client.post(f"{VERSIONS}{version_id}/publish/", {}, format="json")
    assert republish.status_code == 409
    assert republish.json()["error"]["code"] == "pricing_version_not_draft"
    assert changer_client.patch(
        f"{VERSIONS}{version_id}/", {"base_price_toman": 1400}, format="json"
    ).status_code == 409

    # Retire requires its own custom permission and only works on published rows.
    _assert_denied(publisher_client.post(f"{VERSIONS}{version_id}/retire/", {}, format="json"))
    retirer = make_pricing_staff("retire_pricingruleversion")
    retirer_client = _client_for(retirer)
    retired = retirer_client.post(
        f"{VERSIONS}{version_id}/retire/",
        {"request_id": "req-retire-1", "reason": "synthetic sunset"},
        format="json",
    )
    assert retired.status_code == 200, retired.content
    retired_body = retired.json()
    assert retired_body["status"] == RuleVersionStatus.RETIRED
    assert retired_body["retired_by"] == str(retirer.id)
    assert retired_body["retired_at"] is not None
    assert AuditLog.objects.filter(
        action="pricing.version.retired",
        entity_id=version_id,
        actor_id=retirer.id,
        request_id="req-retire-1",
        reason="synthetic sunset",
    ).exists()
    second_retire = retirer_client.post(
        f"{VERSIONS}{version_id}/retire/", {}, format="json"
    )
    assert second_retire.status_code == 409
    assert second_retire.json()["error"]["code"] == "pricing_version_not_published"

    # Not publishable draft returns a mapped conflict error.
    bad_version = make_version(
        rule,
        version_number=2,
        effective_from=timezone.now() + timedelta(days=3),
    )
    condition = PricingCondition.objects.create(
        version=bad_version,
        condition_type="quantity_range",
        operator="between",
        min_value=Decimal("1"),
        max_value=Decimal("5"),
    )
    blocked = publisher_client.post(
        f"{VERSIONS}{bad_version.id}/publish/", {}, format="json"
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "pricing_version_not_publishable"
    condition.delete()

    # An inactive product target maps to a safe 400 target error.
    inactive_product = make_product(is_active=False)
    inactive_rule = make_rule(product=inactive_product)
    inactive_version = make_version(
        inactive_rule,
        effective_from=timezone.now() + timedelta(days=5),
    )
    target_error = publisher_client.post(
        f"{VERSIONS}{inactive_version.id}/publish/", {}, format="json"
    )
    assert target_error.status_code == 400
    assert target_error.json()["error"]["code"] == "invalid_pricing_target"

    # Missing records and unknown action fields.
    missing = viewer_client.get(
        f"{VERSIONS}00000000-0000-0000-0000-000000000000/"
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert publisher_client.post(
        f"{VERSIONS}00000000-0000-0000-0000-000000000000/publish/",
        {},
        format="json",
    ).status_code == 404
    assert publisher_client.post(
        f"{VERSIONS}{bad_version.id}/publish/",
        {"unexpected": "x"},
        format="json",
    ).status_code == 400


def test_staff_formula_draft_crud_validation_and_published_lock():
    product = make_product()
    rule = make_rule(product=product)
    draft = make_version(rule, effective_from=timezone.now() - timedelta(days=1))
    published_product = make_product()
    published_rule = make_rule(product=published_product)
    published_version = make_version(
        published_rule, effective_from=timezone.now() - timedelta(days=1)
    )
    published_formula = make_formula(published_version, "published-formula", "100")
    publish_direct(published_version)

    creator = make_pricing_staff("add_pricingformula")
    creator_client = _client_for(creator)
    created = creator_client.post(
        FORMULAS,
        {
            "version": str(draft.id),
            "code": "api-formula-1",
            "label": "API formula",
            "output_basis": "toman",
            "output_unit": "",
            "source": "quantity * 2",
        },
        format="json",
    )
    assert created.status_code == 201, created.content
    body = created.json()
    formula_id = body["id"]
    assert body["code"] == "api-formula-1"
    assert body["ast_checksum"] and len(body["ast_checksum"]) == 64
    assert body["referenced_variables"] == ["quantity"]
    assert "source" not in body
    assert "ast_json" not in body
    assert AuditLog.objects.filter(
        action="pricing.formula.created",
        entity_id=formula_id,
        actor_id=creator.id,
    ).exists()

    # Invalid, read-only, float/unknown and published-version guards.
    invalid_payloads = (
        {
            "version": str(draft.id),
            "code": "formula-no-source",
            "label": "No source",
            "output_basis": "toman",
        },
        {
            "version": str(draft.id),
            "code": "formula-bad-source",
            "label": "Bad source",
            "output_basis": "toman",
            "source": "1 +",
        },
        {
            "version": str(draft.id),
            "code": "formula-unknown",
            "label": "Unknown",
            "output_basis": "toman",
            "source": "100",
            "ast_json": {"secret": "x"},
        },
        {
            "version": str(draft.id),
            "code": "formula-readonly",
            "label": "Read only",
            "output_basis": "toman",
            "source": "100",
            "ast_checksum": "a" * 64,
        },
        {
            "version": str(draft.id),
            "code": "formula-bad-basis",
            "label": "Bad basis",
            "output_basis": "invalid",
            "source": "100",
        },
    )
    for payload in invalid_payloads:
        rejected = creator_client.post(FORMULAS, payload, format="json")
        assert rejected.status_code == 400, (payload, rejected.content)
    published_block = creator_client.post(
        FORMULAS,
        {
            "version": str(published_version.id),
            "code": "formula-on-published",
            "label": "Published lock",
            "output_basis": "toman",
            "source": "100",
        },
        format="json",
    )
    assert published_block.status_code == 409
    assert published_block.json()["error"]["code"] == "pricing_version_not_draft"
    assert not PricingFormula.objects.filter(code="formula-on-published").exists()

    viewer = make_pricing_staff("view_pricingformula")
    viewer_client = _client_for(viewer)
    assert viewer_client.get(FORMULAS).status_code == 200
    assert viewer_client.get(f"{FORMULAS}{formula_id}/").status_code == 200
    assert viewer_client.get(f"{FORMULAS}?version={draft.id}").json()["count"] == 1
    _assert_denied(viewer_client.patch(
        f"{FORMULAS}{formula_id}/", {"label": "Denied"}, format="json"
    ))

    changer = make_pricing_staff("change_pricingformula")
    changer_client = _client_for(changer)
    updated = changer_client.patch(
        f"{FORMULAS}{formula_id}/",
        {"label": "API formula v2", "source": "quantity * 3"},
        format="json",
    )
    assert updated.status_code == 200, updated.content
    assert updated.json()["label"] == "API formula v2"
    assert AuditLog.objects.filter(
        action="pricing.formula.updated",
        entity_id=formula_id,
        actor_id=changer.id,
    ).exists()
    for payload in (
        {"version": str(draft.id)},
        {"id": formula_id},
        {"created_at": timezone.now().isoformat()},
        {"unknown": "x"},
        {"source": "1 +"},
    ):
        rejected = changer_client.patch(
            f"{FORMULAS}{formula_id}/", payload, format="json"
        )
        assert rejected.status_code == 400, (payload, rejected.content)

    published_update = changer_client.patch(
        f"{FORMULAS}{published_formula.id}/", {"label": "Nope"}, format="json"
    )
    assert published_update.status_code == 409
    assert published_update.json()["error"]["code"] == "pricing_version_not_draft"
    deleter = make_pricing_staff("delete_pricingformula")
    deleter_client = _client_for(deleter)
    published_delete = deleter_client.delete(f"{FORMULAS}{published_formula.id}/")
    assert published_delete.status_code == 409
    assert published_delete.json()["error"]["code"] == "pricing_version_not_draft"

    deleted = deleter_client.delete(f"{FORMULAS}{formula_id}/")
    assert deleted.status_code == 204
    assert AuditLog.objects.filter(
        action="pricing.formula.deleted",
        entity_id=formula_id,
        actor_id=deleter.id,
    ).exists()
    assert not PricingFormula.objects.filter(pk=formula_id).exists()
    assert published_product and published_rule


def test_staff_component_draft_crud_validation_and_published_lock():
    product = make_product()
    rule = make_rule(product=product)
    draft = make_version(rule, effective_from=timezone.now() - timedelta(days=1))
    other_draft = make_version(
        rule,
        version_number=2,
        effective_from=timezone.now() + timedelta(days=1),
    )
    other_formula = make_formula(other_draft, "other-version-formula", "100")
    published_version = make_published_catalog()[2]

    creator = make_pricing_staff("add_pricingcomponent")
    creator_client = _client_for(creator)
    payload = {
        "version": str(draft.id),
        "code": "api-comp-1",
        "label": "API component",
        "component_type": "design",
        "pricing_basis": "fixed",
        "unit": "",
        "rate_amount": "50",
        "is_customer_visible": True,
        "internal_notes": "staff-only synthetic note",
        "sort_order": 2,
    }
    created = creator_client.post(COMPONENTS, payload, format="json")
    assert created.status_code == 201, created.content
    body = created.json()
    component_id = body["id"]
    assert body["code"] == "api-comp-1"
    assert Decimal(body["rate_amount"]) == Decimal("50")
    assert body["internal_notes"] == "staff-only synthetic note"
    assert Decimal(body["rate_amount"]) != body["rate_amount"] and isinstance(
        body["rate_amount"], str
    )
    assert AuditLog.objects.filter(
        action="pricing.component.created",
        entity_id=component_id,
        actor_id=creator.id,
    ).exists()

    invalid_payloads = [
        payload | {"code": "comp-float", "rate_amount": 50.5},
        payload | {"code": "comp-bool", "rate_amount": True},
        payload | {"code": "comp-bad-type", "component_type": "invalid"},
        payload | {"code": "comp-bad-basis", "pricing_basis": "invalid"},
        payload | {"code": "comp-other-formula", "formula": str(other_formula.id)},
        payload | {"code": "comp-unknown", "ast_json": {}},
        payload | {"code": "comp-readonly", "id": "00000000-0000-0000-0000-000000000000"},
    ]
    for invalid in invalid_payloads:
        rejected = creator_client.post(COMPONENTS, invalid, format="json")
        assert rejected.status_code == 400, (invalid.get("code"), rejected.content)
    published_lock = creator_client.post(
        COMPONENTS,
        payload | {"version": str(published_version.id), "code": "comp-published-lock"},
        format="json",
    )
    assert published_lock.status_code == 409
    assert published_lock.json()["error"]["code"] == "pricing_version_not_draft"

    viewer = make_pricing_staff("view_pricingcomponent")
    viewer_client = _client_for(viewer)
    assert viewer_client.get(COMPONENTS).status_code == 200
    assert viewer_client.get(f"{COMPONENTS}{component_id}/").status_code == 200
    _assert_denied(viewer_client.delete(f"{COMPONENTS}{component_id}/"))

    changer = make_pricing_staff("change_pricingcomponent")
    changer_client = _client_for(changer)
    updated = changer_client.patch(
        f"{COMPONENTS}{component_id}/",
        {"label": "API component v2", "rate_amount": "60", "internal_notes": "updated"},
        format="json",
    )
    assert updated.status_code == 200, updated.content
    assert updated.json()["label"] == "API component v2"
    assert Decimal(updated.json()["rate_amount"]) == Decimal("60")
    assert AuditLog.objects.filter(
        action="pricing.component.updated",
        entity_id=component_id,
        actor_id=changer.id,
    ).exists()
    for invalid in (
        {"version": str(draft.id)},
        {"id": component_id},
        {"rate_amount": 60.5},
        {"rate_amount": False},
        {"unknown": "x"},
    ):
        rejected = changer_client.patch(
            f"{COMPONENTS}{component_id}/", invalid, format="json"
        )
        assert rejected.status_code == 400, (invalid, rejected.content)

    published_component = PricingComponent.objects.filter(
        version=published_version
    ).first()
    published_update = changer_client.patch(
        f"{COMPONENTS}{published_component.id}/", {"label": "Nope"}, format="json"
    )
    assert published_update.status_code == 409
    deleter = make_pricing_staff("delete_pricingcomponent")
    deleter_client = _client_for(deleter)
    published_delete = deleter_client.delete(f"{COMPONENTS}{published_component.id}/")
    assert published_delete.status_code == 409

    assert deleter_client.delete(f"{COMPONENTS}{component_id}/").status_code == 204
    assert AuditLog.objects.filter(
        action="pricing.component.deleted",
        entity_id=component_id,
        actor_id=deleter.id,
    ).exists()
    assert not PricingComponent.objects.filter(pk=component_id).exists()


def test_staff_discount_and_surcharge_draft_crud_validation_and_lock():
    product = make_product()
    rule = make_rule(product=product)
    draft = make_version(rule, effective_from=timezone.now() - timedelta(days=1))
    published_version = make_published_catalog()[2]

    discount_creator = make_pricing_staff("add_discountrule")
    discount_client = _client_for(discount_creator)
    discount_payload = {
        "version": str(draft.id),
        "code": "api-discount-1",
        "label": "API synthetic discount",
        "discount_type": "fixed_amount",
        "amount_toman": 10,
        "priority": 1,
        "stacking_behavior": "exclusive",
        "is_active": True,
    }
    created = discount_client.post(DISCOUNTS, discount_payload, format="json")
    assert created.status_code == 201, created.content
    discount_body = created.json()
    discount_id = discount_body["id"]
    assert discount_body["amount_toman"] == 10
    assert AuditLog.objects.filter(
        action="pricing.discount.created",
        entity_id=discount_id,
        actor_id=discount_creator.id,
    ).exists()

    discount_invalid = (
        discount_payload | {"code": "disc-both", "percentage": "10"},
        {k: v for k, v in discount_payload.items() if k != "amount_toman"}
        | {"code": "disc-neither"},
        discount_payload | {"code": "disc-wrong-type", "discount_type": "percentage"},
        discount_payload | {"code": "disc-float", "amount_toman": 10.5},
        discount_payload | {"code": "disc-bool", "amount_toman": True},
        discount_payload
        | {
            "code": "disc-pct-float",
            "discount_type": "percentage",
            "amount_toman": None,
            "percentage": 10.5,
        },
        discount_payload
        | {
            "code": "disc-qty-float",
            "min_quantity": 1.5,
            "max_quantity": 5,
        },
        discount_payload
        | {
            "code": "disc-qty-order",
            "min_quantity": "5",
            "max_quantity": "5",
        },
        discount_payload | {"code": "disc-unknown", "unexpected": "x"},
        discount_payload
        | {"code": "disc-readonly", "id": "00000000-0000-0000-0000-000000000000"},
    )
    for invalid in discount_invalid:
        rejected = discount_client.post(DISCOUNTS, invalid, format="json")
        assert rejected.status_code == 400, (invalid.get("code"), rejected.content)
    published_discount = discount_client.post(
        DISCOUNTS,
        discount_payload | {"version": str(published_version.id), "code": "disc-pub-lock"},
        format="json",
    )
    assert published_discount.status_code == 409
    assert published_discount.json()["error"]["code"] == "pricing_version_not_draft"

    discount_viewer = make_pricing_staff("view_discountrule")
    discount_viewer_client = _client_for(discount_viewer)
    assert discount_viewer_client.get(DISCOUNTS).status_code == 200
    assert discount_viewer_client.get(f"{DISCOUNTS}{discount_id}/").status_code == 200
    _assert_denied(discount_viewer_client.post(DISCOUNTS, discount_payload, format="json"))

    discount_changer = make_pricing_staff("change_discountrule")
    discount_changer_client = _client_for(discount_changer)
    updated = discount_changer_client.patch(
        f"{DISCOUNTS}{discount_id}/",
        {"label": "API synthetic discount v2", "amount_toman": 20},
        format="json",
    )
    assert updated.status_code == 200, updated.content
    assert updated.json()["amount_toman"] == 20
    assert AuditLog.objects.filter(
        action="pricing.discount.updated",
        entity_id=discount_id,
        actor_id=discount_changer.id,
    ).exists()
    for invalid in (
        {"version": str(draft.id)},
        {"id": discount_id},
        {"amount_toman": 20.5},
        {"percentage": "10"},
        {"unknown": "x"},
    ):
        rejected = discount_changer_client.patch(
            f"{DISCOUNTS}{discount_id}/", invalid, format="json"
        )
        assert rejected.status_code == 400, (invalid, rejected.content)

    published_discount_version = make_version(
        make_rule(product=make_product()),
        effective_from=timezone.now() - timedelta(days=1),
    )
    published_discount_row = DiscountRule.objects.create(
        version=published_discount_version,
        code="published-discount-lock",
        label="Published discount lock",
        discount_type="fixed_amount",
        amount_toman=5,
    )
    publish_direct(published_discount_version)
    assert discount_changer_client.patch(
        f"{DISCOUNTS}{published_discount_row.id}/", {"label": "Nope"}, format="json"
    ).status_code == 409
    discount_deleter = make_pricing_staff("delete_discountrule")
    discount_deleter_client = _client_for(discount_deleter)
    assert discount_deleter_client.delete(
        f"{DISCOUNTS}{published_discount_row.id}/"
    ).status_code == 409
    assert discount_deleter_client.delete(f"{DISCOUNTS}{discount_id}/").status_code == 204
    assert AuditLog.objects.filter(
        action="pricing.discount.deleted",
        entity_id=discount_id,
        actor_id=discount_deleter.id,
    ).exists()

    # Surcharge rules mirror the same controls.
    surcharge_creator = make_pricing_staff("add_surchargerule")
    surcharge_client = _client_for(surcharge_creator)
    surcharge_payload = {
        "version": str(draft.id),
        "code": "api-surcharge-1",
        "label": "API synthetic surcharge",
        "surcharge_type": "fixed_amount",
        "amount_toman": 15,
        "priority": 2,
        "stacking_behavior": "stackable",
        "is_active": True,
    }
    surcharge_created = surcharge_client.post(SURCHARGES, surcharge_payload, format="json")
    assert surcharge_created.status_code == 201, surcharge_created.content
    surcharge_id = surcharge_created.json()["id"]
    assert surcharge_created.json()["amount_toman"] == 15
    assert AuditLog.objects.filter(
        action="pricing.surcharge.created",
        entity_id=surcharge_id,
        actor_id=surcharge_creator.id,
    ).exists()
    for invalid in (
        surcharge_payload | {"code": "surch-both", "percentage": "10"},
        {k: v for k, v in surcharge_payload.items() if k != "amount_toman"}
        | {"code": "surch-neither"},
        surcharge_payload | {"code": "surch-wrong-type", "surcharge_type": "percentage"},
        surcharge_payload | {"code": "surch-float", "amount_toman": 15.5},
        surcharge_payload | {"code": "surch-bool", "amount_toman": True},
        surcharge_payload | {"code": "surch-unknown", "unexpected": "x"},
    ):
        rejected = surcharge_client.post(SURCHARGES, invalid, format="json")
        assert rejected.status_code == 400, (invalid.get("code"), rejected.content)
    assert surcharge_client.post(
        SURCHARGES,
        surcharge_payload | {"version": str(published_version.id), "code": "surch-pub-lock"},
        format="json",
    ).status_code == 409

    surcharge_viewer = make_pricing_staff("view_surchargerule")
    surcharge_viewer_client = _client_for(surcharge_viewer)
    assert surcharge_viewer_client.get(SURCHARGES).status_code == 200
    assert surcharge_viewer_client.get(f"{SURCHARGES}{surcharge_id}/").status_code == 200

    surcharge_changer = make_pricing_staff("change_surchargerule")
    surcharge_changer_client = _client_for(surcharge_changer)
    surcharge_updated = surcharge_changer_client.patch(
        f"{SURCHARGES}{surcharge_id}/",
        {"label": "API synthetic surcharge v2", "amount_toman": 25},
        format="json",
    )
    assert surcharge_updated.status_code == 200, surcharge_updated.content
    assert surcharge_updated.json()["amount_toman"] == 25
    assert AuditLog.objects.filter(
        action="pricing.surcharge.updated",
        entity_id=surcharge_id,
        actor_id=surcharge_changer.id,
    ).exists()
    for invalid in (
        {"version": str(draft.id)},
        {"amount_toman": 25.5},
        {"percentage": "10"},
        {"unknown": "x"},
    ):
        rejected = surcharge_changer_client.patch(
            f"{SURCHARGES}{surcharge_id}/", invalid, format="json"
        )
        assert rejected.status_code == 400, (invalid, rejected.content)
    published_surcharge_version = make_version(
        make_rule(product=make_product()),
        effective_from=timezone.now() - timedelta(days=1),
    )
    published_surcharge = SurchargeRule.objects.create(
        version=published_surcharge_version,
        code="published-surcharge-lock",
        label="Published surcharge lock",
        surcharge_type="fixed_amount",
        amount_toman=5,
    )
    publish_direct(published_surcharge_version)
    assert surcharge_changer_client.patch(
        f"{SURCHARGES}{published_surcharge.id}/", {"label": "Nope"}, format="json"
    ).status_code == 409
    surcharge_deleter = make_pricing_staff("delete_surchargerule")
    surcharge_deleter_client = _client_for(surcharge_deleter)
    assert surcharge_deleter_client.delete(
        f"{SURCHARGES}{published_surcharge.id}/"
    ).status_code == 409
    assert surcharge_deleter_client.delete(f"{SURCHARGES}{surcharge_id}/").status_code == 204
    assert AuditLog.objects.filter(
        action="pricing.surcharge.deleted",
        entity_id=surcharge_id,
        actor_id=surcharge_deleter.id,
        entity_type="SurchargeRule",
    ).exists()


def test_staff_condition_draft_crud_validation_and_lock():
    product = make_product()
    rule = make_rule(product=product)
    draft = make_version(rule, effective_from=timezone.now() - timedelta(days=1))
    other_draft = make_version(
        rule, version_number=2, effective_from=timezone.now() + timedelta(days=1)
    )
    component = make_component(
        draft, "cond-comp", pricing_basis="fixed", rate_amount=Decimal("10")
    )
    other_component = make_component(
        other_draft, "cond-other-comp", pricing_basis="fixed", rate_amount=Decimal("10")
    )
    other_discount = DiscountRule.objects.create(
        version=other_draft,
        code="cond-other-discount",
        label="Other discount",
        discount_type="fixed_amount",
        amount_toman=5,
    )
    published_version = make_published_catalog()[2]
    published_component = PricingComponent.objects.filter(
        version=published_version
    ).first()

    creator = make_pricing_staff("add_pricingcondition")
    creator_client = _client_for(creator)
    payload = {
        "version": str(draft.id),
        "component": str(component.id),
        "condition_type": "attribute_comparison",
        "attribute_code": "pages",
        "operator": "greater_than_or_equal",
        "min_value": "1",
        "max_value": "10",
        "sort_order": 1,
    }
    created = creator_client.post(CONDITIONS, payload, format="json")
    assert created.status_code == 201, created.content
    body = created.json()
    condition_id = body["id"]
    assert body["component"] == str(component.id)
    assert Decimal(body["min_value"]) == Decimal("1")
    assert AuditLog.objects.filter(
        action="pricing.condition.created",
        entity_id=condition_id,
        actor_id=creator.id,
    ).exists()

    invalid_payloads = (
        {k: v for k, v in payload.items() if k != "component"},
        payload | {"discount_rule": str(other_discount.id)},
        payload | {"component": str(other_component.id)},
        payload | {"condition_type": "invalid"},
        payload | {"operator": "invalid"},
        payload | {"min_value": "20", "max_value": "10"},
        payload | {"min_value": 1.5},
        payload | {"min_value": True},
        payload | {"value_json": {"nested": [1.5]}},
        payload | {"unknown_field": "x"},
        payload | {"id": "00000000-0000-0000-0000-000000000000"},
    )
    for invalid in invalid_payloads:
        rejected = creator_client.post(CONDITIONS, invalid, format="json")
        assert rejected.status_code == 400, (invalid, rejected.content)
    published_lock = creator_client.post(
        CONDITIONS,
        payload
        | {
            "version": str(published_version.id),
            "component": str(published_component.id),
            "condition_type": "quantity_range",
            "operator": "between",
            "attribute_code": "",
        },
        format="json",
    )
    assert published_lock.status_code == 409
    assert published_lock.json()["error"]["code"] == "pricing_version_not_draft"

    viewer = make_pricing_staff("view_pricingcondition")
    viewer_client = _client_for(viewer)
    assert viewer_client.get(CONDITIONS).status_code == 200
    assert viewer_client.get(f"{CONDITIONS}{condition_id}/").status_code == 200
    _assert_denied(viewer_client.patch(
        f"{CONDITIONS}{condition_id}/", {"sort_order": 2}, format="json"
    ))

    changer = make_pricing_staff("change_pricingcondition")
    changer_client = _client_for(changer)
    updated = changer_client.patch(
        f"{CONDITIONS}{condition_id}/",
        {"min_value": "2", "sort_order": 2},
        format="json",
    )
    assert updated.status_code == 200, updated.content
    assert Decimal(updated.json()["min_value"]) == Decimal("2")
    assert AuditLog.objects.filter(
        action="pricing.condition.updated",
        entity_id=condition_id,
        actor_id=changer.id,
    ).exists()
    for invalid in (
        {"version": str(draft.id)},
        {"min_value": "30", "max_value": "10"},
        {"min_value": 2.5},
        {"id": condition_id},
        {"unknown": "x"},
    ):
        rejected = changer_client.patch(
            f"{CONDITIONS}{condition_id}/", invalid, format="json"
        )
        assert rejected.status_code == 400, (invalid, rejected.content)
    published_condition_version = make_version(
        make_rule(product=make_product()),
        effective_from=timezone.now() - timedelta(days=1),
    )
    published_condition_component = make_component(
        published_condition_version,
        "published-condition-comp",
        pricing_basis="fixed",
        rate_amount=Decimal("1"),
    )
    published_condition = PricingCondition.objects.create(
        version=published_condition_version,
        component=published_condition_component,
        condition_type="quantity_range",
        operator="between",
        min_value=Decimal("1"),
        max_value=Decimal("5"),
    )
    publish_direct(published_condition_version)
    assert changer_client.patch(
        f"{CONDITIONS}{published_condition.id}/",
        {"sort_order": 3},
        format="json",
    ).status_code == 409
    deleter = make_pricing_staff("delete_pricingcondition")
    deleter_client = _client_for(deleter)
    assert deleter_client.delete(f"{CONDITIONS}{published_condition.id}/").status_code == 409
    assert deleter_client.delete(f"{CONDITIONS}{condition_id}/").status_code == 204
    assert AuditLog.objects.filter(
        action="pricing.condition.deleted",
        entity_id=condition_id,
        actor_id=deleter.id,
    ).exists()
    assert not PricingCondition.objects.filter(pk=condition_id).exists()


def test_staff_tier_draft_crud_service_validation_overlap_and_lock():
    product = make_product()
    rule = make_rule(product=product)
    draft = make_version(rule, effective_from=timezone.now() - timedelta(days=1))
    component = make_component(
        draft, "tier-comp", component_type="per_unit", pricing_basis="per_unit"
    )
    published_version = make_published_catalog()[2]
    published_component = PricingComponent.objects.filter(
        version=published_version
    ).first()

    creator = make_pricing_staff("add_pricingtier")
    creator_client = _client_for(creator)
    payload = {
        "component": str(component.id),
        "code": "api-tier-1",
        "min_quantity": 1,
        "max_quantity": 10,
        "unit_rate": "2",
    }
    created = creator_client.post(TIERS, payload, format="json")
    assert created.status_code == 201, created.content
    body = created.json()
    tier_id = body["id"]
    assert body["code"] == "api-tier-1"
    assert body["version_id"] == str(draft.id)
    assert Decimal(body["unit_rate"]) == Decimal("2")
    assert AuditLog.objects.filter(
        action="pricing.tier.created",
        entity_id=tier_id,
        actor_id=creator.id,
    ).exists()

    invalid_payloads = (
        payload | {"code": "tier-float-min", "min_quantity": 1.5},
        payload | {"code": "tier-bool-min", "min_quantity": True},
        payload | {"code": "tier-max-small", "max_quantity": 1},
        payload | {"code": "tier-unit-float", "unit_rate": 2.5},
        payload | {"code": "tier-unit-bool", "unit_rate": False},
        payload | {"code": "tier-percent-high", "percentage_rate": "101"},
        payload | {"code": "tier-missing-component", "component": None},
        payload | {"code": "tier-unknown", "unexpected": "x"},
        payload
        | {
            "code": "tier-readonly-version",
            "version_id": str(draft.id),
        },
    )
    for invalid in invalid_payloads:
        rejected = creator_client.post(TIERS, invalid, format="json")
        assert rejected.status_code == 400, (invalid.get("code"), rejected.content)

    overlap = creator_client.post(
        TIERS,
        payload
        | {
            "code": "api-tier-overlap",
            "min_quantity": 5,
            "max_quantity": 20,
            "unit_rate": "3",
        },
        format="json",
    )
    assert overlap.status_code == 409, overlap.content
    assert overlap.json()["error"]["code"] == "pricing_tier_overlap"
    assert PricingTier.objects.filter(component=component).count() == 1

    published_lock = creator_client.post(
        TIERS,
        payload
        | {
            "component": str(published_component.id),
            "code": "tier-published-lock",
        },
        format="json",
    )
    assert published_lock.status_code == 409
    assert published_lock.json()["error"]["code"] == "pricing_version_not_draft"
    assert not PricingTier.objects.filter(code="tier-published-lock").exists()

    viewer = make_pricing_staff("view_pricingtier")
    viewer_client = _client_for(viewer)
    assert viewer_client.get(TIERS).status_code == 200
    assert viewer_client.get(f"{TIERS}{tier_id}/").status_code == 200
    assert viewer_client.get(f"{TIERS}?component={component.id}").json()["count"] == 1
    _assert_denied(viewer_client.delete(f"{TIERS}{tier_id}/"))

    changer = make_pricing_staff("change_pricingtier")
    changer_client = _client_for(changer)
    updated = changer_client.patch(
        f"{TIERS}{tier_id}/",
        {"unit_rate": "2.5", "max_quantity": 12},
        format="json",
    )
    assert updated.status_code == 200, updated.content
    assert Decimal(updated.json()["unit_rate"]) == Decimal("2.5")
    assert AuditLog.objects.filter(
        action="pricing.tier.updated",
        entity_id=tier_id,
        actor_id=changer.id,
    ).exists()
    for invalid in (
        {"component": str(component.id)},
        {"min_quantity": 2.5},
        {"min_quantity": True},
        {"unit_rate": 2.5},
        {"max_quantity": 1},
        {"id": tier_id},
        {"unknown": "x"},
    ):
        rejected = changer_client.patch(f"{TIERS}{tier_id}/", invalid, format="json")
        assert rejected.status_code == 400, (invalid, rejected.content)

    published_tier_version = make_version(
        make_rule(product=make_product()),
        effective_from=timezone.now() - timedelta(days=1),
    )
    published_tier_component = make_component(
        published_tier_version,
        "published-tier-comp-row",
        component_type="per_unit",
        pricing_basis="per_unit",
    )
    published_tier = PricingTier.objects.create(
        component=published_tier_component,
        code="published-tier-row",
        min_quantity=1,
        max_quantity=5,
        unit_rate=Decimal("1"),
    )
    publish_direct(published_tier_version)
    published_update = changer_client.patch(
        f"{TIERS}{published_tier.id}/", {"unit_rate": "1.5"}, format="json"
    )
    assert published_update.status_code == 409
    assert published_update.json()["error"]["code"] == "pricing_version_not_draft"
    deleter = make_pricing_staff("delete_pricingtier")
    deleter_client = _client_for(deleter)
    published_delete = deleter_client.delete(f"{TIERS}{published_tier.id}/")
    assert published_delete.status_code == 409
    assert published_delete.json()["error"]["code"] == "pricing_version_not_draft"
    assert PricingTier.objects.filter(pk=published_tier.id).exists()

    deleted = deleter_client.delete(f"{TIERS}{tier_id}/")
    assert deleted.status_code == 204
    assert AuditLog.objects.filter(
        action="pricing.tier.deleted",
        entity_id=tier_id,
        actor_id=deleter.id,
    ).exists()
    assert not PricingTier.objects.filter(pk=tier_id).exists()


def test_staff_config_cross_model_permissions_are_not_interchangeable():
    product = make_product()
    rule = make_rule(product=product)
    draft = make_version(rule, effective_from=timezone.now() - timedelta(days=1))
    component = make_component(
        draft, "scope-comp", pricing_basis="fixed", rate_amount=Decimal("10")
    )
    formula = make_formula(draft, "scope-formula", "100")
    tier = {
        "component": str(component.id),
        "code": "scope-tier",
        "min_quantity": 1,
        "max_quantity": 3,
        "unit_rate": "1",
    }
    discount = DiscountRule.objects.create(
        version=draft,
        code="scope-discount",
        label="Scope discount",
        discount_type="fixed_amount",
        amount_toman=5,
    )
    surcharge = SurchargeRule.objects.create(
        version=draft,
        code="scope-surcharge",
        label="Scope surcharge",
        surcharge_type="fixed_amount",
        amount_toman=5,
    )
    condition = PricingCondition.objects.create(
        version=draft,
        component=component,
        condition_type="quantity_range",
        operator="between",
        min_value=Decimal("1"),
        max_value=Decimal("3"),
    )

    # Viewing one model never grants viewing any sibling pricing model.
    resources = [
        ("view_pricingruleversion", f"{VERSIONS}{draft.id}/", [FORMULAS, COMPONENTS, TIERS, DISCOUNTS, SURCHARGES, CONDITIONS]),
        ("view_pricingformula", f"{FORMULAS}{formula.id}/", [VERSIONS, COMPONENTS, TIERS, DISCOUNTS, SURCHARGES, CONDITIONS]),
        ("view_pricingcomponent", f"{COMPONENTS}{component.id}/", [VERSIONS, FORMULAS, TIERS, DISCOUNTS, SURCHARGES, CONDITIONS]),
        ("view_discountrule", f"{DISCOUNTS}{discount.id}/", [VERSIONS, FORMULAS, COMPONENTS, TIERS, SURCHARGES, CONDITIONS]),
        ("view_surchargerule", f"{SURCHARGES}{surcharge.id}/", [VERSIONS, FORMULAS, COMPONENTS, TIERS, DISCOUNTS, CONDITIONS]),
        ("view_pricingcondition", f"{CONDITIONS}{condition.id}/", [VERSIONS, FORMULAS, COMPONENTS, TIERS, DISCOUNTS, SURCHARGES]),
    ]
    for codename, detail_url, forbidden_lists in resources:
        staff = make_pricing_staff(codename)
        client = _client_for(staff)
        assert client.get(detail_url).status_code == 200, codename
        for list_url in forbidden_lists:
            assert client.get(list_url).status_code == 403, (codename, list_url)
    viewer_tier = make_pricing_staff("view_pricingtier")
    tier_viewer_client = _client_for(viewer_tier)
    assert tier_viewer_client.get(TIERS).status_code == 200
    for list_url in (
        VERSIONS,
        FORMULAS,
        COMPONENTS,
        DISCOUNTS,
        SURCHARGES,
        CONDITIONS,
    ):
        assert tier_viewer_client.get(list_url).status_code == 403, list_url
    tier_creator = make_pricing_staff("add_pricingtier")
    assert _client_for(tier_creator).post(
        TIERS,
        tier | {"code": "scope-tier-create"},
        format="json",
    ).status_code == 201
    # Exercise a draft create with exact sibling permission only.
    sibling = make_pricing_staff("add_pricingformula")
    denied_tier = _client_for(sibling).post(
        TIERS,
        tier | {"code": "scope-tier-sibling-denied"},
        format="json",
    )
    assert denied_tier.status_code == 403
    assert not PricingTier.objects.filter(code="scope-tier-sibling-denied").exists()


def test_staff_config_anonymous_and_customer_denied_every_endpoint(api_client):
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(rule, effective_from=timezone.now() - timedelta(days=1))
    formula = make_formula(version, "anon-formula", "100")
    component = make_component(
        version, "anon-component", pricing_basis="fixed", rate_amount=Decimal("10")
    )
    tier = PricingTier.objects.create(
        component=component,
        code="anon-tier",
        min_quantity=1,
        max_quantity=5,
        unit_rate=Decimal("1"),
    )
    discount = DiscountRule.objects.create(
        version=version,
        code="anon-discount",
        label="Anon discount",
        discount_type="fixed_amount",
        amount_toman=5,
    )
    surcharge = SurchargeRule.objects.create(
        version=version,
        code="anon-surcharge",
        label="Anon surcharge",
        surcharge_type="fixed_amount",
        amount_toman=5,
    )
    condition = PricingCondition.objects.create(
        version=version,
        component=component,
        condition_type="quantity_range",
        operator="between",
        min_value=Decimal("1"),
        max_value=Decimal("5"),
    )
    service_code = make_service_code(code="anon-service")
    endpoints = [
        (SERVICE_CODES, f"{SERVICE_CODES}{service_code.id}/"),
        (RULES, f"{RULES}{rule.id}/"),
        (VERSIONS, f"{VERSIONS}{version.id}/"),
        (FORMULAS, f"{FORMULAS}{formula.id}/"),
        (COMPONENTS, f"{COMPONENTS}{component.id}/"),
        (TIERS, f"{TIERS}{tier.id}/"),
        (DISCOUNTS, f"{DISCOUNTS}{discount.id}/"),
        (SURCHARGES, f"{SURCHARGES}{surcharge.id}/"),
        (CONDITIONS, f"{CONDITIONS}{condition.id}/"),
    ]

    for list_url, detail_url in endpoints:
        assert api_client.get(list_url).status_code == 401
        assert api_client.post(list_url, {}, format="json").status_code == 401
        assert api_client.get(detail_url).status_code == 401
        assert api_client.patch(detail_url, {}, format="json").status_code == 401
        if list_url != VERSIONS:
            assert api_client.delete(detail_url).status_code == 401

    assert api_client.post(
        f"{VERSIONS}{version.id}/publish/", {}, format="json"
    ).status_code == 401
    assert api_client.post(
        f"{VERSIONS}{version.id}/retire/", {}, format="json"
    ).status_code == 401

    # A non-staff user holding every pricing permission still fails staff gate.
    customer = make_customer()
    from tests.pricing_api_helpers import grant_all_pricing_permissions

    grant_all_pricing_permissions(customer.user)
    authenticate(api_client, customer.user)
    for list_url, detail_url in endpoints:
        assert api_client.get(list_url).status_code == 403
        assert api_client.post(list_url, {}, format="json").status_code == 403
        assert api_client.get(detail_url).status_code == 403
        assert api_client.patch(detail_url, {}, format="json").status_code == 403
        if list_url != VERSIONS:
            assert api_client.delete(detail_url).status_code == 403
    assert api_client.post(
        f"{VERSIONS}{version.id}/publish/", {}, format="json"
    ).status_code == 403
    assert api_client.post(
        f"{VERSIONS}{version.id}/retire/", {}, format="json"
    ).status_code == 403
