from django.urls import path

from .views import (
    CustomerDeliveryReportView,
    CustomerFileReportView,
    CustomerInvoiceReportView,
    CustomerOrderReportView,
    CustomerPaymentReportView,
    CustomerQuoteReportView,
    StaffExportDetailView,
    StaffExportDownloadView,
    StaffExportListCreateView,
    StaffReportCatalogView,
    StaffReportDetailView,
)

app_name = "reports_api"

urlpatterns = [
    path(
        "customer/orders/",
        CustomerOrderReportView.as_view(),
        name="customer-orders",
    ),
    path(
        "customer/payments/",
        CustomerPaymentReportView.as_view(),
        name="customer-payments",
    ),
    path(
        "customer/invoices/",
        CustomerInvoiceReportView.as_view(),
        name="customer-invoices",
    ),
    path(
        "customer/quotes/",
        CustomerQuoteReportView.as_view(),
        name="customer-quotes",
    ),
    path(
        "customer/files/",
        CustomerFileReportView.as_view(),
        name="customer-files",
    ),
    path(
        "customer/deliveries/",
        CustomerDeliveryReportView.as_view(),
        name="customer-deliveries",
    ),
    path("admin/", StaffReportCatalogView.as_view(), name="staff-catalog"),
    path(
        "admin/exports/",
        StaffExportListCreateView.as_view(),
        name="staff-export-list-create",
    ),
    path(
        "admin/exports/<uuid:pk>/",
        StaffExportDetailView.as_view(),
        name="staff-export-detail",
    ),
    path(
        "admin/exports/<uuid:pk>/download/",
        StaffExportDownloadView.as_view(),
        name="staff-export-download",
    ),
    path(
        "admin/<str:report_code>/",
        StaffReportDetailView.as_view(),
        name="staff-report-detail",
    ),
]
