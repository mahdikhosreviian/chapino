"""Sprint 8 customer reports, management reports and CSV export tests (PostgreSQL)."""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog, DataAccessLog
from apps.delivery import services as delivery_services
from apps.delivery.constants import DeliveryMethod
from apps.files.storage import storage_key_exists
from apps.finance import services as finance_services
from apps.finance.models import Invoice
from apps.inventory.selectors import stock_balances
from apps.orders.models import OrderItem
from apps.prepress import services as prepress_services
from apps.pricing.models import PriceQuote
from apps.production import services as production_services
from apps.purchasing import services as purchasing_services
from apps.reports import constants, errors
from apps.reports import selectors as report_selectors
from apps.reports import services as report_services
from apps.reports.models import ReportExportJob
from apps.reports.tasks import generate_report_export
from tests.catalog_helpers import make_method
from tests.files_helpers import upload_file
from tests.sprint6_helpers import (
    all_inventory_staff,
    all_machine_staff,
    all_production_staff,
    assign_and_start_stage,
    grant_inventory_permissions,
    make_inventory_setup,
    make_production_setup,
    start_ready_job,
)
from tests.sprint7_helpers import (
    all_delivery_staff,
    all_finance_staff,
    all_purchasing_staff,
    key,
    make_cash_account,
    make_customer_order,
    make_delivery_ready_order,
    make_supplier_invoice_and_payable,
)
from tests.sprint8_helpers import (
    REPORT_PERMS,
    all_report_staff,
    api_client_for,
    assert_error,
    assert_list,
    make_customer,
    make_export_job,
    make_report_staff,
    make_staff_user,
)

pytestmark = pytest.mark.django_db

REPORTS = "/api/v1/reports"
CUSTOMER = f"{REPORTS}/customer"
ADMIN = f"{REPORTS}/admin"

CUSTOMER_ORDER_FIELDS = {
    "id",
    "order_number",
    "status",
    "currency",
    "subtotal_toman",
    "adjustments_total_toman",
    "grand_total_toman",
    "created_at",
    "confirmed_at",
    "cancelled_at",
}
CUSTOMER_PAYMENT_FIELDS = {
    "id",
    "payment_number",
    "amount_toman",
    "method",
    "status",
    "paid_at",
    "confirmed_at",
    "created_at",
}
CUSTOMER_INVOICE_FIELDS = {
    "id",
    "invoice_number",
    "order",
    "currency",
    "subtotal_toman",
    "adjustments_total_toman",
    "grand_total_toman",
    "issued_at",
    "receivable_status",
    "paid_amount_toman",
    "outstanding_amount_toman",
}
CUSTOMER_QUOTE_FIELDS = {
    "id",
    "quote_number",
    "status",
    "currency",
    "subtotal_toman",
    "adjustments_total_toman",
    "grand_total_toman",
    "valid_from",
    "valid_until",
    "accepted_at",
    "created_at",
}
CUSTOMER_FILE_FIELDS = {
    "id",
    "order",
    "display_name",
    "current_version_number",
    "versions",
    "created_at",
    "updated_at",
}
CUSTOMER_FILE_VERSION_FIELDS = {
    "version_number",
    "original_filename",
    "detected_format",
    "size_bytes",
    "created_at",
}
CUSTOMER_DELIVERY_FIELDS = {
    "id",
    "shipment_number",
    "order",
    "delivery_method",
    "status",
    "tracking_code",
    "dispatched_at",
    "delivered_at",
    "cancelled_at",
    "created_at",
}


def _today():
    return timezone.localdate()


def _get_report(client, code, *, start=None, end=None):
    params = {}
    if start is not None:
        params["start_date"] = start
    if end is not None:
        params["end_date"] = end
    response = client.get(f"{ADMIN}/{code}/", params)
    assert response.status_code == 200, response.content
    return response.json()


# --- Customer report endpoints ----------------------------------------------


