"""Customer-facing pricing endpoints: own quotes, requests and acceptance."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import HasCustomerProfile
from apps.pricing import services
from apps.pricing.api.common import (
    IDEMPOTENCY_KEY_PARAMETER,
    PRICING_TAG,
    body_request_id,
    customer_quote_or_404,
    quote_detail_queryset,
    require_idempotency_key,
)
from apps.pricing.api.exceptions import call_pricing_service
from apps.pricing.api.serializers import (
    CustomerQuoteDetailSerializer,
    CustomerQuoteRequestCreateSerializer,
    CustomerQuoteRequestSerializer,
    CustomerQuoteSummarySerializer,
    RequestIdSerializer,
)
from apps.pricing.models import PriceQuote, PriceQuoteRequest

CUSTOMER_PERMISSIONS = [IsAuthenticated, HasCustomerProfile]


@extend_schema(tags=[PRICING_TAG])
class CustomerQuoteListView(generics.ListAPIView):
    serializer_class = CustomerQuoteSummarySerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "pricing_read"
    filterset_fields = ["status"]
    ordering_fields = ["created_at", "valid_until", "grand_total_toman"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PriceQuote.objects.none()
        return PriceQuote.objects.filter(customer__user=self.request.user)


@extend_schema(tags=[PRICING_TAG])
class CustomerQuoteDetailView(generics.RetrieveAPIView):
    serializer_class = CustomerQuoteDetailSerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "pricing_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return quote_detail_queryset().none()
        return quote_detail_queryset().filter(customer__user=self.request.user)


@extend_schema(
    tags=[PRICING_TAG],
    request=RequestIdSerializer,
    responses={200: CustomerQuoteDetailSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Accept one unexpired issued quote owned by the authenticated customer. "
        "The quote amount is never accepted from the client."
    ),
)
class CustomerQuoteAcceptView(APIView):
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "pricing_accept"

    def post(self, request, pk):
        quote = customer_quote_or_404(request, pk)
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
        return Response(CustomerQuoteDetailSerializer(accepted).data)


@extend_schema(tags=[PRICING_TAG])
class CustomerQuoteRequestListCreateView(generics.ListCreateAPIView):
    serializer_class = CustomerQuoteRequestSerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "pricing_request"
    filterset_fields = ["status"]
    ordering_fields = ["created_at", "reviewed_at"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PriceQuoteRequest.objects.none()
        return PriceQuoteRequest.objects.select_related("artwork").filter(customer__user=self.request.user)

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CustomerQuoteRequestCreateSerializer
        return CustomerQuoteRequestSerializer

    @extend_schema(
        tags=[PRICING_TAG],
        request=CustomerQuoteRequestCreateSerializer,
        responses={201: CustomerQuoteRequestSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
        description=(
            "Submit a quote request for the authenticated customer. The "
            "Idempotency-Key header is mandatory; retries replay the same request."
            " For design_mode=upload, send one design_file as multipart/form-data "
            "and requested_attributes as a JSON object string. For design_mode=studio, "
            "supply an optional design_brief without a file."
        ),
    )
    def post(self, request, *args, **kwargs):
        serializer = CustomerQuoteRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = require_idempotency_key(request)
        customer = request.user.customer_profile
        quote_request = call_pricing_service(
            services.submit_quote_request,
            actor=request.user,
            customer=customer,
            product=serializer.validated_data.get("product"),
            service_code=serializer.validated_data.get("service_code"),
            requested_attributes=serializer.validated_data.get(
                "requested_attributes", {}
            ),
            notes=serializer.validated_data.get("notes", ""),
            design_mode=serializer.validated_data.get("design_mode", ""),
            design_brief=serializer.validated_data.get("design_brief", ""),
            design_file=serializer.validated_data.get("design_file"),
            idempotency_key=idempotency_key,
            request_id=body_request_id(serializer.validated_data),
        )
        return Response(
            CustomerQuoteRequestSerializer(quote_request).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PRICING_TAG])
class CustomerQuoteRequestDetailView(generics.RetrieveAPIView):
    serializer_class = CustomerQuoteRequestSerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "pricing_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PriceQuoteRequest.objects.none()
        return PriceQuoteRequest.objects.select_related("artwork").filter(customer__user=self.request.user)
