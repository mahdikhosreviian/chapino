"""Staff pricing endpoints: configuration, quotes, requests and overrides."""

from __future__ import annotations

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import (
    DjangoModelPermissionsWithView,
    IsStaffUser,
)
from apps.pricing import services
from apps.pricing.api.common import (
    IDEMPOTENCY_KEY_PARAMETER,
    PRICING_TAG,
    adjustment_rule_state,
    audit_config_change,
    body_request_id,
    component_state,
    condition_state,
    formula_state,
    locked_draft_version,
    quote_detail_queryset,
    require_idempotency_key,
    rule_state,
    service_code_state,
)
from apps.pricing.api.exceptions import (
    call_pricing_service,
    config_write,
)
from apps.pricing.api.permissions import (
    HasPricingPermission,
    OVERRIDE_PERMISSION,
    PUBLISH_PERMISSION,
    RETIRE_PERMISSION,
)
from apps.pricing.api.serializers import (
    ManualOverrideSerializer,
    RequestIdSerializer,
    StaffDiscountRuleSerializer,
    StaffPricingComponentSerializer,
    StaffPricingConditionSerializer,
    StaffPricingFormulaSerializer,
    StaffPricingRuleSerializer,
    StaffPricingRuleVersionSerializer,
    StaffPricingServiceCodeSerializer,
    StaffPricingTierSerializer,
    StaffQuoteDetailSerializer,
    StaffQuoteIssueSerializer,
    StaffQuoteRequestCreateSerializer,
    StaffQuoteRequestIssueSerializer,
    StaffQuoteRequestRejectSerializer,
    StaffQuoteRequestSerializer,
    StaffQuoteSummarySerializer,
    StaffSurchargeRuleSerializer,
    VersionActionSerializer,
)
from apps.pricing.calculation import QuoteItemInput
from apps.pricing.models import (
    DiscountRule,
    PriceQuote,
    PriceQuoteRequest,
    PricingComponent,
    PricingCondition,
    PricingFormula,
    PricingRule,
    PricingRuleVersion,
    PricingServiceCode,
    PricingTier,
    SurchargeRule,
)

STAFF_PERMISSIONS = [IsStaffUser, DjangoModelPermissionsWithView]


def _request_id(request) -> str:
    return str(getattr(request, "request_id", "") or "")


def _service_request_id(validated_data) -> str:
    return str(validated_data.get("request_id") or "")


# ---------------------------------------------------------------------------
# Simple configuration: service codes and rules
# ---------------------------------------------------------------------------


class SimpleConfigWriteMixin:
    audit_entity_type = ""
    audit_action_prefix = ""
    audit_state = None

    def _state(self, instance):
        return self.audit_state(instance) if self.audit_state else {}

    def perform_create(self, serializer):
        with transaction.atomic():
            instance = config_write(lambda: serializer.save())
            audit_config_change(
                request=self.request,
                action=f"{self.audit_action_prefix}.created",
                entity_type=self.audit_entity_type,
                entity_id=instance.pk,
                after=self._state(instance),
            )

    def perform_update(self, serializer):
        before = self._state(serializer.instance)
        with transaction.atomic():
            instance = config_write(lambda: serializer.save())
            audit_config_change(
                request=self.request,
                action=f"{self.audit_action_prefix}.updated",
                entity_type=self.audit_entity_type,
                entity_id=instance.pk,
                before=before,
                after=self._state(instance),
            )

    def perform_destroy(self, instance):
        entity_id = instance.pk
        before = self._state(instance)
        with transaction.atomic():
            config_write(lambda: instance.delete())
            audit_config_change(
                request=self.request,
                action=f"{self.audit_action_prefix}.deleted",
                entity_type=self.audit_entity_type,
                entity_id=entity_id,
                before=before,
            )


class StaffServiceCodeListCreateView(
    SimpleConfigWriteMixin, generics.ListCreateAPIView
):
    queryset = PricingServiceCode.objects.all()
    serializer_class = StaffPricingServiceCodeSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    filterset_fields = ["is_active"]
    search_fields = ["code", "label"]
    ordering_fields = ["code", "label", "created_at"]
    ordering = ["code"]
    audit_entity_type = "PricingServiceCode"
    audit_action_prefix = "pricing.service_code"
    audit_state = staticmethod(service_code_state)


