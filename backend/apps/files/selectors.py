"""Read-side query helpers for the Files domain."""

from __future__ import annotations

import django_filters
from django.db.models import Prefetch

from .constants import ProcessingJobStatus
from .models import (
    DesignFile,
    FileAccessGrant,
    FileChecksum,
    FileProcessingJob,
    FileUploadSession,
    FileVersion,
)


class DesignFileFilter(django_filters.FilterSet):
    order = django_filters.UUIDFilter(field_name="order_id")
    order_item = django_filters.UUIDFilter(field_name="order_item_id")
    created_after = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="gte"
    )
    created_before = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="lte"
    )

    class Meta:
        model = DesignFile
        fields = ["order", "order_item", "created_after", "created_before"]


def _version_prefetch():
    jobs = FileProcessingJob.objects.order_by("created_at")
    return Prefetch(
        "versions",
        queryset=FileVersion.objects.select_related(
            "uploaded_by", "checksum_record"
        )
        .prefetch_related(Prefetch("processing_jobs", queryset=jobs))
        .order_by("version_number"),
    )


def customer_design_file_queryset(user):
    return (
        DesignFile.objects.select_related(
            "order", "order_item", "owner__user", "created_by"
        )
        .filter(order__customer__user=user)
        .prefetch_related(_version_prefetch())
        .order_by("-created_at")
    )


def staff_design_file_queryset():
    return (
        DesignFile.objects.select_related(
            "order", "order_item", "owner__user", "created_by"
        )
        .prefetch_related(_version_prefetch())
        .order_by("-created_at")
    )


def customer_upload_session_queryset(user):
    return FileUploadSession.objects.select_related(
        "order", "order_item", "design_file", "created_by", "completed_version"
    ).filter(order__customer__user=user)


def staff_upload_session_queryset():
    return FileUploadSession.objects.select_related(
        "order", "order_item", "design_file", "created_by", "completed_version"
    )


def version_detail_queryset():
    return FileVersion.objects.select_related(
        "design_file__order", "design_file__owner__user", "uploaded_by"
    ).prefetch_related(
        Prefetch(
            "processing_jobs",
            queryset=FileProcessingJob.objects.order_by("created_at"),
        )
    )


def current_version_for(design_file) -> FileVersion | None:
    return (
        FileVersion.objects.filter(
            design_file=design_file,
            version_number=design_file.current_version_number,
        )
        .select_related("design_file", "uploaded_by")
        .first()
    )


def compare_file_versions(design_file, from_version: int, to_version: int) -> dict:
    versions = {
        version.version_number: version
        for version in FileVersion.objects.filter(
            design_file=design_file,
            version_number__in=[from_version, to_version],
        )
        .select_related("checksum_record")
        .prefetch_related("processing_jobs")
    }
    left = versions.get(from_version)
    right = versions.get(to_version)
    if left is None or right is None:
        return {"found": False}

    def metadata(version):
        for job in version.processing_jobs.all():
            if (
                job.status == ProcessingJobStatus.SUCCEEDED
                and isinstance(job.result, dict)
            ):
                value = job.result.get("metadata")
                return value if isinstance(value, dict) else {}
        return {}

    left_meta = metadata(left)
    right_meta = metadata(right)
    changed_fields = []
    if left.checksum_sha256 != right.checksum_sha256:
        changed_fields.append("checksum_sha256")
    if left.size_bytes != right.size_bytes:
        changed_fields.append("size_bytes")
    if left.detected_format != right.detected_format:
        changed_fields.append("detected_format")
    if left.original_filename != right.original_filename:
        changed_fields.append("original_filename")
    if left_meta != right_meta:
        changed_fields.append("metadata")
    return {
        "found": True,
        "design_file_id": design_file.id,
        "from_version": left,
        "to_version": right,
        "identical_checksum": left.checksum_sha256 == right.checksum_sha256,
        "same_format": left.detected_format == right.detected_format,
        "size_delta_bytes": right.size_bytes - left.size_bytes,
        "changed_fields": changed_fields,
        "from_metadata": left_meta,
        "to_metadata": right_meta,
    }


def grant_for_token(grant_id):
    return FileAccessGrant.objects.select_related(
        "file_version__design_file__order", "user", "created_by"
    ).filter(pk=grant_id).first()


def checksum_for(version) -> FileChecksum | None:
    try:
        return version.checksum_record
    except FileChecksum.DoesNotExist:
        return None
