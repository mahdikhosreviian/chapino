"""Staff-facing file endpoints gated by exact permission codenames."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.files import services
from apps.files.api.chunking import extract_chunk_payload
from apps.files.api.common import (
    FILES_TAG,
    IDEMPOTENCY_KEY_PARAMETER,
    body_request_id,
    require_idempotency_key,
)
from apps.files.api.exceptions import call_file_service
from apps.files.api.permissions import HasFilePermission
from apps.files.api.serializers import (
    DownloadGrantCreateSerializer,
    DownloadGrantResponseSerializer,
    StaffDesignFileSerializer,
    StaffUploadSessionSerializer,
    UploadSessionCompleteSerializer,
    UploadSessionCreateSerializer,
)
from apps.files.constants import FILE_PERMISSIONS
from apps.files.selectors import (
    DesignFileFilter,
    staff_design_file_queryset,
    staff_upload_session_queryset,
)

STAFF_PERMISSIONS = [HasFilePermission]


def _refetch_staff_session(session_id):
    return staff_upload_session_queryset().get(pk=session_id)


def _grant_payload(grant, token: str) -> dict:
    from django.urls import reverse

    path = reverse("files_api:download-grant-consume", kwargs={"pk": grant.id})
    return {
        "id": grant.id,
        "file_version_id": grant.file_version_id,
        "download_url": f"{path}?token={token}",
        "expires_at": grant.expires_at,
    }


@extend_schema(tags=[FILES_TAG])
class StaffDesignFileListView(generics.ListAPIView):
    serializer_class = StaffDesignFileSerializer
    permission_classes = STAFF_PERMISSIONS
    required_file_permission = FILE_PERMISSIONS["view"]
    throttle_scope = "files_read"
    filterset_class = DesignFileFilter
    search_fields = ["display_name", "order__order_number"]
    ordering_fields = ["created_at", "updated_at", "display_name"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return staff_design_file_queryset().none()
        return staff_design_file_queryset()


@extend_schema(tags=[FILES_TAG])
class StaffDesignFileDetailView(generics.RetrieveAPIView):
    serializer_class = StaffDesignFileSerializer
    permission_classes = STAFF_PERMISSIONS
    required_file_permission = FILE_PERMISSIONS["view"]
    throttle_scope = "files_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return staff_design_file_queryset().none()
        return staff_design_file_queryset()


@extend_schema(
    tags=[FILES_TAG],
    request=UploadSessionCreateSerializer,
    responses={201: StaffUploadSessionSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Create an upload session on behalf of any order. Requires "
        "files.upload_designfile; no automatic role grant is encoded."
    ),
)
class StaffUploadSessionCreateView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_file_permission = FILE_PERMISSIONS["upload"]
    throttle_scope = "files_upload"

    def post(self, request):
        serializer = UploadSessionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        data = serializer.validated_data
        session = call_file_service(
            services.create_upload_session,
            actor=request.user,
            order_id=data["order"],
            order_item_id=data.get("order_item"),
            design_file_id=data.get("design_file"),
            filename=data["filename"],
            total_size_bytes=data["total_size_bytes"],
            expected_checksum_sha256=data.get("expected_checksum_sha256", ""),
            customer=None,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        session = _refetch_staff_session(session.pk)
        return Response(
            StaffUploadSessionSerializer(session).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[FILES_TAG])
class StaffUploadSessionDetailView(generics.RetrieveAPIView):
    serializer_class = StaffUploadSessionSerializer
    permission_classes = STAFF_PERMISSIONS
    required_file_permission = FILE_PERMISSIONS["upload"]
    throttle_scope = "files_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return staff_upload_session_queryset().none()
        return staff_upload_session_queryset()


@extend_schema(
    tags=[FILES_TAG],
    request=None,
    responses={200: StaffUploadSessionSerializer},
    description="Upload one raw or multipart chunk for any in-progress session.",
)
class StaffUploadChunkView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_file_permission = FILE_PERMISSIONS["upload"]
    throttle_scope = "files_upload"

    def put(self, request, pk, index: int):
        data, chunk_sha = extract_chunk_payload(request)
        session = call_file_service(
            services.upload_chunk,
            actor=request.user,
            session_id=pk,
            index=index,
            data=data,
            chunk_sha256=chunk_sha,
            customer=None,
        )
        session = _refetch_staff_session(session.pk)
        return Response(StaffUploadSessionSerializer(session).data)


@extend_schema(
    tags=[FILES_TAG],
    request=UploadSessionCompleteSerializer,
    responses={200: StaffUploadSessionSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description="Complete any in-progress upload session and create a version.",
)
class StaffUploadSessionCompleteView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_file_permission = FILE_PERMISSIONS["upload"]
    throttle_scope = "files_upload"

    def post(self, request, pk):
        serializer = UploadSessionCompleteSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        session = call_file_service(
            services.complete_upload_session,
            actor=request.user,
            session_id=pk,
            customer=None,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        session = _refetch_staff_session(session.pk)
        return Response(StaffUploadSessionSerializer(session).data)


@extend_schema(
    tags=[FILES_TAG],
    request=DownloadGrantCreateSerializer,
    responses={201: DownloadGrantResponseSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Create a short-lived single-use download capability for any file "
        "version. Requires files.download_designfile."
    ),
)
class StaffDownloadGrantCreateView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_file_permission = FILE_PERMISSIONS["download"]
    throttle_scope = "files_download"

    def post(self, request, pk):
        serializer = DownloadGrantCreateSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        grant, token = call_file_service(
            services.create_download_grant,
            actor=request.user,
            version_id=pk,
            customer=None,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        return Response(
            DownloadGrantResponseSerializer(_grant_payload(grant, token)).data,
            status=status.HTTP_201_CREATED,
        )
