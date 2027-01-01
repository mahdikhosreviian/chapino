from django.urls import path

from .customer_views import (
    CustomerDesignFileDetailView,
    CustomerDesignFileListView,
    CustomerDownloadGrantCreateView,
    CustomerFileVersionCompareView,
    CustomerUploadChunkView,
    CustomerUploadSessionCompleteView,
    CustomerUploadSessionCreateView,
    CustomerUploadSessionDetailView,
    DownloadGrantConsumeView,
)
from .staff_views import (
    StaffDesignFileDetailView,
    StaffDesignFileListView,
    StaffDownloadGrantCreateView,
    StaffUploadChunkView,
    StaffUploadSessionCompleteView,
    StaffUploadSessionCreateView,
    StaffUploadSessionDetailView,
)

app_name = "files_api"

urlpatterns = [
    # Staff routes (exact permission codenames; no automatic role grants).
    path("admin/files/", StaffDesignFileListView.as_view(), name="staff-file-list"),
    path(
        "admin/files/<uuid:pk>/",
        StaffDesignFileDetailView.as_view(),
        name="staff-file-detail",
    ),
    path(
        "admin/upload-sessions/",
        StaffUploadSessionCreateView.as_view(),
        name="staff-upload-session-create",
    ),
    path(
        "admin/upload-sessions/<uuid:pk>/",
        StaffUploadSessionDetailView.as_view(),
        name="staff-upload-session-detail",
    ),
    path(
        "admin/upload-sessions/<uuid:pk>/chunks/<int:index>/",
        StaffUploadChunkView.as_view(),
        name="staff-upload-chunk",
    ),
    path(
        "admin/upload-sessions/<uuid:pk>/complete/",
        StaffUploadSessionCompleteView.as_view(),
        name="staff-upload-session-complete",
    ),
    path(
        "admin/versions/<uuid:pk>/download-grants/",
        StaffDownloadGrantCreateView.as_view(),
        name="staff-download-grant-create",
    ),
    # Customer routes (authenticated ownership only).
    path("", CustomerDesignFileListView.as_view(), name="customer-file-list"),
    path(
        "upload-sessions/",
        CustomerUploadSessionCreateView.as_view(),
        name="customer-upload-session-create",
    ),
    path(
        "upload-sessions/<uuid:pk>/",
        CustomerUploadSessionDetailView.as_view(),
        name="customer-upload-session-detail",
    ),
    path(
        "upload-sessions/<uuid:pk>/chunks/<int:index>/",
        CustomerUploadChunkView.as_view(),
        name="customer-upload-chunk",
    ),
    path(
        "upload-sessions/<uuid:pk>/complete/",
        CustomerUploadSessionCompleteView.as_view(),
        name="customer-upload-session-complete",
    ),
    path(
        "<uuid:pk>/",
        CustomerDesignFileDetailView.as_view(),
        name="customer-file-detail",
    ),
    path(
        "<uuid:pk>/versions/compare/",
        CustomerFileVersionCompareView.as_view(),
        name="customer-file-compare",
    ),
    path(
        "versions/<uuid:pk>/download-grants/",
        CustomerDownloadGrantCreateView.as_view(),
        name="customer-download-grant-create",
    ),
    # Capability route (opaque short-lived single-use token, no session auth).
    path(
        "download-grants/<uuid:pk>/",
        DownloadGrantConsumeView.as_view(),
        name="download-grant-consume",
    ),
]
