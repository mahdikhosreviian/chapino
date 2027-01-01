"""Staff-facing machine endpoints gated by exact permission codenames."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.machines import selectors, services
from apps.machines.api.common import (
    IDEMPOTENCY_KEY_PARAMETER,
    MACHINES_TAG,
    body_request_id,
    require_idempotency_key,
)
from apps.machines.api.exceptions import call_machine_service
from apps.machines.api.permissions import HasMachinePermission
from apps.machines.api.serializers import (
    MachineActionSerializer,
    CapabilityCreateSerializer,
    CompatibilityCreateSerializer,
    DowntimeCreateSerializer,
    DowntimeEndSerializer,
    MachineCapabilitySerializer,
    MachineCreateSerializer,
    MachineDowntimeSerializer,
    MachineMaintenanceSerializer,
    MachineMaterialCompatibilitySerializer,
    MachineOperatorAssignmentSerializer,
    MachineProductionLogSerializer,
    MachineSerializer,
    MachineUpdateSerializer,
    MaintenanceCompleteSerializer,
    MaintenanceCreateSerializer,
    OperatorAssignmentCreateSerializer,
)
from apps.machines.api.throttling import MethodScopedRateThrottle
from apps.machines.constants import MACHINE_PERMISSIONS
from apps.machines.errors import MachinePermissionDenied
from apps.machines.models import (
    Machine,
    MachineCapability,
    MachineDowntime,
    MachineMaintenance,
    MachineMaterialCompatibility,
    MachineOperatorAssignment,
    MachineProductionLog,
)

STAFF_PERMISSIONS = [HasMachinePermission]


def _require_permission(request, permission: str) -> None:
    if not request.user.has_perm(permission):
        raise MachinePermissionDenied(f"Missing permission: {permission}")


class _MachineListCreateView(generics.ListAPIView):
    serializer_class = MachineSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "machines_read"
    method_throttle_scopes = {
        "GET": "machines_read",
        "POST": "machines_mutation",
    }

    def get_permissions(self):
        self.required_machine_permission = (
            MACHINE_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else MACHINE_PERMISSIONS["manage"]
        )
        return [HasMachinePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Machine.objects.none()
        return selectors.machine_queryset(self.request.query_params)


@extend_schema(tags=[MACHINES_TAG])
class MachineListCreateView(_MachineListCreateView):
    @extend_schema(
        request=MachineCreateSerializer,
        responses={201: MachineSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = MachineCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        machine = call_machine_service(
            services.create_machine,
            actor=request.user,
            code=data["code"],
            name=data["name"],
            description=data.get("description", ""),
            max_width_mm=data.get("max_width_mm"),
            max_height_mm=data.get("max_height_mm"),
            max_units_per_hour=data.get("max_units_per_hour"),
            notes=data.get("notes", ""),
            is_active=data.get("is_active", True),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        machine = selectors.machine_queryset().get(pk=machine.pk)
        return Response(
            MachineSerializer(machine).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[MACHINES_TAG])
class MachineDetailView(generics.RetrieveAPIView):
    serializer_class = MachineSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "machines_read"
    method_throttle_scopes = {
        "GET": "machines_read",
        "PATCH": "machines_mutation",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        self.required_machine_permission = (
            MACHINE_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else MACHINE_PERMISSIONS["manage"]
        )
        return [HasMachinePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Machine.objects.none()
        return selectors.machine_queryset()

    @extend_schema(
        request=MachineUpdateSerializer,
        responses={200: MachineSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        serializer = MachineUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {
            k: v
            for k, v in data.items()
            if k
            in (
                "name",
                "description",
                "max_width_mm",
                "max_height_mm",
                "max_units_per_hour",
                "notes",
                "is_active",
            )
        }
        machine = call_machine_service(
            services.update_machine,
            actor=request.user,
            machine_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        machine = selectors.machine_queryset().get(pk=machine.pk)
        return Response(MachineSerializer(machine).data)


@extend_schema(tags=[MACHINES_TAG])
class CapabilityListCreateView(generics.ListAPIView):
    serializer_class = MachineCapabilitySerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "machines_read"
    method_throttle_scopes = {
        "GET": "machines_read",
        "POST": "machines_mutation",
    }

    def get_permissions(self):
        self.required_machine_permission = (
            MACHINE_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else MACHINE_PERMISSIONS["manage"]
        )
        return [HasMachinePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineCapability.objects.none()
        return selectors.capability_queryset(self.request.query_params)

    @extend_schema(
        request=CapabilityCreateSerializer,
        responses={201: MachineCapabilitySerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = CapabilityCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        capability = call_machine_service(
            services.create_machine_capability,
            actor=request.user,
            machine_id=data["machine"],
            production_method_id=data["production_method"],
            min_width_mm=data.get("min_width_mm"),
            max_width_mm=data.get("max_width_mm"),
            min_height_mm=data.get("min_height_mm"),
            max_height_mm=data.get("max_height_mm"),
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        capability = selectors.capability_queryset().get(pk=capability.pk)
        return Response(
            MachineCapabilitySerializer(capability).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[MACHINES_TAG])
class CapabilityDetailView(generics.RetrieveAPIView):
    serializer_class = MachineCapabilitySerializer
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["view"]
    throttle_scope = "machines_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineCapability.objects.none()
        return selectors.capability_queryset()


@extend_schema(tags=[MACHINES_TAG])
class CompatibilityListCreateView(generics.ListAPIView):
    serializer_class = MachineMaterialCompatibilitySerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "machines_read"
    method_throttle_scopes = {
        "GET": "machines_read",
        "POST": "machines_mutation",
    }

    def get_permissions(self):
        self.required_machine_permission = (
            MACHINE_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else MACHINE_PERMISSIONS["manage"]
        )
        return [HasMachinePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineMaterialCompatibility.objects.none()
        return selectors.compatibility_queryset(self.request.query_params)

    @extend_schema(
        request=CompatibilityCreateSerializer,
        responses={201: MachineMaterialCompatibilitySerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = CompatibilityCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        compatibility = call_machine_service(
            services.create_machine_compatibility,
            actor=request.user,
            machine_id=data["machine"],
            material_id=data["material"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        compatibility = selectors.compatibility_queryset().get(pk=compatibility.pk)
        return Response(
            MachineMaterialCompatibilitySerializer(compatibility).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[MACHINES_TAG])
class CompatibilityDetailView(generics.RetrieveAPIView):
    serializer_class = MachineMaterialCompatibilitySerializer
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["view"]
    throttle_scope = "machines_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineMaterialCompatibility.objects.none()
        return selectors.compatibility_queryset()


@extend_schema(tags=[MACHINES_TAG])
class OperatorAssignmentListCreateView(generics.ListAPIView):
    serializer_class = MachineOperatorAssignmentSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "machines_read"
    method_throttle_scopes = {
        "GET": "machines_read",
        "POST": "machines_mutation",
    }

    def get_permissions(self):
        self.required_machine_permission = (
            MACHINE_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else MACHINE_PERMISSIONS["manage"]
        )
        return [HasMachinePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineOperatorAssignment.objects.none()
        return selectors.operator_assignment_queryset(self.request.query_params)

    @extend_schema(
        request=OperatorAssignmentCreateSerializer,
        responses={201: MachineOperatorAssignmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = OperatorAssignmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        assignment = call_machine_service(
            services.assign_machine_operator,
            actor=request.user,
            machine_id=data["machine"],
            operator_id=data["operator"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        assignment = selectors.operator_assignment_queryset().get(pk=assignment.pk)
        return Response(
            MachineOperatorAssignmentSerializer(assignment).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[MACHINES_TAG])
class OperatorAssignmentDetailView(generics.RetrieveAPIView):
    serializer_class = MachineOperatorAssignmentSerializer
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["view"]
    throttle_scope = "machines_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineOperatorAssignment.objects.none()
        return selectors.operator_assignment_queryset()


@extend_schema(tags=[MACHINES_TAG])
class OperatorAssignmentDeactivateView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["manage"]
    throttle_scope = "machines_mutation"

    @extend_schema(
        request=MachineActionSerializer,
        responses={200: MachineOperatorAssignmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = MachineActionSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        assignment = call_machine_service(
            services.deactivate_machine_operator,
            actor=request.user,
            assignment_id=pk,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        assignment = selectors.operator_assignment_queryset().get(pk=assignment.pk)
        return Response(MachineOperatorAssignmentSerializer(assignment).data)


@extend_schema(tags=[MACHINES_TAG])
class MaintenanceListCreateView(generics.ListAPIView):
    serializer_class = MachineMaintenanceSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "machines_read"
    method_throttle_scopes = {
        "GET": "machines_read",
        "POST": "machines_mutation",
    }

    def get_permissions(self):
        self.required_machine_permission = (
            MACHINE_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else MACHINE_PERMISSIONS["manage"]
        )
        return [HasMachinePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineMaintenance.objects.none()
        return selectors.maintenance_queryset(self.request.query_params)

    @extend_schema(
        request=MaintenanceCreateSerializer,
        responses={201: MachineMaintenanceSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = MaintenanceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        maintenance = call_machine_service(
            services.schedule_maintenance,
            actor=request.user,
            machine_id=data["machine"],
            title=data["title"],
            description=data.get("description", ""),
            maintenance_type=data["maintenance_type"],
            scheduled_start_at=data["scheduled_start_at"],
            scheduled_end_at=data["scheduled_end_at"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        maintenance = selectors.maintenance_queryset().get(pk=maintenance.pk)
        return Response(
            MachineMaintenanceSerializer(maintenance).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[MACHINES_TAG])
class MaintenanceDetailView(generics.RetrieveAPIView):
    serializer_class = MachineMaintenanceSerializer
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["view"]
    throttle_scope = "machines_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineMaintenance.objects.none()
        return selectors.maintenance_queryset()


@extend_schema(tags=[MACHINES_TAG])
class MaintenanceStartView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["manage"]
    throttle_scope = "machines_mutation"

    @extend_schema(
        request=MachineActionSerializer,
        responses={200: MachineMaintenanceSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = MachineActionSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        maintenance = call_machine_service(
            services.start_maintenance,
            actor=request.user,
            maintenance_id=pk,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        maintenance = selectors.maintenance_queryset().get(pk=maintenance.pk)
        return Response(MachineMaintenanceSerializer(maintenance).data)


@extend_schema(tags=[MACHINES_TAG])
class MaintenanceCompleteView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["manage"]
    throttle_scope = "machines_mutation"

    @extend_schema(
        request=MaintenanceCompleteSerializer,
        responses={200: MachineMaintenanceSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = MaintenanceCompleteSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        maintenance = call_machine_service(
            services.complete_maintenance,
            actor=request.user,
            maintenance_id=pk,
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        maintenance = selectors.maintenance_queryset().get(pk=maintenance.pk)
        return Response(MachineMaintenanceSerializer(maintenance).data)


@extend_schema(tags=[MACHINES_TAG])
class DowntimeListCreateView(generics.ListAPIView):
    serializer_class = MachineDowntimeSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "machines_read"
    method_throttle_scopes = {
        "GET": "machines_read",
        "POST": "machines_downtime",
    }

    def get_permissions(self):
        self.required_machine_permission = (
            MACHINE_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else MACHINE_PERMISSIONS["log_downtime"]
        )
        return [HasMachinePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineDowntime.objects.none()
        return selectors.downtime_queryset(self.request.query_params)

    @extend_schema(
        request=DowntimeCreateSerializer,
        responses={201: MachineDowntimeSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = DowntimeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        downtime = call_machine_service(
            services.start_downtime,
            actor=request.user,
            machine_id=data["machine"],
            downtime_type=data["downtime_type"],
            reason=data["reason"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        downtime = selectors.downtime_queryset().get(pk=downtime.pk)
        return Response(
            MachineDowntimeSerializer(downtime).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[MACHINES_TAG])
class DowntimeDetailView(generics.RetrieveAPIView):
    serializer_class = MachineDowntimeSerializer
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["view"]
    throttle_scope = "machines_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineDowntime.objects.none()
        return selectors.downtime_queryset()


@extend_schema(tags=[MACHINES_TAG])
class DowntimeEndView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["log_downtime"]
    throttle_scope = "machines_downtime"

    @extend_schema(
        request=DowntimeEndSerializer,
        responses={200: MachineDowntimeSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = DowntimeEndSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        downtime = call_machine_service(
            services.end_downtime,
            actor=request.user,
            downtime_id=pk,
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        downtime = selectors.downtime_queryset().get(pk=downtime.pk)
        return Response(MachineDowntimeSerializer(downtime).data)


@extend_schema(tags=[MACHINES_TAG])
class ProductionLogListView(generics.ListAPIView):
    serializer_class = MachineProductionLogSerializer
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["view"]
    throttle_scope = "machines_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineProductionLog.objects.none()
        return selectors.production_log_queryset(self.request.query_params)


@extend_schema(tags=[MACHINES_TAG])
class ProductionLogDetailView(generics.RetrieveAPIView):
    serializer_class = MachineProductionLogSerializer
    permission_classes = STAFF_PERMISSIONS
    required_machine_permission = MACHINE_PERMISSIONS["view"]
    throttle_scope = "machines_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MachineProductionLog.objects.none()
        return selectors.production_log_queryset()
