"""Read-only selectors and bounded report computations for Sprint 8 reports."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone

from apps.customers.models import Customer
from apps.delivery.constants import ShipmentStatus
from apps.delivery.models import Shipment
from apps.files.models import DesignFile
from apps.finance.constants import PayableStatus, PaymentStatus, ReceivableStatus
from apps.finance.models import CustomerReceivable, Invoice, Payment, SupplierPayable
from apps.inventory.selectors import stock_balances
from apps.machines.models import MachineProductionLog
from apps.orders.models import Order
from apps.pricing.models import PriceQuote
from apps.production.models import (
    OperatorAssignment,
    ProductionJob,
    ProductionStage,
    ProductionWaste,
)
from apps.purchasing.models import GoodsReceipt, PurchaseOrder, Supplier
from apps.reports import constants
from apps.reports.errors import ReportNotFound

CURRENCY = constants.CURRENCY_TOMAN


def _decimal_text(value) -> str:
    if value is None:
        value = Decimal("0")
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _int(value) -> int:
    return int(value) if value is not None else 0


def _iso(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return timezone.localtime(value).isoformat()
    return value.isoformat()


def _range_bounds(start_date: date, end_date: date):
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(
        datetime.combine(start_date, datetime.min.time()), tz
    )
    end_dt = timezone.make_aware(
        datetime.combine(end_date + timedelta(days=1), datetime.min.time()), tz
    )
    return start_dt, end_dt


def _prorate(start_date: date, end_date: date):
    """Return (start, end_exclusive) aware datetimes."""

    return _range_bounds(start_date, end_date)


# --- Customer report querysets ----------------------------------------------


def customer_orders_queryset(customer):
    return Order.objects.filter(customer=customer).order_by("-created_at")


def customer_payments_queryset(customer):
    return Payment.objects.filter(customer=customer).order_by("-created_at")


def customer_invoices_queryset(customer):
    return (
        Invoice.objects.filter(customer=customer)
        .select_related("receivable")
        .order_by("-issued_at")
    )


def customer_quotes_queryset(customer):
    return PriceQuote.objects.filter(customer=customer).order_by("-created_at")


def customer_files_queryset(customer):
    return (
        DesignFile.objects.filter(owner=customer)
        .prefetch_related("versions")
        .order_by("-created_at")
    )


def customer_deliveries_queryset(customer):
    return (
        Shipment.objects.filter(order__customer=customer)
        .select_related("order")
        .order_by("-created_at")
    )


# --- Management reports -----------------------------------------------------


def _bucket_date(value):
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        return value.date()
    return value


def _sales_series(start_date, end_date, *, monthly: bool):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    trunc = TruncMonth if monthly else TruncDate
    invoices = {
        _bucket_date(bucket): total
        for bucket, total in (
            Invoice.objects.filter(
                issued_at__gte=start_dt, issued_at__lt=end_dt
            )
            .annotate(bucket=trunc("issued_at"))
            .values_list("bucket")
            .annotate(total=Sum("grand_total_toman"))
            .values_list("bucket", "total")
        )
    }
    payments = {
        _bucket_date(bucket): total
        for bucket, total in (
            Payment.objects.filter(
                status=PaymentStatus.CONFIRMED,
                confirmed_at__gte=start_dt,
                confirmed_at__lt=end_dt,
            )
            .annotate(bucket=trunc("confirmed_at"))
            .values_list("bucket")
            .annotate(total=Sum("amount_toman"))
            .values_list("bucket", "total")
        )
    }
    buckets = []
    if monthly:
        cursor = date(start_date.year, start_date.month, 1)
        last = date(end_date.year, end_date.month, 1)
        while cursor <= last:
            buckets.append(cursor)
            cursor = (
                date(cursor.year + 1, 1, 1)
                if cursor.month == 12
                else date(cursor.year, cursor.month + 1, 1)
            )
    else:
        cursor = start_date
        while cursor <= end_date:
            buckets.append(cursor)
            cursor += timedelta(days=1)
    rows = []
    invoice_total = 0
    payment_total = 0
    for bucket in buckets:
        invoice_value = _int(invoices.get(bucket))
        payment_value = _int(payments.get(bucket))
        invoice_total += invoice_value
        payment_total += payment_value
        row = {
            "invoice_total_toman": invoice_value,
            "confirmed_payments_toman": payment_value,
        }
        if monthly:
            row["month"] = bucket.strftime("%Y-%m")
        else:
            row["date"] = bucket.isoformat()
        rows.append(row)
    return {
        "rows": rows,
        "totals": {
            "invoice_total_toman": invoice_total,
            "confirmed_payments_toman": payment_total,
        },
    }


def _orders_overview(start_date, end_date):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    queryset = Order.objects.filter(created_at__gte=start_dt, created_at__lt=end_dt)
    by_status = list(
        queryset.values("status")
        .annotate(
            order_count=Count("id"),
            subtotal_toman=Sum("subtotal_toman"),
            adjustments_total_toman=Sum("adjustments_total_toman"),
            grand_total_toman=Sum("grand_total_toman"),
        )
        .order_by("status")
    )
    status_rows = [
        {
            "status": row["status"],
            "order_count": int(row["order_count"] or 0),
            "subtotal_toman": _int(row["subtotal_toman"]),
            "adjustments_total_toman": _int(row["adjustments_total_toman"]),
            "grand_total_toman": _int(row["grand_total_toman"]),
        }
        for row in by_status
    ]
    totals = queryset.aggregate(
        order_count=Count("id"),
        subtotal_toman=Sum("subtotal_toman"),
        adjustments_total_toman=Sum("adjustments_total_toman"),
        grand_total_toman=Sum("grand_total_toman"),
    )
    return {
        "order_count": int(totals["order_count"] or 0),
        "subtotal_toman": _int(totals["subtotal_toman"]),
        "adjustments_total_toman": _int(totals["adjustments_total_toman"]),
        "grand_total_toman": _int(totals["grand_total_toman"]),
        "by_status": status_rows,
        "overdue": {
            "available": False,
            "code": "overdue_report_unavailable",
            "reason": "No approved order due-date/SLA policy is configured.",
        },
    }


def _order_profitability(start_date, end_date):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    invoices = list(
        Invoice.objects.filter(issued_at__gte=start_dt, issued_at__lt=end_dt)
        .select_related("order")
        .order_by("issued_at", "invoice_number")
    )
    order_ids = [invoice.order_id for invoice in invoices]
    jobs_by_order: dict = {}
    for job in ProductionJob.objects.filter(order_id__in=order_ids).values(
        "order_id", "actual_cost_toman"
    ):
        jobs_by_order.setdefault(job["order_id"], []).append(
            job["actual_cost_toman"]
        )
    rows = []
    total_invoiced = 0
    total_recorded_cost = 0
    incomplete_count = 0
    complete_count = 0
    for invoice in invoices:
        costs = jobs_by_order.get(invoice.order_id, [])
        missing = sum(1 for cost in costs if cost is None)
        recorded_cost = sum(int(cost) for cost in costs if cost is not None)
        complete = bool(costs) and missing == 0
        gross_profit = invoice.grand_total_toman - recorded_cost if complete else None
        total_invoiced += invoice.grand_total_toman
        total_recorded_cost += recorded_cost
        if complete:
            complete_count += 1
        else:
            incomplete_count += 1
        rows.append(
            {
                "invoice_number": invoice.invoice_number,
                "order_id": str(invoice.order_id),
                "invoice_total_toman": invoice.grand_total_toman,
                "production_jobs_count": len(costs),
                "missing_cost_jobs_count": missing,
                "recorded_production_cost_toman": recorded_cost,
                "cost_data_complete": complete,
                "gross_profit_toman": gross_profit,
            }
        )
    return {
        "invoices": rows,
        "totals": {
            "invoice_count": len(rows),
            "invoice_total_toman": total_invoiced,
            "recorded_production_cost_toman": total_recorded_cost,
            "complete_cost_invoice_count": complete_count,
            "incomplete_cost_invoice_count": incomplete_count,
            "gross_profit_toman": (
                total_invoiced - total_recorded_cost if incomplete_count == 0 and rows else None
            ),
        },
    }


def _production_costs(start_date, end_date):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    queryset = ProductionJob.objects.filter(
        created_at__gte=start_dt, created_at__lt=end_dt
    )
    aggregates = queryset.aggregate(
        job_count=Count("id"),
        recorded_cost_toman=Sum("actual_cost_toman"),
    )
    missing_cost = queryset.filter(actual_cost_toman__isnull=True).count()
    by_status = [
        {
            "status": row["status"],
            "job_count": int(row["job_count"] or 0),
            "recorded_cost_toman": _int(row["recorded_cost_toman"]),
        }
        for row in queryset.values("status")
        .annotate(
            job_count=Count("id"), recorded_cost_toman=Sum("actual_cost_toman")
        )
        .order_by("status")
    ]
    return {
        "job_count": int(aggregates["job_count"] or 0),
        "recorded_production_cost_toman": _int(aggregates["recorded_cost_toman"]),
        "jobs_without_recorded_cost": missing_cost,
        "cost_data_complete": missing_cost == 0,
        "by_status": by_status,
    }


def _sales_breakdown(start_date, end_date):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    rows = (
        Invoice.objects.filter(issued_at__gte=start_dt, issued_at__lt=end_dt)
        .values(
            "items__order_item__product_id",
            "items__order_item__product__name",
            "items__order_item__product__category_id",
            "items__order_item__product__category__name",
        )
        .annotate(
            line_total_toman=Sum("items__line_total_toman"),
            quantity=Sum("items__quantity"),
        )
        .order_by(
            "-line_total_toman", "items__order_item__product__name"
        )
    )
    result = []
    total = 0
    for row in rows:
        amount = _int(row["line_total_toman"])
        if not amount and row["items__order_item__product_id"] is None:
            continue
        total += amount
        result.append(
            {
                "product_id": (
                    str(row["items__order_item__product_id"])
                    if row["items__order_item__product_id"]
                    else None
                ),
                "product_name": row["items__order_item__product__name"] or "",
                "category_id": (
                    str(row["items__order_item__product__category_id"])
                    if row["items__order_item__product__category_id"]
                    else None
                ),
                "category_name": (
                    row["items__order_item__product__category__name"] or ""
                ),
                "quantity": _decimal_text(row["quantity"]),
                "line_total_toman": amount,
            }
        )
    return {"rows": result, "total_toman": total}


def _frequent_customers(start_date, end_date):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    rows = list(
        Order.objects.filter(created_at__gte=start_dt, created_at__lt=end_dt)
        .values("customer_id", "customer__company_name", "customer__user_id")
        .annotate(
            order_count=Count("id"),
            order_total_toman=Sum("grand_total_toman"),
        )
        .order_by("-order_count", "-order_total_toman", "customer_id")[
            : constants.FREQUENT_CUSTOMERS_LIMIT
        ]
    )
    user_ids = [row["customer__user_id"] for row in rows]
    from django.contrib.auth import get_user_model

    User = get_user_model()
    users = {
        user.id: user
        for user in User.objects.filter(id__in=user_ids).only(
            "id", "first_name", "last_name", "email"
        )
    }
    result = []
    for row in rows:
        user = users.get(row["customer__user_id"])
        display = ""
        if user is not None:
            display = (
                user.get_full_name().strip() or user.email or user.get_username()
            )
        if row["customer__company_name"]:
            display = row["customer__company_name"]
        result.append(
            {
                "customer_id": str(row["customer_id"]),
                "customer_name": display,
                "order_count": int(row["order_count"] or 0),
                "order_total_toman": _int(row["order_total_toman"]),
            }
        )
    return {"rows": result, "limit": constants.FREQUENT_CUSTOMERS_LIMIT}


def _operator_performance(start_date, end_date):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    assignments = list(
        OperatorAssignment.objects.filter(
            stage__status="completed",
            stage__actual_end_at__gte=start_dt,
            stage__actual_end_at__lt=end_dt,
        )
        .select_related("stage", "operator")
        .order_by("operator_id", "assigned_at")
    )
    grouped: dict = {}
    for assignment in assignments:
        bucket = grouped.setdefault(
            assignment.operator_id,
            {
                "operator_id": str(assignment.operator_id),
                "operator_username": assignment.operator.get_username(),
                "completed_assignments": 0,
                "good_quantity": 0,
                "defective_quantity": 0,
                "recorded_duration_seconds": 0,
                "assignments_without_duration": 0,
            },
        )
        bucket["completed_assignments"] += 1
        bucket["good_quantity"] += int(assignment.stage.good_quantity or 0)
        bucket["defective_quantity"] += int(
            assignment.stage.defective_quantity or 0
        )
        start = assignment.stage.actual_start_at
        end = assignment.stage.actual_end_at
        if start is not None and end is not None and end >= start:
            bucket["recorded_duration_seconds"] += int((end - start).total_seconds())
        else:
            bucket["assignments_without_duration"] += 1
    rows = sorted(
        grouped.values(),
        key=lambda item: (
            -item["completed_assignments"],
            item["operator_username"],
        ),
    )
    return {"rows": rows, "operator_count": len(rows)}


def _machine_productivity(start_date, end_date):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    logs = MachineProductionLog.objects.filter(
        started_at__gte=start_dt, started_at__lt=end_dt
    )
    aggregates = {
        row["machine_id"]: row
        for row in logs.values(
            "machine_id", "machine__code", "machine__name"
        )
        .annotate(
            log_count=Count("id"),
            good_quantity=Sum("good_quantity"),
            defective_quantity=Sum("defective_quantity"),
        )
    }
    runtime: dict = {}
    for machine_id, started_at, ended_at in logs.values_list(
        "machine_id", "started_at", "ended_at"
    ):
        bucket = runtime.setdefault(
            machine_id, {"seconds": 0, "logs_without_end": 0}
        )
        if ended_at is not None and ended_at >= started_at:
            bucket["seconds"] += int((ended_at - started_at).total_seconds())
        else:
            bucket["logs_without_end"] += 1
    rows = []
    for machine_id, row in aggregates.items():
        extra = runtime.get(machine_id, {"seconds": 0, "logs_without_end": 0})
        rows.append(
            {
                "machine_id": str(machine_id),
                "machine_code": row["machine__code"],
                "machine_name": row["machine__name"],
                "log_count": int(row["log_count"] or 0),
                "good_quantity": int(row["good_quantity"] or 0),
                "defective_quantity": int(row["defective_quantity"] or 0),
                "recorded_runtime_seconds": extra["seconds"],
                "logs_without_end": extra["logs_without_end"],
            }
        )
    rows.sort(key=lambda item: item["machine_code"])
    return {"rows": rows, "machine_count": len(rows)}


def _material_waste(start_date, end_date):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    queryset = ProductionWaste.objects.filter(
        created_at__gte=start_dt, created_at__lt=end_dt
    )
    grouped = (
        queryset.values(
            "material_id", "material__code", "material__name", "unit"
        )
        .annotate(quantity=Sum("quantity"), waste_count=Count("id"))
        .order_by("-quantity", "material__code", "unit")
    )
    rows = []
    total_records = 0
    for row in grouped:
        total_records += int(row["waste_count"] or 0)
        rows.append(
            {
                "material_id": (
                    str(row["material_id"]) if row["material_id"] else None
                ),
                "material_code": row["material__code"] or "",
                "material_name": row["material__name"] or "",
                "unit": row["unit"] or "",
                "quantity": _decimal_text(row["quantity"]),
                "waste_record_count": int(row["waste_count"] or 0),
            }
        )
    return {"rows": rows, "waste_record_count": total_records}


def _low_stock_alerts():
    rows = stock_balances({"low_stock": True})
    return {"items": rows, "count": len(rows)}


def _customer_debts(start_date, end_date):
    _, end_dt = _range_bounds(start_date, end_date)
    receivables_qs = CustomerReceivable.objects.filter(
        status__in=[ReceivableStatus.OPEN, ReceivableStatus.PARTIAL],
        outstanding_amount_toman__gt=0,
        created_at__lt=end_dt,
    )
    customer_rows = list(
        receivables_qs.values("customer_id", "customer__company_name", "customer__user_id")
        .annotate(
            invoice_count=Count("id"),
            outstanding_amount_toman=Sum("outstanding_amount_toman"),
        )
        .order_by("-outstanding_amount_toman", "customer_id")
    )
    from django.contrib.auth import get_user_model

    User = get_user_model()
    users = {
        user.id: user
        for user in User.objects.filter(
            id__in=[row["customer__user_id"] for row in customer_rows]
        ).only("id", "first_name", "last_name", "email")
    }
    receivable_customers = []
    receivable_total = 0
    for row in customer_rows:
        user = users.get(row["customer__user_id"])
        name = row["customer__company_name"] or ""
        if not name and user is not None:
            name = (
                user.get_full_name().strip() or user.email or user.get_username()
            )
        outstanding = _int(row["outstanding_amount_toman"])
        receivable_total += outstanding
        receivable_customers.append(
            {
                "customer_id": str(row["customer_id"]),
                "customer_name": name,
                "invoice_count": int(row["invoice_count"] or 0),
                "outstanding_amount_toman": outstanding,
            }
        )
    payables_qs = SupplierPayable.objects.filter(
        status__in=[PayableStatus.OPEN, PayableStatus.PARTIAL],
        outstanding_amount_toman__gt=0,
        created_at__lt=end_dt,
    )
    supplier_rows = list(
        payables_qs.values("supplier_id", "supplier_name")
        .annotate(
            invoice_count=Count("id"),
            outstanding_amount_toman=Sum("outstanding_amount_toman"),
        )
        .order_by("-outstanding_amount_toman", "supplier_id")
    )
    payable_suppliers = []
    payable_total = 0
    for row in supplier_rows:
        outstanding = _int(row["outstanding_amount_toman"])
        payable_total += outstanding
        payable_suppliers.append(
            {
                "supplier_id": str(row["supplier_id"]),
                "supplier_name": row["supplier_name"],
                "invoice_count": int(row["invoice_count"] or 0),
                "outstanding_amount_toman": outstanding,
            }
        )
    return {
        "as_of_date": end_date.isoformat(),
        "receivables": {
            "total_outstanding_toman": receivable_total,
            "count": int(
                receivables_qs.aggregate(count=Count("id"))["count"] or 0
            ),
            "customers": receivable_customers,
        },
        "payables": {
            "total_outstanding_toman": payable_total,
            "count": int(payables_qs.aggregate(count=Count("id"))["count"] or 0),
            "suppliers": payable_suppliers,
        },
    }


def _supplier_performance(start_date, end_date):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    po_rows = {
        row["supplier_id"]: row
        for row in PurchaseOrder.objects.filter(
            ordered_at__gte=start_dt, ordered_at__lt=end_dt
        )
        .values("supplier_id")
        .annotate(po_count=Count("id"))
    }
    supplier_ids = set(po_rows.keys())
    receipts = list(
        GoodsReceipt.objects.filter(
            received_at__gte=start_dt, received_at__lt=end_dt
        )
        .select_related("purchase_order")
        .values(
            "purchase_order__supplier_id",
            "received_quantity",
            "accepted_quantity",
            "discrepancy_reason",
            "quality_rating",
        )
    )
    suppliers_data: dict = {}
    for row in receipts:
        supplier_id = row["purchase_order__supplier_id"]
        supplier_ids.add(supplier_id)
        bucket = suppliers_data.setdefault(
            supplier_id,
            {
                "receipt_count": 0,
                "received_quantity": Decimal("0"),
                "accepted_quantity": Decimal("0"),
                "receipts_with_discrepancy": 0,
                "quality_rating_count": 0,
                "quality_rating_sum": 0,
            },
        )
        bucket["receipt_count"] += 1
        bucket["received_quantity"] += row["received_quantity"] or Decimal("0")
        bucket["accepted_quantity"] += row["accepted_quantity"] or Decimal("0")
        if (row["discrepancy_reason"] or "").strip():
            bucket["receipts_with_discrepancy"] += 1
        if row["quality_rating"] is not None:
            bucket["quality_rating_count"] += 1
            bucket["quality_rating_sum"] += int(row["quality_rating"])
    suppliers = {
        supplier.id: supplier
        for supplier in Supplier.objects.filter(id__in=supplier_ids).only(
            "id", "code", "name"
        )
    }
    rows = []
    for supplier_id in supplier_ids:
        supplier = suppliers.get(supplier_id)
        if supplier is None:
            continue
        bucket = suppliers_data.get(
            supplier_id,
            {
                "receipt_count": 0,
                "received_quantity": Decimal("0"),
                "accepted_quantity": Decimal("0"),
                "receipts_with_discrepancy": 0,
                "quality_rating_count": 0,
                "quality_rating_sum": 0,
            },
        )
        rating_count = bucket["quality_rating_count"]
        rows.append(
            {
                "supplier_id": str(supplier.id),
                "supplier_code": supplier.code,
                "supplier_name": supplier.name,
                "purchase_order_count": int(
                    (po_rows.get(supplier_id) or {}).get("po_count") or 0
                ),
                "receipt_count": bucket["receipt_count"],
                "received_quantity": _decimal_text(bucket["received_quantity"]),
                "accepted_quantity": _decimal_text(bucket["accepted_quantity"]),
                "receipts_with_discrepancy": bucket["receipts_with_discrepancy"],
                "quality_rating_count": rating_count,
                "quality_rating_sum": bucket["quality_rating_sum"],
                "quality_rating_average": (
                    _decimal_text(
                        Decimal(bucket["quality_rating_sum"]) / Decimal(rating_count)
                    )
                    if rating_count
                    else None
                ),
            }
        )
    rows.sort(key=lambda item: (item["supplier_name"], item["supplier_code"]))
    return {"rows": rows, "supplier_count": len(rows)}


def _delivery_time(start_date, end_date):
    start_dt, end_dt = _range_bounds(start_date, end_date)
    shipments = list(
        Shipment.objects.filter(
            status=ShipmentStatus.DELIVERED,
            dispatched_at__isnull=False,
            delivered_at__isnull=False,
            delivered_at__gte=start_dt,
            delivered_at__lt=end_dt,
        ).values("delivery_method", "dispatched_at", "delivered_at")
    )
    by_method: dict = {}
    total_seconds = 0
    counted = 0
    for row in shipments:
        if row["delivered_at"] < row["dispatched_at"]:
            continue
        seconds = int(
            (row["delivered_at"] - row["dispatched_at"]).total_seconds()
        )
        total_seconds += seconds
        counted += 1
        bucket = by_method.setdefault(
            row["delivery_method"],
            {"shipment_count": 0, "total_delivery_seconds": 0},
        )
        bucket["shipment_count"] += 1
        bucket["total_delivery_seconds"] += seconds
    method_rows = []
    for method in sorted(by_method):
        bucket = by_method[method]
        count = bucket["shipment_count"]
        method_rows.append(
            {
                "delivery_method": method,
                "shipment_count": count,
                "total_delivery_seconds": bucket["total_delivery_seconds"],
                "average_delivery_seconds": (
                    bucket["total_delivery_seconds"] // count if count else None
                ),
            }
        )
    return {
        "shipment_count": counted,
        "total_delivery_seconds": total_seconds,
        "average_delivery_seconds": total_seconds // counted if counted else None,
        "by_method": method_rows,
    }


def build_report_data(report_code: str, start_date: date, end_date: date) -> dict:
    if report_code not in constants.REPORT_DEFINITIONS:
        raise ReportNotFound("The requested report does not exist.")
    if report_code == "sales_daily":
        return _sales_series(start_date, end_date, monthly=False)
    if report_code == "sales_monthly":
        return _sales_series(start_date, end_date, monthly=True)
    if report_code == "orders_overview":
        return _orders_overview(start_date, end_date)
    if report_code == "order_profitability":
        return _order_profitability(start_date, end_date)
    if report_code == "production_costs":
        return _production_costs(start_date, end_date)
    if report_code == "sales_breakdown":
        return _sales_breakdown(start_date, end_date)
    if report_code == "frequent_customers":
        return _frequent_customers(start_date, end_date)
    if report_code == "operator_performance":
        return _operator_performance(start_date, end_date)
    if report_code == "machine_productivity":
        return _machine_productivity(start_date, end_date)
    if report_code == "material_waste":
        return _material_waste(start_date, end_date)
    if report_code == "low_stock_alerts":
        return _low_stock_alerts()
    if report_code == "customer_debts":
        return _customer_debts(start_date, end_date)
    if report_code == "supplier_performance":
        return _supplier_performance(start_date, end_date)
    if report_code == "delivery_time":
        return _delivery_time(start_date, end_date)
    raise ReportNotFound("The requested report does not exist.")
