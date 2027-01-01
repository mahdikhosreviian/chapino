"""Transactional pricing services: publication, tiers, quotes and overrides.

Every state-changing service runs in one ``transaction.atomic`` block. Shared
lock ordering is documented per service and enforced with transaction-scoped
PostgreSQL advisory locks:

* publish: publish scope -> component tier scopes (sorted) -> version row
* tier edit: tier scope -> version row -> component row -> tier row
* quote create/accept/override: idempotency scope -> quote row (when needed)
* quote request issue/reject: request idempotency -> request row ->
  nested quote idempotency

No external I/O, signal hooks or best-effort audit writes occur in these
transactions. Audit and idempotency rows commit or roll back with the action.
"""

from __future__ import annotations

import copy
import hmac
import re
import uuid
from collections.abc import Mapping
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import DatabaseError, transaction
from django.db.models import Max

from apps.audit.services import record_audit
from apps.pricing.artwork import stage_artwork
from apps.pricing.calculation import (
    CalculatedAdjustment,
    QuoteItemInput,
    calculate_quote,
    verify_quote_integrity,
)
from apps.pricing.constants import (
    CURRENCY_TOMAN,
    DEFAULT_QUOTE_VALIDITY_HOURS,
    IDEMPOTENCY_OPERATION_QUOTE_ACCEPT,
    IDEMPOTENCY_OPERATION_QUOTE_CREATE,
    IDEMPOTENCY_OPERATION_QUOTE_OVERRIDE,
    IDEMPOTENCY_OPERATION_QUOTE_REQUEST_ISSUE,
    IDEMPOTENCY_OPERATION_QUOTE_REQUEST_REJECT,
    IDEMPOTENCY_OPERATION_QUOTE_REQUEST_SUBMIT,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_OVERRIDE_REASON_LENGTH,
    MAX_QUANTITY_INTEGER,
    MAX_REQUEST_ID_LENGTH,
    MIN_IDEMPOTENCY_KEY_LENGTH,
)
from apps.pricing.errors import (
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidPricingInput,
    OverrideBelowMinimum,
    OverridePermissionDenied,
    OverrideReasonRequired,
    OverrideSnapshotMismatch,
    PricingInputMismatch,
    PricingPermissionDenied,
    PricingVersionNotDraft,
    PricingVersionNotPublished,
    PricingVersionNotPublishable,
    PricingWindowOverlap,
    QuoteExpired,
    QuoteIntegrityError,
    QuoteNotAcceptable,
    QuoteOwnershipError,
    TierOverlapError,
    TierValidationError,
)
from apps.pricing.inputs import (
    attribute_schema_fingerprint,
    normalize_attribute_schema,
    normalize_attribute_value,
)
from apps.pricing.locking import (
    acquire_transaction_lock,
    database_now,
    publish_scope_for_rule,
    tier_scope_for_component,
)
from apps.pricing.models import (
    AdjustmentKind,
    PriceAdjustment,
    PriceQuote,
    PriceQuoteItem,
    PriceQuoteItemRuleVersion,
    PriceQuoteRequest,
    PricingComponent,
    PricingIdempotencyRecord,
    PricingRule,
    PricingRuleVersion,
    PricingTier,
    QuoteRequestStatus,
    QuoteStatus,
    RuleVersionStatus,
)
from apps.pricing.money import canonical_decimal_string, parse_decimal
from apps.pricing.snapshots import hash_payload
from apps.pricing.validation import (
    attribute_map_for_product,
    formula_allowed_variables,
    validate_tier_set,
    validate_version_for_publication,
)

_IDEMPOTENCY_KEY_RE = re.compile(
    rf"^[A-Za-z0-9][A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH - 1},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH - 1}}}$"
)
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_DEFAULT_VALIDITY = timedelta(hours=DEFAULT_QUOTE_VALIDITY_HOURS)
_TIER_EDIT_FIELDS = frozenset(
    {"code", "min_quantity", "max_quantity", "unit_rate", "percentage_rate", "formula"}
)

PUBLISH_PERMISSION = "pricing.publish_pricingruleversion"
RETIRE_PERMISSION = "pricing.retire_pricingruleversion"
OVERRIDE_PERMISSION = "pricing.manual_override_pricequote"
CHANGE_QUOTE_PERMISSION = "pricing.change_pricequote"
REVIEW_REQUEST_PERMISSION = "pricing.change_pricequoterequest"


def _require_active_actor(actor):
    if actor is None or not getattr(actor, "pk", None):
        raise PricingPermissionDenied("A saved authenticated actor is required.")
    if not getattr(actor, "is_active", False):
        raise PricingPermissionDenied("The acting user is inactive.")
    return actor


def _require_staff(actor):
    _require_active_actor(actor)
    if not getattr(actor, "is_staff", False):
        raise PricingPermissionDenied("A staff actor is required.")
    return actor


def _require_permission(actor, permission: str):
    _require_staff(actor)
    if not actor.has_perm(permission):
        raise PricingPermissionDenied(f"Missing permission: {permission}")
    return actor


def _clean_request_id(request_id: str) -> str:
    if request_id is None:
        return ""
    if not isinstance(request_id, str):
        raise InvalidPricingInput("request_id must be a string.")
    request_id = request_id.strip()
    if len(request_id) > MAX_REQUEST_ID_LENGTH:
        raise InvalidPricingInput("request_id is too long.")
    return request_id


def _validate_idempotency_key(key: str) -> str:
    if not isinstance(key, str) or not _IDEMPOTENCY_KEY_RE.fullmatch(key):
        raise InvalidIdempotencyKey(
            "Idempotency keys must be 8-128 URL-safe characters."
        )
    return key


def _actor_scope(actor) -> str:
    return f"user:{actor.pk}"


def _lock_idempotency(actor_scope: str, operation: str, key: str) -> None:
    acquire_transaction_lock(
        f"pricing:idempotency:{actor_scope}:{operation}:{key}"
    )


def _existing_idempotency(
    *, actor_scope: str, operation: str, key: str, request_hash: str
):
    record = PricingIdempotencyRecord.objects.filter(
        actor_scope=actor_scope,
        operation=operation,
        idempotency_key=key,
    ).first()
    if record is None:
        return None
    if not hmac.compare_digest(record.request_hash, request_hash):
        raise IdempotencyConflict(
            "The idempotency key was reused with a different request."
        )
    return record