def test_customer_report_endpoints_isolation_fields_and_permissions():
    finance_actor = all_finance_staff()
    delivery_actor = all_delivery_staff()

    ready = make_delivery_ready_order()
    customer_a = ready["customer"]
    order_a = ready["order"]
    file_a = ready["version"].design_file
    quote_a = PriceQuote.objects.get(customer=customer_a)

    customer_b, order_b = make_customer_order()
    _session_b, version_b = upload_file(
        order_b, actor=customer_b.user, filename="b-artwork.png"
    )
    file_b = version_b.design_file
    quote_b = PriceQuote.objects.get(customer=customer_b)

    invoice_a = finance_services.create_invoice(
        actor=finance_actor,
        order_id=order_a.id,
        idempotency_key=key("inv-a"),
        request_id="req-inv-a",
    )
    invoice_b = finance_services.create_invoice(
        actor=finance_actor,
        order_id=order_b.id,
        idempotency_key=key("inv-b"),
    )
    account = make_cash_account(finance_actor)
    payment_a = finance_services.record_manual_payment(
        actor=finance_actor,
        customer_id=customer_a.id,
        amount_toman=100,
        method="cash",
        cash_account_id=account.id,
        allocations=[{"order": order_a.id, "amount_toman": 100}],
        idempotency_key=key("pay-a"),
    )
    payment_b = finance_services.record_manual_payment(
        actor=finance_actor,
        customer_id=customer_b.id,
        amount_toman=50,
        method="bank_transfer",
        cash_account_id=account.id,
        idempotency_key=key("pay-b"),
    )
    shipment_a = delivery_services.create_shipment(
        actor=delivery_actor,
        order_id=order_a.id,
        delivery_method=DeliveryMethod.PICKUP,
        idempotency_key=key("ship-a"),
    )

    # Anonymous and non-customer callers cannot use customer reports.
    anon = APIClient()
    staff_client = api_client_for(make_staff_user())
    for suffix in (
        "orders",
        "payments",
        "invoices",
        "quotes",
        "files",
        "deliveries",
    ):
        assert anon.get(f"{CUSTOMER}/{suffix}/").status_code == 401
        assert staff_client.get(f"{CUSTOMER}/{suffix}/").status_code == 403

    client_a = api_client_for(customer_a.user)
    client_b = api_client_for(customer_b.user)

    orders_a = assert_list(client_a.get(f"{CUSTOMER}/orders/"))
    assert orders_a["count"] == 1
    row = orders_a["results"][0]
    assert set(row) == CUSTOMER_ORDER_FIELDS
    assert row["id"] == str(order_a.id)
    assert row["order_number"] == order_a.order_number
    assert row["grand_total_toman"] == order_a.grand_total_toman
    assert row["currency"] == "TOM"

    orders_b = assert_list(client_b.get(f"{CUSTOMER}/orders/"))
    assert [item["id"] for item in orders_b["results"]] == [str(order_b.id)]

    payments_a = assert_list(client_a.get(f"{CUSTOMER}/payments/"))
    assert payments_a["count"] == 1
    payment_row = payments_a["results"][0]
    assert set(payment_row) == CUSTOMER_PAYMENT_FIELDS
    assert payment_row["id"] == str(payment_a.id)
    assert payment_row["amount_toman"] == 100
    assert payment_row["method"] == "cash"
    assert payment_row["status"] == "confirmed"

    payments_b = assert_list(client_b.get(f"{CUSTOMER}/payments/"))
    assert [item["id"] for item in payments_b["results"]] == [str(payment_b.id)]

    invoices_a = assert_list(client_a.get(f"{CUSTOMER}/invoices/"))
    assert invoices_a["count"] == 1
    invoice_row = invoices_a["results"][0]
    assert set(invoice_row) == CUSTOMER_INVOICE_FIELDS
    assert invoice_row["id"] == str(invoice_a.id)
    assert invoice_row["order"] == str(order_a.id)
    assert invoice_row["grand_total_toman"] == order_a.grand_total_toman
    assert invoice_row["paid_amount_toman"] == 100
    assert (
        invoice_row["outstanding_amount_toman"]
        == order_a.grand_total_toman - 100
    )
    assert invoice_row["receivable_status"] == "partial"

    invoices_b = assert_list(client_b.get(f"{CUSTOMER}/invoices/"))
    assert [item["id"] for item in invoices_b["results"]] == [str(invoice_b.id)]
    invoice_b_row = invoices_b["results"][0]
    assert invoice_b_row["paid_amount_toman"] == 0
    assert invoice_b_row["outstanding_amount_toman"] == order_b.grand_total_toman
    assert invoice_b_row["receivable_status"] == "open"

    quotes_a = assert_list(client_a.get(f"{CUSTOMER}/quotes/"))
    assert quotes_a["count"] == 1
    quote_row = quotes_a["results"][0]
    assert set(quote_row) == CUSTOMER_QUOTE_FIELDS
    assert quote_row["id"] == str(quote_a.id)
    assert quote_row["quote_number"] == quote_a.quote_number
    assert quote_row["currency"] == "TOM"

    quotes_b = assert_list(client_b.get(f"{CUSTOMER}/quotes/"))
    assert [item["id"] for item in quotes_b["results"]] == [str(quote_b.id)]

    files_a = assert_list(client_a.get(f"{CUSTOMER}/files/"))
    assert files_a["count"] == 1
    file_row = files_a["results"][0]
    assert set(file_row) == CUSTOMER_FILE_FIELDS
    assert file_row["id"] == str(file_a.id)
    assert file_row["order"] == str(order_a.id)
    assert file_row["display_name"] == file_a.display_name
    assert len(file_row["versions"]) == 1
    version_row = file_row["versions"][0]
    assert set(version_row) == CUSTOMER_FILE_VERSION_FIELDS
    assert version_row["version_number"] == 1
    assert version_row["size_bytes"] > 0

    files_b = assert_list(client_b.get(f"{CUSTOMER}/files/"))
    assert files_b["count"] == 1
    assert files_b["results"][0]["id"] == str(file_b.id)
    assert files_b["results"][0]["order"] == str(order_b.id)

    deliveries_a = assert_list(client_a.get(f"{CUSTOMER}/deliveries/"))
    assert deliveries_a["count"] == 1
    delivery_row = deliveries_a["results"][0]
    assert set(delivery_row) == CUSTOMER_DELIVERY_FIELDS
    assert delivery_row["id"] == str(shipment_a.id)
    assert delivery_row["order"] == str(order_a.id)
    assert delivery_row["delivery_method"] == "pickup"
    assert delivery_row["status"] == "planned"

    deliveries_b = assert_list(client_b.get(f"{CUSTOMER}/deliveries/"))
    assert deliveries_b["count"] == 0


# --- Staff catalog, permissions and parameter validation --------------------


