"""Staff-facing inventory endpoints gated by exact permission codenames."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.inventory import selectors, services
from apps.inventory.api.common import (
    IDEMPOTENCY_KEY_PARAMETER,
    INVENTORY_TAG,
    body_request_id,
    require_idempotency_key,
)
from apps.inventory.api.exceptions import call_inventory_service
from apps.inventory.api.permissions import HasInventoryPermission
from apps.inventory.api.serializers import (
    LotCreateSerializer,
    LotUpdateSerializer,
    MaterialCategoryCreateSerializer,
    MaterialCategorySerializer,
    MaterialCategoryUpdateSerializer,
    MaterialCreateSerializer,
    MaterialLotSerializer,
    MaterialSerializer,
    MaterialUpdateSerializer,
    MaterialUsageSerializer,
    StockAdjustmentCreateSerializer,
    StockAdjustmentSerializer,
    StockBalanceSerializer,
    StockCountConfirmSerializer,
    StockCountCreateSerializer,
    StockCountSerializer,
    StockLocationSerializer,
    StockMovementSerializer,
    StockReceiptCreateSerializer,
    StockReservationCreateSerializer,
    StockReservationReleaseSerializer,
    StockReservationSerializer,
    StockTransferCreateSerializer,
    WarehouseCreateSerializer,
    WarehouseSerializer,
    WarehouseUpdateSerializer,
    LocationCreateSerializer,
    LocationUpdateSerializer,
)
from apps.inventory.api.throttling import MethodScopedRateThrottle
from apps.inventory.constants import INVENTORY_PERMISSIONS
from apps.inventory.models import (
    Material,
    MaterialCategory,
    MaterialLot,
    MaterialUsage,
    StockAdjustment,
    StockCount,
    StockLocation,
    StockMovement,
    StockReservation,
    Warehouse,
)

STAFF_PERMISSIONS = [HasInventoryPermission]


def _mutation_scopes(post_scope="inventory_mutation"):
    return {"GET": "inventory_read", "POST": post_scope, "PATCH": "inventory_mutation"}


def _require_permission(request, permission: str) -> None:
    from apps.inventory.errors import InventoryPermissionDenied

    if not request.user.has_perm(permission):
        raise InventoryPermissionDenied(f"Missing permission: {permission}")


# --- Setup endpoints ---------------------------------------------------------


@extend_schema(tags=[INVENTORY_TAG])
class _SetupListCreateView(generics.ListAPIView):
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "inventory_read"
    method_throttle_scopes = {"GET": "inventory_read", "POST": "inventory_mutation"}
    create_serializer_class = None

    def get_permissions(self):
        self.required_inventory_permission = (
            INVENTORY_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else INVENTORY_PERMISSIONS["manage_setup"]
        )
        return [HasInventoryPermission()]

    def post(self, request):
        serializer = self.create_serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        obj = self.perform_create(serializer.validated_data, key, request)
        return Response(self.output_serializer(obj).data, status=status.HTTP_201_CREATED)

    def output_serializer(self, obj):
        return self.get_serializer(obj)


@extend_schema(tags=[INVENTORY_TAG])
class MaterialCategoryListCreateView(_SetupListCreateView):
    serializer_class = MaterialCategorySerializer
    create_serializer_class = MaterialCategoryCreateSerializer

    @extend_schema(
        request=MaterialCategoryCreateSerializer,
        responses={201: MaterialCategorySerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        return super().post(request)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MaterialCategory.objects.none()
        return selectors.material_category_queryset()

    def perform_create(self, data, key, request):
        return call_inventory_service(
            services.create_material_category,
            actor=request.user,
            code=data["code"],
            name=data["name"],
            description=data.get("description", ""),
            is_active=data.get("is_active", True),
            idempotency_key=key,
            request_id=body_request_id(data),
        )


@extend_schema(tags=[INVENTORY_TAG])
class MaterialCategoryDetailView(generics.RetrieveAPIView):
    serializer_class = MaterialCategorySerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MaterialCategory.objects.none()
        return selectors.material_category_queryset()

    @extend_schema(
        request=MaterialCategoryUpdateSerializer,
        responses={200: MaterialCategorySerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        _require_permission(request, INVENTORY_PERMISSIONS["manage_setup"])
        serializer = MaterialCategoryUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {
            k: v
            for k, v in data.items()
            if k in ("name", "description", "is_active")
        }
        obj = call_inventory_service(
            services.update_material_category,
            actor=request.user,
            category_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        return Response(MaterialCategorySerializer(obj).data)


@extend_schema(tags=[INVENTORY_TAG])
class WarehouseListCreateView(_SetupListCreateView):
    serializer_class = WarehouseSerializer
    create_serializer_class = WarehouseCreateSerializer

    @extend_schema(
        request=WarehouseCreateSerializer,
        responses={201: WarehouseSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        return super().post(request)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Warehouse.objects.none()
        return selectors.warehouse_queryset()

    def perform_create(self, data, key, request):
        return call_inventory_service(
            services.create_warehouse,
            actor=request.user,
            code=data["code"],
            name=data["name"],
            address=data.get("address", ""),
            is_active=data.get("is_active", True),
            idempotency_key=key,
            request_id=body_request_id(data),
        )


@extend_schema(tags=[INVENTORY_TAG])
class WarehouseDetailView(generics.RetrieveAPIView):
    serializer_class = WarehouseSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Warehouse.objects.none()
        return selectors.warehouse_queryset()

    @extend_schema(
        request=WarehouseUpdateSerializer,
        responses={200: WarehouseSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        _require_permission(request, INVENTORY_PERMISSIONS["manage_setup"])
        serializer = WarehouseUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {
            k: v for k, v in data.items() if k in ("name", "address", "is_active")
        }
        obj = call_inventory_service(
            services.update_warehouse,
            actor=request.user,
            warehouse_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        return Response(WarehouseSerializer(obj).data)


@extend_schema(tags=[INVENTORY_TAG])
class LocationListCreateView(_SetupListCreateView):
    serializer_class = StockLocationSerializer
    create_serializer_class = LocationCreateSerializer

    @extend_schema(
        request=LocationCreateSerializer,
        responses={201: StockLocationSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        return super().post(request)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockLocation.objects.none()
        return selectors.location_queryset()

    def perform_create(self, data, key, request):
        return call_inventory_service(
            services.create_stock_location,
            actor=request.user,
            warehouse_id=data["warehouse"],
            code=data["code"],
            name=data["name"],
            is_active=data.get("is_active", True),
            idempotency_key=key,
            request_id=body_request_id(data),
        )


@extend_schema(tags=[INVENTORY_TAG])
class LocationDetailView(generics.RetrieveAPIView):
    serializer_class = StockLocationSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockLocation.objects.none()
        return selectors.location_queryset()

    @extend_schema(
        request=LocationUpdateSerializer,
        responses={200: StockLocationSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        _require_permission(request, INVENTORY_PERMISSIONS["manage_setup"])
        serializer = LocationUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {
            k: v for k, v in data.items() if k in ("name", "is_active")
        }
        obj = call_inventory_service(
            services.update_stock_location,
            actor=request.user,
            location_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        return Response(StockLocationSerializer(obj).data)


@extend_schema(tags=[INVENTORY_TAG])
class MaterialListCreateView(_SetupListCreateView):
    serializer_class = MaterialSerializer
    create_serializer_class = MaterialCreateSerializer

    @extend_schema(
        request=MaterialCreateSerializer,
        responses={201: MaterialSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        return super().post(request)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Material.objects.none()
        return selectors.material_queryset()

    def perform_create(self, data, key, request):
        return call_inventory_service(
            services.create_material,
            actor=request.user,
            category_id=data["category"],
            code=data["code"],
            name=data["name"],
            unit=data["unit"],
            minimum_stock_quantity=data.get("minimum_stock_quantity"),
            is_lot_tracked=data.get("is_lot_tracked", False),
            description=data.get("description", ""),
            is_active=data.get("is_active", True),
            idempotency_key=key,
            request_id=body_request_id(data),
        )


@extend_schema(tags=[INVENTORY_TAG])
class MaterialDetailView(generics.RetrieveAPIView):
    serializer_class = MaterialSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Material.objects.none()
        return selectors.material_queryset()

    @extend_schema(
        request=MaterialUpdateSerializer,
        responses={200: MaterialSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        _require_permission(request, INVENTORY_PERMISSIONS["manage_setup"])
        serializer = MaterialUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {
            k: v
            for k, v in data.items()
            if k
            in (
                "name",
                "unit",
                "minimum_stock_quantity",
                "is_lot_tracked",
                "description",
                "is_active",
            )
        }
        obj = call_inventory_service(
            services.update_material,
            actor=request.user,
            material_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        return Response(MaterialSerializer(obj).data)


@extend_schema(tags=[INVENTORY_TAG])
class LotListCreateView(_SetupListCreateView):
    serializer_class = MaterialLotSerializer
    create_serializer_class = LotCreateSerializer

    @extend_schema(
        request=LotCreateSerializer,
        responses={201: MaterialLotSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        return super().post(request)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MaterialLot.objects.none()
        return selectors.lot_queryset()

    def perform_create(self, data, key, request):
        return call_inventory_service(
            services.create_material_lot,
            actor=request.user,
            material_id=data["material"],
            code=data["code"],
            expires_on=data.get("expires_on"),
            notes=data.get("notes", ""),
            is_active=data.get("is_active", True),
            idempotency_key=key,
            request_id=body_request_id(data),
        )


@extend_schema(tags=[INVENTORY_TAG])
class LotDetailView(generics.RetrieveAPIView):
    serializer_class = MaterialLotSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MaterialLot.objects.none()
        return selectors.lot_queryset()

    @extend_schema(
        request=LotUpdateSerializer,
        responses={200: MaterialLotSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        _require_permission(request, INVENTORY_PERMISSIONS["manage_setup"])
        serializer = LotUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {
            k: v for k, v in data.items() if k in ("expires_on", "notes", "is_active")
        }
        obj = call_inventory_service(
            services.update_material_lot,
            actor=request.user,
            lot_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        return Response(MaterialLotSerializer(obj).data)


# --- Balances and ledger -----------------------------------------------------


@extend_schema(tags=[INVENTORY_TAG])
class StockBalanceListView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"

    @extend_schema(responses={200: StockBalanceSerializer(many=True)})
    def get(self, request):
        rows = selectors.stock_balances(request.query_params)
        return Response(StockBalanceSerializer(rows, many=True).data)


@extend_schema(tags=[INVENTORY_TAG])
class MovementListView(generics.ListAPIView):
    serializer_class = StockMovementSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockMovement.objects.none()
        return selectors.movement_queryset(self.request.query_params)


@extend_schema(tags=[INVENTORY_TAG])
class MovementDetailView(generics.RetrieveAPIView):
    serializer_class = StockMovementSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockMovement.objects.none()
        return selectors.movement_queryset()


@extend_schema(tags=[INVENTORY_TAG])
class StockReceiptCreateView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["move_stock"]
    throttle_scope = "inventory_mutation"

    @extend_schema(
        request=StockReceiptCreateSerializer,
        responses={201: StockMovementSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = StockReceiptCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        movement = call_inventory_service(
            services.record_stock_receipt,
            actor=request.user,
            material_id=data["material"],
            location_id=data["location"],
            quantity=data["quantity"],
            reason=data["reason"],
            lot_id=data.get("lot"),
            reference_type=data.get("reference_type", ""),
            reference_id=data.get("reference_id"),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        movement = selectors.movement_queryset().get(pk=movement.pk)
        return Response(
            StockMovementSerializer(movement).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[INVENTORY_TAG])
class StockTransferCreateView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["move_stock"]
    throttle_scope = "inventory_mutation"

    @extend_schema(
        request=StockTransferCreateSerializer,
        responses={201: StockMovementSerializer(many=True)},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = StockTransferCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        result = call_inventory_service(
            services.transfer_stock,
            actor=request.user,
            material_id=data["material"],
            from_location_id=data["from_location"],
            to_location_id=data["to_location"],
            quantity=data["quantity"],
            reason=data["reason"],
            lot_id=data.get("lot"),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        movement_ids = [result["outbound"].pk, result["inbound"].pk]
        movements = list(
            selectors.movement_queryset().filter(pk__in=movement_ids).order_by(
                "sequence_number"
            )
        )
        return Response(
            StockMovementSerializer(movements, many=True).data,
            status=status.HTTP_201_CREATED,
        )


# --- Adjustments, reservations, counts, usages -------------------------------


@extend_schema(tags=[INVENTORY_TAG])
class AdjustmentListCreateView(generics.ListAPIView):
    serializer_class = StockAdjustmentSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "inventory_read"
    method_throttle_scopes = {
        "GET": "inventory_read",
        "POST": "inventory_adjustment",
    }

    def get_permissions(self):
        self.required_inventory_permission = (
            INVENTORY_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else INVENTORY_PERMISSIONS["adjust_stock"]
        )
        return [HasInventoryPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockAdjustment.objects.none()
        return selectors.adjustment_queryset(self.request.query_params)

    @extend_schema(
        request=StockAdjustmentCreateSerializer,
        responses={201: StockAdjustmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = StockAdjustmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        adjustment = call_inventory_service(
            services.create_stock_adjustment,
            actor=request.user,
            material_id=data["material"],
            location_id=data["location"],
            quantity_delta=data["quantity_delta"],
            reason=data["reason"],
            lot_id=data.get("lot"),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        adjustment = selectors.adjustment_queryset().get(pk=adjustment.pk)
        return Response(
            StockAdjustmentSerializer(adjustment).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[INVENTORY_TAG])
class AdjustmentDetailView(generics.RetrieveAPIView):
    serializer_class = StockAdjustmentSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockAdjustment.objects.none()
        return selectors.adjustment_queryset()


@extend_schema(tags=[INVENTORY_TAG])
class ReservationListCreateView(generics.ListAPIView):
    serializer_class = StockReservationSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "inventory_read"
    method_throttle_scopes = {
        "GET": "inventory_read",
        "POST": "inventory_reservation",
    }

    def get_permissions(self):
        self.required_inventory_permission = (
            INVENTORY_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else INVENTORY_PERMISSIONS["reserve_stock"]
        )
        return [HasInventoryPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockReservation.objects.none()
        return selectors.reservation_queryset(self.request.query_params)

    @extend_schema(
        request=StockReservationCreateSerializer,
        responses={201: StockReservationSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = StockReservationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        reservation = call_inventory_service(
            services.reserve_stock,
            actor=request.user,
            material_id=data["material"],
            location_id=data["location"],
            order_id=data["order"],
            quantity=data["quantity"],
            production_job_id=data.get("production_job_id"),
            lot_id=data.get("lot"),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        reservation = selectors.reservation_queryset().get(pk=reservation.pk)
        return Response(
            StockReservationSerializer(reservation).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[INVENTORY_TAG])
class ReservationDetailView(generics.RetrieveAPIView):
    serializer_class = StockReservationSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockReservation.objects.none()
        return selectors.reservation_queryset()


@extend_schema(tags=[INVENTORY_TAG])
class ReservationReleaseView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["reserve_stock"]
    throttle_scope = "inventory_reservation"

    @extend_schema(
        request=StockReservationReleaseSerializer,
        responses={200: StockReservationSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = StockReservationReleaseSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        reservation = call_inventory_service(
            services.release_stock_reservation,
            actor=request.user,
            reservation_id=pk,
            release_reason=data.get("release_reason", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        reservation = selectors.reservation_queryset().get(pk=reservation.pk)
        return Response(StockReservationSerializer(reservation).data)


@extend_schema(tags=[INVENTORY_TAG])
class StockCountListCreateView(generics.ListAPIView):
    serializer_class = StockCountSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "inventory_read"
    method_throttle_scopes = {
        "GET": "inventory_read",
        "POST": "inventory_adjustment",
    }

    def get_permissions(self):
        self.required_inventory_permission = (
            INVENTORY_PERMISSIONS["view"]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else INVENTORY_PERMISSIONS["adjust_stock"]
        )
        return [HasInventoryPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockCount.objects.none()
        return selectors.stock_count_queryset(self.request.query_params)

    @extend_schema(
        request=StockCountCreateSerializer,
        responses={201: StockCountSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = StockCountCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        count = call_inventory_service(
            services.create_stock_count,
            actor=request.user,
            material_id=data["material"],
            location_id=data["location"],
            counted_quantity=data["counted_quantity"],
            lot_id=data.get("lot"),
            reason=data.get("reason", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        count = selectors.stock_count_queryset().get(pk=count.pk)
        return Response(
            StockCountSerializer(count).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[INVENTORY_TAG])
class StockCountDetailView(generics.RetrieveAPIView):
    serializer_class = StockCountSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockCount.objects.none()
        return selectors.stock_count_queryset()


@extend_schema(tags=[INVENTORY_TAG])
class StockCountConfirmView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["adjust_stock"]
    throttle_scope = "inventory_adjustment"

    @extend_schema(
        request=StockCountConfirmSerializer,
        responses={200: StockCountSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = StockCountConfirmSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        count = call_inventory_service(
            services.confirm_stock_count,
            actor=request.user,
            count_id=pk,
            reason=data.get("reason", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        count = selectors.stock_count_queryset().get(pk=count.pk)
        return Response(StockCountSerializer(count).data)


@extend_schema(tags=[INVENTORY_TAG])
class UsageListView(generics.ListAPIView):
    serializer_class = MaterialUsageSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MaterialUsage.objects.none()
        return selectors.usage_queryset(self.request.query_params)


@extend_schema(tags=[INVENTORY_TAG])
class UsageDetailView(generics.RetrieveAPIView):
    serializer_class = MaterialUsageSerializer
    permission_classes = STAFF_PERMISSIONS
    required_inventory_permission = INVENTORY_PERMISSIONS["view"]
    throttle_scope = "inventory_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MaterialUsage.objects.none()
        return selectors.usage_queryset()
