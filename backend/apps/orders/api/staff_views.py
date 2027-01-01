"""Staff-facing order endpoints: conversion, lifecycle, revisions and notes."""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import IsStaffUser
from apps.orders import services
from apps.orders.api.common import (
    IDEMPOTENCY_KEY_PARAMETER,
    ORDERS_TAG,
    body_request_id,
    require_idempotency_key,
)
from apps.orders.api.exceptions import call_order_service
from apps.orders.api.permissions import HasOrderPermission
from apps.orders.api.serializers import (
    OrderCancellationDecisionSerializer,
    OrderCancellationRequestCreateSerializer,
    OrderCancellationWithdrawSerializer,
    OrderNoteCreateSerializer,
    OrderRevisionCreateSerializer,
    OrderTransitionSerializer,
    StaffCancellationRequestSerializer,
    StaffOrderConvertSerializer,
    StaffOrderDetailSerializer,
    StaffOrderNoteSerializer,
    StaffOrderSummarySerializer,
)
from apps.orders.constants import ORDER_PERMISSIONS
from apps.orders.models import Order, OrderCancellationRequest
from apps.orders.selectors import (
    OrderFilter,
    staff_order_detail_queryset,
    staff_order_queryset,
)

STAFF_PERMISSIONS = [IsStaffUser, HasOrderPermission]


def _refetch_order(order):
    return staff_order_detail_queryset().get(pk=order.pk)


def _refetch_cancellation(cancellation):
    return OrderCancellationRequest.objects.select_related(
        "order", "requester", "reviewer"
    ).get(pk=cancellation.pk)


@extend_schema(tags=[ORDERS_TAG])
class StaffOrderListView(generics.ListAPIView):
    serializer_class = StaffOrderSummarySerializer
    permission_classes = STAFF_PERMISSIONS
    required_order_permission = ORDER_PERMISSIONS["view"]
    throttle_scope = "orders_read"
    filterset_class = OrderFilter
    search_fields = [
        "order_number",
        "customer__user__phone_number",
        "customer__company_name",
    ]
    ordering_fields = [
        "created_at",
        "updated_at",
        "grand_total_toman",
        "status",
        "order_number",
    ]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()
        return staff_order_queryset()


@extend_schema(tags=[ORDERS_TAG])
class StaffOrderDetailView(generics.RetrieveAPIView):
    serializer_class = StaffOrderDetailSerializer
    permission_classes = STAFF_PERMISSIONS
    required_order_permission = ORDER_PERMISSIONS["view"]
    throttle_scope = "orders_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()
        return staff_order_detail_queryset()


