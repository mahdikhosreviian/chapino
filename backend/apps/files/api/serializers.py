"""API serializers for private files.

Serializers never expose storage paths/keys, raw tokens or other customers'
data. Original filenames are display metadata only.
"""

from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.files.constants import HASH_REGEX, UploadSessionStatus
from apps.files.models import (
    DesignFile,
    FileAccessGrant,
    FileChecksum,
    FileProcessingJob,
    FileUploadSession,
    FileVersion,
)
from apps.files.storage import list_chunk_indexes


class StrictSerializerMixin:
    """Reject unknown and read-only input fields instead of ignoring them."""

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


class StrictIntegerField(serializers.IntegerField):
    def to_internal_value(self, data):
        if isinstance(data, bool) or isinstance(data, float):
            raise serializers.ValidationError(
                "An integer value is required; floats are not accepted."
            )
        return super().to_internal_value(data)


class RequestIdSerializer(StrictSerializer):
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class UploadSessionCreateSerializer(StrictSerializer):
    order = serializers.UUIDField()
    order_item = serializers.UUIDField(required=False, allow_null=True)
    design_file = serializers.UUIDField(required=False, allow_null=True)
    filename = serializers.CharField(max_length=255, allow_blank=False)
    total_size_bytes = StrictIntegerField(min_value=1)
    expected_checksum_sha256 = serializers.RegexField(
        HASH_REGEX, required=False, allow_blank=True, default=""
    )
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class UploadSessionCompleteSerializer(StrictSerializer):
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class DownloadGrantCreateSerializer(StrictSerializer):
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


# --- Output serializers ------------------------------------------------------


class FileChecksumSerializer(serializers.Serializer):
    algorithm = serializers.CharField(read_only=True)
    value = serializers.CharField(read_only=True)
    size_bytes = serializers.IntegerField(read_only=True)


class CustomerProcessingJobSerializer(serializers.Serializer):
    job_type = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    error_code = serializers.CharField(read_only=True)
    finished_at = serializers.DateTimeField(read_only=True, allow_null=True)


class StaffProcessingJobSerializer(CustomerProcessingJobSerializer):
    attempts = serializers.IntegerField(read_only=True)
    error_message = serializers.CharField(read_only=True)
    started_at = serializers.DateTimeField(read_only=True, allow_null=True)
    result = serializers.JSONField(read_only=True)


class CustomerFileVersionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    version_number = serializers.IntegerField(read_only=True)
    original_filename = serializers.CharField(read_only=True)
    detected_format = serializers.CharField(read_only=True)
    size_bytes = serializers.IntegerField(read_only=True)
    checksum_sha256 = serializers.CharField(read_only=True)
    checksum = serializers.SerializerMethodField()
    processing_jobs = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)

    @extend_schema_field(FileChecksumSerializer(allow_null=True))
    def get_checksum(self, obj):
        try:
            record = obj.checksum_record
        except FileChecksum.DoesNotExist:
            return None
        return FileChecksumSerializer(record).data

    @extend_schema_field(CustomerProcessingJobSerializer(many=True))
    def get_processing_jobs(self, obj):
        jobs = list(obj.processing_jobs.all())
        return CustomerProcessingJobSerializer(jobs, many=True).data


class StaffFileVersionSerializer(CustomerFileVersionSerializer):
    uploaded_by_id = serializers.UUIDField(read_only=True)
    request_id = serializers.CharField(read_only=True)

    @extend_schema_field(StaffProcessingJobSerializer(many=True))
    def get_processing_jobs(self, obj):
        jobs = list(obj.processing_jobs.all())
        return StaffProcessingJobSerializer(jobs, many=True).data


class CustomerDesignFileSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    order_item_id = serializers.UUIDField(read_only=True, allow_null=True)
    display_name = serializers.CharField(read_only=True)
    current_version_number = serializers.IntegerField(read_only=True)
    versions = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)

    @extend_schema_field(CustomerFileVersionSerializer(many=True))
    def get_versions(self, obj):
        versions = list(obj.versions.all())
        return CustomerFileVersionSerializer(versions, many=True).data


class StaffDesignFileSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    order_number = serializers.CharField(
        source="order.order_number", read_only=True
    )
    order_item_id = serializers.UUIDField(read_only=True, allow_null=True)
    owner_id = serializers.UUIDField(read_only=True)
    display_name = serializers.CharField(read_only=True)
    current_version_number = serializers.IntegerField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True)
    request_id = serializers.CharField(read_only=True)
    versions = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)

    @extend_schema_field(StaffFileVersionSerializer(many=True))
    def get_versions(self, obj):
        versions = list(obj.versions.all())
        return StaffFileVersionSerializer(versions, many=True).data


class CustomerUploadSessionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    order_item_id = serializers.UUIDField(read_only=True, allow_null=True)
    design_file_id = serializers.UUIDField(read_only=True, allow_null=True)
    original_filename = serializers.CharField(read_only=True)
    total_size_bytes = serializers.IntegerField(read_only=True)
    chunk_size_bytes = serializers.IntegerField(read_only=True)
    total_chunks = serializers.IntegerField(read_only=True)
    expected_checksum_sha256 = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)
    completed_version_id = serializers.UUIDField(read_only=True, allow_null=True)
    completed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    failure_code = serializers.CharField(read_only=True)
    uploaded_chunks = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_uploaded_chunks(self, obj) -> list[int]:
        if obj.status != UploadSessionStatus.IN_PROGRESS:
            return []
        return list_chunk_indexes(obj.id)


class StaffUploadSessionSerializer(CustomerUploadSessionSerializer):
    created_by_id = serializers.UUIDField(read_only=True)
    request_id = serializers.CharField(read_only=True)


class VersionComparisonSideSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    version_number = serializers.IntegerField(read_only=True)
    original_filename = serializers.CharField(read_only=True)
    detected_format = serializers.CharField(read_only=True)
    size_bytes = serializers.IntegerField(read_only=True)
    checksum_sha256 = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class FileVersionComparisonSerializer(serializers.Serializer):
    design_file_id = serializers.UUIDField(read_only=True)
    from_version = VersionComparisonSideSerializer(read_only=True)
    to_version = VersionComparisonSideSerializer(read_only=True)
    identical_checksum = serializers.BooleanField(read_only=True)
    same_format = serializers.BooleanField(read_only=True)
    size_delta_bytes = serializers.IntegerField(read_only=True)
    changed_fields = serializers.ListField(
        child=serializers.CharField(), read_only=True
    )
    from_metadata = serializers.JSONField(read_only=True)
    to_metadata = serializers.JSONField(read_only=True)


class DownloadGrantResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    file_version_id = serializers.UUIDField(read_only=True)
    download_url = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)


class FileAccessGrantModelSerializer(serializers.ModelSerializer):
    class Meta:
        model = FileAccessGrant
        fields = ["id", "file_version", "expires_at", "used_at"]
