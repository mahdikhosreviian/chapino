"""Customer-facing file endpoints: own files, resumable upload and download grants."""

from __future__ import annotations

from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import HasCustomerProfile
from apps.files import services
from apps.files.api.chunking import extract_chunk_payload
from apps.files.api.common import (
    FILES_TAG,
    IDEMPOTENCY_KEY_PARAMETER,
    body_request_id,
    require_idempotency_key,
)
from apps.files.api.exceptions import call_file_service, raise_file_exception
from apps.files.api.serializers import (
    CustomerDesignFileSerializer,
    CustomerUploadSessionSerializer,
    DownloadGrantCreateSerializer,
    DownloadGrantResponseSerializer,
    FileVersionComparisonSerializer,
    RequestIdSerializer,
    UploadSessionCompleteSerializer,
    UploadSessionCreateSerializer,
)
from apps.files.errors import FileNotFound, InvalidFileInput
from apps.files.selectors import (
    DesignFileFilter,
    compare_file_versions,
    customer_design_file_queryset,
    customer_upload_session_queryset,
)

CUSTOMER_PERMISSIONS = [IsAuthenticated, HasCustomerProfile]
FROM_VERSION_PARAM = OpenApiParameter(
    name="from_version",
    type=int,
    location=OpenApiParameter.QUERY,
    required=True,
    description="Source version number of the same design file.",
)
TO_VERSION_PARAM = OpenApiParameter(
    name="to_version",
    type=int,
    location=OpenApiParameter.QUERY,
    required=True,
    description="Target version number of the same design file.",
)


def _refetch_session(user, session_id):
    return customer_upload_session_queryset(user).get(pk=session_id)


def _grant_payload(grant, token: str) -> dict:
    path = reverse("files_api:download-grant-consume", kwargs={"pk": grant.id})
    return {
        "id": grant.id,
        "file_version_id": grant.file_version_id,
        "download_url": f"{path}?token={token}",
        "expires_at": grant.expires_at,
    }


@extend_schema(tags=[FILES_TAG])
class CustomerDesignFileListView(generics.ListAPIView):
    serializer_class = CustomerDesignFileSerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "files_read"
    filterset_class = DesignFileFilter
    search_fields = ["display_name"]
    ordering_fields = ["created_at", "updated_at", "display_name"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return customer_design_file_queryset(None)
        return customer_design_file_queryset(self.request.user)


@extend_schema(tags=[FILES_TAG])
class CustomerDesignFileDetailView(generics.RetrieveAPIView):
    serializer_class = CustomerDesignFileSerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "files_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return customer_design_file_queryset(None)
        return customer_design_file_queryset(self.request.user)


@extend_schema(
    tags=[FILES_TAG],
    responses={200: FileVersionComparisonSerializer},
    parameters=[FROM_VERSION_PARAM, TO_VERSION_PARAM],
    description=(
        "Compare metadata/checksum/size/format of two versions of one own "
        "design file. No binary diff is claimed."
    ),
)
class CustomerFileVersionCompareView(APIView):
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "files_read"

    def get(self, request, pk):
        design_file = get_object_or_404(
            customer_design_file_queryset(request.user), pk=pk
        )
        raw_from = request.query_params.get("from_version")
        raw_to = request.query_params.get("to_version")
        try:
            from_version = int(raw_from)
            to_version = int(raw_to)
        except (TypeError, ValueError):
            raise_file_exception(
                InvalidFileInput(
                    "from_version and to_version query parameters are required integers."
                )
            )
        if from_version < 1 or to_version < 1:
            raise_file_exception(
                InvalidFileInput("Version numbers must be positive integers.")
            )
        result = compare_file_versions(design_file, from_version, to_version)
        if not result.get("found"):
            raise_file_exception(FileNotFound())
        result = {key: value for key, value in result.items() if key != "found"}
        return Response(FileVersionComparisonSerializer(result).data)


@extend_schema(
    tags=[FILES_TAG],
    request=UploadSessionCreateSerializer,
    responses={201: CustomerUploadSessionSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Create a resumable upload session for an own order. The server "
        "computes chunk sizing and expiry; client storage paths are not accepted."
    ),
)
class CustomerUploadSessionCreateView(APIView):
    permission_classes = CUSTOMER_PERMISSIONS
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
            customer=request.user.customer_profile,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        session = _refetch_session(request.user, session.pk)
        return Response(
            CustomerUploadSessionSerializer(session).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[FILES_TAG])
class CustomerUploadSessionDetailView(generics.RetrieveAPIView):
    serializer_class = CustomerUploadSessionSerializer
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "files_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return customer_upload_session_queryset(None)
        return customer_upload_session_queryset(self.request.user)


@extend_schema(
    tags=[FILES_TAG],
    request=None,
    responses={200: CustomerUploadSessionSerializer},
    description=(
        "Upload one raw or multipart chunk for an in-progress own session. "
        "Optional X-Chunk-SHA256 verifies the chunk digest."
    ),
)
class CustomerUploadChunkView(APIView):
    permission_classes = CUSTOMER_PERMISSIONS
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
            customer=request.user.customer_profile,
        )
        session = _refetch_session(request.user, session.pk)
        return Response(CustomerUploadSessionSerializer(session).data)


@extend_schema(
    tags=[FILES_TAG],
    request=UploadSessionCompleteSerializer,
    responses={200: CustomerUploadSessionSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Assemble an own upload session, verify checksum/type and create a new "
        "immutable file version. A new version invalidates prior approvals."
    ),
)
class CustomerUploadSessionCompleteView(APIView):
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "files_upload"

    def post(self, request, pk):
        serializer = UploadSessionCompleteSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        session = call_file_service(
            services.complete_upload_session,
            actor=request.user,
            session_id=pk,
            customer=request.user.customer_profile,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        session = _refetch_session(request.user, session.pk)
        return Response(CustomerUploadSessionSerializer(session).data)


@extend_schema(
    tags=[FILES_TAG],
    request=DownloadGrantCreateSerializer,
    responses={201: DownloadGrantResponseSerializer},
    parameters=[IDEMPOTENCY_KEY_PARAMETER],
    description=(
        "Create a short-lived single-use download capability for an own file "
        "version. The raw token is only returned in the link."
    ),
)
class CustomerDownloadGrantCreateView(APIView):
    permission_classes = CUSTOMER_PERMISSIONS
    throttle_scope = "files_download"

    def post(self, request, pk):
        serializer = DownloadGrantCreateSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        key = require_idempotency_key(request)
        grant, token = call_file_service(
            services.create_download_grant,
            actor=request.user,
            version_id=pk,
            customer=request.user.customer_profile,
            idempotency_key=key,
            request_id=body_request_id(serializer.validated_data),
        )
        return Response(
            DownloadGrantResponseSerializer(_grant_payload(grant, token)).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=[FILES_TAG],
    responses={200: OpenApiTypes.BINARY},
    description=(
        "Consume a short-lived single-use download capability. Invalid, "
        "expired and used grants return the same generic 404."
    ),
)
class DownloadGrantConsumeView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "files_download"

    def get(self, request, pk):
        token = request.query_params.get("token", "")
        grant = call_file_service(
            services.resolve_download_grant, grant_id=pk, token=token
        )
        handle = call_file_service(services.open_granted_file, grant)
        response = FileResponse(
            handle,
            as_attachment=True,
            filename=grant.file_version.original_filename,
            content_type="application/octet-stream",
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "no-store"
        return response
