from django.urls import path

from .views import (
    AuditLogDetailView,
    AuditLogListView,
    DataAccessLogDetailView,
    DataAccessLogListView,
    SecurityEventDetailView,
    SecurityEventListView,
)

app_name = "audit_api"

urlpatterns = [
    path("audit-logs/", AuditLogListView.as_view(), name="audit-log-list"),
    path(
        "audit-logs/<uuid:pk>/",
        AuditLogDetailView.as_view(),
        name="audit-log-detail",
    ),
    path(
        "security-events/",
        SecurityEventListView.as_view(),
        name="security-event-list",
    ),
    path(
        "security-events/<uuid:pk>/",
        SecurityEventDetailView.as_view(),
        name="security-event-detail",
    ),
    path(
        "data-access-logs/",
        DataAccessLogListView.as_view(),
        name="data-access-log-list",
    ),
    path(
        "data-access-logs/<uuid:pk>/",
        DataAccessLogDetailView.as_view(),
        name="data-access-log-detail",
    ),
]
