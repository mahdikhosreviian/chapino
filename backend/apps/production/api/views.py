"""Staff-facing production endpoints gated by exact permission codenames."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.production import selectors, services
from apps.production.api.common import (
    IDEMPOTENCY_KEY_PARAMETER,
    PRODUCTION_TAG,
    body_request_id,
    require_idempotency_key,
)
from apps.production.api.exceptions import call_production_service
from apps.production.api.permissions import HasProductionPermission
from apps.production.api.serializers import (
    ProductionActionSerializer,
    ActualCostSerializer,
    AssignMachineSerializer,
    AssignOperatorSerializer,
    ProductionIssueCreateSerializer,
    ProductionIssueResolveSerializer,
    JobPauseSerializer,
    MaterialUsageCreateSerializer,
    OperatorAssignmentSerializer,
    OutsourcingCompleteSerializer,
    OutsourcingCreateSerializer,
    OutsourcedProductionSerializer,
    ProductionAssignmentSerializer,
    ProductionEstimateSerializer,
    ProductionIssueSerializer,
    ProductionJobCreateSerializer,
    ProductionJobListSerializer,
    ProductionJobSerializer,
    ProductionMaterialUsageSerializer,
    ProductionQualityCheckSerializer,
    ProductionStageSerializer,
    ProductionStageTemplateSerializer,
    ProductionWasteSerializer,
    QualityCheckCreateSerializer,
    QualityCheckDecideSerializer,
    StageCompleteSerializer,
    StagePauseSerializer,
    StageTemplateCreateSerializer,
    StageTemplateUpdateSerializer,
    WasteCreateSerializer,
)
from apps.production.api.throttling import MethodScopedRateThrottle
from apps.production.constants import PRODUCTION_PERMISSIONS
from apps.production.errors import ProductionPermissionDenied
from apps.production.models import (
    OperatorAssignment,
    OutsourcedProduction,
    ProductionAssignment,
    ProductionIssue,
    ProductionJob,
    ProductionMaterialUsage,
    ProductionQualityCheck,
    ProductionStage,
    ProductionStageTemplate,
    ProductionWaste,
)

STAFF_PERMISSIONS = [HasProductionPermission]
INVENTORY_CONSUME_PERMISSION = "inventory.consume_stock"


def _require_permission(request, permission: str) -> None:
    if not request.user.has_perm(permission):
        raise ProductionPermissionDenied(f"Missing permission: {permission}")


def _request_body(request) -> dict:
    data = request.data
    return data if data is not None else {}


# --- Stage templates ---------------------------------------------------------


@extend_schema(tags=[PRODUCTION_TAG])
class StageTemplateListCreateView(generics.ListAPIView):
    serializer_class = ProductionStageTemplateSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "production_read"
    method_throttle_scopes = {
        "GET": "production_read",
        "POST": "production_mutation",
    }

    def get_permissions(self):
        self.required_production_permission = (
            PRODUCTION_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PRODUCTION_PERMISSIONS["manage_template"]
        )
        return [HasProductionPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ProductionStageTemplate.objects.none()
        return selectors.template_queryset(self.request.query_params)

    @extend_schema(
        request=StageTemplateCreateSerializer,
        responses={201: ProductionStageTemplateSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = StageTemplateCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        template = call_production_service(
            services.create_stage_template,
            actor=request.user,
            product_id=data.get("product"),
            code=data["code"],
            name=data["name"],
            description=data.get("description", ""),
            sequence=data["sequence"],
            requires_quality_check=data.get("requires_quality_check", False),
            planned_duration_minutes=data.get("planned_duration_minutes"),
            is_active=data.get("is_active", True),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        template = selectors.template_queryset().get(pk=template.pk)
        return Response(
            ProductionStageTemplateSerializer(template).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PRODUCTION_TAG])
class StageTemplateDetailView(generics.RetrieveAPIView):
    serializer_class = ProductionStageTemplateSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "production_read"
    method_throttle_scopes = {
        "GET": "production_read",
        "PATCH": "production_mutation",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        self.required_production_permission = (
            PRODUCTION_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PRODUCTION_PERMISSIONS["manage_template"]
        )
        return [HasProductionPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ProductionStageTemplate.objects.none()
        return selectors.template_queryset()

    @extend_schema(
        request=StageTemplateUpdateSerializer,
        responses={200: ProductionStageTemplateSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        serializer = StageTemplateUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {
            field: data[field]
            for field in (
                "name",
                "description",
                "requires_quality_check",
                "planned_duration_minutes",
                "is_active",
            )
            if field in data
        }
        template = call_production_service(
            services.update_stage_template,
            actor=request.user,
            template_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        template = selectors.template_queryset().get(pk=template.pk)
        return Response(ProductionStageTemplateSerializer(template).data)


# --- Production jobs ---------------------------------------------------------


@extend_schema(tags=[PRODUCTION_TAG])
class JobListCreateView(generics.ListAPIView):
    serializer_class = ProductionJobListSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "production_read"
    method_throttle_scopes = {
        "GET": "production_read",
        "POST": "production_mutation",
    }

    def get_permissions(self):
        self.required_production_permission = (
            PRODUCTION_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PRODUCTION_PERMISSIONS["manage_job"]
        )
        return [HasProductionPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ProductionJob.objects.none()
        return selectors.job_queryset(self.request.query_params)

    @extend_schema(
        request=ProductionJobCreateSerializer,
        responses={201: ProductionJobSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = ProductionJobCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        job = call_production_service(
            services.create_production_job,
            actor=request.user,
            order_id=data["order"],
            order_item_id=data.get("order_item"),
            planned_start_at=data.get("planned_start_at"),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        job = selectors.job_detail_queryset().get(pk=job.pk)
        return Response(
            ProductionJobSerializer(job).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[PRODUCTION_TAG])
class JobDetailView(generics.RetrieveAPIView):
    serializer_class = ProductionJobSerializer
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["view"]
    throttle_scope = "production_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ProductionJob.objects.none()
        return selectors.job_detail_queryset()


@extend_schema(tags=[PRODUCTION_TAG])
class JobStartView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["execute"]
    throttle_scope = "production_execution"

    @extend_schema(
        request=ProductionActionSerializer,
        responses={200: ProductionJobSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ProductionActionSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        job = call_production_service(
            services.start_production_job,
            actor=request.user,
            job_id=pk,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        job = selectors.job_detail_queryset().get(pk=job.pk)
        return Response(ProductionJobSerializer(job).data)


@extend_schema(tags=[PRODUCTION_TAG])
class JobPauseView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["execute"]
    throttle_scope = "production_execution"

    @extend_schema(
        request=JobPauseSerializer,
        responses={200: ProductionJobSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = JobPauseSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        job = call_production_service(
            services.pause_production_job,
            actor=request.user,
            job_id=pk,
            reason=data["reason"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        job = selectors.job_detail_queryset().get(pk=job.pk)
        return Response(ProductionJobSerializer(job).data)


@extend_schema(tags=[PRODUCTION_TAG])
class JobResumeView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["execute"]
    throttle_scope = "production_execution"

    @extend_schema(
        request=ProductionActionSerializer,
        responses={200: ProductionJobSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ProductionActionSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        job = call_production_service(
            services.resume_production_job,
            actor=request.user,
            job_id=pk,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        job = selectors.job_detail_queryset().get(pk=job.pk)
        return Response(ProductionJobSerializer(job).data)


@extend_schema(tags=[PRODUCTION_TAG])
class JobCompleteView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["execute"]
    throttle_scope = "production_execution"

    @extend_schema(
        request=ProductionActionSerializer,
        responses={200: ProductionJobSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ProductionActionSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        job = call_production_service(
            services.complete_production_job,
            actor=request.user,
            job_id=pk,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        job = selectors.job_detail_queryset().get(pk=job.pk)
        return Response(ProductionJobSerializer(job).data)


@extend_schema(tags=[PRODUCTION_TAG])
class JobEstimateView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["view"]
    throttle_scope = "production_read"

    @extend_schema(responses={200: ProductionEstimateSerializer})
    def get(self, request, pk):
        estimate = call_production_service(
            services.estimate_production_job,
            actor=request.user,
            job_id=pk,
        )
        return Response(estimate)


@extend_schema(tags=[PRODUCTION_TAG])
class JobActualCostView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["record_cost"]
    throttle_scope = "production_cost"

    @extend_schema(
        request=ActualCostSerializer,
        responses={200: ProductionJobSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ActualCostSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        job = call_production_service(
            services.record_actual_cost,
            actor=request.user,
            job_id=pk,
            actual_cost_toman=data["actual_cost_toman"],
            reason=data["reason"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        job = selectors.job_detail_queryset().get(pk=job.pk)
        return Response(ProductionJobSerializer(job).data)


# --- Stage assignments and execution ----------------------------------------


@extend_schema(tags=[PRODUCTION_TAG])
class StageAssignMachineView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["manage_job"]
    throttle_scope = "production_mutation"

    @extend_schema(
        request=AssignMachineSerializer,
        responses={201: ProductionAssignmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, job_id, stage_id):
        serializer = AssignMachineSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        assignment = call_production_service(
            services.assign_machine,
            actor=request.user,
            job_id=job_id,
            stage_id=stage_id,
            machine_id=data["machine"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        assignment = selectors.machine_assignment_queryset().get(pk=assignment.pk)
        return Response(
            ProductionAssignmentSerializer(assignment).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PRODUCTION_TAG])
class StageAssignOperatorView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["manage_job"]
    throttle_scope = "production_mutation"

    @extend_schema(
        request=AssignOperatorSerializer,
        responses={201: OperatorAssignmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, job_id, stage_id):
        serializer = AssignOperatorSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        assignment = call_production_service(
            services.assign_operator,
            actor=request.user,
            job_id=job_id,
            stage_id=stage_id,
            operator_id=data["operator"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        assignment = selectors.operator_assignment_queryset().get(pk=assignment.pk)
        return Response(
            OperatorAssignmentSerializer(assignment).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PRODUCTION_TAG])
class StageStartView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["execute"]
    throttle_scope = "production_execution"

    @extend_schema(
        request=ProductionActionSerializer,
        responses={200: ProductionStageSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ProductionActionSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        stage = call_production_service(
            services.start_stage,
            actor=request.user,
            stage_id=pk,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        stage = selectors.stage_queryset().get(pk=stage.pk)
        return Response(ProductionStageSerializer(stage).data)


@extend_schema(tags=[PRODUCTION_TAG])
class StagePauseView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["execute"]
    throttle_scope = "production_execution"

    @extend_schema(
        request=StagePauseSerializer,
        responses={200: ProductionStageSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = StagePauseSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        stage = call_production_service(
            services.pause_stage,
            actor=request.user,
            stage_id=pk,
            reason=data["reason"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        stage = selectors.stage_queryset().get(pk=stage.pk)
        return Response(ProductionStageSerializer(stage).data)


@extend_schema(tags=[PRODUCTION_TAG])
class StageResumeView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["execute"]
    throttle_scope = "production_execution"

    @extend_schema(
        request=ProductionActionSerializer,
        responses={200: ProductionStageSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ProductionActionSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        stage = call_production_service(
            services.resume_stage,
            actor=request.user,
            stage_id=pk,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        stage = selectors.stage_queryset().get(pk=stage.pk)
        return Response(ProductionStageSerializer(stage).data)


@extend_schema(tags=[PRODUCTION_TAG])
class StageCompleteView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["execute"]
    throttle_scope = "production_execution"

    @extend_schema(
        request=StageCompleteSerializer,
        responses={200: ProductionStageSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = StageCompleteSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        stage = call_production_service(
            services.complete_stage,
            actor=request.user,
            stage_id=pk,
            good_quantity=data["good_quantity"],
            defective_quantity=data["defective_quantity"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        stage = selectors.stage_queryset().get(pk=stage.pk)
        return Response(ProductionStageSerializer(stage).data)


# --- Material usage and waste ------------------------------------------------


@extend_schema(tags=[PRODUCTION_TAG])
class StageMaterialUsageListCreateView(generics.ListAPIView):
    serializer_class = ProductionMaterialUsageSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "production_read"
    method_throttle_scopes = {
        "GET": "production_read",
        "POST": "production_mutation",
    }

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            self.required_production_permission = PRODUCTION_PERMISSIONS["view"]
        else:
            self.required_production_permission = (
                PRODUCTION_PERMISSIONS["record_usage"],
                INVENTORY_CONSUME_PERMISSION,
            )
        return [HasProductionPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ProductionMaterialUsage.objects.none()
        params = dict(self.request.query_params)
        params["stage"] = str(self.kwargs["pk"])
        return selectors.material_usage_queryset(params)

    @extend_schema(
        request=MaterialUsageCreateSerializer,
        responses={201: ProductionMaterialUsageSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = MaterialUsageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        usage = call_production_service(
            services.record_material_usage,
            actor=request.user,
            stage_id=pk,
            material_id=data["material"],
            location_id=data["location"],
            quantity=data["quantity"],
            reason=data["reason"],
            lot_id=data.get("lot"),
            reservation_id=data.get("reservation"),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        usage = selectors.material_usage_queryset().get(pk=usage.pk)
        return Response(
            ProductionMaterialUsageSerializer(usage).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PRODUCTION_TAG])
class StageWasteListCreateView(generics.ListAPIView):
    serializer_class = ProductionWasteSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "production_read"
    method_throttle_scopes = {
        "GET": "production_read",
        "POST": "production_mutation",
    }

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            self.required_production_permission = PRODUCTION_PERMISSIONS["view"]
        else:
            self.required_production_permission = (
                PRODUCTION_PERMISSIONS["record_usage"],
                INVENTORY_CONSUME_PERMISSION,
            )
        return [HasProductionPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ProductionWaste.objects.none()
        params = dict(self.request.query_params)
        params["stage"] = str(self.kwargs["pk"])
        return selectors.waste_queryset(params)

    @extend_schema(
        request=WasteCreateSerializer,
        responses={201: ProductionWasteSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = WasteCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        waste = call_production_service(
            services.record_production_waste,
            actor=request.user,
            stage_id=pk,
            quantity=data["quantity"],
            reason=data["reason"],
            unit=data.get("unit"),
            material_id=data.get("material"),
            location_id=data.get("location"),
            lot_id=data.get("lot"),
            reservation_id=data.get("reservation"),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        waste = selectors.waste_queryset().get(pk=waste.pk)
        return Response(
            ProductionWasteSerializer(waste).data,
            status=status.HTTP_201_CREATED,
        )


# --- Issues ------------------------------------------------------------------


@extend_schema(tags=[PRODUCTION_TAG])
class JobIssueListCreateView(generics.ListAPIView):
    serializer_class = ProductionIssueSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "production_read"
    method_throttle_scopes = {
        "GET": "production_read",
        "POST": "production_mutation",
    }

    def get_permissions(self):
        self.required_production_permission = (
            PRODUCTION_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PRODUCTION_PERMISSIONS["manage_job"]
        )
        return [HasProductionPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ProductionIssue.objects.none()
        params = dict(self.request.query_params)
        params["job"] = str(self.kwargs["pk"])
        return selectors.issue_queryset(params)

    @extend_schema(
        request=ProductionIssueCreateSerializer,
        responses={201: ProductionIssueSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ProductionIssueCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        issue = call_production_service(
            services.create_production_issue,
            actor=request.user,
            job_id=pk,
            stage_id=data.get("stage"),
            issue_type=data["issue_type"],
            title=data["title"],
            description=data.get("description", ""),
            is_blocking=data.get("is_blocking", False),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        issue = selectors.issue_queryset().get(pk=issue.pk)
        return Response(
            ProductionIssueSerializer(issue).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PRODUCTION_TAG])
class IssueResolveView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["manage_job"]
    throttle_scope = "production_mutation"

    @extend_schema(
        request=ProductionIssueResolveSerializer,
        responses={200: ProductionIssueSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ProductionIssueResolveSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        issue = call_production_service(
            services.resolve_production_issue,
            actor=request.user,
            issue_id=pk,
            resolution_note=data["resolution_note"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        issue = selectors.issue_queryset().get(pk=issue.pk)
        return Response(ProductionIssueSerializer(issue).data)


# --- Quality checks ----------------------------------------------------------


@extend_schema(tags=[PRODUCTION_TAG])
class JobQualityCheckListCreateView(generics.ListAPIView):
    serializer_class = ProductionQualityCheckSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "production_read"
    method_throttle_scopes = {
        "GET": "production_read",
        "POST": "production_quality",
    }

    def get_permissions(self):
        self.required_production_permission = (
            PRODUCTION_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PRODUCTION_PERMISSIONS["manage_qc"]
        )
        return [HasProductionPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ProductionQualityCheck.objects.none()
        params = dict(self.request.query_params)
        params["job"] = str(self.kwargs["pk"])
        return selectors.quality_check_queryset(params)

    @extend_schema(
        request=QualityCheckCreateSerializer,
        responses={201: ProductionQualityCheckSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = QualityCheckCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        check = call_production_service(
            services.create_quality_check,
            actor=request.user,
            job_id=pk,
            stage_id=data.get("stage"),
            checklist=data.get("checklist", []),
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        check = selectors.quality_check_queryset().get(pk=check.pk)
        return Response(
            ProductionQualityCheckSerializer(check).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PRODUCTION_TAG])
class QualityCheckDecideView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["manage_qc"]
    throttle_scope = "production_quality"

    @extend_schema(
        request=QualityCheckDecideSerializer,
        responses={200: ProductionQualityCheckSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = QualityCheckDecideSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        check = call_production_service(
            services.decide_quality_check,
            actor=request.user,
            check_id=pk,
            status=data["status"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        check = selectors.quality_check_queryset().get(pk=check.pk)
        return Response(ProductionQualityCheckSerializer(check).data)


# --- Outsourcing -------------------------------------------------------------


@extend_schema(tags=[PRODUCTION_TAG])
class JobOutsourcingListCreateView(generics.ListAPIView):
    serializer_class = OutsourcedProductionSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "production_read"
    method_throttle_scopes = {
        "GET": "production_read",
        "POST": "production_mutation",
    }

    def get_permissions(self):
        self.required_production_permission = (
            PRODUCTION_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PRODUCTION_PERMISSIONS["manage_outsourcing"]
        )
        return [HasProductionPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return OutsourcedProduction.objects.none()
        params = dict(self.request.query_params)
        params["job"] = str(self.kwargs["pk"])
        return selectors.outsourcing_queryset(params)

    @extend_schema(
        request=OutsourcingCreateSerializer,
        responses={201: OutsourcedProductionSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = OutsourcingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        record = call_production_service(
            services.create_outsourced_production,
            actor=request.user,
            job_id=pk,
            stage_id=data.get("stage"),
            supplier_name=data["supplier_name"],
            description=data.get("description", ""),
            cost_toman=data.get("cost_toman"),
            external_reference=data.get("external_reference", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        record = selectors.outsourcing_queryset().get(pk=record.pk)
        return Response(
            OutsourcedProductionSerializer(record).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PRODUCTION_TAG])
class OutsourcingStartView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["manage_outsourcing"]
    throttle_scope = "production_mutation"

    @extend_schema(
        request=ProductionActionSerializer,
        responses={200: OutsourcedProductionSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ProductionActionSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        record = call_production_service(
            services.start_outsourced_production,
            actor=request.user,
            outsourcing_id=pk,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        record = selectors.outsourcing_queryset().get(pk=record.pk)
        return Response(OutsourcedProductionSerializer(record).data)


@extend_schema(tags=[PRODUCTION_TAG])
class OutsourcingCompleteView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_production_permission = PRODUCTION_PERMISSIONS["manage_outsourcing"]
    throttle_scope = "production_mutation"

    @extend_schema(
        request=OutsourcingCompleteSerializer,
        responses={200: OutsourcedProductionSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = OutsourcingCompleteSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        record = call_production_service(
            services.complete_outsourced_production,
            actor=request.user,
            outsourcing_id=pk,
            cost_toman=data.get("cost_toman"),
            external_reference=data.get("external_reference", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        record = selectors.outsourcing_queryset().get(pk=record.pk)
        return Response(OutsourcedProductionSerializer(record).data)
