"""API serializers for customer reports and staff report exports."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.common.api.serializers import (
    AwareDateTimeField,
    RequestIdMixin,
)
from apps.reports import constants
from apps.reports.models import ReportExportJob


class CustomerOrderReportSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_number = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    currency = serializers.CharField(read_only=True)
    subtotal_toman = serializers.IntegerField(read_only=True)
    adjustments_total_toman = serializers.IntegerField(read_only=True)
    grand_total_toman = serializers.IntegerField(read_only=True)
    created_at = AwareDateTimeField(read_only=True)
    confirmed_at = AwareDateTimeField(read_only=True, allow_null=True)
    cancelled_at = AwareDateTimeField(read_only=True, allow_null=True)


class CustomerPaymentReportSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    payment_number = serializers.CharField(read_only=True)
    amount_toman = serializers.IntegerField(read_only=True)
    method = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    paid_at = AwareDateTimeField(read_only=True, allow_null=True)
    confirmed_at = AwareDateTimeField(read_only=True, allow_null=True)
    created_at = AwareDateTimeField(read_only=True)


class CustomerInvoiceReportSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    invoice_number = serializers.CharField(read_only=True)
    order = serializers.UUIDField(source="order_id", read_only=True)
    currency = serializers.CharField(read_only=True)
    subtotal_toman = serializers.IntegerField(read_only=True)
    adjustments_total_toman = serializers.IntegerField(read_only=True)
    grand_total_toman = serializers.IntegerField(read_only=True)
    issued_at = AwareDateTimeField(read_only=True)
    receivable_status = serializers.SerializerMethodField()
    paid_amount_toman = serializers.SerializerMethodField()
    outstanding_amount_toman = serializers.SerializerMethodField()

    def _receivable(self, obj):
        try:
            return obj.receivable
        except Exception:  # noqa: BLE001 - missing reverse relation
            return None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_receivable_status(self, obj):
        receivable = self._receivable(obj)
        return receivable.status if receivable is not None else None

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_paid_amount_toman(self, obj):
        receivable = self._receivable(obj)
        return receivable.paid_amount_toman if receivable is not None else None

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_outstanding_amount_toman(self, obj):
        receivable = self._receivable(obj)
        return (
            receivable.outstanding_amount_toman
            if receivable is not None
            else None
        )


class CustomerQuoteReportSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    quote_number = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    currency = serializers.CharField(read_only=True)
    subtotal_toman = serializers.IntegerField(read_only=True)
    adjustments_total_toman = serializers.IntegerField(read_only=True)
    grand_total_toman = serializers.IntegerField(read_only=True)
    valid_from = AwareDateTimeField(read_only=True)
    valid_until = AwareDateTimeField(read_only=True)
    accepted_at = AwareDateTimeField(read_only=True, allow_null=True)
    created_at = AwareDateTimeField(read_only=True)


class CustomerFileVersionReportSerializer(serializers.Serializer):
    version_number = serializers.IntegerField(read_only=True)
    original_filename = serializers.CharField(read_only=True)
    detected_format = serializers.CharField(read_only=True)
    size_bytes = serializers.IntegerField(read_only=True)
    created_at = AwareDateTimeField(read_only=True)


class CustomerFileReportSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order = serializers.UUIDField(source="order_id", read_only=True)
    display_name = serializers.CharField(read_only=True)
    current_version_number = serializers.IntegerField(read_only=True)
    versions = CustomerFileVersionReportSerializer(many=True, read_only=True)
    created_at = AwareDateTimeField(read_only=True)
    updated_at = AwareDateTimeField(read_only=True)


class CustomerDeliveryReportSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    shipment_number = serializers.CharField(read_only=True)
    order = serializers.UUIDField(source="order_id", read_only=True)
    delivery_method = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    tracking_code = serializers.CharField(read_only=True)
    dispatched_at = AwareDateTimeField(read_only=True, allow_null=True)
    delivered_at = AwareDateTimeField(read_only=True, allow_null=True)
    cancelled_at = AwareDateTimeField(read_only=True, allow_null=True)
    created_at = AwareDateTimeField(read_only=True)


class ReportExportJobSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    started_at = AwareDateTimeField(read_only=True, allow_null=True)
    completed_at = AwareDateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = ReportExportJob
        fields = [
            "id",
            "report_code",
            "export_format",
            "parameters",
            "status",
            "result_filename",
            "size_bytes",
            "checksum_sha256",
            "error_code",
            "error_message",
            "started_at",
            "completed_at",
            "created_at",
        ]
        read_only_fields = fields


class ReportExportCreateSerializer(RequestIdMixin):
    report_code = serializers.CharField(
        max_length=constants.MAX_REPORT_CODE_LENGTH
    )
    export_format = serializers.ChoiceField(
        choices=constants.EXPORT_FORMAT_CHOICES,
        required=False,
        default=constants.EXPORT_FORMAT_CSV,
    )
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)


class ReportCatalogItemSerializer(serializers.Serializer):
    code = serializers.CharField(read_only=True)
    title = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    required_permissions = serializers.ListField(
        child=serializers.CharField(), read_only=True
    )
    default_range_days = serializers.IntegerField(read_only=True)
    max_range_days = serializers.IntegerField(read_only=True)
