"""API serializers for the Production domain."""

from __future__ import annotations

from decimal import Decimal

from django.utils import timezone as django_timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from apps.production.constants import (
    ISSUE_TYPE_REGEX,
    MAX_CHECKLIST_ITEMS,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_EXTERNAL_REFERENCE_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_SUPPLIER_NAME_LENGTH,
    MAX_TITLE_LENGTH,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
    STAGE_CODE_REGEX,
    QualityCheckStatus,
)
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

_QUANTITY_KWARGS = {
    "max_digits": QUANTITY_MAX_DIGITS,
    "decimal_places": QUANTITY_DECIMAL_PLACES,
}
_TOMAN_MAX = 9_223_372_036_854_775_807


class StrictSerializerMixin:
    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError(
                    {name: ["Unknown field."] for name in unknown}
                )
            read_only = sorted(
                name for name in data if self.fields[name].read_only
            )
            if read_only:
                raise serializers.ValidationError(
                    {name: ["This field is read-only."] for name in read_only}
                )
        return super().to_internal_value(data)


class StrictSerializer(StrictSerializerMixin, serializers.Serializer):
    pass


class RequestIdMixin(StrictSerializer):
    request_id = serializers.CharField(
        max_length=MAX_REQUEST_ID_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )


class AwareDateTimeField(serializers.DateTimeField):
    def to_internal_value(self, value):
        if isinstance(value, str):
            parsed = parse_datetime(value)
            if parsed is None or django_timezone.is_naive(parsed):
                raise serializers.ValidationError(
                    "Datetime must include a timezone offset."
                )
        elif hasattr(value, "tzinfo"):
            if django_timezone.is_naive(value):
                raise serializers.ValidationError(
                    "Datetime must include a timezone offset."
                )
        return super().to_internal_value(value)


# --- Read serializers --------------------------------------------------------


class ProductionStageTemplateSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = ProductionStageTemplate
        fields = [
            "id",
            "product_id",
            "code",
            "name",
            "description",
            "sequence",
            "requires_quality_check",
            "planned_duration_minutes",
            "is_active",
            "created_at",
            "updated_at",
        ]


class ProductionAssignmentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    stage_id = serializers.UUIDField(read_only=True)
    machine_id = serializers.UUIDField(read_only=True)
    assigned_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = ProductionAssignment
        fields = [
            "id",
            "stage_id",
            "machine_id",
            "is_active",
            "assigned_by_id",
            "assigned_at",
            "ended_at",
            "notes",
            "request_id",
            "created_at",
        ]


class OperatorAssignmentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    stage_id = serializers.UUIDField(read_only=True)
    operator_id = serializers.UUIDField(read_only=True)
    machine_id = serializers.UUIDField(read_only=True, allow_null=True)
    assigned_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = OperatorAssignment
        fields = [
            "id",
            "stage_id",
            "operator_id",
            "machine_id",
            "is_active",
            "assigned_by_id",
            "assigned_at",
            "ended_at",
            "notes",
            "request_id",
            "created_at",
        ]


class ProductionStageSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    job_id = serializers.UUIDField(read_only=True)
    template_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = ProductionStage
        fields = [
            "id",
            "job_id",
            "template_id",
            "code",
            "name",
            "sequence",
            "status",
            "requires_quality_check",
            "planned_duration_minutes",
            "pause_reason",
            "actual_start_at",
            "actual_end_at",
            "good_quantity",
            "defective_quantity",
            "notes",
            "request_id",
            "created_at",
            "updated_at",
        ]


class ProductionJobListSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    order_item_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)
    updated_by_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = ProductionJob
        fields = [
            "id",
            "order_id",
            "order_item_id",
            "job_number",
            "status",
            "approved_versions",
            "readiness_snapshot_hash",
            "pause_reason",
            "planned_start_at",
            "actual_start_at",
            "actual_end_at",
            "actual_cost_toman",
            "cost_reason",
            "created_by_id",
            "updated_by_id",
            "request_id",
            "created_at",
            "updated_at",
        ]


class ProductionJobSerializer(ProductionJobListSerializer):
    stages = ProductionStageSerializer(many=True, read_only=True)

    class Meta(ProductionJobListSerializer.Meta):
        fields = ProductionJobListSerializer.Meta.fields + ["stages"]


class ProductionMaterialUsageSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    job_id = serializers.UUIDField(read_only=True)
    stage_id = serializers.UUIDField(read_only=True, allow_null=True)
    material_id = serializers.UUIDField(read_only=True)
    location_id = serializers.UUIDField(read_only=True)
    lot_id = serializers.UUIDField(read_only=True, allow_null=True)
    reservation_id = serializers.UUIDField(read_only=True, allow_null=True)
    inventory_usage_id = serializers.UUIDField(read_only=True)
    recorded_by_id = serializers.UUIDField(read_only=True)
    quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )

    class Meta:
        model = ProductionMaterialUsage
        fields = [
            "id",
            "job_id",
            "stage_id",
            "material_id",
            "location_id",
            "lot_id",
            "reservation_id",
            "quantity",
            "unit",
            "inventory_usage_id",
            "recorded_by_id",
            "request_id",
            "created_at",
        ]


class ProductionWasteSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    job_id = serializers.UUIDField(read_only=True)
    stage_id = serializers.UUIDField(read_only=True, allow_null=True)
    material_id = serializers.UUIDField(read_only=True, allow_null=True)
    location_id = serializers.UUIDField(read_only=True, allow_null=True)
    lot_id = serializers.UUIDField(read_only=True, allow_null=True)
    inventory_usage_id = serializers.UUIDField(read_only=True, allow_null=True)
    recorded_by_id = serializers.UUIDField(read_only=True)
    quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )

    class Meta:
        model = ProductionWaste
        fields = [
            "id",
            "job_id",
            "stage_id",
            "material_id",
            "location_id",
            "lot_id",
            "inventory_usage_id",
            "quantity",
            "unit",
            "reason",
            "recorded_by_id",
            "request_id",
            "created_at",
        ]


class ProductionIssueSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    job_id = serializers.UUIDField(read_only=True)
    stage_id = serializers.UUIDField(read_only=True, allow_null=True)
    resolved_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = ProductionIssue
        fields = [
            "id",
            "job_id",
            "stage_id",
            "issue_type",
            "title",
            "description",
            "is_blocking",
            "status",
            "resolution_note",
            "resolved_by_id",
            "resolved_at",
            "created_by_id",
            "request_id",
            "created_at",
            "updated_at",
        ]


class ProductionQualityCheckSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    job_id = serializers.UUIDField(read_only=True)
    stage_id = serializers.UUIDField(read_only=True, allow_null=True)
    checked_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = ProductionQualityCheck
        fields = [
            "id",
            "job_id",
            "stage_id",
            "status",
            "checklist",
            "notes",
            "checked_by_id",
            "checked_at",
            "created_by_id",
            "request_id",
            "created_at",
            "updated_at",
        ]


class OutsourcedProductionSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    job_id = serializers.UUIDField(read_only=True)
    stage_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = OutsourcedProduction
        fields = [
            "id",
            "job_id",
            "stage_id",
            "supplier_name",
            "description",
            "status",
            "cost_toman",
            "actual_start_at",
            "actual_end_at",
            "external_reference",
            "created_by_id",
            "request_id",
            "created_at",
            "updated_at",
        ]


class ProductionEstimateStageSerializer(serializers.Serializer):
    stage_id = serializers.UUIDField()
    code = serializers.CharField()
    status = serializers.CharField()
    planned_duration_minutes = serializers.IntegerField(allow_null=True)
    estimated_minutes = serializers.IntegerField(allow_null=True)


class ProductionEstimateSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()
    available = serializers.BooleanField()
    reason = serializers.CharField(allow_null=True)
    estimated_completion_at = serializers.DateTimeField(allow_null=True)
    estimated_remaining_minutes = serializers.IntegerField(allow_null=True)
    missing_durations = serializers.ListField(child=serializers.CharField())
    stage_estimates = ProductionEstimateStageSerializer(many=True)


# --- Input serializers -------------------------------------------------------


class StageTemplateCreateSerializer(RequestIdMixin):
    product = serializers.UUIDField(required=False, allow_null=True)
    code = serializers.RegexField(
        STAGE_CODE_REGEX, max_length=MAX_CODE_LENGTH, allow_blank=False
    )
    name = serializers.CharField(max_length=MAX_NAME_LENGTH, allow_blank=False)
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True, default=""
    )
    sequence = serializers.IntegerField(min_value=1, max_value=1_000_000)
    requires_quality_check = serializers.BooleanField(required=False, default=False)
    planned_duration_minutes = serializers.IntegerField(
        min_value=1, max_value=1_000_000, required=False, allow_null=True
    )
    is_active = serializers.BooleanField(required=False, default=True)


class StageTemplateUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(
        max_length=MAX_NAME_LENGTH, allow_blank=False, required=False
    )
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True
    )
    requires_quality_check = serializers.BooleanField(required=False)
    planned_duration_minutes = serializers.IntegerField(
        min_value=1, max_value=1_000_000, required=False, allow_null=True
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(
            key in attrs
            for key in (
                "name",
                "description",
                "requires_quality_check",
                "planned_duration_minutes",
                "is_active",
            )
        ):
            raise serializers.ValidationError("At least one field must be updated.")
        return attrs


class ProductionJobCreateSerializer(RequestIdMixin):
    order = serializers.UUIDField()
    order_item = serializers.UUIDField(required=False, allow_null=True)
    planned_start_at = AwareDateTimeField(required=False, allow_null=True)


class ProductionActionSerializer(RequestIdMixin):
    pass


class JobPauseSerializer(RequestIdMixin):
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH, allow_blank=False)


class StagePauseSerializer(RequestIdMixin):
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH, allow_blank=False)


class AssignMachineSerializer(RequestIdMixin):
    machine = serializers.UUIDField()
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class AssignOperatorSerializer(RequestIdMixin):
    operator = serializers.UUIDField()
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class StageCompleteSerializer(RequestIdMixin):
    good_quantity = serializers.IntegerField(min_value=0, max_value=2_147_483_647)
    defective_quantity = serializers.IntegerField(min_value=0, max_value=2_147_483_647)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class MaterialUsageCreateSerializer(RequestIdMixin):
    material = serializers.UUIDField()
    location = serializers.UUIDField()
    quantity = serializers.DecimalField(
        min_value=Decimal("0.001"), **_QUANTITY_KWARGS
    )
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH, allow_blank=False)
    lot = serializers.UUIDField(required=False, allow_null=True)
    reservation = serializers.UUIDField(required=False, allow_null=True)


class WasteCreateSerializer(RequestIdMixin):
    quantity = serializers.DecimalField(
        min_value=Decimal("0.001"), **_QUANTITY_KWARGS
    )
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH, allow_blank=False)
    unit = serializers.CharField(max_length=32, required=False, allow_blank=False)
    material = serializers.UUIDField(required=False, allow_null=True)
    location = serializers.UUIDField(required=False, allow_null=True)
    lot = serializers.UUIDField(required=False, allow_null=True)
    reservation = serializers.UUIDField(required=False, allow_null=True)


class ProductionIssueCreateSerializer(RequestIdMixin):
    stage = serializers.UUIDField(required=False, allow_null=True)
    issue_type = serializers.RegexField(
        ISSUE_TYPE_REGEX, max_length=64, allow_blank=False
    )
    title = serializers.CharField(max_length=MAX_TITLE_LENGTH, allow_blank=False)
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True, default=""
    )
    is_blocking = serializers.BooleanField(required=False, default=False)


class ProductionIssueResolveSerializer(RequestIdMixin):
    resolution_note = serializers.CharField(
        max_length=MAX_REASON_LENGTH, allow_blank=False
    )


class QualityCheckCreateSerializer(RequestIdMixin):
    stage = serializers.UUIDField(required=False, allow_null=True)
    checklist = serializers.JSONField(required=False, default=list)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )

    def validate_checklist(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("checklist must be a list.")
        if len(value) > MAX_CHECKLIST_ITEMS:
            raise serializers.ValidationError("checklist contains too many items.")
        return value


class QualityCheckDecideSerializer(RequestIdMixin):
    status = serializers.ChoiceField(
        choices=[
            QualityCheckStatus.PASSED,
            QualityCheckStatus.FAILED,
        ]
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class OutsourcingCreateSerializer(RequestIdMixin):
    stage = serializers.UUIDField(required=False, allow_null=True)
    supplier_name = serializers.CharField(
        max_length=MAX_SUPPLIER_NAME_LENGTH, allow_blank=False
    )
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True, default=""
    )
    cost_toman = serializers.IntegerField(
        min_value=0, max_value=_TOMAN_MAX, required=False, allow_null=True
    )
    external_reference = serializers.CharField(
        max_length=MAX_EXTERNAL_REFERENCE_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )


class OutsourcingCompleteSerializer(RequestIdMixin):
    cost_toman = serializers.IntegerField(
        min_value=0, max_value=_TOMAN_MAX, required=False, allow_null=True
    )
    external_reference = serializers.CharField(
        max_length=MAX_EXTERNAL_REFERENCE_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )


class ActualCostSerializer(RequestIdMixin):
    actual_cost_toman = serializers.IntegerField(min_value=0, max_value=_TOMAN_MAX)
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH, allow_blank=False)
