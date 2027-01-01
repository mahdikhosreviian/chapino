"""Synthetic helpers for Sprint 7 Purchasing, Finance and Delivery tests.

All codes, names, amounts, addresses and quality ratings are arbitrary
engineering test values. No real tariffs, policies, credentials or customer
data are encoded.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.utils import timezone
from rest_framework.test import APIClient

from apps.delivery import services as delivery_services
from apps.finance import services as finance_services
from apps.prepress import services as prepress_services
from apps.production import services as production_services
from apps.purchasing import services as purchasing_services
from tests.catalog_helpers import make_method, unique_suffix
from tests.files_helpers import make_raw_order, upload_file
from tests.orders_helpers import (
    create_order_from_quote,
    issue_test_quote,
    make_customer_address,
    make_order_customer,
)
from tests.sprint6_helpers import (
    all_inventory_staff,
    all_machine_staff,
    all_production_staff,
    assign_and_start_stage,
    make_inventory_setup,
    make_machine,
    make_production_setup,
    start_ready_job,
)
from tests.utils import authenticate, create_staff

PURCHASING_PERMISSIONS = (
    "view_supplier",
    "manage_supplier_setup",
    "manage_priceinquiry",
    "manage_purchaseorder",
    "receive_goods",
    "manage_supplierinvoice",
    "record_supplierpayment",
)

FINANCE_PERMISSIONS = (
    "view_finance",
    "manage_cashaccount",
    "record_payment",
    "allocate_payment",
    "reconcile_payment",
    "manage_invoice",
    "record_refund",
    "record_expense",
    "manage_credit",
)

DELIVERY_PERMISSIONS = (
    "view_shipment",
    "manage_shipping_setup",
    "manage_shipment",
    "execute_delivery",
    "confirm_delivery",
)


def key(prefix: str = "s7") -> str:
    return f"{prefix}-{unique_suffix()}"


def _clear_perm_cache(user) -> None:
    for attr in ("_perm_cache", "_user_perm_cache", "_group_perm_cache"):
        if hasattr(user, attr):
            delattr(user, attr)


def _grant_permissions(user, app_label: str, codenames):
    permissions = Permission.objects.filter(
        content_type__app_label=app_label,
        codename__in=list(codenames),
    )
    found = set(permissions.values_list("codename", flat=True))
    missing = sorted(set(codenames) - found)
    assert not missing, f"Missing {app_label} permissions: {missing}"
    user.user_permissions.add(*permissions)
    _clear_perm_cache(user)
    return user


def grant_purchasing_permissions(user, *codenames: str):
    return _grant_permissions(user, "purchasing", codenames)


def grant_finance_permissions(user, *codenames: str):
    return _grant_permissions(user, "finance", codenames)


def grant_delivery_permissions(user, *codenames: str):
    return _grant_permissions(user, "delivery", codenames)


def _make_staff(prefix: str, app_label: str, codenames, **overrides):
    staff = create_staff(
        username=f"{prefix}-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
        **overrides,
    )
    if codenames:
        if app_label == "purchasing":
            grant_purchasing_permissions(staff, *codenames)
        elif app_label == "finance":
            grant_finance_permissions(staff, *codenames)
        elif app_label == "delivery":
            grant_delivery_permissions(staff, *codenames)
    return staff


def make_purchasing_staff(*codenames: str, **overrides):
    return _make_staff("pur-staff", "purchasing", codenames, **overrides)


def make_finance_staff(*codenames: str, **overrides):
    return _make_staff("fin-staff", "finance", codenames, **overrides)


def make_delivery_staff(*codenames: str, **overrides):
    return _make_staff("del-staff", "delivery", codenames, **overrides)


def all_purchasing_staff(**overrides):
    return make_purchasing_staff(*PURCHASING_PERMISSIONS, **overrides)


def all_finance_staff(**overrides):
    return make_finance_staff(*FINANCE_PERMISSIONS, **overrides)


def all_delivery_staff(**overrides):
    return make_delivery_staff(*DELIVERY_PERMISSIONS, **overrides)


def api_client_for(user) -> APIClient:
    client = APIClient()
    authenticate(client, user)
    return client


def make_supplier(actor=None, *, code: str | None = None, name: str = "Synthetic Supplier", **kwargs):
    actor = actor or all_purchasing_staff()
    return purchasing_services.create_supplier(
        actor=actor,
        code=code or f"SUP-{unique_suffix()[:12]}",
        name=name,
        idempotency_key=key("supplier"),
        **kwargs,
    )


def make_cash_account(
    actor=None,
    *,
    code: str | None = None,
    name: str = "Synthetic Cash Account",
    account_type: str = "cash",
    **kwargs,
):
    actor = actor or all_finance_staff()
    return finance_services.create_cash_account(
        actor=actor,
        code=code or f"ACC-{unique_suffix()[:12]}",
        name=name,
        account_type=account_type,
        idempotency_key=key("cash"),
        **kwargs,
    )


def make_shipping_provider(
    actor=None,
    *,
    code: str | None = None,
    name: str = "Synthetic Shipping Provider",
    provider_type: str = "courier",
    **kwargs,
):
    actor = actor or all_delivery_staff()
    return delivery_services.create_shipping_provider(
        actor=actor,
        code=code or f"SHP-P-{unique_suffix()[:10]}",
        name=name,
        provider_type=provider_type,
        idempotency_key=key("provider"),
        **kwargs,
    )


def make_shipping_rate(actor=None, provider=None, *, code: str | None = None, price_toman: int = 5000, **kwargs):
    actor = actor or all_delivery_staff()
    provider = provider or make_shipping_provider(actor)
    return delivery_services.create_shipping_rate(
        actor=actor,
        provider_id=provider.id,
        code=code or f"RATE-{unique_suffix()[:10]}",
        name="Synthetic Rate",
        price_toman=price_toman,
        idempotency_key=key("rate"),
        **kwargs,
    )


def make_customer_order(
    *,
    with_address: bool = True,
    quantity: str = "1",
    base_price_toman: int = 1000,
    component_rate: Decimal = Decimal("250"),
    discount_amount_toman: int | None = None,
):
    """Create a real priced order with a current revision snapshot."""

    customer = make_order_customer(with_address=with_address, is_default=True)
    quote = issue_test_quote(
        customer,
        quantity=quantity,
        base_price_toman=base_price_toman,
        component_rate=component_rate,
        discount_amount_toman=discount_amount_toman,
    )
    address = customer.addresses.filter(is_default=True).first()
    order = create_order_from_quote(
        quote, address_id=address.id if address is not None else None
    )
    return customer, order


def make_po(
    actor=None,
    supplier=None,
    *,
    items=None,
    order_id=None,
    expected_delivery_date=None,
    notes="",
):
    actor = actor or all_purchasing_staff()
    supplier = supplier or make_supplier(actor)
    if items is None:
        items = [
            {
                "material_id": None,
                "supplier_product_id": None,
                "description": "Synthetic line",
                "quantity": "2.000",
                "unit": "pcs",
                "unit_price_toman": 1000,
            }
        ]
    return purchasing_services.create_purchase_order(
        actor=actor,
        supplier_id=supplier.id,
        items=items,
        order_id=order_id,
        expected_delivery_date=expected_delivery_date,
        notes=notes,
        idempotency_key=key("po"),
    )


def make_material_po(
    actor=None,
    supplier=None,
    material=None,
    *,
    location=None,
    quantity: str = "10.000",
    unit_price_toman: int = 1000,
    expected_delivery_date=None,
):
    actor = actor or all_purchasing_staff()
    supplier = supplier or make_supplier(actor)
    material = material or make_inventory_setup(
        all_inventory_staff(), receipt=None
    )["material"]
    item = {
        "material_id": material.id,
        "supplier_product_id": None,
        "description": "Synthetic material line",
        "quantity": quantity,
        "unit": material.unit,
        "unit_price_toman": unit_price_toman,
    }
    po = purchasing_services.create_purchase_order(
        actor=actor,
        supplier_id=supplier.id,
        items=[item],
        expected_delivery_date=expected_delivery_date,
        idempotency_key=key("po-mat"),
    )
    return po, supplier, material


def make_supplier_invoice_and_payable(
    actor=None,
    supplier=None,
    po=None,
    *,
    amount_toman: int = 1000,
    number: str | None = None,
    issue_date=None,
):
    actor = actor or all_purchasing_staff()
    supplier = supplier or make_supplier(actor)
    po = po or make_po(actor, supplier)
    issue_date = issue_date or timezone.localdate()
    invoice = purchasing_services.create_supplier_invoice(
        actor=actor,
        supplier_id=supplier.id,
        purchase_order_id=po.id,
        supplier_invoice_number=number or f"INV-{unique_suffix()[:12]}",
        amount_toman=amount_toman,
        issue_date=issue_date,
        idempotency_key=key("sinv"),
    )
    return invoice, supplier, po


def make_delivery_ready_order(
    *,
    with_address: bool = True,
    quantity: str = "1",
    base_price_toman: int = 1000,
    component_rate: Decimal = Decimal("250"),
    discount_amount_toman: int | None = None,
):
    """Create a real order with revision/address and a completed production job.

    Prepress approval is recorded on the real quote order, then a one-stage
    production job is created, executed and completed so delivery readiness
    passes. The order status is deliberately not mutated.
    """

    customer, order = make_customer_order(
        with_address=with_address,
        quantity=quantity,
        base_price_toman=base_price_toman,
        component_rate=component_rate,
        discount_amount_toman=discount_amount_toman,
    )
    _session, version = upload_file(order, actor=customer.user, filename="artwork.png")
    prepress_services.approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=order.id,
        version_id=version.id,
        approval_text="Synthetic customer approval for production.",
        idempotency_key=key("approve"),
    )
    production_actor = all_production_staff()
    machine_actor = all_machine_staff()
    inventory_actor = all_inventory_staff()
    method = make_method()
    material_setup = make_inventory_setup(inventory_actor, receipt=None)
    setup = make_production_setup(
        production_actor=production_actor,
        machine_actor=machine_actor,
        inventory_actor=inventory_actor,
        stage_count=1,
        requires_quality_check=False,
        method=method,
        material_setup=material_setup,
        ready_order={"customer": customer, "order": order},
    )
    job = setup["job"]
    start_ready_job(job, production_actor)
    stage = assign_and_start_stage(
        job, production_actor, setup["machine"], setup["operator"]
    )
    production_services.complete_stage(
        actor=production_actor,
        stage_id=stage.id,
        good_quantity=1,
        defective_quantity=0,
        idempotency_key=key("complete-stage"),
    )
    production_services.complete_production_job(
        actor=production_actor,
        job_id=job.id,
        idempotency_key=key("complete-job"),
    )
    return {
        "customer": customer,
        "order": order,
        "version": version,
        "production": setup,
        "job": job,
    }


def make_ready_order_with_address(*, with_address: bool = True, filename="artwork.png"):
    """Prepress-ready order with a customer/order compatible with older helpers."""

    customer = make_order_customer(with_address=with_address, is_default=True)
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, filename=filename)
    prepress_services.approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=order.id,
        version_id=version.id,
        approval_text="Synthetic customer approval for production.",
        idempotency_key=key("approve-raw"),
    )
    return {"customer": customer, "order": order, "version": version}


def make_refundable_payment(actor=None, customer=None, *, amount_toman: int = 1000):
    actor = actor or all_finance_staff()
    customer = customer or make_order_customer(with_address=False)
    account = make_cash_account(actor)
    payment = finance_services.record_manual_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=amount_toman,
        method="cash",
        cash_account_id=account.id,
        idempotency_key=key("payment"),
    )
    return payment, customer, account


def future_date(days: int = 2):
    return timezone.localdate() + timedelta(days=days)


def iso(dt) -> str:
    return "" if dt is None else dt.isoformat()
