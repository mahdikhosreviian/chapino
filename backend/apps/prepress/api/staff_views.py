"""Staff-facing prepress endpoints gated by exact permission codenames."""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import IsStaffUser as IsStaffPermission
from apps.orders.models import Order
from apps.prepress import services
from apps.prepress.api.common import (
    IDEMPOTENCY_KEY_PARAMETER,
    PREPRESS_TAG,
    body_request_id,
    require_idempotency_key,
)
from apps.prepress.api.exceptions import call_prepress_service
from apps.prepress.api.permissions import HasPrepressPermission
from apps.prepress.api.serializers import (
    IssueCreateSerializer,
    IssueResolveSerializer,
    ManualInspectionCreateSerializer,
    PrepressProfileSerializer,
    ProductionReadinessSerializer,
    ProfileCreateSerializer,
    ProfileUpdateSerializer,
    RequestRevisionSerializer,
    StaffPrepressInspectionSerializer,
    StaffPrepressIssueSerializer,
)
from apps.prepress.api.throttling import MethodScopedRateThrottle
from apps.prepress.constants import PREPRESS_PERMISSIONS
from apps.prepress.errors import PrepressNotFound, PrepressPermissionDenied
from apps.prepress.models import PrepressProfile
from apps.prepress.selectors import (
    issue_queryset,
    profile_queryset,
    staff_inspection_queryset,
)

STAFF_PERMISSIONS = [HasPrepressPermission]


def _ensure_order_exists(order_id) -> None:
    if not Order.objects.filter(pk=order_id).exists():
        raise Http404()


def _require_permission(request, permission: str) -> None:
    if not request.user.has_perm(permission):
        raise PrepressPermissionDenied(f"Missing permission: {permission}")


def _refetch_inspection(inspection_id):
    return staff_inspection_queryset().get(pk=inspection_id)