def _record_idempotency(
    *,
    actor,
    actor_scope: str,
    operation: str,
    key: str,
    request_hash: str,
    result_type: str,
    result_id,
    response_hash: str,
):
    return PricingIdempotencyRecord.objects.create(
        actor=actor,
        actor_scope=actor_scope,
        operation=operation,
        idempotency_key=key,
        request_hash=request_hash,
        result_type=result_type,
        result_id=str(result_id),
        response_hash=response_hash,
    )


def _quote_result(record):
    if record.result_type != "PriceQuote":
        raise QuoteIntegrityError("The idempotency record points to the wrong type.")
    try:
        quote = PriceQuote.objects.get(pk=record.result_id)
    except (PriceQuote.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise QuoteIntegrityError(
            "The idempotent pricing result no longer exists."
        ) from exc
    verify_quote_integrity(quote)
    return quote


def _quote_request_result(record):
    if record.result_type != "PriceQuoteRequest":
        raise QuoteIntegrityError("The idempotency record points to the wrong type.")
    try:
        return PriceQuoteRequest.objects.get(pk=record.result_id)
    except (PriceQuoteRequest.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise QuoteIntegrityError(
            "The idempotent quote-request result no longer exists."
        ) from exc


def _quote_response_payload(quote) -> dict:
    return {
        "id": str(quote.id),
        "quote_number": quote.quote_number,
        "status": quote.status,
        "snapshot_hash": quote.snapshot_hash,
        "grand_total_toman": quote.grand_total_toman,
    }


def _item_request_payload(item: QuoteItemInput) -> dict:
    return {
        "product_id": str(item.product.pk) if item.product is not None else None,
        "service_code_id": (
            str(item.service_code.pk) if item.service_code is not None else None
        ),
        "quantity": canonical_decimal_string(
            parse_decimal(item.quantity, field="quantity")
        ),
        "attributes": dict(item.attributes),
        "selected_production_method_id": (
            str(item.selected_production_method.pk)
            if item.selected_production_method is not None
            else None
        ),
    }


def _quote_number_for(quote_id) -> str:
    return f"Q-{quote_id.hex.upper()}"


def _audit_value(field: str, value):
    if field in {"effective_from", "effective_to"} and value is not None:
        return value.isoformat()
    return value


def _persist_quote(calculated, *, quote_id, actor, request_id: str) -> PriceQuote:
    snapshot_hash = hash_payload(calculated.snapshot)
    quote = PriceQuote.objects.create(
        id=quote_id,
        quote_number=calculated.snapshot["quote"]["quote_number"],
        customer=calculated.customer,
        customer_group=calculated.customer_group,
        status=QuoteStatus.ISSUED,
        valid_from=calculated.valid_from,
        valid_until=calculated.valid_until,
        currency=calculated.currency,
        subtotal_toman=calculated.subtotal_toman,
        adjustments_total_toman=calculated.adjustments_total_toman,
        grand_total_toman=calculated.grand_total_toman,
        pricing_policy_version=calculated.pricing_policy_version,
        rounding_policy=calculated.rounding_policy,
        snapshot=calculated.snapshot,
        snapshot_hash=snapshot_hash,
        created_by=actor,
        request_id=request_id,
    )
    items_by_line = {}
    for line in calculated.lines:
        item = PriceQuoteItem.objects.create(
            quote=quote,
            line_number=line.line_number,
            item_kind=line.item_kind,
            product=line.product,
            service_code=line.service_code,
            quantity=line.quantity,
            selected_production_method=line.selected_production_method,
            attribute_values=line.attribute_values,
            attribute_schema_snapshot=line.attribute_schema_snapshot,
            input_snapshot={
                "quantity": canonical_decimal_string(line.quantity),
                "attributes": dict(line.attribute_values),
                "selected_production_method_id": (
                    str(line.selected_production_method.id)
                    if line.selected_production_method is not None
                    else None
                ),
            },
            rate_formula_snapshot=line.rate_formula_snapshot,
            internal_breakdown=line.internal_breakdown,
            customer_visible_breakdown=line.customer_visible_breakdown,
            line_total_toman=line.line_total_toman,
            currency=CURRENCY_TOMAN,
        )
        items_by_line[line.line_number] = item
        PriceQuoteItemRuleVersion.objects.create(
            quote_item=item,
            rule_version=line.version,
        )
        for adjustment in line.adjustments:
            _create_adjustment(
                quote=quote,
                item=item,
                adjustment=adjustment,
            )
    verify_quote_integrity(quote)
    return quote


def _create_adjustment(*, quote, item, adjustment: CalculatedAdjustment, **overrides):
    fields = {
        "quote": quote,
        "item": item,
        "kind": adjustment.kind,
        "source_reference": adjustment.source_reference,
        "label": adjustment.label,
        "snapshot": adjustment.snapshot,
        "amount_toman": adjustment.amount_toman,
        "sequence": adjustment.sequence,
    }
    fields.update(overrides)
    return PriceAdjustment.objects.create(**fields)


# ---------------------------------------------------------------------------
# Publication and draft lifecycle
# ---------------------------------------------------------------------------


def create_draft_version(rule: PricingRule, *, actor, request_id="", **data) -> PricingRuleVersion:
    """Create the next draft revision under a rule-scoped advisory lock."""

    actor = _require_staff(actor)
    request_id = _clean_request_id(request_id)
    if rule is None or not getattr(rule, "pk", None):
        raise InvalidPricingInput("A saved pricing rule is required.")
    if "status" in data:
        raise InvalidPricingInput("Draft status cannot be supplied by the caller.")
    for forbidden in ("rule", "version_number", "published_by", "published_at", "retired_by", "retired_at"):
        if forbidden in data:
            raise InvalidPricingInput(
                f"{forbidden} cannot be supplied when creating a draft."
            )
    cleaned = dict(data)
    with transaction.atomic():
        acquire_transaction_lock(f"pricing:rule:{rule.pk}:versions")
        locked_rule = PricingRule.objects.select_for_update().get(pk=rule.pk)
        current_max = (
            PricingRuleVersion.objects.filter(rule=locked_rule).aggregate(
                value=Max("version_number")
            )["value"]
            or 0
        )
        version = PricingRuleVersion(
            rule=locked_rule,
            version_number=current_max + 1,
            status=RuleVersionStatus.DRAFT,
            created_by=actor,
            **cleaned,
        )
        try:
            with transaction.atomic():
                version.save()
        except DatabaseError as exc:
            raise PricingVersionNotPublishable(
                "The draft pricing version could not be created."
            ) from exc
        record_audit(
            action="pricing.version.created",
            entity_type="PricingRuleVersion",
            entity_id=str(version.id),
            actor=actor,
            request_id=request_id,
            after={
                "rule_id": str(locked_rule.id),
                "version_number": version.version_number,
                "effective_from": version.effective_from.isoformat(),
            },
        )
        return version


def _tier_component_ids(version_id) -> list:
    return list(
        PricingComponent.objects.filter(version_id=version_id).values_list(
            "id", flat=True
        )
    )


_VERSION_EDIT_FIELDS = frozenset(
    {
        "effective_from",
        "effective_to",
        "base_price_toman",
        "minimum_quantity",
        "minimum_charge_toman",
        "change_summary",
    }
)


def update_draft_version(version, *, actor, data, request_id=""):
    """Edit only the mutable fields of one draft version under its rule lock."""

    actor = _require_staff(actor)
    request_id = _clean_request_id(request_id)
    if version is None or not getattr(version, "pk", None):
        raise InvalidPricingInput("A saved pricing version is required.")
    cleaned = dict(data)
    unknown = sorted(set(cleaned) - _VERSION_EDIT_FIELDS)
    if unknown:
        raise InvalidPricingInput(
            "Unsupported pricing-version fields: " + ", ".join(unknown[:5])
        )
    with transaction.atomic():
        acquire_transaction_lock(f"pricing:rule:{version.rule_id}:versions")
        locked = PricingRuleVersion.objects.select_for_update().get(pk=version.pk)
        if locked.status != RuleVersionStatus.DRAFT:
            raise PricingVersionNotDraft(
                "Only draft pricing versions can be edited."
            )
        before = {
            field: _audit_value(field, getattr(locked, field))
            for field in sorted(cleaned)
        }
        for field, value in cleaned.items():
            setattr(locked, field, value)
        try:
            with transaction.atomic():
                locked.save(update_fields=[*cleaned, "updated_at"])
        except DatabaseError as exc:
            raise PricingVersionNotPublishable(
                "The draft pricing version could not be updated."
            ) from exc
        record_audit(
            action="pricing.version.updated",
            entity_type="PricingRuleVersion",
            entity_id=str(locked.id),
            actor=actor,
            request_id=request_id,
            before=before,
            after={
                field: _audit_value(field, getattr(locked, field))
                for field in sorted(cleaned)
            },
        )
        return locked


def publish_version(version_id, *, actor, request_id="", reason=""):
    """Validate and publish one draft under a publish-scope advisory lock."""

    actor = _require_permission(actor, PUBLISH_PERMISSION)
    request_id = _clean_request_id(request_id)
    try:
        preloaded = PricingRuleVersion.objects.select_related("rule").get(
            pk=version_id
        )
    except PricingRuleVersion.DoesNotExist as exc:
        raise PricingVersionNotPublishable("The pricing version does not exist.") from exc
    scope = publish_scope_for_rule(preloaded.rule)

    with transaction.atomic():
        acquire_transaction_lock(scope)
        for component_id in sorted(
            _tier_component_ids(preloaded.id), key=lambda value: str(value)
        ):
            acquire_transaction_lock(tier_scope_for_component(component_id))
        version = (
            PricingRuleVersion.objects.select_for_update(of=("self",))
            .select_related(
                "rule",
                "rule__product",
                "rule__service_code",
                "rule__customer_group",
            )
            .get(pk=version_id)
        )
        if version.status != RuleVersionStatus.DRAFT:
            raise PricingVersionNotDraft("Only draft versions can be published.")
        validate_version_for_publication(version)
        previous = {"status": version.status}
        version.status = RuleVersionStatus.PUBLISHED
        version.published_by = actor
        version.published_at = database_now()
        try:
            with transaction.atomic():
                version.save(
                    update_fields=[
                        "status",
                        "published_by",
                        "published_at",
                        "attribute_schema_fingerprints",
                        "updated_at",
                    ]
                )
        except DatabaseError as exc:
            message = str(exc).lower()
            if "overlap" in message:
                raise PricingWindowOverlap(
                    "Another published version overlaps this effective window."
                ) from exc
            raise PricingVersionNotPublishable(
                "The pricing version could not be published."
            ) from exc
        record_audit(
            action="pricing.version.published",
            entity_type="PricingRuleVersion",
            entity_id=str(version.id),
            actor=actor,
            reason=reason,
            request_id=request_id,
            before=previous,
            after={
                "status": version.status,
                "published_at": version.published_at.isoformat(),
                "version_number": version.version_number,
            },
        )
        return version


def retire_version(version_id, *, actor, request_id="", reason=""):
    """Retire a published version; content remains frozen and auditable."""

    actor = _require_permission(actor, RETIRE_PERMISSION)
    request_id = _clean_request_id(request_id)
    try:
        preloaded = PricingRuleVersion.objects.select_related("rule").get(
            pk=version_id
        )
    except PricingRuleVersion.DoesNotExist as exc:
        raise PricingVersionNotPublishable("The pricing version does not exist.") from exc
    scope = publish_scope_for_rule(preloaded.rule)

    with transaction.atomic():
        acquire_transaction_lock(scope)
        version = PricingRuleVersion.objects.select_for_update().get(pk=version_id)
        if version.status != RuleVersionStatus.PUBLISHED:
            raise PricingVersionNotPublished(
                "Only published versions can be retired."
            )
        version.status = RuleVersionStatus.RETIRED
        version.retired_by = actor
        version.retired_at = database_now()
        try:
            with transaction.atomic():
                version.save(
                    update_fields=[
                        "status",
                        "retired_by",
                        "retired_at",
                        "updated_at",
                    ]
                )
        except DatabaseError as exc:
            raise PricingVersionNotPublished(
                "The pricing version could not be retired."
            ) from exc
        record_audit(
            action="pricing.version.retired",
            entity_type="PricingRuleVersion",
            entity_id=str(version.id),
            actor=actor,
            reason=reason,
            request_id=request_id,
            before={"status": RuleVersionStatus.PUBLISHED},
            after={
                "status": version.status,
                "retired_at": version.retired_at.isoformat(),
            },
        )
        return version


# ---------------------------------------------------------------------------
# Tier mutations
# ---------------------------------------------------------------------------


def _lock_component_for_edit(component_id):
    version_id = (
        PricingComponent.objects.filter(pk=component_id)
        .values_list("version_id", flat=True)
        .first()
    )
    if version_id is None:
        raise TierValidationError("The pricing component does not exist.")
    acquire_transaction_lock(tier_scope_for_component(component_id))
    version = (
        PricingRuleVersion.objects.select_for_update(of=("self",))
        .select_related("rule", "rule__product")
        .get(pk=version_id)
    )
    if version.status != RuleVersionStatus.DRAFT:
        raise PricingVersionNotDraft(
            "Tiers can only be edited on draft pricing versions."
        )
    component = PricingComponent.objects.select_for_update().get(pk=component_id)
    return version, component


def _validate_current_tiers(version, component) -> None:
    product = version.rule.product
    attribute_map = attribute_map_for_product(product)
    allowed_variables = formula_allowed_variables(
        version, product=product, attribute_map=attribute_map
    )
    validate_tier_set(
        component,
        tiers=component.tiers.select_related("formula").all(),
        allowed_variables=allowed_variables,
        require_complete=False,
    )


def _save_tier(tier: PricingTier) -> None:
    try:
        with transaction.atomic():
            tier.save()
    except DatabaseError as exc:
        message = str(exc).lower()
        if "overlap" in message:
            raise TierOverlapError(
                "Pricing tier ranges must not overlap within a component."
            ) from exc
        raise TierValidationError("The pricing tier could not be saved.") from exc


def create_tier(*, component, data, actor, request_id=""):
    actor = _require_staff(actor)
    request_id = _clean_request_id(request_id)
    cleaned = dict(data)
    if "component" in cleaned:
        raise InvalidPricingInput("The tier component cannot be changed by the caller.")
    unknown = sorted(set(cleaned) - _TIER_EDIT_FIELDS)
    if unknown:
        raise InvalidPricingInput(
            "Unsupported tier fields: " + ", ".join(unknown[:5])
        )
    with transaction.atomic():
        version, locked_component = _lock_component_for_edit(component.pk)
        tier = PricingTier(component=locked_component, **cleaned)
        _save_tier(tier)
        _validate_current_tiers(version, locked_component)
        record_audit(
            action="pricing.tier.created",
            entity_type="PricingTier",
            entity_id=str(tier.id),
            actor=actor,
            request_id=request_id,
            after={
                "component_id": str(locked_component.id),
                "code": tier.code,
                "min_quantity": tier.min_quantity,
                "max_quantity": tier.max_quantity,
            },
        )
        return tier


def update_tier(tier: PricingTier, *, data, actor, request_id=""):
    actor = _require_staff(actor)
    request_id = _clean_request_id(request_id)
    cleaned = dict(data)
    if "component" in cleaned:
        raise InvalidPricingInput("The tier component cannot be changed by the caller.")
    unknown = sorted(set(cleaned) - _TIER_EDIT_FIELDS)
    if unknown:
        raise InvalidPricingInput(
            "Unsupported tier fields: " + ", ".join(unknown[:5])
        )
    with transaction.atomic():
        version, locked_component = _lock_component_for_edit(tier.component_id)
        locked_tier = PricingTier.objects.select_for_update().get(pk=tier.pk)
        if locked_tier.component_id != locked_component.id:
            raise TierValidationError("The tier does not belong to its component.")
        before = {
            "code": locked_tier.code,
            "min_quantity": locked_tier.min_quantity,
            "max_quantity": locked_tier.max_quantity,
        }
        for field, value in cleaned.items():
            setattr(locked_tier, field, value)
        _save_tier(locked_tier)
        _validate_current_tiers(version, locked_component)
        record_audit(
            action="pricing.tier.updated",
            entity_type="PricingTier",
            entity_id=str(locked_tier.id),
            actor=actor,
            request_id=request_id,
            before=before,
            after={
                "code": locked_tier.code,
                "min_quantity": locked_tier.min_quantity,
                "max_quantity": locked_tier.max_quantity,
            },
        )
        return locked_tier


def delete_tier(tier: PricingTier, *, actor, request_id=""):
    actor = _require_staff(actor)
    request_id = _clean_request_id(request_id)
    with transaction.atomic():
        _version, locked_component = _lock_component_for_edit(tier.component_id)
        locked_tier = PricingTier.objects.select_for_update().get(pk=tier.pk)
        if locked_tier.component_id != locked_component.id:
            raise TierValidationError("The tier does not belong to its component.")
        before = {
            "code": locked_tier.code,
            "min_quantity": locked_tier.min_quantity,
            "max_quantity": locked_tier.max_quantity,
        }
        locked_tier.delete()
        record_audit(
            action="pricing.tier.deleted",
            entity_type="PricingTier",
            entity_id=str(tier.pk),
            actor=actor,
            request_id=request_id,
            before=before,
        )


# ---------------------------------------------------------------------------
# Quote issuance, acceptance and override
# ---------------------------------------------------------------------------


def issue_quote(
    *,
    actor,
    customer,
    items,
    idempotency_key,
    valid_until=None,
    valid_for=_DEFAULT_VALIDITY,
    request_id="",
):
    """Calculate and persist an immutable quote exactly once per key."""

    actor = _require_active_actor(actor)
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    item_list = list(items or [])
    if customer is None or not getattr(customer, "pk", None):
        raise InvalidPricingInput("A saved customer is required for a quote.")
    if not item_list:
        raise InvalidPricingInput("A quote must contain at least one item.")
    if any(not isinstance(item, QuoteItemInput) for item in item_list):
        raise InvalidPricingInput("Quote items must be QuoteItemInput values.")
    if not isinstance(valid_for, timedelta) or valid_for <= timedelta(0):
        raise InvalidPricingInput("valid_for must be a positive timedelta.")
    scope = _actor_scope(actor)
    operation = IDEMPOTENCY_OPERATION_QUOTE_CREATE
    request_payload = {
        "customer_id": str(customer.pk),
        "items": [_item_request_payload(item) for item in item_list],
        "valid_until": valid_until.isoformat() if valid_until is not None else None,
        "validity_seconds": int(valid_for.total_seconds()),
        "request_id": request_id,
    }
    request_hash = hash_payload(request_payload)

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _quote_result(existing)

        at = database_now()
        ends_at = valid_until or (at + valid_for)
        quote_id = uuid.uuid4()
        quote_number = _quote_number_for(quote_id)
        calculated = calculate_quote(
            customer=customer,
            items=item_list,
            at=at,
            valid_from=at,
            valid_until=ends_at,
            request_id=request_id,
            quote_number=quote_number,
        )
        snapshot_hash = hash_payload(calculated.snapshot)
        response_hash = hash_payload(
            {
                "id": str(quote_id),
                "quote_number": quote_number,
                "status": QuoteStatus.ISSUED,
                "snapshot_hash": snapshot_hash,
                "grand_total_toman": calculated.grand_total_toman,
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PriceQuote",
            result_id=quote_id,
            response_hash=response_hash,
        )
        quote = _persist_quote(
            calculated, quote_id=quote_id, actor=actor, request_id=request_id
        )
        record_audit(
            action="pricing.quote.issued",
            entity_type="PriceQuote",
            entity_id=str(quote.id),
            actor=actor,
            request_id=request_id,
            after={
                "quote_number": quote.quote_number,
                "grand_total_toman": quote.grand_total_toman,
                "snapshot_hash": quote.snapshot_hash,
                "valid_until": quote.valid_until.isoformat(),
            },
        )
        from apps.notifications.services import safe_dispatch_event

        quote_customer = quote.customer
        customer_name = (
            quote_customer.company_name
            or quote_customer.user.get_full_name()
            or quote_customer.user.username
        )[:1000]
        safe_dispatch_event(
            recipient=quote_customer.user,
            event_type="quote_sent",
            context={
                "quote_number": quote.quote_number,
                "customer_name": customer_name,
                "total_toman": int(quote.grand_total_toman),
                "valid_until": quote.valid_until.isoformat(),
            },
            idempotency_key=f"quote-sent:{quote.id}",
            customer=quote_customer,
            source_type="PriceQuote",
            source_id=str(quote.id),
            request_id=request_id,
            actor=actor,
        )
        return quote


def _require_quote_actor(actor, quote) -> None:
    _require_active_actor(actor)
    if actor.pk == quote.customer.user_id:
        return
    if getattr(actor, "is_staff", False) and actor.has_perm(CHANGE_QUOTE_PERMISSION):
        return
    raise QuoteOwnershipError("This quote does not belong to the acting user.")


def accept_quote(quote_id, *, actor, idempotency_key, request_id=""):
    """Accept an issued, unexpired quote once; replay returns the resource."""

    actor = _require_active_actor(actor)
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    scope = _actor_scope(actor)
    operation = IDEMPOTENCY_OPERATION_QUOTE_ACCEPT
    request_payload = {
        "quote_id": str(quote_id),
        "actor_id": str(actor.pk),
        "request_id": request_id,
    }
    request_hash = hash_payload(request_payload)

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _quote_result(existing)

        try:
            quote = (
                PriceQuote.objects.select_for_update()
                .select_related("customer__user")
                .get(pk=quote_id)
            )
        except PriceQuote.DoesNotExist as exc:
            raise QuoteNotAcceptable("The quote does not exist.") from exc
        _require_quote_actor(actor, quote)
        if quote.status != QuoteStatus.ISSUED:
            raise QuoteNotAcceptable(
                "Only issued quotes can be accepted."
            )
        now = database_now()
        if now >= quote.valid_until:
            raise QuoteExpired("The quote validity window has ended.")
        response_hash = hash_payload(
            {
                "id": str(quote.id),
                "status": QuoteStatus.ACCEPTED,
                "accepted_at": now.isoformat(),
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PriceQuote",
            result_id=quote.id,
            response_hash=response_hash,
        )
        quote.status = QuoteStatus.ACCEPTED
        quote.accepted_by = actor
        quote.accepted_at = now
        quote.save(
            update_fields=["status", "accepted_by", "accepted_at", "updated_at"]
        )
        record_audit(
            action="pricing.quote.accepted",
            entity_type="PriceQuote",
            entity_id=str(quote.id),
            actor=actor,
            request_id=request_id,
            before={"status": QuoteStatus.ISSUED},
            after={
                "status": quote.status,
                "accepted_at": quote.accepted_at.isoformat(),
                "grand_total_toman": quote.grand_total_toman,
            },
        )
        return quote


def override_quote(
    quote_id,
    *,
    actor,
    new_grand_total_toman,
    reason,
    expected_snapshot_hash,
    idempotency_key,
    request_id="",
):
    """Create a superseding quote revision with an audited manual override."""

    actor = _require_permission(actor, OVERRIDE_PERMISSION)
    request_id = _clean_request_id(request_id)
    if not request_id:
        raise InvalidPricingInput(
            "A request_id is required for an auditable manual override."
        )
    key = _validate_idempotency_key(idempotency_key)
    if not isinstance(reason, str) or not reason.strip():
        raise OverrideReasonRequired("A non-blank override reason is required.")
    reason = reason.strip()
    if len(reason) > MAX_OVERRIDE_REASON_LENGTH:
        raise OverrideReasonRequired("The override reason is too long.")
    if isinstance(new_grand_total_toman, bool) or not isinstance(
        new_grand_total_toman, int
    ):
        raise InvalidPricingInput("The override total must be an integer Toman value.")
    if new_grand_total_toman < 0:
        raise InvalidPricingInput("The override total cannot be negative.")
    if not isinstance(expected_snapshot_hash, str) or not _HASH_RE.fullmatch(
        expected_snapshot_hash
    ):
        raise OverrideSnapshotMismatch(
            "A valid expected quote snapshot hash is required."
        )

    scope = _actor_scope(actor)
    operation = IDEMPOTENCY_OPERATION_QUOTE_OVERRIDE
    request_payload = {
        "quote_id": str(quote_id),
        "new_grand_total_toman": new_grand_total_toman,
        "reason": reason,
        "expected_snapshot_hash": expected_snapshot_hash,
        "actor_id": str(actor.pk),
        "request_id": request_id,
    }
    request_hash = hash_payload(request_payload)

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _quote_result(existing)

        try:
            source = (
                PriceQuote.objects.select_for_update(of=("self",))
                .select_related("customer", "customer_group")
                .get(pk=quote_id)
            )
        except PriceQuote.DoesNotExist as exc:
            raise QuoteNotAcceptable("The quote does not exist.") from exc
        verify_quote_integrity(source)
        if not hmac.compare_digest(source.snapshot_hash, expected_snapshot_hash):
            raise OverrideSnapshotMismatch(
                "The quote changed since the override was prepared."
            )
        if source.status != QuoteStatus.ISSUED:
            raise QuoteNotAcceptable(
                "Only issued quotes can be overridden."
            )
        now = database_now()
        if now >= source.valid_until:
            raise QuoteExpired("The quote validity window has ended.")
        minimum_floor = source.snapshot["quote"]["minimum_floor_toman"]
        if new_grand_total_toman < minimum_floor:
            raise OverrideBelowMinimum(
                "A manual override cannot go below the configured minimum."
            )
        if new_grand_total_toman == source.grand_total_toman:
            raise InvalidPricingInput("The override must change the quote total.")

        delta = new_grand_total_toman - source.grand_total_toman
        new_adjustments_total = source.adjustments_total_toman + delta
        if source.subtotal_toman + new_adjustments_total != new_grand_total_toman:
            raise QuoteIntegrityError("The override total invariant cannot be met.")
        new_id = uuid.uuid4()
        new_number = _quote_number_for(new_id)
        source_items = list(source.items.order_by("line_number"))
        source_adjustments = list(source.adjustments.order_by("sequence"))
        next_sequence = (
            max((item.sequence for item in source_adjustments), default=0) + 1
        )
        snapshot = copy.deepcopy(source.snapshot)
        header = snapshot["quote"]
        header.update(
            {
                "quote_number": new_number,
                "subtotal_toman": source.subtotal_toman,
                "adjustments_total_toman": new_adjustments_total,
                "grand_total_toman": new_grand_total_toman,
                "effective_at": now.isoformat(),
                "valid_from": source.valid_from.isoformat(),
                "valid_until": source.valid_until.isoformat(),
                "minimum_floor_toman": minimum_floor,
            }
        )
        snapshot["override"] = {
            "supersedes_quote_id": str(source.id),
            "source_snapshot_hash": expected_snapshot_hash,
            "before_total_toman": source.grand_total_toman,
            "after_total_toman": new_grand_total_toman,
            "reason": reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
            "overridden_at": now.isoformat(),
        }
        override_adjustment = CalculatedAdjustment(
            kind=AdjustmentKind.MANUAL_OVERRIDE,
            source_reference="manual_override",
            label="Manual override",
            amount_toman=delta,
            sequence=next_sequence,
            snapshot={
                "kind": AdjustmentKind.MANUAL_OVERRIDE,
                "supersedes_quote_id": str(source.id),
                "source_snapshot_hash": expected_snapshot_hash,
                "before_total_toman": source.grand_total_toman,
                "after_total_toman": new_grand_total_toman,
                "actor_id": str(actor.pk),
                "request_id": request_id,
            },
        )
        snapshot["adjustments"].append(
            {
                "line_number": None,
                "kind": override_adjustment.kind,
                "source_reference": override_adjustment.source_reference,
                "label": override_adjustment.label,
                "amount_toman": override_adjustment.amount_toman,
                "sequence": override_adjustment.sequence,
                "snapshot": override_adjustment.snapshot,
            }
        )
        snapshot_hash = hash_payload(snapshot)
        response_hash = hash_payload(
            {
                "id": str(new_id),
                "status": QuoteStatus.ISSUED,
                "snapshot_hash": snapshot_hash,
                "grand_total_toman": new_grand_total_toman,
            }
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PriceQuote",
            result_id=new_id,
            response_hash=response_hash,
        )

        new_quote = PriceQuote.objects.create(
            id=new_id,
            quote_number=new_number,
            customer=source.customer,
            customer_group=source.customer_group,
            status=QuoteStatus.ISSUED,
            valid_from=source.valid_from,
            valid_until=source.valid_until,
            currency=source.currency,
            subtotal_toman=source.subtotal_toman,
            adjustments_total_toman=new_adjustments_total,
            grand_total_toman=new_grand_total_toman,
            pricing_policy_version=source.pricing_policy_version,
            rounding_policy=source.rounding_policy,
            snapshot=snapshot,
            snapshot_hash=snapshot_hash,
            supersedes=source,
            created_by=actor,
            request_id=request_id,
        )
        item_map = {}
        for source_item in source_items:
            new_item = PriceQuoteItem.objects.create(
                quote=new_quote,
                line_number=source_item.line_number,
                item_kind=source_item.item_kind,
                product_id=source_item.product_id,
                service_code_id=source_item.service_code_id,
                quantity=source_item.quantity,
                selected_production_method_id=source_item.selected_production_method_id,
                attribute_values=source_item.attribute_values,
                attribute_schema_snapshot=source_item.attribute_schema_snapshot,
                input_snapshot=source_item.input_snapshot,
                rate_formula_snapshot=source_item.rate_formula_snapshot,
                internal_breakdown=source_item.internal_breakdown,
                customer_visible_breakdown=source_item.customer_visible_breakdown,
                line_total_toman=source_item.line_total_toman,
                currency=source_item.currency,
            )
            item_map[source_item.id] = new_item
            for link in PriceQuoteItemRuleVersion.objects.filter(
                quote_item=source_item
            ):
                PriceQuoteItemRuleVersion.objects.create(
                    quote_item=new_item,
                    rule_version_id=link.rule_version_id,
                )
        for source_adjustment in source_adjustments:
            PriceAdjustment.objects.create(
                quote=new_quote,
                item=(
                    item_map[source_adjustment.item_id]
                    if source_adjustment.item_id
                    else None
                ),
                kind=source_adjustment.kind,
                source_reference=source_adjustment.source_reference,
                label=source_adjustment.label,
                snapshot=source_adjustment.snapshot,
                amount_toman=source_adjustment.amount_toman,
                sequence=source_adjustment.sequence,
                actor_id=source_adjustment.actor_id,
                request_id=source_adjustment.request_id,
                reason=source_adjustment.reason,
                before_total_toman=source_adjustment.before_total_toman,
                after_total_toman=source_adjustment.after_total_toman,
                expected_snapshot_hash=source_adjustment.expected_snapshot_hash,
            )
        PriceAdjustment.objects.create(
            quote=new_quote,
            item=None,
            kind=override_adjustment.kind,
            source_reference=override_adjustment.source_reference,
            label=override_adjustment.label,
            snapshot=override_adjustment.snapshot,
            amount_toman=override_adjustment.amount_toman,
            sequence=override_adjustment.sequence,
            actor=actor,
            request_id=request_id,
            reason=reason,
            before_total_toman=source.grand_total_toman,
            after_total_toman=new_grand_total_toman,
            expected_snapshot_hash=expected_snapshot_hash,
        )
        source.status = QuoteStatus.SUPERSEDED
        source.save(update_fields=["status", "updated_at"])
        verify_quote_integrity(new_quote)
        record_audit(
            action="pricing.quote.overridden",
            entity_type="PriceQuote",
            entity_id=str(new_quote.id),
            actor=actor,
            reason=reason,
            request_id=request_id,
            before={
                "quote_id": str(source.id),
                "grand_total_toman": source.grand_total_toman,
            },
            after={
                "quote_id": str(new_quote.id),
                "quote_number": new_quote.quote_number,
                "grand_total_toman": new_quote.grand_total_toman,
                "minimum_floor_toman": minimum_floor,
                "snapshot_hash": new_quote.snapshot_hash,
            },
        )
        return new_quote


# ---------------------------------------------------------------------------
# Quote requests
# ---------------------------------------------------------------------------


def _request_attributes(product, provided):
    if product is None:
        if provided:
            raise PricingInputMismatch(
                "Service quote requests cannot carry product attributes."
            )
        return {}, {}
    from apps.catalog.models import ProductAttribute

    attributes = {
        attribute.code: attribute
        for attribute in ProductAttribute.objects.filter(product=product)
    }
    unknown = sorted(set(provided) - set(attributes))
    if unknown:
        raise PricingInputMismatch(
            "Unknown pricing attributes: " + ", ".join(unknown[:5])
        )
    values = {}
    schema = {}
    for code, raw in provided.items():
        attribute = attributes[code]
        if not attribute.is_active:
            raise PricingInputMismatch(f"Attribute {code} is inactive.")
        if attribute.data_type == "file":
            raise PricingInputMismatch("File attributes are not supported yet.")
        values[code] = normalize_attribute_value(
            attribute.data_type,
            attribute.options,
            attribute.validation_rules,
            raw,
            field=f"attribute.{code}",
        )
        if code == "quantity" and attribute.data_type == "integer":
            if not 1 <= values[code] <= MAX_QUANTITY_INTEGER:
                raise InvalidPricingInput(
                    "تیراژ خارج از محدودهٔ قابل ثبت است.", field="attribute.quantity"
                )
        schema[code] = {
            **normalize_attribute_schema(
                attribute.data_type, attribute.options, attribute.validation_rules
            ),
            "unit": attribute.unit,
            "is_required": attribute.is_required,
            "fingerprint": attribute_schema_fingerprint(
                attribute.data_type, attribute.options, attribute.validation_rules
            ),
        }
    return values, schema


def submit_quote_request(
    *,
    actor,
    customer,
    product=None,
    service_code=None,
    requested_attributes=None,
    notes="",
    design_mode="",
    design_brief="",
    design_file=None,
    idempotency_key=None,
    request_id="",
):
    """Persist a customer/staff quote request for manual review.

    The HTTP API always supplies an idempotency key. The optional service
    argument keeps existing internal callers backward compatible while making
    retries safe for every externally reachable submission path: the same actor
    and key replay the same request, and a different payload is rejected.
    """

    actor = _require_active_actor(actor)
    request_id = _clean_request_id(request_id)
    if actor.pk != customer.user_id:
        if not (
            getattr(actor, "is_staff", False)
            and actor.has_perm(CHANGE_QUOTE_PERMISSION)
        ):
            raise QuoteOwnershipError(
                "This customer cannot submit a request for another customer."
            )
    item = QuoteItemInput(product=product, service_code=service_code)
    from apps.pricing.calculation import _activate_target

    _activate_target(item)
    if not isinstance(notes, str) or len(notes) > 2000:
        raise InvalidPricingInput("Quote request notes are invalid.")
    if requested_attributes is not None and not isinstance(
        requested_attributes, Mapping
    ):
        raise InvalidPricingInput(
            "Requested attributes must be a mapping.", field="requested_attributes"
        )
    values, schema = _request_attributes(product, dict(requested_attributes or {}))

    key = None
    scope = _actor_scope(actor)
    operation = IDEMPOTENCY_OPERATION_QUOTE_REQUEST_SUBMIT
    if idempotency_key is not None:
        key = _validate_idempotency_key(idempotency_key)
    with stage_artwork(design_mode, design_brief, design_file) as artwork, transaction.atomic():
        if key is not None:
            payload = {
                "actor_id": str(actor.pk),
                "customer_id": str(customer.pk),
                "product_id": str(product.pk) if product is not None else None,
                "service_code_id": (
                    str(service_code.pk) if service_code is not None else None
                ),
                "requested_attributes": values,
                "notes": notes,
                "request_id": request_id,
            }
            if artwork:
                payload["artwork"] = {
                    "mode": artwork.mode,
                    "brief": artwork.brief,
                    "filename": artwork.filename,
                    "checksum": artwork.checksum_sha256,
                }
            request_hash = hash_payload(payload)
            _lock_idempotency(scope, operation, key)
            existing = _existing_idempotency(
                actor_scope=scope,
                operation=operation,
                key=key,
                request_hash=request_hash,
            )
            if existing is not None:
                return _quote_request_result(existing)

        quote_request = PriceQuoteRequest.objects.create(
            customer=customer,
            product=product,
            service_code=service_code,
            requested_attributes=values,
            attribute_schema_snapshot=schema,
            notes=notes,
            status=QuoteRequestStatus.SUBMITTED,
        )
        if artwork:
            artwork.quote_request = quote_request
            artwork.save(force_insert=True)
        if key is not None:
            _record_idempotency(
                actor=actor,
                actor_scope=scope,
                operation=operation,
                key=key,
                request_hash=request_hash,
                result_type="PriceQuoteRequest",
                result_id=quote_request.id,
                response_hash=hash_payload(
                    {
                        "id": str(quote_request.id),
                        "status": quote_request.status,
                        "customer_id": str(quote_request.customer_id),
                    }
                ),
            )
        record_audit(
            action="pricing.quote_request.submitted",
            entity_type="PriceQuoteRequest",
            entity_id=str(quote_request.id),
            actor=actor,
            request_id=request_id,
            after={
                "design_mode": design_mode,
                "customer_id": str(customer.id),
                "product_id": str(product.id) if product is not None else None,
                "service_code_id": (
                    str(service_code.id) if service_code is not None else None
                ),
            },
        )
        return quote_request


def reject_quote_request(
    request_id, *, actor, reason, idempotency_key, request_id_text=""
):
    """Reject a pending request with audit and idempotent replay."""

    actor = _require_permission(actor, REVIEW_REQUEST_PERMISSION)
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidPricingInput("A rejection reason is required.")
    reason = reason.strip()
    if len(reason) > MAX_OVERRIDE_REASON_LENGTH:
        raise InvalidPricingInput("The rejection reason is too long.")
    request_id_text = _clean_request_id(request_id_text)
    key = _validate_idempotency_key(idempotency_key)
    scope = _actor_scope(actor)
    operation = IDEMPOTENCY_OPERATION_QUOTE_REQUEST_REJECT
    request_hash = hash_payload(
        {
            "request_id": str(request_id),
            "actor_id": str(actor.pk),
            "reason": reason,
            "request_id_text": request_id_text,
        }
    )

    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _quote_request_result(existing)

        try:
            quote_request = PriceQuoteRequest.objects.select_for_update().get(
                pk=request_id
            )
        except PriceQuoteRequest.DoesNotExist as exc:
            raise QuoteNotAcceptable("The quote request does not exist.") from exc
        previous_status = quote_request.status
        if quote_request.status not in {
            QuoteRequestStatus.SUBMITTED,
            QuoteRequestStatus.REVIEWING,
        }:
            raise QuoteNotAcceptable(
                "Only pending quote requests can be rejected."
            )
        now = database_now()
        quote_request.status = QuoteRequestStatus.REJECTED
        quote_request.reviewer = actor
        quote_request.reviewed_at = now
        quote_request.decision_reason = reason
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PriceQuoteRequest",
            result_id=quote_request.id,
            response_hash=hash_payload(
                {
                    "id": str(quote_request.id),
                    "status": quote_request.status,
                    "reviewed_at": now.isoformat(),
                }
            ),
        )
        quote_request.save(
            update_fields=[
                "status",
                "reviewer",
                "reviewed_at",
                "decision_reason",
                "updated_at",
            ]
        )
        record_audit(
            action="pricing.quote_request.rejected",
            entity_type="PriceQuoteRequest",
            entity_id=str(quote_request.id),
            actor=actor,
            reason=reason,
            request_id=request_id_text,
            before={"status": previous_status},
            after={
                "status": quote_request.status,
                "reviewed_at": now.isoformat(),
            },
        )
        return quote_request


def issue_quote_from_request(
    request_id,
    *,
    actor,
    quantity=None,
    idempotency_key,
    valid_until=None,
    request_id_text="",
    decision_reason="",
):
    """Issue exactly one quote for a pending request and link it atomically."""

    actor = _require_permission(actor, REVIEW_REQUEST_PERMISSION)
    request_id_text = _clean_request_id(request_id_text)
    key = _validate_idempotency_key(idempotency_key)
    scope = _actor_scope(actor)
    operation = IDEMPOTENCY_OPERATION_QUOTE_REQUEST_ISSUE
    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        try:
            quote_request = (
                PriceQuoteRequest.objects.select_for_update(of=("self",))
                .select_related("customer", "product", "service_code")
                .get(pk=request_id)
            )
        except PriceQuoteRequest.DoesNotExist as exc:
            raise QuoteNotAcceptable("The quote request does not exist.") from exc
        if quantity is None:
            quantity = quote_request.requested_attributes.get("quantity", 1)
        request_hash = hash_payload({
            "request_id": str(request_id),
            "actor_id": str(actor.pk),
            "quantity": canonical_decimal_string(parse_decimal(quantity, field="quantity")),
            "valid_until": valid_until.isoformat() if valid_until else None,
            "request_id_text": request_id_text,
        })
        existing = _existing_idempotency(
            actor_scope=scope, operation=operation, key=key, request_hash=request_hash,
        )
        if existing is not None:
            # Keep existing retry keys usable while checking the stored decision too.
            if quote_request.decision_reason != (decision_reason or "Issued"):
                raise IdempotencyConflict("The decision reason changed on retry.")
            return _quote_result(existing)
        if quote_request.status not in {
            QuoteRequestStatus.SUBMITTED,
            QuoteRequestStatus.REVIEWING,
        }:
            raise QuoteNotAcceptable(
                "Only pending quote requests can be issued."
            )
        previous_status = quote_request.status
        derived_key = "qr-" + hash_payload(
            {
                "request_id": str(quote_request.id),
                "key": key,
                "operation": operation,
            }
        )[:32]
        quote = issue_quote(
            actor=actor,
            customer=quote_request.customer,
            items=[
                QuoteItemInput(
                    product=quote_request.product,
                    service_code=quote_request.service_code,
                    quantity=quantity,
                    attributes=quote_request.requested_attributes,
                )
            ],
            idempotency_key=derived_key,
            valid_until=valid_until,
            request_id=request_id_text,
        )
        now = database_now()
        quote_request.status = QuoteRequestStatus.ISSUED
        quote_request.reviewer = actor
        quote_request.reviewed_at = now
        quote_request.decision_reason = decision_reason or "Issued"
        quote_request.resulting_quote = quote
        quote_request.save(
            update_fields=[
                "status",
                "reviewer",
                "reviewed_at",
                "decision_reason",
                "resulting_quote",
                "updated_at",
            ]
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type="PriceQuote",
            result_id=quote.id,
            response_hash=hash_payload(_quote_response_payload(quote)),
        )
        record_audit(
            action="pricing.quote_request.issued",
            entity_type="PriceQuoteRequest",
            entity_id=str(quote_request.id),
            actor=actor,
            reason=decision_reason,
            request_id=request_id_text,
            before={"status": previous_status},
            after={
                "status": quote_request.status,
                "quote_id": str(quote.id),
                "grand_total_toman": quote.grand_total_toman,
            },
        )
        return quote