def test_staff_catalog_permissions_and_parameter_validation(settings):
    from rest_framework.test import APIClient

    anonymous = APIClient()
    assert anonymous.get(f"{ADMIN}/").status_code == 401

    customer = make_customer()
    customer_client = api_client_for(customer.user)
    assert customer_client.get(f"{ADMIN}/").status_code == 403
    assert customer_client.get(f"{ADMIN}/orders_overview/").status_code == 403
    assert customer_client.get(f"{ADMIN}/exports/").status_code == 403

    no_perms = api_client_for(make_staff_user())
    assert_error(no_perms.get(f"{ADMIN}/"), 403)
    assert_error(no_perms.get(f"{ADMIN}/orders_overview/"), 403)
    assert_error(no_perms.get(f"{ADMIN}/exports/"), 403)

    view_only = make_report_staff("view_report")
    view_client = api_client_for(view_only)
    catalog = view_client.get(f"{ADMIN}/")
    assert catalog.status_code == 200, catalog.content
    items = catalog.json()
    assert isinstance(items, list)
    assert len(items) == len(constants.REPORT_DEFINITIONS)
    assert {item["code"] for item in items} == set(constants.REPORT_DEFINITIONS)
    first = next(item for item in items if item["code"] == "sales_daily")
    assert set(first) == {
        "code",
        "title",
        "description",
        "required_permissions",
        "default_range_days",
        "max_range_days",
    }
    assert first["required_permissions"] == [
        "reports.view_report",
        "finance.view_finance",
    ]
    assert first["default_range_days"] == settings.REPORTS_DEFAULT_RANGE_DAYS
    assert first["max_range_days"] == settings.REPORTS_MAX_RANGE_DAYS
    assert all(
        item["required_permissions"][0] == "reports.view_report"
        for item in items
    )

    # Reports with no extra domain permission work for a base viewer.
    overview = view_client.get(f"{ADMIN}/orders_overview/")
    assert overview.status_code == 200, overview.content
    envelope = overview.json()
    assert set(envelope) == {
        "report_code",
        "title",
        "description",
        "generated_at",
        "currency",
        "parameters",
        "required_permissions",
        "data",
    }
    assert envelope["report_code"] == "orders_overview"
    assert envelope["currency"] == "TOM"
    assert envelope["required_permissions"] == ["reports.view_report"]
    today = _today()
    assert envelope["parameters"] == {
        "start_date": (
            today - timedelta(days=settings.REPORTS_DEFAULT_RANGE_DAYS - 1)
        ).isoformat(),
        "end_date": today.isoformat(),
    }
    assert envelope["data"]["order_count"] == 0
    assert envelope["data"]["by_status"] == []
    assert envelope["data"]["overdue"]["available"] is False
    assert envelope["data"]["overdue"]["code"] == "overdue_report_unavailable"

    # Domain permissions are enforced fail-closed by the report service.
    denied = view_client.get(f"{ADMIN}/sales_daily/")
    assert_error(denied, 403, "report_permission_denied")

    all_staff_client = api_client_for(all_report_staff())
    unknown = all_staff_client.get(f"{ADMIN}/not_a_report/")
    assert_error(unknown, 404, "report_not_found")

    # Date parameter validation.
    bad_format = all_staff_client.get(
        f"{ADMIN}/orders_overview/",
        {"start_date": "2026/01/01", "end_date": "2026-01-05"},
    )
    error = assert_error(bad_format, 400, "invalid_report_input")
    assert "start_date" in error["details"]

    impossible = all_staff_client.get(
        f"{ADMIN}/orders_overview/",
        {"start_date": "2026-01-01", "end_date": "2026-02-30"},
    )
    error = assert_error(impossible, 400, "invalid_report_input")
    assert "end_date" in error["details"]

    reversed_range = all_staff_client.get(
        f"{ADMIN}/orders_overview/",
        {"start_date": "2026-02-01", "end_date": "2026-01-31"},
    )
    error = assert_error(reversed_range, 400, "invalid_report_input")
    assert "start_date" in error["details"]

    settings.REPORTS_MAX_RANGE_DAYS = 5
    too_wide = all_staff_client.get(
        f"{ADMIN}/orders_overview/",
        {"start_date": "2026-01-01", "end_date": "2026-01-10"},
    )
    error = assert_error(too_wide, 400, "invalid_report_input")
    assert "end_date" in error["details"]

    settings.REPORTS_DEFAULT_RANGE_DAYS = 3
    settings.REPORTS_MAX_RANGE_DAYS = 5
    default_envelope = _get_report(all_staff_client, "orders_overview")
    assert default_envelope["parameters"]["start_date"] == (
        today - timedelta(days=2)
    ).isoformat()
    exactly_max = all_staff_client.get(
        f"{ADMIN}/orders_overview/",
        {"start_date": "2026-01-01", "end_date": "2026-01-05"},
    )
    assert exactly_max.status_code == 200, exactly_max.content

    # End-only uses the default range ending at the provided end date.
    end_only = all_staff_client.get(
        f"{ADMIN}/orders_overview/",
        {"end_date": "2026-01-05"},
    )
    assert end_only.status_code == 200, end_only.content
    assert end_only.json()["parameters"] == {
        "start_date": "2026-01-03",
        "end_date": "2026-01-05",
    }

    # A domain-specific viewer can read only the permitted report.
    finance_viewer = api_client_for(
        make_report_staff("view_report", domains=("finance",))
    )
    assert finance_viewer.get(f"{ADMIN}/sales_daily/").status_code == 200
    assert_error(
        finance_viewer.get(f"{ADMIN}/frequent_customers/"),
        403,
        "report_permission_denied",
    )


# --- All management reports with real data ----------------------------------