@extend_schema(
    tags=[ORDERS_TAG],
    request=StaffOrderConvertSerializer,
    responses={201: StaffOrderDetailSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Convert an accepted, unexpired quote for its customer into an "
        "in_person or admin_created order. Staff must choose fulfillment "
        "mode explicitly; channel and totals are server-controlled."
    ),
)
class StaffOrderConvertView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_order_permission = ORDER_PERMISSIONS["convert"]
    throttle_scope = "orders_convert"

    def post(self, request):
        serializer = StaffOrderConvertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        order = call_order_service(
            services.convert_quote_to_order,
            actor=request.user,
            quote_id=serializer.validated_data["quote"],
            channel=serializer.validated_data["channel"],
            idempotency_key=idempotency_key,
            fulfillment_mode=serializer.validated_data["fulfillment_mode"],
            contact=serializer.validated_data.get("contact"),
            address_id=serializer.validated_data.get("address_id"),
            address=serializer.validated_data.get("address"),
            customer=None,
            request_id=body_request_id(serializer.validated_data),
        )
        order = _refetch_order(order)
        return Response(
            StaffOrderDetailSerializer(order).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=[ORDERS_TAG],
    request=OrderTransitionSerializer,
    responses={200: StaffOrderDetailSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Perform an active order status transition (awaiting_payment <-> "
        "on_hold). Cancellation uses its own workflow and reserved future "
        "statuses fail closed."
    ),
)
class StaffOrderTransitionView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_order_permission = ORDER_PERMISSIONS["change_status"]
    throttle_scope = "orders_mutation"

    def post(self, request, pk):
        serializer = OrderTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        order = call_order_service(
            services.transition_order,
            order_id=pk,
            actor=request.user,
            target_status=serializer.validated_data["target_status"],
            expected_status=serializer.validated_data["expected_status"],
            reason=serializer.validated_data["reason"],
            idempotency_key=idempotency_key,
            expected_revision=serializer.validated_data["expected_revision"],
            request_id=body_request_id(serializer.validated_data),
        )
        order = _refetch_order(order)
        return Response(StaffOrderDetailSerializer(order).data)


@extend_schema(
    tags=[ORDERS_TAG],
    request=OrderRevisionCreateSerializer,
    responses={201: StaffOrderDetailSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Create an immutable order revision. Metadata-only revisions change "
        "contact, address or fulfillment; any priced change requires a new "
        "customer-accepted quote."
    ),
)
class StaffOrderRevisionCreateView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_order_permission = ORDER_PERMISSIONS["revise"]
    throttle_scope = "orders_mutation"

    def post(self, request, pk):
        serializer = OrderRevisionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        order = call_order_service(
            services.create_order_revision,
            order_id=pk,
            actor=request.user,
            expected_revision=serializer.validated_data["expected_revision"],
            change_reason=serializer.validated_data["change_reason"],
            idempotency_key=idempotency_key,
            request_id=body_request_id(serializer.validated_data),
            new_quote_id=serializer.validated_data.get("new_quote"),
            fulfillment_mode=serializer.validated_data.get("fulfillment_mode"),
            contact=serializer.validated_data.get("contact"),
            address=serializer.validated_data.get("address"),
            address_id=serializer.validated_data.get("address_id"),
        )
        order = _refetch_order(order)
        return Response(
            StaffOrderDetailSerializer(order).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=[ORDERS_TAG],
    request=OrderNoteCreateSerializer,
    responses={201: StaffOrderNoteSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Append an internal or customer_visible note to an order. Notes are "
        "append-only and internal notes are never returned to customers."
    ),
)
class StaffOrderNoteCreateView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_order_permission = ORDER_PERMISSIONS["add_note"]
    throttle_scope = "orders_mutation"

    def post(self, request, pk):
        serializer = OrderNoteCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        note = call_order_service(
            services.add_order_note,
            order_id=pk,
            actor=request.user,
            visibility=serializer.validated_data["visibility"],
            body=serializer.validated_data["body"],
            idempotency_key=idempotency_key,
            request_id=body_request_id(serializer.validated_data),
        )
        return Response(
            StaffOrderNoteSerializer(note).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[ORDERS_TAG])
class StaffCancellationRequestListCreateView(generics.ListCreateAPIView):
    permission_classes = STAFF_PERMISSIONS
    required_order_permission = ORDER_PERMISSIONS["view"]

    def get_permissions(self):
        if self.request.method == "POST":
            self.required_order_permission = ORDER_PERMISSIONS[
                "request_cancellation"
            ]
        else:
            self.required_order_permission = ORDER_PERMISSIONS["view"]
        return super().get_permissions()

    def get_throttles(self):
        self.throttle_scope = (
            "orders_read"
            if self.request.method == "GET"
            else "orders_cancel_request"
        )
        return super().get_throttles()

    def get_serializer_class(self):
        if self.request.method == "POST":
            return OrderCancellationRequestCreateSerializer
        return StaffCancellationRequestSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return OrderCancellationRequest.objects.none()
        order = get_object_or_404(
            Order.objects.only("id"), pk=self.kwargs["order_id"]
        )
        return OrderCancellationRequest.objects.select_related(
            "order", "requester", "reviewer"
        ).filter(order_id=order.id)

    @extend_schema(
        tags=[ORDERS_TAG],
        request=OrderCancellationRequestCreateSerializer,
        responses={201: StaffCancellationRequestSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description=(
            "Staff with orders.request_order_cancellation may request "
            "cancellation on behalf of a customer with a mandatory reason."
        ),
    )
    def post(self, request, *args, **kwargs):
        serializer = OrderCancellationRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        cancellation = call_order_service(
            services.request_cancellation,
            order_id=self.kwargs["order_id"],
            actor=request.user,
            reason=serializer.validated_data["reason"],
            idempotency_key=idempotency_key,
            request_id=body_request_id(serializer.validated_data),
        )
        cancellation = _refetch_cancellation(cancellation)
        return Response(
            StaffCancellationRequestSerializer(cancellation).data,
            status=status.HTTP_201_CREATED,
        )


class _StaffCancellationDecisionBase(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_order_permission = ORDER_PERMISSIONS["review_cancellation"]
    throttle_scope = "orders_cancel_review"
    approve = False

    @extend_schema(
        tags=[ORDERS_TAG],
        request=OrderCancellationDecisionSerializer,
        responses={200: StaffCancellationRequestSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk, request_id):
        serializer = OrderCancellationDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        cancellation = call_order_service(
            services.review_cancellation,
            order_id=pk,
            cancellation_request_id=request_id,
            actor=request.user,
            approve=self.approve,
            decision_reason=serializer.validated_data["decision_reason"],
            idempotency_key=idempotency_key,
            request_id=body_request_id(serializer.validated_data),
        )
        cancellation = _refetch_cancellation(cancellation)
        return Response(StaffCancellationRequestSerializer(cancellation).data)


@extend_schema(
    tags=[ORDERS_TAG],
    description=(
        "Approve a pending pre-production cancellation request with a "
        "mandatory decision reason, moving the order to cancelled."
    ),
)
class StaffCancellationApproveView(_StaffCancellationDecisionBase):
    approve = True


@extend_schema(
    tags=[ORDERS_TAG],
    description=(
        "Reject a pending pre-production cancellation request with a "
        "mandatory decision reason and restore the recorded previous status."
    ),
)
class StaffCancellationRejectView(_StaffCancellationDecisionBase):
    approve = False


@extend_schema(
    tags=[ORDERS_TAG],
    request=OrderCancellationWithdrawSerializer,
    responses={200: StaffCancellationRequestSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "The staff requester with orders.request_order_cancellation may "
        "withdraw their own staff-initiated pending cancellation request."
    ),
)
class StaffCancellationWithdrawView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_order_permission = ORDER_PERMISSIONS["request_cancellation"]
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
        cancellation = _refetch_cancellation(cancellation)
        return Response(StaffCancellationRequestSerializer(cancellation).data)