@extend_schema(tags=[PREPRESS_TAG])
class StaffOrderInspectionListCreateView(generics.ListAPIView):
    serializer_class = StaffPrepressInspectionSerializer
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "prepress_read"
    method_throttle_scopes = {
        "GET": "prepress_read",
        "POST": "prepress_mutation",
    }
    ordering_fields = ["created_at", "status"]
    ordering = ["-created_at"]

    def get_permissions(self):
        self.required_prepress_permission = (
            PREPRESS_PERMISSIONS["view_inspection"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PREPRESS_PERMISSIONS["inspect"]
        )
        return [HasPrepressPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return staff_inspection_queryset().none()
        order_id = self.kwargs["order_id"]
        _ensure_order_exists(order_id)
        return staff_inspection_queryset().filter(order_id=order_id)

    @extend_schema(
        request=ManualInspectionCreateSerializer,
        responses={201: StaffPrepressInspectionSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description=(
            "Record a manual prepress inspection for the current file version. "
            "Optional profile checklist evaluation records unavailable checks "
            "honestly and fails closed on required unavailable checks."
        ),
    )
    def post(self, request, order_id):
        serializer = ManualInspectionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        data = serializer.validated_data
        inspection = call_prepress_service(
            services.create_manual_inspection,
            actor=request.user,
            order_id=order_id,
            version_id=data["file_version"],
            status=data["status"],
            summary=data["summary"],
            checks=data.get("checks", []),
            profile_id=data.get("profile"),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        inspection = _refetch_inspection(inspection.pk)
        return Response(
            StaffPrepressInspectionSerializer(inspection).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PREPRESS_TAG])
class StaffInspectionDetailView(generics.RetrieveAPIView):
    serializer_class = StaffPrepressInspectionSerializer
    permission_classes = STAFF_PERMISSIONS
    required_prepress_permission = PREPRESS_PERMISSIONS["view_inspection"]
    throttle_scope = "prepress_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return staff_inspection_queryset().none()
        return staff_inspection_queryset()


@extend_schema(
    tags=[PREPRESS_TAG],
    request=IssueCreateSerializer,
    responses={201: StaffPrepressIssueSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description="Add an issue to a manual inspection.",
)
class StaffInspectionIssueCreateView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_prepress_permission = PREPRESS_PERMISSIONS["inspect"]
    throttle_scope = "prepress_mutation"

    def post(self, request, pk):
        serializer = IssueCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        data = serializer.validated_data
        issue = call_prepress_service(
            services.create_prepress_issue,
            actor=request.user,
            inspection_id=pk,
            code=data["code"],
            severity=data["severity"],
            title=data["title"],
            description=data.get("description", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        issue = issue_queryset().get(pk=issue.pk)
        return Response(
            StaffPrepressIssueSerializer(issue).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=[PREPRESS_TAG],
    request=IssueResolveSerializer,
    responses={200: StaffPrepressIssueSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description="Resolve or waive an open prepress issue with a mandatory note.",
)
class StaffIssueResolveView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_prepress_permission = PREPRESS_PERMISSIONS["manage_issue"]
    throttle_scope = "prepress_mutation"

    def post(self, request, pk):
        serializer = IssueResolveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        data = serializer.validated_data
        issue = call_prepress_service(
            services.resolve_prepress_issue,
            actor=request.user,
            issue_id=pk,
            status=data["status"],
            resolution_note=data["resolution_note"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        issue = issue_queryset().get(pk=issue.pk)
        return Response(StaffPrepressIssueSerializer(issue).data)


@extend_schema(
    tags=[PREPRESS_TAG],
    request=RequestRevisionSerializer,
    responses={201: StaffPrepressInspectionSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Request a revised file for the current version. Records a "
        "requires_revision inspection and a blocking issue with the reason."
    ),
)
class StaffOrderRequestRevisionView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_prepress_permission = PREPRESS_PERMISSIONS["request_revision"]
    throttle_scope = "prepress_mutation"

    def post(self, request, order_id):
        serializer = RequestRevisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        data = serializer.validated_data
        inspection = call_prepress_service(
            services.request_file_revision,
            actor=request.user,
            order_id=order_id,
            version_id=data["file_version"],
            reason=data["reason"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        inspection = _refetch_inspection(inspection.pk)
        return Response(
            StaffPrepressInspectionSerializer(inspection).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=[PREPRESS_TAG],
    responses={200: ProductionReadinessSerializer},
    description=(
        "Evaluate the fail-closed production readiness guard for the order. "
        "Every current file version must be processed, inspected and actively "
        "approved with no open blocking issues."
    ),
)
class StaffOrderProductionReadinessView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_prepress_permission = PREPRESS_PERMISSIONS["view_inspection"]
    throttle_scope = "prepress_read"

    def get(self, request, order_id):
        result = call_prepress_service(
            services.production_readiness_for_staff,
            actor=request.user,
            order_id=order_id,
        )
        return Response(ProductionReadinessSerializer(result).data)


@extend_schema(tags=[PREPRESS_TAG])
class StaffProfileListCreateView(APIView):
    permission_classes = [IsStaffPermission]
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "prepress_read"
    method_throttle_scopes = {
        "GET": "prepress_read",
        "POST": "prepress_mutation",
    }

    @extend_schema(
        responses={200: PrepressProfileSerializer(many=True)},
        description="List prepress profiles and checklist items.",
    )
    def get(self, request):
        _require_permission(request, PREPRESS_PERMISSIONS["view_profile"])
        profiles = profile_queryset()
        return Response(PrepressProfileSerializer(profiles, many=True).data)

    @extend_schema(
        request=ProfileCreateSerializer,
        responses={201: PrepressProfileSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description="Create a prepress profile with checklist items.",
    )
    def post(self, request):
        _require_permission(request, PREPRESS_PERMISSIONS["manage_profile"])
        serializer = ProfileCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        data = serializer.validated_data
        profile = call_prepress_service(
            services.create_prepress_profile,
            actor=request.user,
            name=data["name"],
            description=data.get("description", ""),
            checklist_items=data.get("checklist_items", []),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        profile = profile_queryset().get(pk=profile.pk)
        return Response(
            PrepressProfileSerializer(profile).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PREPRESS_TAG])
class StaffProfileDetailView(APIView):
    permission_classes = [IsStaffPermission]
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "prepress_read"
    method_throttle_scopes = {
        "GET": "prepress_read",
        "PATCH": "prepress_mutation",
    }

    def _get_profile(self, pk):
        try:
            return profile_queryset().get(pk=pk)
        except (PrepressProfile.DoesNotExist, ValueError, DjangoValidationError) as exc:
            raise PrepressNotFound() from exc

    @extend_schema(
        responses={200: PrepressProfileSerializer},
        description="Retrieve one prepress profile.",
    )
    def get(self, request, pk):
        _require_permission(request, PREPRESS_PERMISSIONS["view_profile"])
        profile = self._get_profile(pk)
        return Response(PrepressProfileSerializer(profile).data)

    @extend_schema(
        request=ProfileUpdateSerializer,
        responses={200: PrepressProfileSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description="Update prepress profile name, description or active flag.",
    )
    def patch(self, request, pk):
        _require_permission(request, PREPRESS_PERMISSIONS["manage_profile"])
        serializer = ProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        data = serializer.validated_data
        updates = {
            field: value
            for field, value in data.items()
            if field != "request_id"
        }
        profile = call_prepress_service(
            services.update_prepress_profile,
            actor=request.user,
            profile_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        profile = profile_queryset().get(pk=profile.pk)
        return Response(PrepressProfileSerializer(profile).data)