def test_all_management_reports_reflect_real_domain_data(settings):
    finance_actor = all_finance_staff()
    purchasing_actor = all_purchasing_staff()
    production_actor = all_production_staff()
    grant_inventory_permissions(production_actor, "consume_stock")
    machine_actor = all_machine_staff()
    inventory_actor = all_inventory_staff()
    delivery_actor = all_delivery_staff()

    customer_a, order_a = make_customer_order(quantity="2")
    _session, version = upload_file(
        order_a, actor=customer_a.user, filename="artwork.png"
    )
    prepress_services.approve_file_version(
        actor=customer_a.user,
        customer=customer_a,
        order_id=order_a.id,
        version_id=version.id,
        approval_text="Synthetic customer approval for production.",
        idempotency_key=key("approve"),
    )
    method = make_method()
    material_setup = make_inventory_setup(inventory_actor, receipt="100.000")
    setup = make_production_setup(
        production_actor=production_actor,
        machine_actor=machine_actor,
        inventory_actor=inventory_actor,
        stage_count=1,
        requires_quality_check=False,
        method=method,
        material_setup=material_setup,
        ready_order={"customer": customer_a, "order": order_a},
    )
    job = setup["job"]
    start_ready_job(job, production_actor)
    stage = assign_and_start_stage(
        job, production_actor, setup["machine"], setup["operator"]
    )
    production_services.record_material_usage(
        actor=production_actor,
        stage_id=stage.id,
        material_id=setup["material"].id,
        location_id=setup["location"].id,
        quantity="1.000",
        reason="Synthetic material usage",
        idempotency_key=key("usage"),
    )
    production_services.record_production_waste(
        actor=production_actor,
        stage_id=stage.id,
        quantity="1.250",
        reason="Synthetic material waste",
        material_id=setup["material"].id,
        location_id=setup["location"].id,
        idempotency_key=key("waste"),
    )
    production_services.complete_stage(
        actor=production_actor,
        stage_id=stage.id,
        good_quantity=2,
        defective_quantity=1,
        idempotency_key=key("complete-stage"),
    )
    production_services.complete_production_job(
        actor=production_actor,
        job_id=job.id,
        idempotency_key=key("complete-job"),
    )
    production_services.record_actual_cost(
        actor=production_actor,
        job_id=job.id,
        actual_cost_toman=150,
        reason="Synthetic actual production cost",
        idempotency_key=key("cost"),
    )
    order_a.refresh_from_db()

    invoice_a = finance_services.create_invoice(
        actor=finance_actor,
        order_id=order_a.id,
        idempotency_key=key("inv-a"),
    )
    account = make_cash_account(finance_actor)
    amount_a = order_a.grand_total_toman
    finance_services.record_manual_payment(
        actor=finance_actor,
        customer_id=customer_a.id,
        amount_toman=amount_a,
        method="cash",
        cash_account_id=account.id,
        allocations=[{"order": order_a.id, "amount_toman": amount_a}],
        idempotency_key=key("pay-a"),
    )

    customer_b, order_b = make_customer_order()
    invoice_b = finance_services.create_invoice(
        actor=finance_actor,
        order_id=order_b.id,
        idempotency_key=key("inv-b"),
    )

    from tests.sprint7_helpers import make_material_po

    po, supplier, _po_material = make_material_po(
        purchasing_actor, quantity="2.000"
    )
    _supplier_invoice, supplier, po = make_supplier_invoice_and_payable(
        purchasing_actor, supplier=supplier, po=po, amount_toman=3000
    )
    po_item = po.items.order_by("line_number").first()
    purchasing_services.create_goods_receipt(
        actor=purchasing_actor,
        purchase_order_id=po.id,
        item_id=po_item.id,
        received_quantity="2.000",
        accepted_quantity="2.000",
        location_id=setup["location"].id,
        quality_rating=4,
        quality_notes="Synthetic quality note",
        idempotency_key=key("grn"),
    )

    low_setup = make_inventory_setup(
        inventory_actor,
        receipt="2.000",
        minimum_stock_quantity="5.000",
        with_second_location=False,
    )

    shipment = delivery_services.create_shipment(
        actor=delivery_actor,
        order_id=order_a.id,
        delivery_method=DeliveryMethod.PICKUP,
        idempotency_key=key("ship"),
    )
    delivery_services.dispatch_shipment(
        actor=delivery_actor,
        shipment_id=shipment.id,
        responsible_person_name="Synthetic Responsible Person",
        idempotency_key=key("dispatch"),
    )
    delivery_services.confirm_shipment_delivery(
        actor=delivery_actor,
        shipment_id=shipment.id,
        recipient_name="Synthetic Recipient",
        signature_recorded=True,
        proof_note="Synthetic proof note",
        idempotency_key=key("confirm"),
    )

    client = api_client_for(all_report_staff())
    today = _today()
    start = today.isoformat()
    end = today.isoformat()

    # Daily and monthly sales/collections.
    daily = _get_report(client, "sales_daily", start=start, end=end)
    assert daily["data"]["rows"] == [
        {
            "date": today.isoformat(),
            "invoice_total_toman": (
                invoice_a.grand_total_toman + invoice_b.grand_total_toman
            ),
            "confirmed_payments_toman": amount_a,
        }
    ]
    assert daily["data"]["totals"] == {
        "invoice_total_toman": (
            invoice_a.grand_total_toman + invoice_b.grand_total_toman
        ),
        "confirmed_payments_toman": amount_a,
    }
    monthly = _get_report(client, "sales_monthly", start=start, end=end)
    assert monthly["data"]["rows"] == [
        {
            "month": today.strftime("%Y-%m"),
            "invoice_total_toman": (
                invoice_a.grand_total_toman + invoice_b.grand_total_toman
            ),
            "confirmed_payments_toman": amount_a,
        }
    ]

    # Orders overview.
    overview = _get_report(client, "orders_overview", start=start, end=end)
    data = overview["data"]
    assert data["order_count"] == 2
    assert data["subtotal_toman"] == order_a.subtotal_toman + order_b.subtotal_toman
    assert data["adjustments_total_toman"] == 0
    assert data["grand_total_toman"] == (
        order_a.grand_total_toman + order_b.grand_total_toman
    )
    assert data["by_status"] == [
        {
            "status": order_a.status,
            "order_count": 2,
            "subtotal_toman": (
                order_a.subtotal_toman + order_b.subtotal_toman
            ),
            "adjustments_total_toman": 0,
            "grand_total_toman": (
                order_a.grand_total_toman + order_b.grand_total_toman
            ),
        }
    ]
    assert data["overdue"]["available"] is False

    # Order profitability distinguishes complete and incomplete cost data.
    profitability = _get_report(
        client, "order_profitability", start=start, end=end
    )
    rows = {
        row["invoice_number"]: row for row in profitability["data"]["invoices"]
    }
    row_a = rows[invoice_a.invoice_number]
    assert row_a["order_id"] == str(order_a.id)
    assert row_a["invoice_total_toman"] == invoice_a.grand_total_toman
    assert row_a["production_jobs_count"] == 1
    assert row_a["missing_cost_jobs_count"] == 0
    assert row_a["recorded_production_cost_toman"] == 150
    assert row_a["cost_data_complete"] is True
    assert row_a["gross_profit_toman"] == invoice_a.grand_total_toman - 150
    row_b = rows[invoice_b.invoice_number]
    assert row_b["production_jobs_count"] == 0
    assert row_b["cost_data_complete"] is False
    assert row_b["gross_profit_toman"] is None
    assert profitability["data"]["totals"] == {
        "invoice_count": 2,
        "invoice_total_toman": (
            invoice_a.grand_total_toman + invoice_b.grand_total_toman
        ),
        "recorded_production_cost_toman": 150,
        "complete_cost_invoice_count": 1,
        "incomplete_cost_invoice_count": 1,
        "gross_profit_toman": None,
    }

    # Production costs.
    costs = _get_report(client, "production_costs", start=start, end=end)
    assert costs["data"]["job_count"] == 1
    assert costs["data"]["recorded_production_cost_toman"] == 150
    assert costs["data"]["jobs_without_recorded_cost"] == 0
    assert costs["data"]["cost_data_complete"] is True
    assert costs["data"]["by_status"] == [
        {
            "status": "completed",
            "job_count": 1,
            "recorded_cost_toman": 150,
        }
    ]

    # Sales breakdown and frequent customers.
    order_item_a = OrderItem.objects.filter(order=order_a).first()
    breakdown = _get_report(client, "sales_breakdown", start=start, end=end)
    product_rows = {
        row["product_id"]: row for row in breakdown["data"]["rows"]
    }
    product_row = product_rows[str(order_item_a.product_id)]
    assert product_row["product_name"] == order_item_a.product.name
    assert Decimal(product_row["quantity"]) == order_item_a.quantity
    assert product_row["line_total_toman"] == order_item_a.line_total_toman
    assert breakdown["data"]["total_toman"] == sum(
        row["line_total_toman"] for row in breakdown["data"]["rows"]
    )
    assert str(order_b.items.first().product_id) in product_rows

    frequent = _get_report(client, "frequent_customers", start=start, end=end)
    frequent_rows = {
        row["customer_id"]: row for row in frequent["data"]["rows"]
    }
    assert set(frequent_rows) == {str(customer_a.id), str(customer_b.id)}
    assert frequent_rows[str(customer_a.id)]["order_count"] == 1
    assert frequent_rows[str(customer_a.id)]["order_total_toman"] == (
        order_a.grand_total_toman
    )
    assert frequent_rows[str(customer_a.id)]["customer_name"]
    assert frequent["data"]["limit"] == constants.FREQUENT_CUSTOMERS_LIMIT

    # Operator performance and machine productivity.
    operator_report = _get_report(
        client, "operator_performance", start=start, end=end
    )
    operator_rows = operator_report["data"]["rows"]
    assert operator_report["data"]["operator_count"] == len(operator_rows)
    operator_row = next(
        row
        for row in operator_rows
        if row["operator_id"] == str(setup["operator"].id)
    )
    assert operator_row["completed_assignments"] == 1
    assert operator_row["good_quantity"] == 2
    assert operator_row["defective_quantity"] == 1
    assert operator_row["recorded_duration_seconds"] >= 0
    assert operator_row["assignments_without_duration"] == 0

    machine_report = _get_report(
        client, "machine_productivity", start=start, end=end
    )
    machine_rows = machine_report["data"]["rows"]
    assert machine_report["data"]["machine_count"] == len(machine_rows)
    machine_row = next(
        row
        for row in machine_rows
        if row["machine_id"] == str(setup["machine"].id)
    )
    assert machine_row["machine_code"] == setup["machine"].code
    assert machine_row["machine_name"] == setup["machine"].name
    assert machine_row["log_count"] == 1
    assert machine_row["recorded_runtime_seconds"] >= 0

    # Material waste.
    waste_report = _get_report(client, "material_waste", start=start, end=end)
    waste_rows = waste_report["data"]["rows"]
    assert waste_report["data"]["waste_record_count"] == 1
    assert len(waste_rows) == 1
    assert waste_rows[0]["material_id"] == str(setup["material"].id)
    assert waste_rows[0]["material_code"] == setup["material"].code
    assert waste_rows[0]["unit"] == setup["material"].unit
    assert Decimal(waste_rows[0]["quantity"]) == Decimal("1.250")
    assert waste_rows[0]["waste_record_count"] == 1

    # Low stock alerts.
    low_report = _get_report(client, "low_stock_alerts", start=start, end=end)
    expected_low = stock_balances({"low_stock": True})
    assert low_report["data"]["count"] == len(expected_low)
    low_row = next(
        row
        for row in low_report["data"]["items"]
        if row["material_id"] == str(low_setup["material"].id)
    )
    assert low_row["location_id"] == str(low_setup["location"].id)
    assert Decimal(low_row["physical_quantity"]) == Decimal("2")
    assert Decimal(low_row["minimum_stock_quantity"]) == Decimal("5")

    # Customer and supplier debts.
    debts = _get_report(client, "customer_debts", start=start, end=end)
    assert debts["data"]["as_of_date"] == today.isoformat()
    assert debts["data"]["receivables"] == {
        "total_outstanding_toman": order_b.grand_total_toman,
        "count": 1,
        "customers": [
            {
                "customer_id": str(customer_b.id),
                "customer_name": debts["data"]["receivables"]["customers"][0][
                    "customer_name"
                ],
                "invoice_count": 1,
                "outstanding_amount_toman": order_b.grand_total_toman,
            }
        ],
    }
    assert debts["data"]["payables"]["total_outstanding_toman"] == 3000
    assert debts["data"]["payables"]["count"] == 1
    assert debts["data"]["payables"]["suppliers"] == [
        {
            "supplier_id": str(supplier.id),
            "supplier_name": supplier.name,
            "invoice_count": 1,
            "outstanding_amount_toman": 3000,
        }
    ]

    # Supplier performance.
    supplier_report = _get_report(
        client, "supplier_performance", start=start, end=end
    )
    assert supplier_report["data"]["supplier_count"] == 1
    supplier_row = supplier_report["data"]["rows"][0]
    assert supplier_row["supplier_id"] == str(supplier.id)
    assert supplier_row["supplier_code"] == supplier.code
    assert supplier_row["purchase_order_count"] == 1
    assert supplier_row["receipt_count"] == 1
    assert Decimal(supplier_row["received_quantity"]) == Decimal("2")
    assert Decimal(supplier_row["accepted_quantity"]) == Decimal("2")
    assert supplier_row["receipts_with_discrepancy"] == 0
    assert supplier_row["quality_rating_count"] == 1
    assert supplier_row["quality_rating_sum"] == 4
    assert Decimal(supplier_row["quality_rating_average"]) == Decimal("4")

    # Delivery time.
    delivery_report = _get_report(client, "delivery_time", start=start, end=end)
    assert delivery_report["data"]["shipment_count"] == 1
    assert delivery_report["data"]["total_delivery_seconds"] >= 0
    assert (
        delivery_report["data"]["average_delivery_seconds"]
        == delivery_report["data"]["total_delivery_seconds"]
    )
    assert delivery_report["data"]["by_method"] == [
        {
            "delivery_method": "pickup",
            "shipment_count": 1,
            "total_delivery_seconds": delivery_report["data"][
                "total_delivery_seconds"
            ],
            "average_delivery_seconds": delivery_report["data"][
                "total_delivery_seconds"
            ],
        }
    ]


