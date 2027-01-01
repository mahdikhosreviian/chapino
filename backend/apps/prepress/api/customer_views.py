"""Customer-facing prepress endpoints: own inspections and file approvals."""

from __future__ import annotations

from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import HasCustomerProfile
from apps.orders.models import Order
from apps.prepress import services
from apps.prepress.api.common import (
    IDEMPOTENCY_KEY_PARAMETER,
    PREPRESS_TAG,
    body_request_id,
    require_idempotency_key,
)
from apps.prepress.api.exceptions import call_prepress_service
from apps.prepress.api.serializers import (
    ApprovalCreateSerializer,
    CustomerFileApprovalSerializer,
    CustomerPrepressInspectionSerializer,
)
from apps.prepress.api.throttling import MethodScopedRateThrottle
from apps.prepress.selectors import (
    customer_approval_queryset,
    customer_inspection_queryset,
)

CUSTOMER_PERMISSIONS = [IsAuthenticated, HasCustomerProfile]


def _ensure_own_order(user, order_id) -> None:
    if not Order.objects.filter(
        pk=order_id, customer__user=user
    ).exists():
        raise Http404()


@extend_schema(tags=[PREPRESS_TAG])
class CustomerOrderInspectionListView(generics.ListAPIView):
    serializer_class = CustomerPrepressInspectionSerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "prepress_read"
    ordering_fields = ["created_at", "status"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return customer_inspection_queryset(None).none()
        order_id = self.kwargs["order_id"]
        _ensure_own_order(self.request.user, order_id)
        return customer_inspection_queryset(self.request.user).filter(
            order_id=order_id
        )


@extend_schema(tags=[PREPRESS_TAG])
class CustomerOrderInspectionDetailView(generics.RetrieveAPIView):
    serializer_class = CustomerPrepressInspectionSerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "prepress_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return customer_inspection_queryset(None).none()
        return customer_inspection_queryset(self.request.user).filter(
            order_id=self.kwargs["order_id"]
        )


@extend_schema(tags=[PREPRESS_TAG])
class CustomerOrderApprovalListCreateView(APIView):
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "prepress_read"
    method_throttle_scopes = {
        "GET": "prepress_read",
        "POST": "prepress_approval",
    }

    @extend_schema(
        responses={200: CustomerFileApprovalSerializer(many=True)},
        description="List own order file approvals and their append-only events.",
    )
    def get(self, request, order_id):
        _ensure_own_order(request.user, order_id)
        approvals = customer_approval_queryset(request.user).filter(
            order_id=order_id
        )
        return Response(
            CustomerFileApprovalSerializer(approvals, many=True).data
        )

    @extend_schema(
        request=ApprovalCreateSerializer,
        responses={201: CustomerFileApprovalSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description=(
            "Approve the exact current version of an own design file. Only the "
            "owning customer may approve; mandatory approval text is stored."
        ),
    )
    def post(self, request, order_id):
        serializer = ApprovalCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        data = serializer.validated_data
        approval = call_prepress_service(
            services.approve_file_version,
            actor=request.user,
            customer=request.user.customer_profile,
            order_id=order_id,
            version_id=data["file_version"],
            approval_text=data["approval_text"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        approval = customer_approval_queryset(request.user).get(pk=approval.pk)
        return Response(
            CustomerFileApprovalSerializer(approval).data,
            status=status.HTTP_201_CREATED,
        )
