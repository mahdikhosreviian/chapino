"""API serializers for the Machines domain."""

from __future__ import annotations

from decimal import Decimal

from django.utils import timezone as django_timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from apps.machines.constants import (
    CAPACITY_DECIMAL_PLACES,
    CAPACITY_MAX_DIGITS,
    CODE_REGEX,
    DIMENSION_DECIMAL_PLACES,
    DIMENSION_MAX_DIGITS,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_TITLE_LENGTH,
    DowntimeType,
    MaintenanceType,
)
from apps.machines.models import (
    Machine,
    MachineCapability,
    MachineDowntime,
    MachineMaintenance,
    MachineMaterialCompatibility,
    MachineOperatorAssignment,
    MachineProductionLog,
)

_DIMENSION_KWARGS = {
    "max_digits": DIMENSION_MAX_DIGITS,
    "decimal_places": DIMENSION_DECIMAL_PLACES,
}
_CAPACITY_KWARGS = {
    "max_digits": CAPACITY_MAX_DIGITS,
    "decimal_places": CAPACITY_DECIMAL_PLACES,
}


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


class MachineSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    max_width_mm = serializers.DecimalField(
        allow_null=True, read_only=True, **_DIMENSION_KWARGS
    )
    max_height_mm = serializers.DecimalField(
        allow_null=True, read_only=True, **_DIMENSION_KWARGS
    )
    max_units_per_hour = serializers.DecimalField(
        allow_null=True, read_only=True, **_CAPACITY_KWARGS
    )

    class Meta:
        model = Machine
        fields = [
            "id",
            "code",
            "name",
            "description",
            "status",
            "is_active",
            "max_width_mm",
            "max_height_mm",
            "max_units_per_hour",
            "notes",
            "created_at",
            "updated_at",
        ]


class MachineCapabilitySerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    machine_id = serializers.UUIDField(read_only=True)
    production_method_id = serializers.UUIDField(read_only=True)
    min_width_mm = serializers.DecimalField(
        allow_null=True, read_only=True, **_DIMENSION_KWARGS
    )
    max_width_mm = serializers.DecimalField(
        allow_null=True, read_only=True, **_DIMENSION_KWARGS
    )
    min_height_mm = serializers.DecimalField(
        allow_null=True, read_only=True, **_DIMENSION_KWARGS
    )
    max_height_mm = serializers.DecimalField(
        allow_null=True, read_only=True, **_DIMENSION_KWARGS
    )

    class Meta:
        model = MachineCapability
        fields = [
            "id",
            "machine_id",
            "production_method_id",
            "min_width_mm",
            "max_width_mm",
            "min_height_mm",
            "max_height_mm",
            "notes",
            "created_at",
            "updated_at",
        ]


class MachineMaterialCompatibilitySerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    machine_id = serializers.UUIDField(read_only=True)
    material_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = MachineMaterialCompatibility
        fields = [
            "id",
            "machine_id",
            "material_id",
            "notes",
            "created_at",
            "updated_at",
        ]


class MachineOperatorAssignmentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    machine_id = serializers.UUIDField(read_only=True)
    operator_id = serializers.UUIDField(read_only=True)
    assigned_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = MachineOperatorAssignment
        fields = [
            "id",
            "machine_id",
            "operator_id",
            "is_active",
            "assigned_by_id",
            "assigned_at",
            "ended_at",
            "notes",
            "request_id",
            "created_at",
            "updated_at",
        ]


class MachineMaintenanceSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    machine_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = MachineMaintenance
        fields = [
            "id",
            "machine_id",
            "title",
            "description",
            "maintenance_type",
            "status",
            "scheduled_start_at",
            "scheduled_end_at",
            "actual_start_at",
            "actual_end_at",
            "notes",
            "created_by_id",
            "request_id",
            "created_at",
            "updated_at",
        ]


class MachineDowntimeSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    machine_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True)
    resolved_by_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = MachineDowntime
        fields = [
            "id",
            "machine_id",
            "downtime_type",
            "reason",
            "started_at",
            "ended_at",
            "resolved_by_id",
            "notes",
            "created_by_id",
            "request_id",
            "created_at",
            "updated_at",
        ]


class MachineProductionLogSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    machine_id = serializers.UUIDField(read_only=True)
    operator_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = MachineProductionLog
        fields = [
            "id",
            "machine_id",
            "production_job_id",
            "production_stage_id",
            "operator_id",
            "started_at",
            "ended_at",
            "good_quantity",
            "defective_quantity",
            "notes",
            "created_by_id",
            "request_id",
            "created_at",
        ]


# --- Input serializers -------------------------------------------------------


class MachineCreateSerializer(RequestIdMixin):
    code = serializers.RegexField(
        CODE_REGEX, max_length=MAX_CODE_LENGTH, allow_blank=False
    )
    name = serializers.CharField(max_length=MAX_NAME_LENGTH, allow_blank=False)
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True, default=""
    )
    max_width_mm = serializers.DecimalField(
        min_value=Decimal("0.01"), required=False, allow_null=True, **_DIMENSION_KWARGS
    )
    max_height_mm = serializers.DecimalField(
        min_value=Decimal("0.01"), required=False, allow_null=True, **_DIMENSION_KWARGS
    )
    max_units_per_hour = serializers.DecimalField(
        min_value=Decimal("0.001"), required=False, allow_null=True, **_CAPACITY_KWARGS
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )
    is_active = serializers.BooleanField(required=False, default=True)


class MachineUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(
        max_length=MAX_NAME_LENGTH, allow_blank=False, required=False
    )
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True
    )
    max_width_mm = serializers.DecimalField(
        min_value=Decimal("0.01"), required=False, allow_null=True, **_DIMENSION_KWARGS
    )
    max_height_mm = serializers.DecimalField(
        min_value=Decimal("0.01"), required=False, allow_null=True, **_DIMENSION_KWARGS
    )
    max_units_per_hour = serializers.DecimalField(
        min_value=Decimal("0.001"), required=False, allow_null=True, **_CAPACITY_KWARGS
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(
            key in attrs
            for key in (
                "name",
                "description",
                "max_width_mm",
                "max_height_mm",
                "max_units_per_hour",
                "notes",
                "is_active",
            )
        ):
            raise serializers.ValidationError("At least one field must be updated.")
        return attrs


class CapabilityCreateSerializer(RequestIdMixin):
    machine = serializers.UUIDField()
    production_method = serializers.UUIDField()
    min_width_mm = serializers.DecimalField(
        min_value=Decimal("0"), required=False, allow_null=True, **_DIMENSION_KWARGS
    )
    max_width_mm = serializers.DecimalField(
        min_value=Decimal("0.01"), required=False, allow_null=True, **_DIMENSION_KWARGS
    )
    min_height_mm = serializers.DecimalField(
        min_value=Decimal("0"), required=False, allow_null=True, **_DIMENSION_KWARGS
    )
    max_height_mm = serializers.DecimalField(
        min_value=Decimal("0.01"), required=False, allow_null=True, **_DIMENSION_KWARGS
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class CompatibilityCreateSerializer(RequestIdMixin):
    machine = serializers.UUIDField()
    material = serializers.UUIDField()
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class OperatorAssignmentCreateSerializer(RequestIdMixin):
    machine = serializers.UUIDField()
    operator = serializers.UUIDField()
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class MaintenanceCreateSerializer(RequestIdMixin):
    machine = serializers.UUIDField()
    title = serializers.CharField(max_length=MAX_TITLE_LENGTH, allow_blank=False)
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True, default=""
    )
    maintenance_type = serializers.ChoiceField(choices=MaintenanceType.choices)
    scheduled_start_at = AwareDateTimeField()
    scheduled_end_at = AwareDateTimeField()
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class MaintenanceCompleteSerializer(RequestIdMixin):
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class DowntimeCreateSerializer(RequestIdMixin):
    machine = serializers.UUIDField()
    downtime_type = serializers.ChoiceField(choices=DowntimeType.choices)
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH, allow_blank=False)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class DowntimeEndSerializer(RequestIdMixin):
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class MachineActionSerializer(RequestIdMixin):
    pass