# --- Export job API, idempotency and download -------------------------------


def test_export_job_api_idempotency_permissions_download_and_audit(
    django_capture_on_commit_callbacks,
):
    staff = all_report_staff()
    client = api_client_for(staff)
    today = _today()
    payload = {
        "report_code": "orders_overview",
        "export_format": "csv",
        "start_date": today.isoformat(),
        "end_date": today.isoformat(),
        "request_id": "req-export-1",
    }

    with django_capture_on_commit_callbacks(execute=True):
        created = client.post(
            f"{ADMIN}/exports/",
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="export-key-0001",
        )
    assert created.status_code == 201, created.content
    body = created.json()
    job_id = body["id"]
    assert body["report_code"] == "orders_overview"
    assert body["export_format"] == "csv"
    assert body["parameters"] == {
        "start_date": today.isoformat(),
        "end_date": today.isoformat(),
    }

    job = ReportExportJob.objects.get(pk=job_id)
    assert job.status == constants.ExportStatus.COMPLETED
    assert job.requested_by_id == staff.id
    assert job.request_id == "req-export-1"
    assert job.result_filename == (
        f"report_orders_overview_{job.id.hex[:12]}.csv"
    )
    assert job.storage_key == f"reports/exports/{job.id.hex}.csv"
    assert job.completed_at is not None and job.started_at is not None
    assert job.size_bytes > 0
    assert len(job.checksum_sha256) == 64
    assert storage_key_exists(job.storage_key)
    assert AuditLog.objects.filter(
        action=constants.OPERATION_EXPORT_REQUESTED,
        entity_id=str(job.id),
        actor=staff,
    ).count() == 1
    completed_audit = AuditLog.objects.get(
        action=constants.OPERATION_EXPORT_COMPLETED,
        entity_id=str(job.id),
    )
    assert completed_audit.actor_id == staff.id
    assert completed_audit.request_id == "req-export-1"

    # Identical replay returns 200 with the same job and no duplicate audit.
    with django_capture_on_commit_callbacks(execute=True):
        replay = client.post(
            f"{ADMIN}/exports/",
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="export-key-0001",
        )
    assert replay.status_code == 200, replay.content
    assert replay.json()["id"] == job_id
    assert replay.json()["status"] == "completed"
    assert ReportExportJob.objects.filter(requested_by=staff).count() == 1
    assert AuditLog.objects.filter(
        action=constants.OPERATION_EXPORT_REQUESTED,
        entity_id=str(job.id),
    ).count() == 1

    # Same key with different payload conflicts.
    conflict = client.post(
        f"{ADMIN}/exports/",
        {**payload, "start_date": (today - timedelta(days=1)).isoformat()},
        format="json",
        HTTP_IDEMPOTENCY_KEY="export-key-0001",
    )
    assert_error(conflict, 409, "report_conflict")

    # Missing or malformed idempotency key.
    missing_key = client.post(f"{ADMIN}/exports/", payload, format="json")
    error = assert_error(missing_key, 400, "invalid_report_input")
    assert "idempotency_key" in error["details"]
    short_key = client.post(
        f"{ADMIN}/exports/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="short",
    )
    error = assert_error(short_key, 400, "invalid_report_input")
    assert "idempotency_key" in error["details"]
    bad_chars = client.post(
        f"{ADMIN}/exports/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="bad key! value",
    )
    error = assert_error(bad_chars, 400, "invalid_report_input")
    assert "idempotency_key" in error["details"]

    # Unsupported formats fail closed; invalid format is a serializer error.
    xlsx = client.post(
        f"{ADMIN}/exports/",
        {**payload, "export_format": "xlsx"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="export-key-xlsx",
    )
    error = assert_error(xlsx, 400, "export_format_unavailable")
    assert "export_format" in error["details"]
    pdf = client.post(
        f"{ADMIN}/exports/",
        {**payload, "export_format": "pdf"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="export-key-pdf",
    )
    assert_error(pdf, 400, "export_format_unavailable")
    invalid_format = client.post(
        f"{ADMIN}/exports/",
        {**payload, "export_format": "docx"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="export-key-docx",
    )
    assert invalid_format.status_code == 400
    assert "export_format" in invalid_format.json()["error"]["details"]

    unknown_report = client.post(
        f"{ADMIN}/exports/",
        {**payload, "report_code": "not_a_report"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="export-key-unknown",
    )
    assert_error(unknown_report, 404, "report_not_found")

    missing_code = client.post(
        f"{ADMIN}/exports/",
        {"export_format": "csv"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="export-key-missing",
    )
    assert missing_code.status_code == 400
    assert "report_code" in missing_code.json()["error"]["details"]

    # Domain permission checks apply to exports.
    no_domain = api_client_for(make_report_staff(*REPORT_PERMS))
    domain_denied = no_domain.post(
        f"{ADMIN}/exports/",
        {**payload, "report_code": "sales_daily"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="export-key-domain",
    )
    assert_error(domain_denied, 403, "report_permission_denied")

    view_only = api_client_for(make_report_staff("view_report"))
    assert view_only.get(f"{ADMIN}/exports/").status_code == 403
    assert (
        view_only.post(
            f"{ADMIN}/exports/",
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="export-key-view",
        ).status_code
        == 403
    )

    # List and detail are scoped to the requesting user and support filters.
    other_staff = all_report_staff()
    other_client = api_client_for(other_staff)
    with django_capture_on_commit_callbacks(execute=True):
        other_created = other_client.post(
            f"{ADMIN}/exports/",
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="other-export-key",
        )
    assert other_created.status_code == 201, other_created.content
    other_job_id = other_created.json()["id"]

    listing = assert_list(client.get(f"{ADMIN}/exports/"))
    assert [row["id"] for row in listing["results"]] == [job_id]
    filtered = assert_list(
        client.get(
            f"{ADMIN}/exports/",
            {
                "status": "completed",
                "report_code": "orders_overview",
                "export_format": "csv",
            },
        )
    )
    assert filtered["count"] == 1
    assert (
        assert_list(client.get(f"{ADMIN}/exports/?status=failed"))["count"] == 0
    )
    assert client.get(f"{ADMIN}/exports/{job_id}/").status_code == 200
    assert client.get(f"{ADMIN}/exports/{other_job_id}/").status_code == 404
    assert client.get(f"{ADMIN}/exports/{uuid4()}/").status_code == 404

    # Download streams the stored CSV with safe headers and data-access audit.
    download = client.get(f"{ADMIN}/exports/{job_id}/download/")
    assert download.status_code == 200
    content = b"".join(download.streaming_content)
    assert download["Content-Type"].startswith("text/csv")
    assert download["X-Content-Type-Options"] == "nosniff"
    assert download["Cache-Control"] == "no-store"
    assert job.result_filename in download["Content-Disposition"]
    for closer in download._resource_closers:
        closer()
    download._resource_closers.clear()

    assert content.decode("utf-8").startswith("path,value\n")
    assert "report_code,orders_overview" in content.decode("utf-8")
    assert hashlib.sha256(content).hexdigest() == job.checksum_sha256
    assert len(content) == job.size_bytes
    access = DataAccessLog.objects.get(
        access_type=constants.DATA_ACCESS_EXPORT_DOWNLOAD,
        entity_type="ReportExportJob",
        entity_id=str(job.id),
    )
    assert access.actor_id == staff.id
    assert access.reason == "staff_report_export_download"
    assert access.metadata == {
        "report_code": "orders_overview",
        "export_format": "csv",
        "size_bytes": job.size_bytes,
    }

    # Another staff user cannot download or inspect someone else's export.
    other_download = other_client.get(f"{ADMIN}/exports/{job_id}/download/")
    assert_error(other_download, 404, "report_not_found")


def test_export_download_state_and_integrity_errors(monkeypatch):
    staff = all_report_staff()
    client = api_client_for(staff)

    # Pending job cannot be downloaded.
    pending, _created = make_export_job(
        staff,
        report_code="orders_overview",
        params={"start_date": _today().isoformat(), "end_date": _today().isoformat()},
        idempotency_key=key("pending"),
    )
    assert pending.status == constants.ExportStatus.PENDING
    pending_download = client.get(f"{ADMIN}/exports/{pending.id}/download/")
    assert_error(pending_download, 409, "report_conflict")

    # Failed job cannot be downloaded.
    failed_job, _created = make_export_job(
        staff,
        report_code="orders_overview",
        params={"start_date": _today().isoformat(), "end_date": _today().isoformat()},
        idempotency_key=key("failed"),
    )
    monkeypatch.setattr(
        report_services,
        "build_report_payload",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    assert report_services.process_report_export(failed_job.id) is None
    failed_job.refresh_from_db()
    assert failed_job.status == constants.ExportStatus.FAILED
    failed_download = client.get(f"{ADMIN}/exports/{failed_job.id}/download/")
    assert_error(failed_download, 409, "report_conflict")

    # Completed job whose stored file is missing returns an integrity error.
    monkeypatch.undo()
    completed = make_export_job(
        staff,
        report_code="orders_overview",
        params={"start_date": _today().isoformat(), "end_date": _today().isoformat()},
        idempotency_key=key("missing-file"),
    )[0]
    assert report_services.process_report_export(completed.id) is not None
    completed.refresh_from_db()
    assert completed.status == constants.ExportStatus.COMPLETED
    from apps.files.storage import remove_storage_key

    remove_storage_key(completed.storage_key)
    missing = client.get(f"{ADMIN}/exports/{completed.id}/download/")
    assert_error(missing, 409, "report_integrity_error")

    # Direct service-level permissions and missing-job errors.
    with pytest.raises(errors.ReportPermissionDenied):
        report_services.open_export_download(
            actor=make_report_staff("view_report"), job_id=completed.id
        )
    with pytest.raises(errors.ReportNotFound):
        report_services.open_export_download(actor=staff, job_id=uuid4())
    with pytest.raises(errors.ReportNotFound):
        report_services.open_export_download(actor=staff, job_id="not-a-uuid")


# --- CSV rendering, processing, failures and service validation -------------


def test_render_csv_flattening_float_rejection_and_processing(monkeypatch):
    payload = {
        "z": {"b": [1, {"nested": True}], "a": None},
        "a_bool": False,
        "empty": [],
        "dec": Decimal("12.5000"),
        "text": "x,y",
    }
    text = report_services.render_csv(payload).decode("utf-8")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows == [
        ["path", "value"],
        ["a_bool", "false"],
        ["dec", "12.5000"],
        ["empty", "[]"],
        ["text", "x,y"],
        ["z.a", ""],
        ["z.b[0]", "1"],
        ["z.b[1].nested", "true"],
    ]
    with pytest.raises(errors.ReportIntegrityError):
        report_services.render_csv({"bad": 1.5})
    with pytest.raises(errors.ReportIntegrityError):
        report_services.render_csv({"nested": [{"x": 0.1}]})

    staff = all_report_staff()
    today = _today().isoformat()

    # Failure while building the payload marks the job failed with safe audit.
    failing, _created = make_export_job(
        staff,
        report_code="orders_overview",
        params={"start_date": today, "end_date": today},
        idempotency_key=key("fail"),
    )
    monkeypatch.setattr(
        report_services,
        "build_report_payload",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    assert report_services.process_report_export(failing.id) is None
    failing.refresh_from_db()
    assert failing.status == constants.ExportStatus.FAILED
    assert failing.error_code == "export_generation_failed"
    assert failing.error_message == "Report export generation failed."
    assert failing.completed_at is not None
    assert failing.result_filename == ""
    assert failing.storage_key == ""
    assert failing.size_bytes is None
    assert failing.checksum_sha256 == ""
    assert not storage_key_exists(f"reports/exports/{failing.id.hex}.csv")
    assert AuditLog.objects.filter(
        action=constants.OPERATION_EXPORT_FAILED,
        entity_id=str(failing.id),
    ).exists()
    # Reprocessing a terminal job is a no-op.
    assert report_services.process_report_export(failing.id) is None
    assert report_services.process_report_export(uuid4()) is None
    assert report_services.process_report_export("not-a-uuid") is None

    # Float output also fails closed and leaves no stored object behind.
    monkeypatch.setattr(
        report_services,
        "build_report_payload",
        lambda *args, **kwargs: {"float": 1.5},
    )
    float_job, _created = make_export_job(
        staff,
        report_code="orders_overview",
        params={"start_date": today, "end_date": today},
        idempotency_key=key("float"),
    )
    assert report_services.process_report_export(float_job.id) is None
    float_job.refresh_from_db()
    assert float_job.status == constants.ExportStatus.FAILED
    assert not storage_key_exists(f"reports/exports/{float_job.id.hex}.csv")

    # Successful manual processing writes verifiable content and audit.
    monkeypatch.undo()
    success, created = make_export_job(
        staff,
        report_code="orders_overview",
        params={"start_date": today, "end_date": today},
        idempotency_key=key("success"),
    )
    assert created is True
    processed = report_services.process_report_export(success.id)
    assert processed is not None
    success.refresh_from_db()
    assert success.status == constants.ExportStatus.COMPLETED
    assert success.error_code == ""
    assert success.result_filename == (
        f"report_orders_overview_{success.id.hex[:12]}.csv"
    )
    stored = success.storage_key
    assert storage_key_exists(stored)
    from apps.files.storage import open_stored_file

    handle = open_stored_file(stored)
    try:
        content = handle.read()
    finally:
        handle.close()
    assert hashlib.sha256(content).hexdigest() == success.checksum_sha256
    assert len(content) == success.size_bytes
    assert report_services.process_report_export(success.id) is None

    # The Celery task wrapper returns the processed status.
    task_job, _created = make_export_job(
        staff,
        report_code="low_stock_alerts",
        params={"start_date": today, "end_date": today},
        idempotency_key=key("task"),
    )
    assert generate_report_export(str(task_job.id)) == "completed"
    task_job.refresh_from_db()
    assert task_job.status == constants.ExportStatus.COMPLETED
    assert generate_report_export(str(uuid4())) == "failed"


def test_report_service_parameter_and_permission_validation(settings):
    staff = all_report_staff()
    today = _today()

    start, end = report_services.resolve_parameters({})
    assert end == today
    assert start == today - timedelta(days=settings.REPORTS_DEFAULT_RANGE_DAYS - 1)

    explicit = date(2026, 1, 10)
    assert report_services.resolve_parameters(
        {"start_date": explicit, "end_date": explicit}
    ) == (explicit, explicit)
    assert report_services.resolve_parameters(
        {"start_date": "2026-01-10", "end_date": "2026-01-12"}
    ) == (date(2026, 1, 10), date(2026, 1, 12))

    with pytest.raises(errors.InvalidReportInput) as exc:
        report_services.resolve_parameters({"start_date": "2026/01/10"})
    assert exc.value.field == "start_date"
    with pytest.raises(errors.InvalidReportInput) as exc:
        report_services.resolve_parameters({"start_date": 12345})
    assert exc.value.field == "start_date"
    with pytest.raises(errors.InvalidReportInput) as exc:
        report_services.resolve_parameters({"start_date": datetime(2026, 1, 10, 12)})
    assert exc.value.field == "start_date"
    with pytest.raises(errors.InvalidReportInput) as exc:
        report_services.resolve_parameters({"end_date": "2026-02-30"})
    assert exc.value.field == "end_date"
    with pytest.raises(errors.InvalidReportInput) as exc:
        report_services.resolve_parameters(
            {"start_date": "2026-02-02", "end_date": "2026-02-01"}
        )
    assert exc.value.field == "start_date"
    settings.REPORTS_MAX_RANGE_DAYS = 3
    with pytest.raises(errors.InvalidReportInput) as exc:
        report_services.resolve_parameters(
            {"start_date": "2026-02-01", "end_date": "2026-02-04"}
        )
    assert exc.value.field == "end_date"
    assert report_services.resolve_parameters(
        {"start_date": "2026-02-01", "end_date": "2026-02-03"}
    ) == (date(2026, 2, 1), date(2026, 2, 3))
    settings.REPORTS_MAX_RANGE_DAYS = 180
    settings.REPORTS_DEFAULT_RANGE_DAYS = 30

    assert report_services.report_required_permissions("sales_daily") == (
        "reports.view_report",
        "finance.view_finance",
    )
    with pytest.raises(errors.ReportNotFound):
        report_services.report_required_permissions("unknown_report")

    customer = make_customer()
    with pytest.raises(errors.ReportPermissionDenied):
        report_services.catalog_for(customer.user)
    with pytest.raises(errors.ReportPermissionDenied):
        report_services.catalog_for(make_report_staff("export_report"))
    inactive = make_report_staff(*REPORT_PERMS, is_active=False)
    with pytest.raises(errors.ReportPermissionDenied):
        report_services.catalog_for(inactive)
    with pytest.raises(errors.ReportPermissionDenied):
        report_services.get_management_report(
            actor=customer.user, report_code="orders_overview"
        )
    with pytest.raises(errors.ReportNotFound):
        report_services.get_management_report(
            actor=staff, report_code="unknown_report"
        )
    with pytest.raises(errors.ReportNotFound):
        report_selectors.build_report_data(
            "unknown_report", today, today
        )

    with pytest.raises(errors.ReportPermissionDenied):
        report_services.create_export_job(
            actor=make_report_staff("view_report"),
            report_code="orders_overview",
            export_format="csv",
            idempotency_key=key("noperm"),
        )
    with pytest.raises(errors.ReportNotFound):
        report_services.create_export_job(
            actor=staff,
            report_code="unknown_report",
            export_format="csv",
            idempotency_key=key("unknown"),
        )
    with pytest.raises(errors.InvalidReportInput) as exc:
        report_services.create_export_job(
            actor=staff,
            report_code="orders_overview",
            export_format="docx",
            idempotency_key=key("badfmt"),
        )
    assert exc.value.field == "export_format"
    with pytest.raises(errors.ReportFormatUnavailable):
        report_services.create_export_job(
            actor=staff,
            report_code="orders_overview",
            export_format="xlsx",
            idempotency_key=key("xlsx"),
        )
    with pytest.raises(errors.InvalidReportInput) as exc:
        report_services.create_export_job(
            actor=staff,
            report_code="orders_overview",
            export_format="csv",
            idempotency_key="short",
        )
    assert exc.value.field == "idempotency_key"

    # An invalid end date still reports the exact field through the service.
    with pytest.raises(errors.InvalidReportInput) as exc:
        report_services.get_management_report(
            actor=staff,
            report_code="orders_overview",
            params={"start_date": "2026-01-01", "end_date": "bad-date"},
        )
    assert exc.value.field == "end_date"

    built = report_services.build_report_payload(
        "orders_overview", date(2026, 1, 1), date(2026, 1, 2)
    )
    assert built["report_code"] == "orders_overview"
    assert built["currency"] == "TOM"
    assert built["data"]["order_count"] == 0


def test_customer_reports_empty_state_for_fresh_customer():
    customer = make_customer()
    client = api_client_for(customer.user)
    for suffix in (
        "orders",
        "payments",
        "invoices",
        "quotes",
        "files",
        "deliveries",
    ):
        body = assert_list(client.get(f"{CUSTOMER}/{suffix}/"))
        assert body["count"] == 0
        assert body["results"] == []