class StaffServiceCodeDetailView(
    SimpleConfigWriteMixin, generics.RetrieveUpdateDestroyAPIView
):
    queryset = PricingServiceCode.objects.all()
    serializer_class = StaffPricingServiceCodeSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    http_method_names = ["get", "patch", "delete", "head", "options"]
    audit_entity_type = "PricingServiceCode"
    audit_action_prefix = "pricing.service_code"
    audit_state = staticmethod(service_code_state)


class StaffRuleListCreateView(
    SimpleConfigWriteMixin, generics.ListCreateAPIView
):
    queryset = PricingRule.objects.select_related(
        "product", "service_code", "customer_group"
    )
    serializer_class = StaffPricingRuleSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    filterset_fields = ["product", "service_code", "customer_group"]
    search_fields = ["code", "name"]
    ordering_fields = ["code", "name", "created_at"]
    ordering = ["code"]
    audit_entity_type = "PricingRule"
    audit_action_prefix = "pricing.rule"
    audit_state = staticmethod(rule_state)


class StaffRuleDetailView(
    SimpleConfigWriteMixin, generics.RetrieveUpdateDestroyAPIView
):
    queryset = PricingRule.objects.select_related(
        "product", "service_code", "customer_group"
    )
    serializer_class = StaffPricingRuleSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    http_method_names = ["get", "patch", "delete", "head", "options"]
    audit_entity_type = "PricingRule"
    audit_action_prefix = "pricing.rule"
    audit_state = staticmethod(rule_state)


# ---------------------------------------------------------------------------
# Versions and draft-child configuration
# ---------------------------------------------------------------------------


class StaffVersionListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffPricingRuleVersionSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    filterset_fields = ["rule", "status"]
    search_fields = ["rule__code", "rule__name"]
    ordering_fields = ["version_number", "effective_from", "created_at"]
    ordering = ["-created_at"]

    def get_queryset(self):
        return PricingRuleVersion.objects.select_related(
            "rule", "rule__product", "rule__service_code", "rule__customer_group"
        )


class StaffVersionDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = StaffPricingRuleVersionSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return PricingRuleVersion.objects.select_related(
            "rule", "rule__product", "rule__service_code", "rule__customer_group"
        )


class StaffVersionPublishView(APIView):
    permission_classes = [IsStaffUser, HasPricingPermission]
    throttle_scope = "pricing_config_write"
    required_pricing_permission = PUBLISH_PERMISSION

    @extend_schema(
        tags=[PRICING_TAG],
        request=VersionActionSerializer,
        responses={200: StaffPricingRuleVersionSerializer},
        description="Publish one validated draft under the Phase 3 service locks.",
    )
    def post(self, request, pk):
        version = get_object_or_404(PricingRuleVersion, pk=pk)
        serializer = VersionActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        published = call_pricing_service(
            services.publish_version,
            version.id,
            actor=request.user,
            request_id=_service_request_id(serializer.validated_data),
            reason=serializer.validated_data.get("reason", ""),
        )
        return Response(
            StaffPricingRuleVersionSerializer(published).data,
            status=status.HTTP_200_OK,
        )


class StaffVersionRetireView(APIView):
    permission_classes = [IsStaffUser, HasPricingPermission]
    throttle_scope = "pricing_config_write"
    required_pricing_permission = RETIRE_PERMISSION

    @extend_schema(
        tags=[PRICING_TAG],
        request=VersionActionSerializer,
        responses={200: StaffPricingRuleVersionSerializer},
        description="Retire one published version; content remains frozen.",
    )
    def post(self, request, pk):
        version = get_object_or_404(PricingRuleVersion, pk=pk)
        serializer = VersionActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        retired = call_pricing_service(
            services.retire_version,
            version.id,
            actor=request.user,
            request_id=_service_request_id(serializer.validated_data),
            reason=serializer.validated_data.get("reason", ""),
        )
        return Response(
            StaffPricingRuleVersionSerializer(retired).data,
            status=status.HTTP_200_OK,
        )


