"""Constants and report registry for the Sprint 8 reports domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

CURRENCY_TOMAN = "TOM"
MAX_REPORT_CODE_LENGTH = 64
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8
MAX_FILENAME_LENGTH = 255
MAX_STORAGE_KEY_LENGTH = 500
MAX_ERROR_CODE_LENGTH = 64
MAX_ERROR_MESSAGE_LENGTH = 500
MAX_REQUEST_ID_LENGTH = 64
HASH_REGEX = r"^[0-9a-f]{64}$"
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)
STORAGE_KEY_REGEX = r"^[a-z0-9][a-z0-9/_.-]*$"

REPORT_PERMISSIONS = {
    "view": "reports.view_report",
    "export": "reports.export_report",
}

OPERATION_EXPORT_REQUESTED = "reports.export.requested"
OPERATION_EXPORT_COMPLETED = "reports.export.completed"
OPERATION_EXPORT_FAILED = "reports.export.failed"
DATA_ACCESS_EXPORT_DOWNLOAD = "report_export.download"

EXPORT_FORMAT_CSV = "csv"
EXPORT_FORMATS = ("csv", "xlsx", "pdf")
SUPPORTED_EXPORT_FORMATS = (EXPORT_FORMAT_CSV,)


class ExportFormat(models.TextChoices):
    CSV = "csv", _("CSV")
    XLSX = "xlsx", _("XLSX")
    PDF = "pdf", _("PDF")


EXPORT_FORMAT_CHOICES = tuple(ExportFormat.choices)


class ExportStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    PROCESSING = "processing", _("Processing")
    COMPLETED = "completed", _("Completed")
    FAILED = "failed", _("Failed")


EXPORT_STATUS_CHOICES = tuple(ExportStatus.choices)
EXPORT_STATUS_VALUES = tuple(value for value, _label in ExportStatus.choices)

# Management report registry. Each report requires the base report-view
# permission plus the documented domain permissions from OD-S8-08.
REPORT_DEFINITIONS = {
    "sales_daily": {
        "title": "Daily sales and collections",
        "description": (
            "Issued invoice totals and confirmed customer payments grouped by day."
        ),
        "additional_permissions": ("finance.view_finance",),
    },
    "sales_monthly": {
        "title": "Monthly sales and collections",
        "description": (
            "Issued invoice totals and confirmed customer payments grouped by month."
        ),
        "additional_permissions": ("finance.view_finance",),
    },
    "orders_overview": {
        "title": "Order overview",
        "description": (
            "Order counts and totals by status for the period; overdue orders "
            "are explicitly unavailable until an approved SLA policy exists."
        ),
        "additional_permissions": (),
    },
    "order_profitability": {
        "title": "Order profitability",
        "description": (
            "Issued invoice totals minus recorded production actual costs; "
            "incomplete cost data is flagged rather than treated as zero cost."
        ),
        "additional_permissions": ("finance.view_finance",),
    },
    "production_costs": {
        "title": "Production costs",
        "description": "Recorded production actual costs and missing cost entries.",
        "additional_permissions": ("finance.view_finance",),
    },
    "sales_breakdown": {
        "title": "Sales breakdown",
        "description": (
            "Issued invoice item totals grouped by product and product category."
        ),
        "additional_permissions": ("finance.view_finance",),
    },
    "frequent_customers": {
        "title": "Frequent customers",
        "description": "Customers ranked by order count and order value in the period.",
        "additional_permissions": ("customers.view_customer",),
    },
    "operator_performance": {
        "title": "Operator performance",
        "description": (
            "Completed production stage assignments with good and defective quantities."
        ),
        "additional_permissions": ("production.view_productionjob",),
    },
    "machine_productivity": {
        "title": "Machine productivity",
        "description": "Machine production logs, quantities and recorded run time.",
        "additional_permissions": ("machines.view_machine",),
    },
    "material_waste": {
        "title": "Material waste",
        "description": "Recorded production waste quantities grouped by material.",
        "additional_permissions": ("inventory.view_material",),
    },
    "low_stock_alerts": {
        "title": "Low stock alerts",
        "description": (
            "Material/location balances at or below the recorded minimum stock."
        ),
        "additional_permissions": ("inventory.view_material",),
    },
    "customer_debts": {
        "title": "Customer and supplier debts",
        "description": (
            "Open Finance customer receivables and supplier payables outstanding."
        ),
        "additional_permissions": ("finance.view_finance",),
    },
    "supplier_performance": {
        "title": "Supplier performance",
        "description": (
            "Purchase orders, goods receipts, accepted quantities and recorded "
            "quality ratings grouped by supplier."
        ),
        "additional_permissions": ("purchasing.view_supplier",),
    },
    "delivery_time": {
        "title": "Average delivery time",
        "description": (
            "Recorded shipment dispatch-to-delivered elapsed time grouped by method."
        ),
        "additional_permissions": ("delivery.view_shipment",),
    },
}

REPORT_CODES = tuple(REPORT_DEFINITIONS.keys())
FREQUENT_CUSTOMERS_LIMIT = 20
