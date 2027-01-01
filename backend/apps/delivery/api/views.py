"""Staff-only delivery endpoints gated by exact permission codenames."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.delivery import selectors, services
from apps.delivery.api.common import (
    DELIVERY_TAG,
    IDEMPOTENCY_KEY_PARAMETER,
    body_request_id,
    require_idempotency_key,
)
from apps.delivery.api.exceptions import call_delivery_service
from apps.delivery.api.permissions import HasDeliveryPermission
from apps.delivery.api.serializers import (
    CancelShipmentSerializer,
    ConfirmShipmentSerializer,
    DeliveryConfirmationSerializer,
    DeliverySerializer,
    DispatchShipmentSerializer,
    FailShipmentSerializer,
    InTransitShipmentSerializer,
    ShipmentCreateSerializer,
    ShipmentSerializer,
    ShippingProviderCreateSerializer,
    ShippingProviderSerializer,
    ShippingProviderUpdateSerializer,
    ShippingRateCreateSerializer,
    ShippingRateSerializer,
    ShippingRateUpdateSerializer,
)
from apps.delivery.api.throttling import MethodScopedRateThrottle
from apps.delivery.constants import DELIVERY_PERMISSIONS
from apps.delivery.models import (
    Delivery,
    DeliveryConfirmation,
    Shipment,
    ShippingProvider,
    ShippingRate,
)

STAFF_PERMISSIONS = [HasDeliveryPermission]
VIEW_PERMISSION = DELIVERY_PERMISSIONS["view"]


def _request_body(request) -> dict:
    data = request.data
    return data if data is not None else {}


class DeliveryReadDetailView(generics.RetrieveAPIView):
    permission_classes = STAFF_PERMISSIONS
    required_delivery_permission = VIEW_PERMISSION
    throttle_scope = "delivery_read"


# --- Provider and rate setup -------------------------------------------------


@extend_schema(tags=[DELIVERY_TAG])
class ShippingProviderListCreateView(generics.ListAPIView):
    serializer_class = ShippingProviderSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "delivery_read"
    method_throttle_scopes = {
        "GET": "delivery_read",
        "POST": "delivery_mutation",
    }

    def get_permissions(self):
        self.required_delivery_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else DELIVERY_PERMISSIONS["manage_setup"]
        )
        return [HasDeliveryPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ShippingProvider.objects.none()
        return selectors.provider_queryset(self.request.query_params)

    @extend_schema(
        request=ShippingProviderCreateSerializer,
        responses={201: ShippingProviderSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = ShippingProviderCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        provider = call_delivery_service(
            services.create_shipping_provider,
            actor=request.user,
            code=data["code"],
            name=data["name"],
            provider_type=data["provider_type"],
            phone=data.get("phone", ""),
            email=data.get("email", ""),
            tracking_url_template=data.get("tracking_url_template", ""),
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        provider = selectors.provider_queryset().get(pk=provider.pk)
        return Response(
            ShippingProviderSerializer(provider).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[DELIVERY_TAG])
class ShippingProviderDetailView(generics.RetrieveAPIView):
    serializer_class = ShippingProviderSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "delivery_read"
    method_throttle_scopes = {
        "GET": "delivery_read",
        "PATCH": "delivery_mutation",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        self.required_delivery_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else DELIVERY_PERMISSIONS["manage_setup"]
        )
        return [HasDeliveryPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ShippingProvider.objects.none()
        return selectors.provider_queryset()

    @extend_schema(
        request=ShippingProviderUpdateSerializer,
        responses={200: ShippingProviderSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        serializer = ShippingProviderUpdateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {
            field: data[field]
            for field in (
                "name",
                "provider_type",
                "phone",
                "email",
                "tracking_url_template",
                "is_active",
                "notes",
            )
            if field in data
        }
        provider = call_delivery_service(
            services.update_shipping_provider,
            actor=request.user,
            provider_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        provider = selectors.provider_queryset().get(pk=provider.pk)
        return Response(ShippingProviderSerializer(provider).data)


@extend_schema(tags=[DELIVERY_TAG])
class ShippingRateListCreateView(generics.ListAPIView):
    serializer_class = ShippingRateSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "delivery_read"
    method_throttle_scopes = {
        "GET": "delivery_read",
        "POST": "delivery_mutation",
    }

    def get_permissions(self):
        self.required_delivery_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else DELIVERY_PERMISSIONS["manage_setup"]
        )
        return [HasDeliveryPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ShippingRate.objects.none()
        return selectors.rate_queryset(self.request.query_params)

    @extend_schema(
        request=ShippingRateCreateSerializer,
        responses={201: ShippingRateSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = ShippingRateCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        rate = call_delivery_service(
            services.create_shipping_rate,
            actor=request.user,
            provider_id=data["provider"],
            code=data["code"],
            name=data["name"],
            price_toman=data["price_toman"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        rate = selectors.rate_queryset().get(pk=rate.pk)
        return Response(
            ShippingRateSerializer(rate).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[DELIVERY_TAG])
class ShippingRateDetailView(generics.RetrieveAPIView):
    serializer_class = ShippingRateSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "delivery_read"
    method_throttle_scopes = {
        "GET": "delivery_read",
        "PATCH": "delivery_mutation",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        self.required_delivery_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else DELIVERY_PERMISSIONS["manage_setup"]
        )
        return [HasDeliveryPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ShippingRate.objects.none()
        return selectors.rate_queryset()

    @extend_schema(
        request=ShippingRateUpdateSerializer,
        responses={200: ShippingRateSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        serializer = ShippingRateUpdateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {
            field: data[field]
            for field in ("name", "price_toman", "is_active", "notes")
            if field in data
        }
        rate = call_delivery_service(
            services.update_shipping_rate,
            actor=request.user,
            rate_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        rate = selectors.rate_queryset().get(pk=rate.pk)
        return Response(ShippingRateSerializer(rate).data)


# --- Shipments ---------------------------------------------------------------


@extend_schema(tags=[DELIVERY_TAG])
class ShipmentListCreateView(generics.ListAPIView):
    serializer_class = ShipmentSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "delivery_read"
    method_throttle_scopes = {
        "GET": "delivery_read",
        "POST": "delivery_mutation",
    }

    def get_permissions(self):
        self.required_delivery_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else DELIVERY_PERMISSIONS["manage_shipment"]
        )
        return [HasDeliveryPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Shipment.objects.none()
        return selectors.shipment_queryset(self.request.query_params)

    @extend_schema(
        request=ShipmentCreateSerializer,
        responses={201: ShipmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = ShipmentCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        shipment = call_delivery_service(
            services.create_shipment,
            actor=request.user,
            order_id=data["order"],
            delivery_method=data["delivery_method"],
            provider_id=data.get("provider"),
            rate_id=data.get("rate"),
            shipping_cost_toman=data.get("shipping_cost_toman"),
            tracking_code=data.get("tracking_code", ""),
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        shipment = selectors.shipment_queryset().get(pk=shipment.pk)
        return Response(
            ShipmentSerializer(shipment).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[DELIVERY_TAG])
class ShipmentDetailView(DeliveryReadDetailView):
    serializer_class = ShipmentSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Shipment.objects.none()
        return selectors.shipment_queryset()


@extend_schema(tags=[DELIVERY_TAG])
class ShipmentCancelView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_delivery_permission = DELIVERY_PERMISSIONS["manage_shipment"]
    throttle_scope = "delivery_mutation"

    @extend_schema(
        request=CancelShipmentSerializer,
        responses={200: ShipmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = CancelShipmentSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        shipment = call_delivery_service(
            services.cancel_shipment,
            actor=request.user,
            shipment_id=pk,
            cancellation_reason=data["cancellation_reason"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        shipment = selectors.shipment_queryset().get(pk=shipment.pk)
        return Response(ShipmentSerializer(shipment).data)


@extend_schema(tags=[DELIVERY_TAG])
class ShipmentDispatchView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_delivery_permission = DELIVERY_PERMISSIONS["execute"]
    throttle_scope = "delivery_execution"

    @extend_schema(
        request=DispatchShipmentSerializer,
        responses={200: ShipmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = DispatchShipmentSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        shipment = call_delivery_service(
            services.dispatch_shipment,
            actor=request.user,
            shipment_id=pk,
            responsible_person_name=data["responsible_person_name"],
            tracking_code=data.get("tracking_code", ""),
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        shipment = selectors.shipment_queryset().get(pk=shipment.pk)
        return Response(ShipmentSerializer(shipment).data)


@extend_schema(tags=[DELIVERY_TAG])
class ShipmentInTransitView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_delivery_permission = DELIVERY_PERMISSIONS["execute"]
    throttle_scope = "delivery_execution"

    @extend_schema(
        request=InTransitShipmentSerializer,
        responses={200: ShipmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = InTransitShipmentSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        shipment = call_delivery_service(
            services.mark_shipment_in_transit,
            actor=request.user,
            shipment_id=pk,
            tracking_code=data.get("tracking_code"),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        shipment = selectors.shipment_queryset().get(pk=shipment.pk)
        return Response(ShipmentSerializer(shipment).data)


@extend_schema(tags=[DELIVERY_TAG])
class ShipmentFailView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_delivery_permission = DELIVERY_PERMISSIONS["execute"]
    throttle_scope = "delivery_execution"

    @extend_schema(
        request=FailShipmentSerializer,
        responses={200: ShipmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = FailShipmentSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        shipment = call_delivery_service(
            services.fail_shipment,
            actor=request.user,
            shipment_id=pk,
            failure_reason=data["failure_reason"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        shipment = selectors.shipment_queryset().get(pk=shipment.pk)
        return Response(ShipmentSerializer(shipment).data)


@extend_schema(tags=[DELIVERY_TAG])
class ShipmentConfirmView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_delivery_permission = DELIVERY_PERMISSIONS["confirm"]
    throttle_scope = "delivery_execution"

    @extend_schema(
        request=ConfirmShipmentSerializer,
        responses={200: ShipmentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ConfirmShipmentSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        shipment = call_delivery_service(
            services.confirm_shipment_delivery,
            actor=request.user,
            shipment_id=pk,
            recipient_name=data["recipient_name"],
            signature_recorded=data.get("signature_recorded", False),
            proof_note=data.get("proof_note", ""),
            has_discrepancy=data.get("has_discrepancy", False),
            discrepancy_notes=data.get("discrepancy_notes", ""),
            has_damage=data.get("has_damage", False),
            damage_notes=data.get("damage_notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        shipment = selectors.shipment_queryset().get(pk=shipment.pk)
        return Response(ShipmentSerializer(shipment).data)


# --- Read-only delivery records ----------------------------------------------


@extend_schema(tags=[DELIVERY_TAG])
class DeliveryListView(generics.ListAPIView):
    serializer_class = DeliverySerializer
    permission_classes = STAFF_PERMISSIONS
    required_delivery_permission = VIEW_PERMISSION
    throttle_scope = "delivery_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Delivery.objects.none()
        return selectors.delivery_queryset(self.request.query_params)


@extend_schema(tags=[DELIVERY_TAG])
class DeliveryDetailView(DeliveryReadDetailView):
    serializer_class = DeliverySerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Delivery.objects.none()
        return selectors.delivery_queryset()


@extend_schema(tags=[DELIVERY_TAG])
class DeliveryConfirmationListView(generics.ListAPIView):
    serializer_class = DeliveryConfirmationSerializer
    permission_classes = STAFF_PERMISSIONS
    required_delivery_permission = VIEW_PERMISSION
    throttle_scope = "delivery_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DeliveryConfirmation.objects.none()
        return selectors.confirmation_queryset(self.request.query_params)


@extend_schema(tags=[DELIVERY_TAG])
class DeliveryConfirmationDetailView(DeliveryReadDetailView):
    serializer_class = DeliveryConfirmationSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DeliveryConfirmation.objects.none()
        return selectors.confirmation_queryset()