class DraftChildWriteMixin:
    audit_entity_type = ""
    audit_action_prefix = ""
    audit_state = None

    def _state(self, instance):
        return self.audit_state(instance) if self.audit_state else {}

    def _version_id_for_create(self, serializer):
        return serializer.validated_data["version"].pk

    def perform_create(self, serializer):
        with transaction.atomic():
            locked_draft_version(self._version_id_for_create(serializer))
            instance = config_write(lambda: serializer.save())
            audit_config_change(
                request=self.request,
                action=f"{self.audit_action_prefix}.created",
                entity_type=self.audit_entity_type,
                entity_id=instance.pk,
                after=self._state(instance),
            )

    def perform_update(self, serializer):
        instance = serializer.instance
        before = self._state(instance)
        with transaction.atomic():
            locked_draft_version(instance.version_id)
            instance = config_write(lambda: serializer.save())
            audit_config_change(
                request=self.request,
                action=f"{self.audit_action_prefix}.updated",
                entity_type=self.audit_entity_type,
                entity_id=instance.pk,
                before=before,
                after=self._state(instance),
            )

    def perform_destroy(self, instance):
        entity_id = instance.pk
        version_id = instance.version_id
        before = self._state(instance)
        with transaction.atomic():
            locked_draft_version(version_id)
            config_write(lambda: instance.delete())
            audit_config_change(
                request=self.request,
                action=f"{self.audit_action_prefix}.deleted",
                entity_type=self.audit_entity_type,
                entity_id=entity_id,
                before=before,
            )


class StaffFormulaListCreateView(
    DraftChildWriteMixin, generics.ListCreateAPIView
):
    serializer_class = StaffPricingFormulaSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    filterset_fields = ["version"]
    search_fields = ["code", "label"]
    ordering_fields = ["code", "created_at"]
    ordering = ["code"]
    audit_entity_type = "PricingFormula"
    audit_action_prefix = "pricing.formula"
    audit_state = staticmethod(formula_state)

    def get_queryset(self):
        return PricingFormula.objects.select_related(
            "version", "version__rule"
        )


class StaffFormulaDetailView(
    DraftChildWriteMixin, generics.RetrieveUpdateDestroyAPIView
):
    serializer_class = StaffPricingFormulaSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    http_method_names = ["get", "patch", "delete", "head", "options"]
    audit_entity_type = "PricingFormula"
    audit_action_prefix = "pricing.formula"
    audit_state = staticmethod(formula_state)

    def get_queryset(self):
        return PricingFormula.objects.select_related(
            "version", "version__rule"
        )


class StaffComponentListCreateView(
    DraftChildWriteMixin, generics.ListCreateAPIView
):
    serializer_class = StaffPricingComponentSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    filterset_fields = [
        "version",
        "component_type",
        "pricing_basis",
        "is_customer_visible",
    ]
    search_fields = ["code", "label"]
    ordering_fields = ["sort_order", "code", "created_at"]
    ordering = ["sort_order", "code"]
    audit_entity_type = "PricingComponent"
    audit_action_prefix = "pricing.component"
    audit_state = staticmethod(component_state)

    def get_queryset(self):
        return PricingComponent.objects.select_related(
            "version", "formula", "production_method"
        )


class StaffComponentDetailView(
    DraftChildWriteMixin, generics.RetrieveUpdateDestroyAPIView
):
    serializer_class = StaffPricingComponentSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    http_method_names = ["get", "patch", "delete", "head", "options"]
    audit_entity_type = "PricingComponent"
    audit_action_prefix = "pricing.component"
    audit_state = staticmethod(component_state)

    def get_queryset(self):
        return PricingComponent.objects.select_related(
            "version", "formula", "production_method"
        )


class StaffDiscountListCreateView(
    DraftChildWriteMixin, generics.ListCreateAPIView
):
    serializer_class = StaffDiscountRuleSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    filterset_fields = ["version", "is_active", "discount_type"]
    search_fields = ["code", "label"]
    ordering_fields = ["priority", "code", "created_at"]
    ordering = ["priority", "code"]
    audit_entity_type = "DiscountRule"
    audit_action_prefix = "pricing.discount"
    audit_state = staticmethod(adjustment_rule_state)

    def get_queryset(self):
        return DiscountRule.objects.select_related("version")


class StaffDiscountDetailView(
    DraftChildWriteMixin, generics.RetrieveUpdateDestroyAPIView
):
    serializer_class = StaffDiscountRuleSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    http_method_names = ["get", "patch", "delete", "head", "options"]
    audit_entity_type = "DiscountRule"
    audit_action_prefix = "pricing.discount"
    audit_state = staticmethod(adjustment_rule_state)

    def get_queryset(self):
        return DiscountRule.objects.select_related("version")


