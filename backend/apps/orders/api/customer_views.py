"""Customer-facing order endpoints: own orders, conversion and cancellation."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import HasCustomerProfile
from apps.orders import services
from apps.orders.api.common import (
    IDEMPOTENCY_KEY_PARAMETER,
    ORDERS_TAG,
    body_request_id,
    require_idempotency_key,
)
from apps.orders.api.exceptions import call_order_service
from apps.orders.api.serializers import (
    CustomerCancellationRequestSerializer,
    CustomerOrderConvertSerializer,
    CustomerOrderDetailSerializer,
    CustomerOrderSummarySerializer,
    OrderCancellationRequestCreateSerializer,
    OrderCancellationWithdrawSerializer,
)
from apps.orders.constants import OrderChannel
from apps.orders.models import OrderCancellationRequest
from apps.orders.selectors import (
    CustomerOrderFilter,
    customer_order_detail_queryset,
    customer_order_queryset,
)

CUSTOMER_PERMISSIONS = [IsAuthenticated, HasCustomerProfile]


@extend_schema(tags=[ORDERS_TAG])
class CustomerOrderListView(generics.ListAPIView):
    serializer_class = CustomerOrderSummarySerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "orders_read"
    filterset_class = CustomerOrderFilter
    search_fields = ["order_number"]
    ordering_fields = ["created_at", "updated_at", "grand_total_toman", "status"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return customer_order_queryset(None)
        return customer_order_queryset(self.request.user)


@extend_schema(tags=[ORDERS_TAG])
class CustomerOrderDetailView(generics.RetrieveAPIView):
    serializer_class = CustomerOrderDetailSerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "orders_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return customer_order_detail_queryset(None)
        return customer_order_detail_queryset(self.request.user)


@extend_schema(
    tags=[ORDERS_TAG],
    request=CustomerOrderConvertSerializer,
    responses={201: CustomerOrderDetailSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Convert one of the authenticated customer's accepted, unexpired "
        "quotes into an online order. Prices and status are copied from the "
        "accepted immutable quote snapshot; no client price fields exist."
    ),
)
class CustomerOrderConvertView(APIView):
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "orders_convert"

    def post(self, request):
        serializer = CustomerOrderConvertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        customer = request.user.customer_profile
        order = call_order_service(
            services.convert_quote_to_order,
            actor=request.user,
            quote_id=serializer.validated_data["quote"],
            channel=OrderChannel.ONLINE,
            idempotency_key=idempotency_key,
            fulfillment_mode=None,
            contact=serializer.validated_data.get("contact"),
            address_id=serializer.validated_data.get("address_id"),
            customer=customer,
            request_id=body_request_id(serializer.validated_data),
        )
        order = customer_order_detail_queryset(request.user).get(pk=order.pk)
        return Response(
            CustomerOrderDetailSerializer(order).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=[ORDERS_TAG],
    request=OrderCancellationRequestCreateSerializer,
    responses={201: CustomerCancellationRequestSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Request pre-production cancellation of an own order. A mandatory "
        "reason is required and the order enters cancellation_requested "
        "pending staff review."
    ),
)
class CustomerCancellationRequestCreateView(APIView):
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "orders_cancel_request"

    def post(self, request, pk):
        serializer = OrderCancellationRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        cancellation = call_order_service(
            services.request_cancellation,
            order_id=pk,
            actor=request.user,
            reason=serializer.validated_data["reason"],
            idempotency_key=idempotency_key,
            request_id=body_request_id(serializer.validated_data),
        )
        cancellation = OrderCancellationRequest.objects.select_related(
            "order"
        ).get(pk=cancellation.pk)
        return Response(
            CustomerCancellationRequestSerializer(cancellation).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=[ORDERS_TAG],
    request=OrderCancellationWithdrawSerializer,
    responses={200: CustomerCancellationRequestSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Withdraw the authenticated customer's own pending cancellation "
        "request and restore the recorded previous order status."
    ),
)
class CustomerCancellationWithdrawView(APIView):
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "orders_cancel_request"

    def post(self, request, pk, request_id):
        serializer = OrderCancellationWithdrawSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        cancellation = call_order_service(
            services.withdraw_cancellation,
            order_id=pk,
            cancellation_request_id=request_id,
            actor=request.user,
            idempotency_key=idempotency_key,
            reason=serializer.validated_data.get("reason", ""),
            request_id=body_request_id(serializer.validated_data),
        )
        cancellation = OrderCancellationRequest.objects.select_related(
            "order"
        ).get(pk=cancellation.pk)
        return Response(CustomerCancellationRequestSerializer(cancellation).data)
