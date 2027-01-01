from django.urls import path

from .customer_views import (
    CustomerOrderApprovalListCreateView,
    CustomerOrderInspectionDetailView,
    CustomerOrderInspectionListView,
)
from .staff_views import (
    StaffInspectionDetailView,
    StaffInspectionIssueCreateView,
    StaffIssueResolveView,
    StaffOrderInspectionListCreateView,
    StaffOrderProductionReadinessView,
    StaffOrderRequestRevisionView,
    StaffProfileDetailView,
    StaffProfileListCreateView,
)

app_name = "prepress_api"

urlpatterns = [
    # Staff routes (exact permission codenames; no automatic role grants).
    path(
        "admin/profiles/",
        StaffProfileListCreateView.as_view(),
        name="staff-profile-list-create",
    ),
    path(
        "admin/profiles/<uuid:pk>/",
        StaffProfileDetailView.as_view(),
        name="staff-profile-detail",
    ),
    path(
        "admin/orders/<uuid:order_id>/inspections/",
        StaffOrderInspectionListCreateView.as_view(),
        name="staff-order-inspection-list-create",
    ),
    path(
        "admin/orders/<uuid:order_id>/request-revision/",
        StaffOrderRequestRevisionView.as_view(),
        name="staff-order-request-revision",
    ),
    path(
        "admin/orders/<uuid:order_id>/production-readiness/",
        StaffOrderProductionReadinessView.as_view(),
        name="staff-order-production-readiness",
    ),
    path(
        "admin/inspections/<uuid:pk>/",
        StaffInspectionDetailView.as_view(),
        name="staff-inspection-detail",
    ),
    path(
        "admin/inspections/<uuid:pk>/issues/",
        StaffInspectionIssueCreateView.as_view(),
        name="staff-inspection-issue-create",
    ),
    path(
        "admin/issues/<uuid:pk>/resolve/",
        StaffIssueResolveView.as_view(),
        name="staff-issue-resolve",
    ),
    # Customer routes (authenticated ownership only).
    path(
        "orders/<uuid:order_id>/inspections/",
        CustomerOrderInspectionListView.as_view(),
        name="customer-order-inspection-list",
    ),
    path(
        "orders/<uuid:order_id>/inspections/<uuid:pk>/",
        CustomerOrderInspectionDetailView.as_view(),
        name="customer-order-inspection-detail",
    ),
    path(
        "orders/<uuid:order_id>/file-approvals/",
        CustomerOrderApprovalListCreateView.as_view(),
        name="customer-order-approval-list-create",
    ),
]