class StaffSurchargeListCreateView(
    DraftChildWriteMixin, generics.ListCreateAPIView
):
    serializer_class = StaffSurchargeRuleSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    filterset_fields = ["version", "is_active", "surcharge_type"]
    search_fields = ["code", "label"]
    ordering_fields = ["priority", "code", "created_at"]
    ordering = ["priority", "code"]
    audit_entity_type = "SurchargeRule"
    audit_action_prefix = "pricing.surcharge"
    audit_state = staticmethod(adjustment_rule_state)

    def get_queryset(self):
        return SurchargeRule.objects.select_related("version")


class StaffSurchargeDetailView(
    DraftChildWriteMixin, generics.RetrieveUpdateDestroyAPIView
):
    serializer_class = StaffSurchargeRuleSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    http_method_names = ["get", "patch", "delete", "head", "options"]
    audit_entity_type = "SurchargeRule"
    audit_action_prefix = "pricing.surcharge"
    audit_state = staticmethod(adjustment_rule_state)

    def get_queryset(self):
        return SurchargeRule.objects.select_related("version")


class StaffConditionListCreateView(
    DraftChildWriteMixin, generics.ListCreateAPIView
):
    serializer_class = StaffPricingConditionSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    filterset_fields = [
        "version",
        "condition_type",
        "component",
        "discount_rule",
        "surcharge_rule",
    ]
    ordering_fields = ["sort_order", "created_at"]
    ordering = ["sort_order", "created_at"]
    audit_entity_type = "PricingCondition"
    audit_action_prefix = "pricing.condition"
    audit_state = staticmethod(condition_state)

    def get_queryset(self):
        return PricingCondition.objects.select_related(
            "version", "component", "discount_rule", "surcharge_rule"
        )


class StaffConditionDetailView(
    DraftChildWriteMixin, generics.RetrieveUpdateDestroyAPIView
):
    serializer_class = StaffPricingConditionSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    http_method_names = ["get", "patch", "delete", "head", "options"]
    audit_entity_type = "PricingCondition"
    audit_action_prefix = "pricing.condition"
    audit_state = staticmethod(condition_state)

    def get_queryset(self):
        return PricingCondition.objects.select_related(
            "version", "component", "discount_rule", "surcharge_rule"
        )


# ---------------------------------------------------------------------------
# Tiers use the Phase 3 services
# ---------------------------------------------------------------------------


class StaffTierListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffPricingTierSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    filterset_fields = ["component", "component__version"]
    search_fields = ["code"]
    ordering_fields = ["component", "min_quantity", "code"]
    ordering = ["component", "min_quantity"]

    def get_queryset(self):
        return PricingTier.objects.select_related(
            "component", "component__version", "formula"
        )

    @extend_schema(
        tags=[PRICING_TAG],
        request=StaffPricingTierSerializer,
        responses={201: StaffPricingTierSerializer},
        description="Create one tier through the Phase 3 tier service.",
    )
    def post(self, request, *args, **kwargs):
        serializer = StaffPricingTierSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        component = data.pop("component")
        tier = call_pricing_service(
            services.create_tier,
            component=component,
            data=data,
            actor=request.user,
            request_id=_request_id(request),
        )
        return Response(
            StaffPricingTierSerializer(tier).data,
            status=status.HTTP_201_CREATED,
        )


class StaffTierDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffPricingTierSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_config"
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return PricingTier.objects.select_related(
            "component", "component__version", "formula"
        )

    @extend_schema(
        tags=[PRICING_TAG],
        request=StaffPricingTierSerializer,
        responses={200: StaffPricingTierSerializer},
        description="Update one draft tier through the Phase 3 tier service.",
    )
    def patch(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = StaffPricingTierSerializer(
            instance,
            data=request.data,
            partial=True,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        component = data.pop("component", None)
        if component is not None and component.id != instance.component_id:
            raise ValidationError(
                {"component": ["The tier component cannot be changed."]}
            )
        tier = call_pricing_service(
            services.update_tier,
            instance,
            data=data,
            actor=request.user,
            request_id=_request_id(request),
        )
        return Response(StaffPricingTierSerializer(tier).data)

    def delete(self, request, *args, **kwargs):
        instance = self.get_object()
        call_pricing_service(
            services.delete_tier,
            instance,
            actor=request.user,
            request_id=_request_id(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Staff quotes
# ---------------------------------------------------------------------------


class StaffQuoteListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffQuoteSummarySerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_read"
    filterset_fields = ["status", "customer"]
    search_fields = ["quote_number"]
    ordering_fields = ["created_at", "valid_until", "grand_total_toman"]
    ordering = ["-created_at"]

    def get_queryset(self):
        return PriceQuote.objects.select_related("customer", "supersedes")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return StaffQuoteIssueSerializer
        return StaffQuoteSummarySerializer

    def get_permissions(self):
        if self.request.method == "POST":
            self.required_pricing_permission = "pricing.add_pricequote"
            return [IsStaffUser(), HasPricingPermission()]
        return super().get_permissions()

    @extend_schema(
        tags=[PRICING_TAG],
        request=StaffQuoteIssueSerializer,
        responses={201: StaffQuoteDetailSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description=(
            "Issue a quote for a customer through the Phase 3 calculation "
            "service. Client-supplied prices are rejected as unknown fields."
        ),
    )
    def post(self, request, *args, **kwargs):
        serializer = StaffQuoteIssueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        items = [
            QuoteItemInput(
                product=entry.get("product"),
                service_code=entry.get("service_code"),
                quantity=entry.get("quantity", 1),
                attributes=entry.get("attributes", {}),
                selected_production_method=entry.get("selected_production_method"),
            )
            for entry in serializer.validated_data["items"]
        ]
        quote = call_pricing_service(
            services.issue_quote,
            actor=request.user,
            customer=serializer.validated_data["customer"],
            items=items,
            idempotency_key=idempotency_key,
            request_id=body_request_id(serializer.validated_data),
        )
        quote = quote_detail_queryset().get(pk=quote.pk)
        return Response(
            StaffQuoteDetailSerializer(quote).data,
            status=status.HTTP_201_CREATED,
        )


class StaffQuoteDetailView(generics.RetrieveAPIView):
    serializer_class = StaffQuoteDetailSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_read"

    def get_queryset(self):
        return quote_detail_queryset()


class StaffQuoteAcceptView(APIView):
    permission_classes = [IsStaffUser, HasPricingPermission]
    throttle_scope = "pricing_accept"
    required_pricing_permission = "pricing.change_pricequote"

    @extend_schema(
        tags=[PRICING_TAG],
        request=RequestIdSerializer,
        responses={200: StaffQuoteDetailSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description=(
            "Accept a quote on behalf of its customer. Requires the standard "
            "pricing.change_pricequote permission."
        ),
    )
    def post(self, request, pk):
        quote = get_object_or_404(PriceQuote, pk=pk)
        serializer = RequestIdSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        accepted = call_pricing_service(
            services.accept_quote,
            quote.id,
            actor=request.user,
            idempotency_key=idempotency_key,
            request_id=body_request_id(serializer.validated_data),
        )
        accepted = quote_detail_queryset().get(pk=accepted.pk)
        return Response(StaffQuoteDetailSerializer(accepted).data)


class StaffQuoteOverrideView(APIView):
    permission_classes = [IsStaffUser, HasPricingPermission]
    throttle_scope = "pricing_override"
    required_pricing_permission = OVERRIDE_PERMISSION

    @extend_schema(
        tags=[PRICING_TAG],
        request=ManualOverrideSerializer,
        responses={200: StaffQuoteDetailSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description=(
            "Create an audited superseding quote revision. The expected "
            "snapshot hash, reason and request_id are mandatory; the minimum "
            "floor is read from the immutable snapshot."
        ),
    )
    def post(self, request, pk):
        quote = get_object_or_404(PriceQuote, pk=pk)
        serializer = ManualOverrideSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        overridden = call_pricing_service(
            services.override_quote,
            quote.id,
            actor=request.user,
            new_grand_total_toman=serializer.validated_data[
                "new_grand_total_toman"
            ],
            reason=serializer.validated_data["reason"],
            expected_snapshot_hash=serializer.validated_data[
                "expected_snapshot_hash"
            ],
            idempotency_key=idempotency_key,
            request_id=serializer.validated_data["request_id"],
        )
        overridden = quote_detail_queryset().get(pk=overridden.pk)
        return Response(StaffQuoteDetailSerializer(overridden).data)


# ---------------------------------------------------------------------------
# Staff quote requests
# ---------------------------------------------------------------------------


class StaffQuoteRequestListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffQuoteRequestSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_read"
    filterset_fields = ["status", "customer", "product", "service_code"]
    search_fields = ["customer__user__username", "notes"]
    ordering_fields = ["created_at", "reviewed_at"]
    ordering = ["-created_at"]

    def get_queryset(self):
        return PriceQuoteRequest.objects.select_related(
            "customer", "product", "service_code", "reviewer", "resulting_quote", "artwork"
        )

    def get_serializer_class(self):
        if self.request.method == "POST":
            return StaffQuoteRequestCreateSerializer
        return StaffQuoteRequestSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            self.required_pricing_permission = services.CHANGE_QUOTE_PERMISSION
            return [IsStaffUser(), HasPricingPermission()]
        return super().get_permissions()

    @extend_schema(
        tags=[PRICING_TAG],
        request=StaffQuoteRequestCreateSerializer,
        responses={201: StaffQuoteRequestSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description=(
            "Submit a quote request for a customer. Cross-customer submission "
            "requires pricing.change_pricequote; retries are idempotent."
        ),
    )
    def post(self, request, *args, **kwargs):
        serializer = StaffQuoteRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        quote_request = call_pricing_service(
            services.submit_quote_request,
            actor=request.user,
            customer=serializer.validated_data["customer"],
            product=serializer.validated_data.get("product"),
            service_code=serializer.validated_data.get("service_code"),
            requested_attributes=serializer.validated_data.get(
                "requested_attributes", {}
            ),
            notes=serializer.validated_data.get("notes", ""),
            idempotency_key=idempotency_key,
            request_id=body_request_id(serializer.validated_data),
        )
        return Response(
            StaffQuoteRequestSerializer(quote_request).data,
            status=status.HTTP_201_CREATED,
        )


class StaffQuoteRequestDetailView(generics.RetrieveAPIView):
    serializer_class = StaffQuoteRequestSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_scope = "pricing_read"

    def get_queryset(self):
        return PriceQuoteRequest.objects.select_related(
            "customer", "product", "service_code", "reviewer", "resulting_quote", "artwork"
        )


class StaffQuoteRequestRejectView(APIView):
    permission_classes = [IsStaffUser, HasPricingPermission]
    throttle_scope = "pricing_request_review"
    required_pricing_permission = "pricing.change_pricequoterequest"

    @extend_schema(
        tags=[PRICING_TAG],
        request=StaffQuoteRequestRejectSerializer,
        responses={200: StaffQuoteRequestSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description="Reject a pending quote request with audit and idempotent replay.",
    )
    def post(self, request, pk):
        quote_request = get_object_or_404(PriceQuoteRequest, pk=pk)
        serializer = StaffQuoteRequestRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        rejected = call_pricing_service(
            services.reject_quote_request,
            quote_request.id,
            actor=request.user,
            reason=serializer.validated_data["reason"],
            idempotency_key=idempotency_key,
            request_id_text=_service_request_id(serializer.validated_data),
        )
        return Response(StaffQuoteRequestSerializer(rejected).data)


class StaffQuoteRequestIssueView(APIView):
    permission_classes = [IsStaffUser, HasPricingPermission]
    throttle_scope = "pricing_request_review"
    required_pricing_permission = "pricing.change_pricequoterequest"

    @extend_schema(
        tags=[PRICING_TAG],
        request=StaffQuoteRequestIssueSerializer,
        responses={200: StaffQuoteDetailSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description=(
            "Issue exactly one quote for a pending request through the Phase 3 "
            "service. The technical validity default remains unchanged."
        ),
    )
    def post(self, request, pk):
        quote_request = get_object_or_404(PriceQuoteRequest, pk=pk)
        serializer = StaffQuoteRequestIssueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        quote = call_pricing_service(
            services.issue_quote_from_request,
            quote_request.id,
            actor=request.user,
            quantity=serializer.validated_data.get("quantity"),
            idempotency_key=idempotency_key,
            request_id_text=_service_request_id(serializer.validated_data),
            decision_reason=serializer.validated_data.get("decision_reason", ""),
        )
        quote = quote_detail_queryset().get(pk=quote.pk)
        return Response(StaffQuoteDetailSerializer(quote).data)
