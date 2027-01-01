from django.urls import path

from .customer_views import (
    CustomerCancellationRequestCreateView,
    CustomerCancellationWithdrawView,
    CustomerOrderConvertView,
    CustomerOrderDetailView,
    CustomerOrderListView,
)
from .staff_views import (
    StaffCancellationApproveView,
    StaffCancellationRejectView,
    StaffCancellationRequestListCreateView,
    StaffCancellationWithdrawView,
    StaffOrderConvertView,
    StaffOrderDetailView,
    StaffOrderListView,
    StaffOrderNoteCreateView,
    StaffOrderRevisionCreateView,
    StaffOrderTransitionView,
)

app_name = "orders_api"

urlpatterns = [
    # Staff routes (exact permission codenames; no guest or reorder routes).
    path("admin/", StaffOrderListView.as_view(), name="staff-order-list"),
    path(
        "admin/from-quote/",
        StaffOrderConvertView.as_view(),
        name="staff-order-convert",
    ),
    path(
        "admin/<uuid:pk>/",
        StaffOrderDetailView.as_view(),
        name="staff-order-detail",
    ),
    path(
        "admin/<uuid:pk>/transition/",
        StaffOrderTransitionView.as_view(),
        name="staff-order-transition",
    ),
    path(
        "admin/<uuid:pk>/revisions/",
        StaffOrderRevisionCreateView.as_view(),
        name="staff-order-revisions",
    ),
    path(
        "admin/<uuid:pk>/notes/",
        StaffOrderNoteCreateView.as_view(),
        name="staff-order-notes",
    ),
    path(
        "admin/<uuid:order_id>/cancellation-requests/",
        StaffCancellationRequestListCreateView.as_view(),
        name="staff-cancellation-requests",
    ),
    path(
        "admin/<uuid:pk>/cancellation-requests/<uuid:request_id>/approve/",
        StaffCancellationApproveView.as_view(),
        name="staff-cancellation-approve",
    ),
    path(
        "admin/<uuid:pk>/cancellation-requests/<uuid:request_id>/reject/",
        StaffCancellationRejectView.as_view(),
        name="staff-cancellation-reject",
    ),
    path(
        "admin/<uuid:pk>/cancellation-requests/<uuid:request_id>/withdraw/",
        StaffCancellationWithdrawView.as_view(),
        name="staff-cancellation-withdraw",
    ),
    # Customer routes (authenticated ownership only).
    path("", CustomerOrderListView.as_view(), name="customer-order-list"),
    path(
        "from-quote/",
        CustomerOrderConvertView.as_view(),
        name="customer-order-convert",
    ),
    path(
        "<uuid:pk>/",
        CustomerOrderDetailView.as_view(),
        name="customer-order-detail",
    ),
    path(
        "<uuid:pk>/cancellation-requests/",
        CustomerCancellationRequestCreateView.as_view(),
        name="customer-cancellation-request-create",
    ),
    path(
        "<uuid:pk>/cancellation-requests/<uuid:request_id>/withdraw/",
        CustomerCancellationWithdrawView.as_view(),
        name="customer-cancellation-withdraw",
    ),
]
