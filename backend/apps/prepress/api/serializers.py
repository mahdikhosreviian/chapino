"""API serializers for prepress inspections, issues, profiles and approvals."""

from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.prepress.constants import (
    CODE_REGEX,
    CheckType,
    InspectionStatus,
    IssueSeverity,
    IssueStatus,
)
from apps.prepress.models import (
    ApprovalEvent,
    FileApproval,
    PrepressChecklist,
    PrepressInspection,
    PrepressIssue,
    PrepressProfile,
)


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


class RequestIdSerializer(StrictSerializer):
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class PrepressChecklistItemInputSerializer(StrictSerializer):
    code = serializers.RegexField(CODE_REGEX, max_length=64)
    label = serializers.CharField(max_length=255, allow_blank=False)
    check_type = serializers.ChoiceField(choices=CheckType.choices)
    severity_on_fail = serializers.ChoiceField(
        choices=IssueSeverity.choices,
        required=False,
        default=IssueSeverity.WARNING,
    )
    is_required = serializers.BooleanField(required=False, default=True)
    sequence = serializers.IntegerField(min_value=1)
    config = serializers.JSONField(required=False, default=dict)


class ProfileCreateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=150, allow_blank=False)
    description = serializers.CharField(
        max_length=4000, required=False, allow_blank=True, default=""
    )
    checklist_items = PrepressChecklistItemInputSerializer(
        many=True, required=False, default=list
    )
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class ProfileUpdateSerializer(StrictSerializer):
    name = serializers.CharField(
        max_length=150, allow_blank=False, required=False
    )
    description = serializers.CharField(
        max_length=4000, allow_blank=True, required=False
    )
    is_active = serializers.BooleanField(required=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )

    def validate(self, attrs):
        if not any(key in attrs for key in ("name", "description", "is_active")):
            raise serializers.ValidationError(
                "At least one of name, description or is_active is required."
            )
        return attrs


class ManualInspectionCreateSerializer(StrictSerializer):
    file_version = serializers.UUIDField()
    status = serializers.ChoiceField(
        choices=[
            (InspectionStatus.PASSED, "Passed"),
            (InspectionStatus.ISSUES_FOUND, "Issues found"),
        ]
    )
    summary = serializers.CharField(max_length=2000, allow_blank=False)
    checks = serializers.JSONField(required=False, default=list)
    profile = serializers.UUIDField(required=False, allow_null=True)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class IssueCreateSerializer(StrictSerializer):
    code = serializers.RegexField(CODE_REGEX, max_length=64)
    severity = serializers.ChoiceField(choices=IssueSeverity.choices)
    title = serializers.CharField(max_length=255, allow_blank=False)
    description = serializers.CharField(
        max_length=4000, required=False, allow_blank=True, default=""
    )
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class IssueResolveSerializer(StrictSerializer):
    status = serializers.ChoiceField(
        choices=[
            (IssueStatus.RESOLVED, "Resolved"),
            (IssueStatus.WAIVED, "Waived"),
        ]
    )
    resolution_note = serializers.CharField(max_length=2000, allow_blank=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class RequestRevisionSerializer(StrictSerializer):
    file_version = serializers.UUIDField()
    reason = serializers.CharField(max_length=2000, allow_blank=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class ApprovalCreateSerializer(StrictSerializer):
    file_version = serializers.UUIDField()
    approval_text = serializers.CharField(max_length=4000, allow_blank=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


# --- Output serializers ------------------------------------------------------


class PrepressChecklistSerializer(serializers.Serializer):
    code = serializers.CharField(read_only=True)
    label = serializers.CharField(read_only=True)
    check_type = serializers.CharField(read_only=True)
    severity_on_fail = serializers.CharField(read_only=True)
    is_required = serializers.BooleanField(read_only=True)
    sequence = serializers.IntegerField(read_only=True)
    config = serializers.JSONField(read_only=True)


class PrepressProfileSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    checklist_items = PrepressChecklistSerializer(many=True, read_only=True)
    created_by_id = serializers.UUIDField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class CustomerPrepressIssueSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    inspection_id = serializers.UUIDField(read_only=True)
    file_version_id = serializers.UUIDField(read_only=True)
    code = serializers.CharField(read_only=True)
    severity = serializers.CharField(read_only=True)
    title = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    resolution_note = serializers.CharField(read_only=True)
    resolved_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)


class StaffPrepressIssueSerializer(CustomerPrepressIssueSerializer):
    resolved_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    updated_at = serializers.DateTimeField(read_only=True)


class CustomerPrepressInspectionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    file_version_id = serializers.UUIDField(read_only=True)
    design_file_id = serializers.UUIDField(
        source="file_version.design_file_id", read_only=True
    )
    source = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    summary = serializers.CharField(read_only=True)
    checks = serializers.JSONField(read_only=True)
    issues = CustomerPrepressIssueSerializer(many=True, read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class StaffPrepressInspectionSerializer(CustomerPrepressInspectionSerializer):
    profile_id = serializers.UUIDField(read_only=True, allow_null=True)
    inspector_id = serializers.UUIDField(read_only=True, allow_null=True)
    request_id = serializers.CharField(read_only=True)
    issues = StaffPrepressIssueSerializer(many=True, read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class CustomerApprovalEventSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    event_type = serializers.CharField(read_only=True)
    reason = serializers.CharField(read_only=True)
    occurred_at = serializers.DateTimeField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class StaffApprovalEventSerializer(CustomerApprovalEventSerializer):
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)
    system_actor = serializers.CharField(read_only=True)


class CustomerFileApprovalSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    design_file_id = serializers.UUIDField(read_only=True)
    file_version_id = serializers.UUIDField(read_only=True)
    file_version_number = serializers.IntegerField(
        source="file_version.version_number", read_only=True
    )
    file_checksum_sha256 = serializers.CharField(
        source="file_version.checksum_sha256", read_only=True
    )
    approval_text = serializers.CharField(read_only=True)
    approved_at = serializers.DateTimeField(read_only=True)
    status = serializers.CharField(read_only=True)
    revoked_at = serializers.DateTimeField(read_only=True, allow_null=True)
    revocation_reason = serializers.CharField(read_only=True)
    events = CustomerApprovalEventSerializer(many=True, read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class StaffFileApprovalSerializer(CustomerFileApprovalSerializer):
    approving_user_id = serializers.UUIDField(read_only=True)
    revoked_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    events = StaffApprovalEventSerializer(many=True, read_only=True)


class ReadinessBlockerSerializer(serializers.Serializer):
    code = serializers.CharField(read_only=True)
    message = serializers.CharField(read_only=True)
    design_file_id = serializers.SerializerMethodField()
    version_id = serializers.SerializerMethodField()

    @extend_schema_field(OpenApiTypes.STR)
    def get_design_file_id(self, obj):
        value = obj.get("design_file_id") if isinstance(obj, dict) else None
        return str(value) if value else None

    @extend_schema_field(OpenApiTypes.STR)
    def get_version_id(self, obj):
        value = obj.get("version_id") if isinstance(obj, dict) else None
        return str(value) if value else None


class ProductionReadinessSerializer(serializers.Serializer):
    order_id = serializers.UUIDField(read_only=True)
    ready = serializers.BooleanField(read_only=True)
    blockers = ReadinessBlockerSerializer(many=True, read_only=True)
    approved_version_ids = serializers.ListField(
        child=serializers.UUIDField(), read_only=True
    )
