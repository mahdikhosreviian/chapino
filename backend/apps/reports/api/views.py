"""Customer and staff report API endpoints."""

from __future__ import annotations

import ipaddress

from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import (
    HasCustomerProfile,
    HasExplicitPermissions,
)
from apps.common.api.throttling import MethodScopedRateThrottle
from apps.reports import constants, selectors, services
from apps.reports.api.exceptions import call_report_service
from apps.reports.api.serializers import (
    CustomerDeliveryReportSerializer,
    CustomerFileReportSerializer,
    CustomerInvoiceReportSerializer,
    CustomerOrderReportSerializer,
    CustomerPaymentReportSerializer,
    CustomerQuoteReportSerializer,
    ReportCatalogItemSerializer,
    ReportExportCreateSerializer,
    ReportExportJobSerializer,
)
from apps.reports.models import ReportExportJob

TAG = "reports"
IDEMPOTENCY_KEY_PARAMETER = OpenApiParameter(
    name="Idempotency-Key",
    type=str,
    location=OpenApiParameter.HEADER,
    required=True,
    description=(
        "Stable 8-128 character key required to create a report export. "
        "Replaying the same requester/key/payload returns the original job; "
        "changing the payload is rejected."
    ),
)
PERMS = constants.REPORT_PERMISSIONS
SELF_PERMISSIONS = [IsAuthenticated, HasCustomerProfile]


def _client_ip(request):
    value = request.META.get("REMOTE_ADDR")
    if not value:
        return None
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return None
    return value


def _request_id(request) -> str:
    return str(getattr(request, "request_id", "") or "")


@extend_schema(tags=[TAG])
class CustomerOrderReportView(generics.ListAPIView):
    serializer_class = CustomerOrderReportSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "reports_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return selectors.Order.objects.none()
        return selectors.customer_orders_queryset(
            self.request.user.customer_profile
        )


@extend_schema(tags=[TAG])
class CustomerPaymentReportView(generics.ListAPIView):
    serializer_class = CustomerPaymentReportSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "reports_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return selectors.Payment.objects.none()
        return selectors.customer_payments_queryset(
            self.request.user.customer_profile
        )


@extend_schema(tags=[TAG])
class CustomerInvoiceReportView(generics.ListAPIView):
    serializer_class = CustomerInvoiceReportSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "reports_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return selectors.Invoice.objects.none()
        return selectors.customer_invoices_queryset(
            self.request.user.customer_profile
        )


@extend_schema(tags=[TAG])
class CustomerQuoteReportView(generics.ListAPIView):
    serializer_class = CustomerQuoteReportSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "reports_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return selectors.PriceQuote.objects.none()
        return selectors.customer_quotes_queryset(
            self.request.user.customer_profile
        )


@extend_schema(tags=[TAG])
class CustomerFileReportView(generics.ListAPIView):
    serializer_class = CustomerFileReportSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "reports_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return selectors.DesignFile.objects.none()
        return selectors.customer_files_queryset(
            self.request.user.customer_profile
        )


@extend_schema(tags=[TAG])
class CustomerDeliveryReportView(generics.ListAPIView):
    serializer_class = CustomerDeliveryReportSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "reports_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return selectors.Shipment.objects.none()
        return selectors.customer_deliveries_queryset(
            self.request.user.customer_profile
        )


# --- Staff management reports -------------------------------------------------


@extend_schema(tags=[TAG])
class StaffReportCatalogView(APIView):
    permission_classes = [HasExplicitPermissions]
    required_permissions = [PERMS["view"]]
    throttle_scope = "reports_read"

    @extend_schema(responses={200: ReportCatalogItemSerializer(many=True)})
    def get(self, request):
        rows = request.user
        items = services.catalog_for(rows)
        return Response(ReportCatalogItemSerializer(items, many=True).data)


@extend_schema(tags=[TAG], responses={200: OpenApiTypes.OBJECT})
class StaffReportDetailView(APIView):
    permission_classes = [HasExplicitPermissions]
    required_permissions = [PERMS["view"]]
    throttle_scope = "reports_read"

    def get(self, request, report_code):
        payload = call_report_service(
            services.get_management_report,
            actor=request.user,
            report_code=report_code,
            params=request.query_params,
        )
        return Response(payload)


@extend_schema(tags=[TAG])
class StaffExportListCreateView(generics.ListAPIView):
    serializer_class = ReportExportJobSerializer
    permission_classes = [HasExplicitPermissions]
    required_permissions = [PERMS["export"]]
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "reports_read"
    method_throttle_scopes = {
        "GET": "reports_read",
        "POST": "reports_export",
    }

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ReportExportJob.objects.none()
        queryset = ReportExportJob.objects.filter(requested_by=self.request.user)
        params = self.request.query_params
        for field in ("status", "report_code", "export_format"):
            value = (params.get(field) or "").strip()
            if value:
                queryset = queryset.filter(**{field: value})
        return queryset.order_by("-created_at")

    @extend_schema(
        request=ReportExportCreateSerializer,
        responses={201: ReportExportJobSerializer, 200: ReportExportJobSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, *args, **kwargs):
        serializer = ReportExportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        request_id = str(data.pop("request_id", "") or "")
        idempotency_key = request.META.get("HTTP_IDEMPOTENCY_KEY")
        job, created = call_report_service(
            services.create_export_job,
            actor=request.user,
            report_code=data["report_code"],
            export_format=data.get("export_format", constants.EXPORT_FORMAT_CSV),
            params={
                "start_date": data.get("start_date"),
                "end_date": data.get("end_date"),
            },
            idempotency_key=idempotency_key,
            request_id=request_id,
        )
        return Response(
            ReportExportJobSerializer(job).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


@extend_schema(tags=[TAG])
class StaffExportDetailView(generics.RetrieveAPIView):
    serializer_class = ReportExportJobSerializer
    permission_classes = [HasExplicitPermissions]
    required_permissions = [PERMS["export"]]
    throttle_scope = "reports_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ReportExportJob.objects.none()
        return ReportExportJob.objects.filter(requested_by=self.request.user)


@extend_schema(tags=[TAG])
class StaffExportDownloadView(APIView):
    permission_classes = [HasExplicitPermissions]
    required_permissions = [PERMS["export"]]
    throttle_scope = "reports_download"

    @extend_schema(responses={(200, "text/csv"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        job, handle = call_report_service(
            services.open_export_download,
            actor=request.user,
            job_id=pk,
            request_id=_request_id(request),
            ip_address=_client_ip(request),
        )
        response = FileResponse(
            handle,
            as_attachment=True,
            filename=job.result_filename,
            content_type="text/csv; charset=utf-8",
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "no-store"
        return response
