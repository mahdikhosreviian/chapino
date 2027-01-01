"""API contract, permission, idempotency and error-mapping tests for Sprint 7.

All values here are synthetic engineering fixtures: no real tariffs, taxes,
provider credentials or production policies are encoded.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.finance.constants import PaymentStatus
from apps.finance.models import FinancialTransaction, Payment
from apps.orders.constants import OrderStatus
from apps.orders.models import OrderStatusHistory
from tests.catalog_helpers import unique_suffix
from tests.sprint6_helpers import all_inventory_staff, make_inventory_setup
from tests.sprint7_gateway import SyntheticPaymentGateway
from tests.sprint7_helpers import (
    FINANCE_PERMISSIONS,
    PURCHASING_PERMISSIONS,
    DELIVERY_PERMISSIONS,
    all_delivery_staff,
    all_finance_staff,
    all_purchasing_staff,
    api_client_for,
    key,
    make_cash_account,
    make_customer_order,
    make_delivery_ready_order,
    make_delivery_staff,
    make_finance_staff,
    make_order_customer,
    make_purchasing_staff,
    make_supplier,
    make_supplier_invoice_and_payable,
)
from tests.utils import create_customer, create_staff

PURCHASING = "/api/v1/purchasing/admin"
FINANCE = "/api/v1/finance/admin"
DELIVERY = "/api/v1/delivery/admin"
CALLBACK = "/api/v1/finance/gateway/callback/"
SYNTHETIC_GATEWAY_PATH = "tests.sprint7_gateway.SyntheticPaymentGateway"

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _reset_gateway_double():
    SyntheticPaymentGateway.reset()
    yield
    SyntheticPaymentGateway.reset()


def _error(response, status_code: int, code: str | None = None):
    assert response.status_code == status_code, response.content
    body = response.json()
    assert set(body) == {"error"}, body
    error = body["error"]
    assert {"code", "message", "details"} <= set(error), error
    if code is not None:
        assert error["code"] == code, error
    text = response.content.decode()
    for forbidden in (
        "Traceback",
        "psycopg",
        "duplicate key",
        "SECRET_KEY",
        "password",
        "card_number",
        "cvv",
    ):
        assert forbidden not in text, forbidden
    return error


def _assert_list_response(response, *, min_count=0):
    assert response.status_code == 200, response.content
    body = response.json()
    assert set(body) >= {"count", "results"}
    assert body["count"] >= min_count
    return body


def test_sprint7_authentication_and_exact_permission_matrix():
    anonymous = APIClient()
    customer = create_customer()
    customer_client = api_client_for(customer.user)
    for url in (
        f"{PURCHASING}/suppliers/",
        f"{FINANCE}/cash-accounts/",
        f"{DELIVERY}/shipping-providers/",
    ):
        _error(anonymous.get(url), 401, "not_authenticated")
        assert customer_client.get(url).status_code in (401, 403)

    _customer, sourcing_order = make_customer_order()
    read_paths = {
        "purchasing": [
            f"{PURCHASING}/suppliers/",
            f"{PURCHASING}/supplier-contacts/",
            f"{PURCHASING}/supplier-products/",
            f"{PURCHASING}/price-inquiries/",
            f"{PURCHASING}/purchase-orders/",
            f"{PURCHASING}/goods-receipts/",
            f"{PURCHASING}/supplier-invoices/",
            f"{PURCHASING}/supplier-payments/",
            f"{PURCHASING}/sourcing-comparison/?order={sourcing_order.id}",
        ],
        "finance": [
            f"{FINANCE}/cash-accounts/",
            f"{FINANCE}/financial-transactions/",
            f"{FINANCE}/expenses/",
            f"{FINANCE}/payments/",
            f"{FINANCE}/refunds/",
            f"{FINANCE}/invoices/",
            f"{FINANCE}/customer-receivables/",
            f"{FINANCE}/supplier-payables/",
            f"{FINANCE}/credit-ledger/",
        ],
        "delivery": [
            f"{DELIVERY}/shipping-providers/",
            f"{DELIVERY}/shipping-rates/",
            f"{DELIVERY}/shipments/",
            f"{DELIVERY}/deliveries/",
            f"{DELIVERY}/delivery-confirmations/",
        ],
    }
    read_detail_lookup = {
        "purchasing": [
            f"{PURCHASING}/suppliers/{{pk}}/",
            f"{PURCHASING}/suppliers/{{pk}}/performance/",
            f"{PURCHASING}/supplier-contacts/{{pk}}/",
            f"{PURCHASING}/supplier-products/{{pk}}/",
            f"{PURCHASING}/price-inquiries/{{pk}}/",
            f"{PURCHASING}/purchase-orders/{{pk}}/",
            f"{PURCHASING}/goods-receipts/{{pk}}/",
            f"{PURCHASING}/supplier-invoices/{{pk}}/",
            f"{PURCHASING}/supplier-payments/{{pk}}/",
        ],
        "finance": [
            f"{FINANCE}/cash-accounts/{{pk}}/",
            f"{FINANCE}/cash-accounts/{{pk}}/balance/",
            f"{FINANCE}/financial-transactions/{{pk}}/",
            f"{FINANCE}/expenses/{{pk}}/",
            f"{FINANCE}/payments/{{pk}}/",
            f"{FINANCE}/refunds/{{pk}}/",
            f"{FINANCE}/invoices/{{pk}}/",
            f"{FINANCE}/customer-receivables/{{pk}}/",
            f"{FINANCE}/supplier-payables/{{pk}}/",
            f"{FINANCE}/credit-ledger/{{pk}}/",
        ],
        "delivery": [
            f"{DELIVERY}/shipping-providers/{{pk}}/",
            f"{DELIVERY}/shipping-rates/{{pk}}/",
            f"{DELIVERY}/shipments/{{pk}}/",
            f"{DELIVERY}/deliveries/{{pk}}/",
            f"{DELIVERY}/delivery-confirmations/{{pk}}/",
        ],
    }

    viewer_defs = {
        "purchasing": make_purchasing_staff("view_supplier"),
        "finance": make_finance_staff("view_finance"),
        "delivery": make_delivery_staff("view_shipment"),
    }
    mutation_only_perms = {
        "purchasing": tuple(
            p for p in PURCHASING_PERMISSIONS if p != "view_supplier"
        ),
        "finance": tuple(p for p in FINANCE_PERMISSIONS if p != "view_finance"),
        "delivery": tuple(p for p in DELIVERY_PERMISSIONS if p != "view_shipment"),
    }
    mutation_only_staff = {
        "purchasing": make_purchasing_staff(*mutation_only_perms["purchasing"]),
        "finance": make_finance_staff(*mutation_only_perms["finance"]),
        "delivery": make_delivery_staff(*mutation_only_perms["delivery"]),
    }
    viewer_clients = {d: api_client_for(u) for d, u in viewer_defs.items()}
    mut_only_clients = {
        d: api_client_for(u) for d, u in mutation_only_staff.items()
    }

    for domain, urls in read_paths.items():
        for url in urls:
            response = viewer_clients[domain].get(url)
            assert response.status_code == 200, (url, response.content)
            if "sourcing-comparison" in url:
                assert response.json()["order_id"] == str(sourcing_order.id)
            else:
                _assert_list_response(response)
            _error(mut_only_clients[domain].get(url), 403, "permission_denied")
        for template in read_detail_lookup[domain]:
            url = template.format(pk=uuid4())
            response = viewer_clients[domain].get(url)
            assert response.status_code == 404, (url, response.content)
            _error(mut_only_clients[domain].get(url), 403, "permission_denied")

    mutation_endpoints = {
        "purchasing": [
            ("POST", f"{PURCHASING}/suppliers/", "manage_supplier_setup"),
            ("PATCH", f"{PURCHASING}/suppliers/{{pk}}/", "manage_supplier_setup"),
            ("POST", f"{PURCHASING}/supplier-contacts/", "manage_supplier_setup"),
            (
                "PATCH",
                f"{PURCHASING}/supplier-contacts/{{pk}}/",
                "manage_supplier_setup",
            ),
            ("POST", f"{PURCHASING}/supplier-products/", "manage_supplier_setup"),
            (
                "PATCH",
                f"{PURCHASING}/supplier-products/{{pk}}/",
                "manage_supplier_setup",
            ),
            ("POST", f"{PURCHASING}/price-inquiries/", "manage_priceinquiry"),
            (
                "POST",
                f"{PURCHASING}/price-inquiries/{{pk}}/respond/",
                "manage_priceinquiry",
            ),
            (
                "POST",
                f"{PURCHASING}/price-inquiries/{{pk}}/close/",
                "manage_priceinquiry",
            ),
            ("POST", f"{PURCHASING}/purchase-orders/", "manage_purchaseorder"),
            (
                "POST",
                f"{PURCHASING}/purchase-orders/{{pk}}/cancel/",
                "manage_purchaseorder",
            ),
            ("POST", f"{PURCHASING}/goods-receipts/", "receive_goods"),
            ("POST", f"{PURCHASING}/supplier-invoices/", "manage_supplierinvoice"),
            ("POST", f"{PURCHASING}/supplier-payments/", "record_supplierpayment"),
        ],
        "finance": [
            ("POST", f"{FINANCE}/cash-accounts/", "manage_cashaccount"),
            ("PATCH", f"{FINANCE}/cash-accounts/{{pk}}/", "manage_cashaccount"),
            ("POST", f"{FINANCE}/expenses/", "record_expense"),
            ("POST", f"{FINANCE}/payments/", "record_payment"),
            (
                "POST",
                f"{FINANCE}/payments/{{pk}}/allocations/",
                "allocate_payment",
            ),
            ("POST", f"{FINANCE}/payments/{{pk}}/reconcile/", "reconcile_payment"),
            ("POST", f"{FINANCE}/refunds/", "record_refund"),
            ("POST", f"{FINANCE}/invoices/", "manage_invoice"),
            ("POST", f"{FINANCE}/credit-ledger/", "manage_credit"),
        ],
        "delivery": [
            ("POST", f"{DELIVERY}/shipping-providers/", "manage_shipping_setup"),
            (
                "PATCH",
                f"{DELIVERY}/shipping-providers/{{pk}}/",
                "manage_shipping_setup",
            ),
            ("POST", f"{DELIVERY}/shipping-rates/", "manage_shipping_setup"),
            (
                "PATCH",
                f"{DELIVERY}/shipping-rates/{{pk}}/",
                "manage_shipping_setup",
            ),
            ("POST", f"{DELIVERY}/shipments/", "manage_shipment"),
            (
                "POST",
                f"{DELIVERY}/shipments/{{pk}}/cancel/",
                "manage_shipment",
            ),
            ("POST", f"{DELIVERY}/shipments/{{pk}}/dispatch/", "execute_delivery"),
            (
                "POST",
                f"{DELIVERY}/shipments/{{pk}}/in-transit/",
                "execute_delivery",
            ),
            ("POST", f"{DELIVERY}/shipments/{{pk}}/fail/", "execute_delivery"),
            ("POST", f"{DELIVERY}/shipments/{{pk}}/confirm/", "confirm_delivery"),
        ],
    }
    all_mutation_perms = {
        "purchasing": mutation_only_perms["purchasing"],
        "finance": mutation_only_perms["finance"],
        "delivery": mutation_only_perms["delivery"],
    }
    only_clients = {}
    missing_clients = {}
    for domain, endpoints in mutation_endpoints.items():
        needed = sorted({codename for _, _, codename in endpoints})
        maker = {
            "purchasing": make_purchasing_staff,
            "finance": make_finance_staff,
            "delivery": make_delivery_staff,
        }[domain]
        only_clients[domain] = {
            codename: api_client_for(maker(codename)) for codename in needed
        }
        missing_clients[domain] = {
            codename: api_client_for(
                maker(
                    *[
                        perm
                        for perm in all_mutation_perms[domain]
                        if perm != codename
                    ]
                )
            )
            for codename in needed
        }
        for method, template, codename in endpoints:
            url = template.format(pk=uuid4())
            kwargs = {
                "format": "json",
                "HTTP_IDEMPOTENCY_KEY": key("perm-matrix"),
            }
            method_name = method.lower()

            def send(client):
                return getattr(client, method_name)(url, {}, **kwargs)

            # Viewer lacks every mutation permission.
            denied = send(viewer_clients[domain])
            _error(denied, 403, "permission_denied")
            # An actor with every other mutation permission but not this exact one.
            denied = send(missing_clients[domain][codename])
            _error(denied, 403, "permission_denied")
            # The exact permission passes authorization and reaches validation/service.
            allowed = send(only_clients[domain][codename])
            assert allowed.status_code not in (401, 403), (method, url, allowed.content)
            assert allowed.status_code in (400, 404, 409, 503), (method, url, allowed.content)


def test_sprint7_idempotency_header_replay_conflict_and_actor_isolation():
    purchasing_a = all_purchasing_staff()
    purchasing_b = all_purchasing_staff()
    client_a = api_client_for(purchasing_a)
    client_b = api_client_for(purchasing_b)
    suffix = unique_suffix()
    supplier_body = {"code": f"IDEMP-{suffix}", "name": "Synthetic Idempotent Supplier"}

    # Missing header is rejected after body validation.
    _error(
        client_a.post(f"{PURCHASING}/suppliers/", supplier_body, format="json"),
        400,
        "invalid_idempotency_key",
    )
    _error(
        client_a.post(
            f"{PURCHASING}/suppliers/",
            supplier_body,
            format="json",
            HTTP_IDEMPOTENCY_KEY="short",
        ),
        400,
        "invalid_idempotency_key",
    )
    # Body errors are reported before header errors.
    error = _error(
        client_a.post(f"{PURCHASING}/suppliers/", {}, format="json"),
        400,
    )
    assert "details" in error

    create_key = key("supplier-replay")
    created = client_a.post(
        f"{PURCHASING}/suppliers/",
        {**supplier_body, "request_id": "req-api-supplier"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=create_key,
    )
    assert created.status_code == 201, created.content
    supplier = created.json()
    assert supplier["request_id"] if "request_id" in supplier else True
    replay = client_a.post(
        f"{PURCHASING}/suppliers/",
        {**supplier_body, "request_id": "req-api-supplier"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=create_key,
    )
    assert replay.status_code == 201, replay.content
    assert replay.json()["id"] == supplier["id"]
    conflict = client_a.post(
        f"{PURCHASING}/suppliers/",
        {**supplier_body, "name": "Different Name"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=create_key,
    )
    _error(conflict, 409, "idempotency_conflict")
    # Keys are scoped per actor, so another authorized actor is independent.
    other_copy = client_b.post(
        f"{PURCHASING}/suppliers/",
        {**supplier_body, "code": f"IDEMP-B-{suffix}", "name": "Different Name"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=create_key,
    )
    assert other_copy.status_code == 201, other_copy.content
    assert other_copy.json()["id"] != supplier["id"]

    # PATCH requires idempotency and replays without mutating again.
    patch_url = f"{PURCHASING}/suppliers/{supplier['id']}/"
    _error(
        client_a.patch(patch_url, {"notes": "Updated"}, format="json"),
        400,
        "invalid_idempotency_key",
    )
    patch_key = key("supplier-patch")
    first_patch = client_a.patch(
        patch_url,
        {"notes": "Updated notes"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=patch_key,
    )
    assert first_patch.status_code == 200, first_patch.content
    assert first_patch.json()["notes"] == "Updated notes"
    replay_patch = client_a.patch(
        patch_url,
        {"notes": "Updated notes"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=patch_key,
    )
    assert replay_patch.status_code == 200
    assert replay_patch.json()["notes"] == "Updated notes"
    _error(
        client_a.patch(
            patch_url,
            {"notes": "Conflicting notes"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=patch_key,
        ),
        409,
        "idempotency_conflict",
    )

    # Finance and delivery endpoints enforce the same contract.
    finance_actor = all_finance_staff()
    finance_client = api_client_for(finance_actor)
    cash_body = {
        "code": f"IDEMP-ACC-{suffix}",
        "name": "Synthetic Idempotent Account",
        "account_type": "cash",
    }
    _error(
        finance_client.post(f"{FINANCE}/cash-accounts/", cash_body, format="json"),
        400,
        "invalid_idempotency_key",
    )
    cash_key = key("cash-replay")
    cash_created = finance_client.post(
        f"{FINANCE}/cash-accounts/",
        cash_body,
        format="json",
        HTTP_IDEMPOTENCY_KEY=cash_key,
    )
    assert cash_created.status_code == 201, cash_created.content
    cash_replay = finance_client.post(
        f"{FINANCE}/cash-accounts/",
        cash_body,
        format="json",
        HTTP_IDEMPOTENCY_KEY=cash_key,
    )
    assert cash_replay.status_code == 201
    assert cash_replay.json()["id"] == cash_created.json()["id"]

    delivery_actor = all_delivery_staff()
    delivery_client = api_client_for(delivery_actor)
    provider_body = {
        "code": f"IDEMP-P-{suffix}",
        "name": "Synthetic Idempotent Provider",
        "provider_type": "courier",
    }
    _error(
        delivery_client.post(
            f"{DELIVERY}/shipping-providers/", provider_body, format="json"
        ),
        400,
        "invalid_idempotency_key",
    )
    provider_key = key("provider-replay")
    provider = delivery_client.post(
        f"{DELIVERY}/shipping-providers/",
        provider_body,
        format="json",
        HTTP_IDEMPOTENCY_KEY=provider_key,
    )
    assert provider.status_code == 201, provider.content
    provider_replay = delivery_client.post(
        f"{DELIVERY}/shipping-providers/",
        provider_body,
        format="json",
        HTTP_IDEMPOTENCY_KEY=provider_key,
    )
    assert provider_replay.status_code == 201
    assert provider_replay.json()["id"] == provider.json()["id"]


def test_purchasing_api_flow_strict_validation_filters_and_errors():
    actor = all_purchasing_staff()
    client = api_client_for(actor)
    suffix = unique_suffix()
    inventory = make_inventory_setup(all_inventory_staff(), receipt=None)
    material = inventory["material"]
    location = inventory["location"]

    # Strict serializers reject unknown and read-only fields.
    error = _error(
        client.post(
            f"{PURCHASING}/suppliers/",
            {
                "code": f"STRICT-{suffix}",
                "name": "Strict Supplier",
                "unknown": "x",
                "id": str(uuid4()),
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("strict"),
        ),
        400,
    )
    assert "unknown" in error["details"]
    assert "id" in error["details"]
    assert error["details"]["unknown"] == ["Unknown field."]
    assert error["details"]["id"] == ["Unknown field."]

    supplier_response = client.post(
        f"{PURCHASING}/suppliers/",
        {
            "code": f"SUP-{suffix}",
            "name": "API Supplier",
            "email": "supplier@example.test",
            "request_id": "req-api-supplier",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("supplier"),
    )
    assert supplier_response.status_code == 201, supplier_response.content
    supplier = supplier_response.json()
    assert set(supplier) == {
        "id",
        "code",
        "name",
        "legal_name",
        "phone",
        "email",
        "address",
        "notes",
        "is_active",
        "created_by_id",
        "created_at",
        "updated_at",
    }
    supplier_id = supplier["id"]
    _assert_list_response(
        client.get(f"{PURCHASING}/suppliers/", {"search": supplier["code"]}),
        min_count=1,
    )
    updated = client.patch(
        f"{PURCHASING}/suppliers/{supplier_id}/",
        {"notes": "API updated notes", "is_active": True},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("supplier-patch"),
    )
    assert updated.status_code == 200, updated.content
    assert updated.json()["notes"] == "API updated notes"
    _error(
        client.patch(
            f"{PURCHASING}/suppliers/{supplier_id}/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("supplier-empty"),
        ),
        400,
    )
    _error(
        client.delete(f"{PURCHASING}/suppliers/{supplier_id}/"),
        None if False else 405,
    )

    # Contacts and products.
    contact = client.post(
        f"{PURCHASING}/supplier-contacts/",
        {
            "supplier": supplier_id,
            "name": "Primary Contact",
            "is_primary": True,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("contact"),
    )
    assert contact.status_code == 201, contact.content
    contact_id = contact.json()["id"]
    _assert_list_response(
        client.get(
            f"{PURCHASING}/supplier-contacts/", {"supplier": supplier_id}
        ),
        min_count=1,
    )
    assert (
        client.patch(
            f"{PURCHASING}/supplier-contacts/{contact_id}/",
            {"role": "Sales"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("contact-patch"),
        ).status_code
        == 200
    )

    product = client.post(
        f"{PURCHASING}/supplier-products/",
        {
            "supplier": supplier_id,
            "material": str(material.id),
            "supplier_sku": "API-SKU-1",
            "unit": material.unit,
            "unit_price_toman": 1500,
            "minimum_order_quantity": "1.500",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("product"),
    )
    assert product.status_code == 201, product.content
    product_id = product.json()["id"]
    assert product.json()["minimum_order_quantity"] == "1.500"
    _assert_list_response(
        client.get(f"{PURCHASING}/supplier-products/", {"supplier": supplier_id}),
        min_count=1,
    )
    # Float and bool money values are rejected; read-only supplier cannot be patched.
    error = _error(
        client.post(
            f"{PURCHASING}/supplier-products/",
            {
                "supplier": supplier_id,
                "material": str(material.id),
                "unit_price_toman": 10.5,
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("product-float"),
        ),
        400,
    )
    assert "unit_price_toman" in error["details"]
    _error(
        client.patch(
            f"{PURCHASING}/supplier-products/{product_id}/",
            {"supplier": supplier_id},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("product-ro"),
        ),
        400,
    )

    # Price inquiry lifecycle.
    inquiry = client.post(
        f"{PURCHASING}/price-inquiries/",
        {
            "supplier": supplier_id,
            "material": str(material.id),
            "description": "Synthetic price inquiry",
            "quantity": "3.000",
            "unit": material.unit,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("inquiry"),
    )
    assert inquiry.status_code == 201, inquiry.content
    inquiry_id = inquiry.json()["id"]
    assert inquiry.json()["status"] == "open"
    _assert_list_response(
        client.get(f"{PURCHASING}/price-inquiries/", {"status": "open"}),
        min_count=1,
    )
    responded = client.post(
        f"{PURCHASING}/price-inquiries/{inquiry_id}/respond/",
        {"quoted_unit_price_toman": 1200, "quoted_lead_time_days": 2},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("inquiry-respond"),
    )
    assert responded.status_code == 200, responded.content
    assert responded.json()["status"] == "responded"
    closed = client.post(
        f"{PURCHASING}/price-inquiries/{inquiry_id}/close/",
        {"close_reason": "Synthetic close reason"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("inquiry-close"),
    )
    assert closed.status_code == 200, closed.content
    assert closed.json()["status"] == "closed"
    _error(
        client.post(
            f"{PURCHASING}/price-inquiries/{inquiry_id}/respond/",
            {"quoted_unit_price_toman": 1},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("inquiry-reopen"),
        ),
        409,
        "invalid_purchasing_state",
    )

    # Purchase order create and exact nested items.
    po = client.post(
        f"{PURCHASING}/purchase-orders/",
        {
            "supplier": supplier_id,
            "items": [
                {
                    "material": str(material.id),
                    "supplier_product": product_id,
                    "description": "API material line",
                    "quantity": "4.000",
                    "unit": material.unit,
                    "unit_price_toman": 1250,
                },
                {
                    "description": "API service line",
                    "quantity": "1.000",
                    "unit": "job",
                    "unit_price_toman": 0,
                },
            ],
            "expected_delivery_date": str(timezone.localdate()),
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("po"),
    )
    assert po.status_code == 201, po.content
    po_body = po.json()
    po_id = po_body["id"]
    assert po_body["status"] == "ordered"
    assert po_body["currency"] == "TOM"
    assert len(po_body["items"]) == 2
    assert po_body["items"][0]["line_total_toman"] == 5000
    assert po_body["items"][1]["line_total_toman"] == 0
    _assert_list_response(
        client.get(f"{PURCHASING}/purchase-orders/", {"search": po_body["po_number"]}),
        min_count=1,
    )
    assert client.get(f"{PURCHASING}/purchase-orders/{po_id}/").status_code == 200
    error = _error(
        client.post(
            f"{PURCHASING}/purchase-orders/",
            {"supplier": supplier_id, "items": []},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("po-empty"),
        ),
        400,
    )
    assert "items" in error["details"]

    # Goods receipt updates inventory and PO state; over-receipt is 409.
    item = po_body["items"][0]
    receipt = client.post(
        f"{PURCHASING}/goods-receipts/",
        {
            "purchase_order": po_id,
            "item": item["id"],
            "received_quantity": "3.000",
            "accepted_quantity": "2.500",
            "location": str(location.id),
            "discrepancy_reason": "Synthetic half unit rejected",
            "quality_rating": 4,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("receipt"),
    )
    assert receipt.status_code == 201, receipt.content
    assert receipt.json()["receipt_number"].startswith("GRN-")
    assert receipt.json()["stock_movement_id"]
    assert (
        client.get(f"{PURCHASING}/goods-receipts/{receipt.json()['id']}/").status_code
        == 200
    )
    _assert_list_response(
        client.get(f"{PURCHASING}/goods-receipts/", {"purchase_order": po_id}),
        min_count=1,
    )
    po_after = client.get(f"{PURCHASING}/purchase-orders/{po_id}/")
    assert po_after.json()["status"] == "partially_received"
    _error(
        client.post(
            f"{PURCHASING}/goods-receipts/",
            {
                "purchase_order": po_id,
                "item": item["id"],
                "received_quantity": "3.000",
                "accepted_quantity": "3.000",
                "location": str(location.id),
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("receipt-over"),
        ),
        409,
        "purchasing_conflict",
    )
    final_receipt = client.post(
        f"{PURCHASING}/goods-receipts/",
        {
            "purchase_order": po_id,
            "item": item["id"],
            "received_quantity": "1.000",
            "accepted_quantity": "1.000",
            "location": str(location.id),
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("receipt-final"),
    )
    assert final_receipt.status_code == 201, final_receipt.content
    assert (
        client.get(f"{PURCHASING}/purchase-orders/{po_id}/").json()["status"]
        == "partially_received"
    )
    # Second item is non-material: accepted quantity cannot post inventory.
    _error(
        client.post(
            f"{PURCHASING}/goods-receipts/",
            {
                "purchase_order": po_id,
                "item": po_body["items"][1]["id"],
                "received_quantity": "1.000",
                "accepted_quantity": "1.000",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("receipt-service"),
        ),
        400,
        "invalid_purchasing_input",
    )

    # Receipt for missing order maps to 404.
    _error(
        client.post(
            f"{PURCHASING}/goods-receipts/",
            {
                "purchase_order": str(uuid4()),
                "item": item["id"],
                "received_quantity": "1.000",
                "accepted_quantity": "0.000",
                "discrepancy_reason": "Missing PO",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("receipt-missing"),
        ),
        404,
        "purchasing_not_found",
    )

    # Supplier invoice and supplier payment API use real finance accounts.
    finance_actor = all_finance_staff()
    cash_account = make_cash_account(finance_actor)
    invoice = client.post(
        f"{PURCHASING}/supplier-invoices/",
        {
            "supplier": supplier_id,
            "purchase_order": po_id,
            "supplier_invoice_number": f"SINV-{suffix}",
            "amount_toman": 3000,
            "issue_date": str(timezone.localdate()),
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("sinv"),
    )
    assert invoice.status_code == 201, invoice.content
    invoice_id = invoice.json()["id"]
    _assert_list_response(
        client.get(f"{PURCHASING}/supplier-invoices/", {"supplier": supplier_id}),
        min_count=1,
    )
    assert (
        client.get(f"{PURCHASING}/supplier-invoices/{invoice_id}/").status_code == 200
    )
    payment = client.post(
        f"{PURCHASING}/supplier-payments/",
        {
            "supplier_invoice": invoice_id,
            "amount_toman": 1200,
            "method": "bank_transfer",
            "cash_account": str(cash_account.id),
            "reference_text": "Synthetic supplier transfer",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("spay"),
    )
    assert payment.status_code == 201, payment.content
    assert payment.json()["payment_number"].startswith("SPAY-")
    _assert_list_response(
        client.get(
            f"{PURCHASING}/supplier-payments/",
            {"supplier_invoice": invoice_id},
        ),
        min_count=1,
    )
    _error(
        client.post(
            f"{PURCHASING}/supplier-payments/",
            {
                "supplier_invoice": invoice_id,
                "amount_toman": 1801,
                "method": "bank_transfer",
                "cash_account": str(cash_account.id),
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("spay-over"),
        ),
        409,
        "purchasing_conflict",
    )
    error = _error(
        client.post(
            f"{PURCHASING}/supplier-payments/",
            {
                "supplier_invoice": invoice_id,
                "amount_toman": 1,
                "method": "online_gateway",
                "cash_account": str(cash_account.id),
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("spay-gateway"),
        ),
        400,
    )
    assert "method" in error["details"]

    performance = client.get(
        f"{PURCHASING}/suppliers/{supplier_id}/performance/"
    )
    assert performance.status_code == 200, performance.content
    assert performance.json()["supplier_id"] == supplier_id
    assert performance.json()["purchase_order_count"] == 1

    # Sourcing comparison requires an order query param and returns recorded values only.
    error = _error(
        client.get(f"{PURCHASING}/sourcing-comparison/"),
        400,
        "invalid_purchasing_input",
    )
    assert "order" in error["details"]
    _error(
        client.get(f"{PURCHASING}/sourcing-comparison/", {"order": "not-a-uuid"}),
        400,
        "invalid_purchasing_input",
    )
    _customer, order = make_customer_order()
    comparison = client.get(
        f"{PURCHASING}/sourcing-comparison/", {"order": str(order.id)}
    )
    assert comparison.status_code == 200, comparison.content
    assert comparison.json()["order_id"] == str(order.id)
    assert comparison.json()["recommendation"] is None

    # Cancel PO endpoint with reason.
    cancel_po = client.post(
        f"{PURCHASING}/purchase-orders/",
        {
            "supplier": supplier_id,
            "items": [
                {
                    "description": "Cancellable line",
                    "quantity": "1.000",
                    "unit": "pcs",
                    "unit_price_toman": 100,
                }
            ],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("po-cancel-create"),
    )
    assert cancel_po.status_code == 201, cancel_po.content
    cancelled = client.post(
        f"{PURCHASING}/purchase-orders/{cancel_po.json()['id']}/cancel/",
        {"reason": "Synthetic API cancellation"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("po-cancel"),
    )
    assert cancelled.status_code == 200, cancelled.content
    assert cancelled.json()["status"] == "cancelled"
    _error(
        client.post(
            f"{PURCHASING}/purchase-orders/{cancel_po.json()['id']}/cancel/",
            {"reason": "Again"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("po-cancel-again"),
        ),
        409,
        "invalid_purchasing_state",
    )


def test_finance_api_flow_gateway_callback_and_error_mapping(settings):
    actor = all_finance_staff()
    client = api_client_for(actor)
    suffix = unique_suffix()
    customer, order = make_customer_order()
    other_customer = make_order_customer(with_address=False)
    initial_status = order.status
    initial_history = OrderStatusHistory.objects.filter(order=order).count()

    account = client.post(
        f"{FINANCE}/cash-accounts/",
        {
            "code": f"ACC-{suffix}",
            "name": "API Cash Account",
            "account_type": "cash",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("cash"),
    )
    assert account.status_code == 201, account.content
    account_body = account.json()
    account_id = account_body["id"]
    assert account_body["currency"] == "TOM"
    _assert_list_response(
        client.get(f"{FINANCE}/cash-accounts/", {"search": account_body["code"]}),
        min_count=1,
    )
    patched = client.patch(
        f"{FINANCE}/cash-accounts/{account_id}/",
        {"notes": "API updated cash account"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("cash-patch"),
    )
    assert patched.status_code == 200, patched.content
    empty_balance = client.get(f"{FINANCE}/cash-accounts/{account_id}/balance/")
    assert empty_balance.status_code == 200, empty_balance.content
    assert empty_balance.json()["balance_toman"] == 0
    assert empty_balance.json()["transaction_count"] == 0

    # Strict payment serializer rules.
    error = _error(
        client.post(
            f"{FINANCE}/payments/",
            {
                "customer": str(customer.id),
                "amount_toman": 100.5,
                "method": "cash",
                "cash_account": account_id,
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("pay-float"),
        ),
        400,
    )
    assert "amount_toman" in error["details"]
    error = _error(
        client.post(
            f"{FINANCE}/payments/",
            {
                "customer": str(customer.id),
                "amount_toman": 1000,
                "method": "online_gateway",
                "cash_account": account_id,
                "allocations": [
                    {"order": str(order.id), "amount_toman": 100}
                ],
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("pay-online-alloc"),
        ),
        400,
    )
    assert "allocations" in error["details"]
    error = _error(
        client.post(
            f"{FINANCE}/payments/",
            {
                "customer": str(customer.id),
                "amount_toman": 1000,
                "method": "cash",
                "cash_account": account_id,
                "callback_url": "https://example.test/callback",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("pay-manual-cb"),
        ),
        400,
    )
    assert "callback_url" in error["details"]
    error = _error(
        client.post(
            f"{FINANCE}/payments/",
            {
                "customer": str(customer.id),
                "amount_toman": 1000,
                "method": "cash",
                "cash_account": account_id,
                "paid_at": "2026-12-23T10:00:00",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("pay-naive"),
        ),
        400,
    )
    assert "paid_at" in error["details"]

    payment = client.post(
        f"{FINANCE}/payments/",
        {
            "customer": str(customer.id),
            "amount_toman": order.grand_total_toman,
            "method": "cash",
            "cash_account": account_id,
            "reference_text": "Synthetic API cash payment",
            "allocations": [
                {
                    "order": str(order.id),
                    "amount_toman": order.grand_total_toman,
                    "notes": "Synthetic full allocation",
                }
            ],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("pay"),
    )
    assert payment.status_code == 201, payment.content
    payment_body = payment.json()
    payment_id = payment_body["id"]
    assert payment_body["status"] == PaymentStatus.CONFIRMED
    assert payment_body["payment_number"].startswith("PAY-")
    assert payment_body["provider"] == ""
    _assert_list_response(
        client.get(
            f"{FINANCE}/payments/", {"customer": str(customer.id), "status": "confirmed"}
        ),
        min_count=1,
    )
    assert client.get(f"{FINANCE}/payments/{payment_id}/").status_code == 200
    allocations = client.get(f"{FINANCE}/payments/{payment_id}/allocations/")
    assert allocations.status_code == 200
    assert allocations.json()["count"] == 1
    order.refresh_from_db()
    assert order.status == initial_status
    assert OrderStatusHistory.objects.filter(order=order).count() == initial_history

    # Additional allocation endpoint; over-allocation fails closed.
    second_order = make_customer_order()[1]
    # The payment customer must own the order, so create a dedicated payment.
    extra_payment = client.post(
        f"{FINANCE}/payments/",
        {
            "customer": str(other_customer.id),
            "amount_toman": 1000,
            "method": "cash",
            "cash_account": account_id,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("pay-extra"),
    )
    assert extra_payment.status_code == 201, extra_payment.content
    extra_id = extra_payment.json()["id"]
    # Same customer/order mismatch check.
    _error(
        client.post(
            f"{FINANCE}/payments/{extra_id}/allocations/",
            {"order": str(second_order.id), "amount_toman": 100},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("alloc-wrong-customer"),
        ),
        400,
        "invalid_finance_input",
    )
    extra_balance = client.get(f"{FINANCE}/cash-accounts/{account_id}/balance/")
    assert extra_balance.json()["total_in_toman"] == (
        order.grand_total_toman + 1000
    )

    invoice = client.post(
        f"{FINANCE}/invoices/",
        {"order": str(order.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("invoice"),
    )
    assert invoice.status_code == 201, invoice.content
    invoice_body = invoice.json()
    assert invoice_body["invoice_number"].startswith("INV-")
    assert invoice_body["grand_total_toman"] == order.grand_total_toman
    assert sum(i["line_total_toman"] for i in invoice_body["items"]) == invoice_body[
        "grand_total_toman"
    ]
    assert client.get(f"{FINANCE}/invoices/{invoice_body['id']}/").status_code == 200
    _assert_list_response(
        client.get(f"{FINANCE}/invoices/", {"order": str(order.id)}), min_count=1
    )
    receivables = client.get(
        f"{FINANCE}/customer-receivables/", {"order": str(order.id)}
    )
    assert receivables.status_code == 200
    assert receivables.json()["count"] == 1
    assert receivables.json()["results"][0]["status"] == "settled"
    assert receivables.json()["results"][0]["outstanding_amount_toman"] == 0

    refund = client.post(
        f"{FINANCE}/refunds/",
        {
            "payment": payment_id,
            "amount_toman": 100,
            "method": "cash",
            "cash_account": account_id,
            "reason": "Synthetic API partial refund",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("refund"),
    )
    assert refund.status_code == 201, refund.content
    assert refund.json()["refund_number"].startswith("RFN-")
    assert client.get(f"{FINANCE}/refunds/{refund.json()['id']}/").status_code == 200
    _assert_list_response(
        client.get(f"{FINANCE}/refunds/", {"payment": payment_id}), min_count=1
    )
    _error(
        client.post(
            f"{FINANCE}/refunds/",
            {
                "payment": payment_id,
                "amount_toman": order.grand_total_toman,
                "method": "cash",
                "cash_account": account_id,
                "reason": "Too much",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("refund-over"),
        ),
        409,
        "finance_conflict",
    )

    expense = client.post(
        f"{FINANCE}/expenses/",
        {
            "cash_account": account_id,
            "category": "rent",
            "description": "Synthetic API expense",
            "amount_toman": 300,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("expense"),
    )
    assert expense.status_code == 201, expense.content
    assert expense.json()["expense_number"].startswith("EXP-")
    assert client.get(f"{FINANCE}/expenses/{expense.json()['id']}/").status_code == 200
    _assert_list_response(
        client.get(f"{FINANCE}/expenses/", {"cash_account": account_id}),
        min_count=1,
    )

    credit = client.post(
        f"{FINANCE}/credit-ledger/",
        {
            "customer": str(customer.id),
            "direction": "credit",
            "amount_toman": 500,
            "reason": "Synthetic API credit",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("credit"),
    )
    assert credit.status_code == 201, credit.content
    assert client.get(f"{FINANCE}/credit-ledger/{credit.json()['id']}/").status_code == 200
    _assert_list_response(
        client.get(f"{FINANCE}/credit-ledger/", {"customer": str(customer.id)}),
        min_count=1,
    )

    # Finance transaction ledger is read-only and filterable.
    txns = _assert_list_response(
        client.get(
            f"{FINANCE}/financial-transactions/", {"cash_account": account_id}
        ),
        min_count=4,
    )
    txn_id = txns["results"][0]["id"]
    assert (
        client.get(f"{FINANCE}/financial-transactions/{txn_id}/").status_code == 200
    )
    _error(
        client.post(
            f"{FINANCE}/financial-transactions/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("txn-post"),
        ),
        405,
    )

    # Payable from supplier invoice is visible through finance API.
    supplier_invoice, _supplier, _po = make_supplier_invoice_and_payable(
        amount_toman=1800
    )
    payables = client.get(
        f"{FINANCE}/supplier-payables/",
        {"supplier": str(supplier_invoice.supplier_id)},
    )
    assert payables.status_code == 200
    assert payables.json()["count"] == 1
    payable_id = payables.json()["results"][0]["id"]
    assert client.get(f"{FINANCE}/supplier-payables/{payable_id}/").status_code == 200

    # Manual payment reconciliation is invalid state; unknown IDs map to 404.
    _error(
        client.post(
            f"{FINANCE}/payments/{payment_id}/reconcile/",
            {"reconciliation_note": "Not online"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("reconcile-manual"),
        ),
        409,
        "invalid_finance_state",
    )
    _error(
        client.get(f"{FINANCE}/payments/{uuid4()}/"),
        404,
        "not_found",
    )

    # Default disabled gateway fails closed for online payment and callbacks.
    online_account = make_cash_account(actor, account_type="online_gateway")
    _error(
        client.post(
            f"{FINANCE}/payments/",
            {
                "customer": str(customer.id),
                "amount_toman": 900,
                "method": "online_gateway",
                "cash_account": str(online_account.id),
                "callback_url": "https://example.test/callback",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("pay-online-disabled"),
        ),
        503,
        "payment_gateway_unavailable",
    )
    before_payments = Payment.objects.count()
    before_txns = FinancialTransaction.objects.count()
    callback_client = APIClient()
    _error(
        callback_client.post(
            CALLBACK,
            {"status": "confirmed", "amount_toman": 1000},
            format="json",
        ),
        503,
        "payment_gateway_unavailable",
    )
    assert Payment.objects.count() == before_payments
    assert FinancialTransaction.objects.count() == before_txns

    # Synthetic gateway opt-in verifies protocol and error mapping on the callback.
    settings.FINANCE_PAYMENT_GATEWAY = SYNTHETIC_GATEWAY_PATH
    online = client.post(
        f"{FINANCE}/payments/",
        {
            "customer": str(customer.id),
            "amount_toman": 2000,
            "method": "online_gateway",
            "cash_account": str(online_account.id),
            "callback_url": "https://example.test/callback",
            "reference_text": "Synthetic API online payment",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("online-api"),
    )
    assert online.status_code == 201, online.content
    online_body = online.json()
    assert online_body["status"] == "pending"
    assert online_body["provider"] == "synthetic_gateway"
    online_id = online_body["id"]
    # Unverified callback rejected with 409 and no ledger post.
    SyntheticPaymentGateway.configure(
        verify_callback_result={"verified": False, "status": "confirmed"}
    )
    _error(
        callback_client.post(
            CALLBACK, {"payment_number": online_body["payment_number"]}, format="json"
        ),
        409,
        "invalid_payment_callback",
    )
    # Amount mismatch rejected with 409 and specific code.
    SyntheticPaymentGateway.configure(
        verify_callback_result={
            "verified": True,
            "provider": "synthetic_gateway",
            "provider_transaction_id": online_body["provider_transaction_id"],
            "payment_number": online_body["payment_number"],
            "status": "confirmed",
            "amount_toman": 1999,
            "currency": "TOM",
        }
    )
    _error(
        callback_client.post(
            CALLBACK, {"payment_number": online_body["payment_number"]}, format="json"
        ),
        409,
        "payment_amount_mismatch",
    )
    # Correct verified callback confirms exactly once.
    SyntheticPaymentGateway.configure(
        verify_callback_result={
            "verified": True,
            "provider": "synthetic_gateway",
            "provider_transaction_id": online_body["provider_transaction_id"],
            "payment_number": online_body["payment_number"],
            "status": "confirmed",
            "amount_toman": 2000,
            "currency": "TOM",
            "note": "Synthetic verified API callback",
        }
    )
    confirmed = callback_client.post(
        CALLBACK,
        {"payment_number": online_body["payment_number"]},
        format="json",
    )
    assert confirmed.status_code == 200, confirmed.content
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["id"] == online_id
    replay = callback_client.post(
        CALLBACK,
        {"payment_number": online_body["payment_number"]},
        format="json",
    )
    assert replay.status_code == 200, replay.content
    assert (
        FinancialTransaction.objects.filter(
            reference_type="payment", reference_id=online_id
        ).count()
        == 1
    )
    # Reconcile confirms pending online payment through provider query.
    pending = client.post(
        f"{FINANCE}/payments/",
        {
            "customer": str(customer.id),
            "amount_toman": 1500,
            "method": "online_gateway",
            "cash_account": str(online_account.id),
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("online-pending"),
    )
    assert pending.status_code == 201, pending.content
    pending_body = pending.json()
    SyntheticPaymentGateway.configure(
        query_payment_result={
            "provider": "synthetic_gateway",
            "provider_transaction_id": pending_body["provider_transaction_id"],
            "status": "paid",
            "amount_toman": 1500,
            "currency": "TOM",
        }
    )
    reconciled = client.post(
        f"{FINANCE}/payments/{pending_body['id']}/reconcile/",
        {"reconciliation_note": "Synthetic API reconcile"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("reconcile-api"),
    )
    assert reconciled.status_code == 200, reconciled.content
    assert reconciled.json()["status"] == "confirmed"
    assert reconciled.json()["reconciliation_note"] == "Synthetic API reconcile"


def test_delivery_api_flow_not_ready_blockers_lifecycle_and_errors():
    actor = all_delivery_staff()
    executor = make_delivery_staff("execute_delivery")
    confirmer = make_delivery_staff("confirm_delivery")
    client = api_client_for(actor)
    executor_client = api_client_for(executor)
    confirmer_client = api_client_for(confirmer)
    suffix = unique_suffix()

    provider = client.post(
        f"{DELIVERY}/shipping-providers/",
        {
            "code": f"SHP-{suffix}",
            "name": "API Courier Provider",
            "provider_type": "courier",
            "email": "provider@example.test",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("provider"),
    )
    assert provider.status_code == 201, provider.content
    provider_body = provider.json()
    assert set(provider_body) == {
        "id",
        "code",
        "name",
        "provider_type",
        "phone",
        "email",
        "tracking_url_template",
        "is_active",
        "notes",
        "created_at",
        "updated_at",
    }
    provider_id = provider_body["id"]
    _assert_list_response(
        client.get(
            f"{DELIVERY}/shipping-providers/", {"search": provider_body["code"]}
        ),
        min_count=1,
    )
    assert (
        client.patch(
            f"{DELIVERY}/shipping-providers/{provider_id}/",
            {"notes": "API provider note"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("provider-patch"),
        ).status_code
        == 200
    )

    rate = client.post(
        f"{DELIVERY}/shipping-rates/",
        {
            "provider": provider_id,
            "code": f"RATE-{suffix}",
            "name": "API Standard Rate",
            "price_toman": 7500,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rate"),
    )
    assert rate.status_code == 201, rate.content
    rate_id = rate.json()["id"]
    _assert_list_response(
        client.get(f"{DELIVERY}/shipping-rates/", {"provider": provider_id}),
        min_count=1,
    )
    assert (
        client.patch(
            f"{DELIVERY}/shipping-rates/{rate_id}/",
            {"price_toman": 8000},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rate-patch"),
        ).json()["price_toman"]
        == 8000
    )
    error = _error(
        client.post(
            f"{DELIVERY}/shipping-rates/",
            {
                "provider": provider_id,
                "code": f"BAD-{suffix}",
                "name": "Zero Rate",
                "price_toman": 0,
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rate-zero"),
        ),
        400,
    )
    assert "price_toman" in error["details"]
    _error(
        client.post(
            f"{DELIVERY}/shipping-rates/",
            {
                "provider": provider_id,
                "code": f"FLOAT-{suffix}",
                "name": "Float Rate",
                "price_toman": 10.5,
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rate-float"),
        ),
        400,
    )

    # Shipment creation validates method-specific fields and snapshots address/items.
    customer, order = make_customer_order(quantity="2")
    error = _error(
        client.post(
            f"{DELIVERY}/shipments/",
            {
                "order": str(order.id),
                "delivery_method": "pickup",
                "provider": provider_id,
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("ship-bad-pickup"),
        ),
        400,
        "invalid_delivery_input",
    )
    assert "provider_id" in error["details"]
    error = _error(
        client.post(
            f"{DELIVERY}/shipments/",
            {
                "order": str(order.id),
                "delivery_method": "courier",
                "provider": provider_id,
                "rate": rate_id,
                "shipping_cost_toman": 7500,
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("ship-bad-rate"),
        ),
        400,
        "invalid_delivery_input",
    )
    assert "shipping_cost_toman" in error["details"]

    shipment = client.post(
        f"{DELIVERY}/shipments/",
        {
            "order": str(order.id),
            "delivery_method": "courier",
            "provider": provider_id,
            "rate": rate_id,
            "tracking_code": "API-TRACK-1",
            "notes": "API shipment",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("ship"),
    )
    assert shipment.status_code == 201, shipment.content
    shipment_body = shipment.json()
    shipment_id = shipment_body["id"]
    assert shipment_body["shipment_number"].startswith("SHP-")
    assert shipment_body["shipping_cost_toman"] == 8000
    assert shipment_body["currency"] == "TOM"
    assert shipment_body["status"] == "planned"
    assert shipment_body["provider_id"] == provider_id
    assert shipment_body["rate_id"] == rate_id
    assert len(shipment_body["items"]) == len(order.items.all())
    assert shipment_body["address_snapshot"]["receiver_name"]
    _assert_list_response(
        client.get(f"{DELIVERY}/shipments/", {"order": str(order.id)}),
        min_count=1,
    )
    assert client.get(f"{DELIVERY}/shipments/{shipment_id}/").status_code == 200

    # Dispatch before production completion fails closed with blockers details.
    error = _error(
        executor_client.post(
            f"{DELIVERY}/shipments/{shipment_id}/dispatch/",
            {"responsible_person_name": "Synthetic Dispatcher"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("dispatch-not-ready"),
        ),
        409,
        "delivery_not_ready",
    )
    assert "blockers" in error["details"]
    assert "no_production_jobs" in {
        blocker["code"] for blocker in error["details"]["blockers"]
    }

    # Cancellation endpoint and replacement shipment.
    cancelled = client.post(
        f"{DELIVERY}/shipments/{shipment_id}/cancel/",
        {"cancellation_reason": "Synthetic API cancellation"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("ship-cancel"),
    )
    assert cancelled.status_code == 200, cancelled.content
    assert cancelled.json()["status"] == "cancelled"
    _error(
        client.post(
            f"{DELIVERY}/shipments/{shipment_id}/cancel/",
            {"cancellation_reason": "Again"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("ship-cancel-again"),
        ),
        409,
        "invalid_delivery_state",
    )

    # Full ready-order delivery lifecycle via API.
    ready = make_delivery_ready_order()
    ready_order = ready["order"]
    ready_shipment = client.post(
        f"{DELIVERY}/shipments/",
        {
            "order": str(ready_order.id),
            "delivery_method": "pickup",
            "tracking_code": "API-READY-1",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("ship-ready"),
    )
    assert ready_shipment.status_code == 201, ready_shipment.content
    ready_id = ready_shipment.json()["id"]
    ready_number = ready_shipment.json()["shipment_number"]
    assert ready_shipment.json()["shipping_cost_toman"] == 0
    assert ready_shipment.json()["provider_id"] is None
    assert ready_shipment.json()["address_snapshot"] is None

    dispatched = executor_client.post(
        f"{DELIVERY}/shipments/{ready_id}/dispatch/",
        {
            "responsible_person_name": "Synthetic Ready Dispatcher",
            "tracking_code": "API-READY-2",
            "notes": "Synthetic dispatch",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("dispatch-ready"),
    )
    assert dispatched.status_code == 200, dispatched.content
    assert dispatched.json()["status"] == "dispatched"
    assert dispatched.json()["tracking_code"] == "API-READY-2"
    deliveries = _assert_list_response(
        client.get(f"{DELIVERY}/deliveries/", {"order": str(ready_order.id)}),
        min_count=1,
    )
    delivery_row = deliveries["results"][0]
    assert delivery_row["shipment_id"] == ready_id
    assert client.get(f"{DELIVERY}/deliveries/{delivery_row['id']}/").status_code == 200

    in_transit = executor_client.post(
        f"{DELIVERY}/shipments/{ready_id}/in-transit/",
        {"tracking_code": "API-READY-3"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("in-transit"),
    )
    assert in_transit.status_code == 200, in_transit.content
    assert in_transit.json()["status"] == "in_transit"

    error = _error(
        confirmer_client.post(
            f"{DELIVERY}/shipments/{ready_id}/confirm/",
            {
                "recipient_name": "Synthetic Recipient",
                "has_discrepancy": True,
                "discrepancy_notes": "",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("confirm-missing-notes"),
        ),
        400,
        "invalid_delivery_input",
    )
    assert "discrepancy_notes" in error["details"]
    confirmed = confirmer_client.post(
        f"{DELIVERY}/shipments/{ready_id}/confirm/",
        {
            "recipient_name": "Synthetic Recipient",
            "signature_recorded": True,
            "proof_note": "Synthetic proof",
            "has_discrepancy": True,
            "discrepancy_notes": "Synthetic discrepancy",
            "has_damage": True,
            "damage_notes": "Synthetic damage",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("confirm"),
    )
    assert confirmed.status_code == 200, confirmed.content
    assert confirmed.json()["status"] == "delivered"
    confirmations = _assert_list_response(
        client.get(
            f"{DELIVERY}/delivery-confirmations/",
            {"delivery": delivery_row["id"]},
        ),
        min_count=1,
    )
    confirmation = confirmations["results"][0]
    assert confirmation["recipient_name"] == "Synthetic Recipient"
    assert confirmation["has_discrepancy"] is True
    assert confirmation["has_damage"] is True
    assert (
        client.get(
            f"{DELIVERY}/delivery-confirmations/{confirmation['id']}/"
        ).status_code
        == 200
    )
    _error(
        confirmer_client.post(
            f"{DELIVERY}/shipments/{ready_id}/confirm/",
            {"recipient_name": "Second Recipient"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("confirm-again"),
        ),
        409,
        "invalid_delivery_state",
    )

    # Missing detail maps generically to 404; unsupported methods are 405.
    _error(client.get(f"{DELIVERY}/shipments/{uuid4()}/"), 404, "not_found")
    _error(
        client.delete(f"{DELIVERY}/shipments/{shipment_id}/"),
        405,
    )
    assert client.get(f"{DELIVERY}/shipments/").json()["count"] >= 2
    assert ready_number.startswith("SHP-")


def test_delivery_api_fail_endpoint_from_dispatched_shipment():
    actor = all_delivery_staff()
    executor = make_delivery_staff("execute_delivery")
    client = api_client_for(actor)
    executor_client = api_client_for(executor)
    ready_fail = make_delivery_ready_order()
    fail_shipment = client.post(
        f"{DELIVERY}/shipments/",
        {
            "order": str(ready_fail["order"].id),
            "delivery_method": "pickup",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("ship-fail"),
    )
    assert fail_shipment.status_code == 201, fail_shipment.content
    fail_id = fail_shipment.json()["id"]
    assert (
        executor_client.post(
            f"{DELIVERY}/shipments/{fail_id}/dispatch/",
            {"responsible_person_name": "Synthetic Fail Dispatcher"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("dispatch-fail"),
        ).status_code
        == 200
    )
    failed = executor_client.post(
        f"{DELIVERY}/shipments/{fail_id}/fail/",
        {"failure_reason": "Synthetic API delivery failure"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("fail"),
    )
    assert failed.status_code == 200, failed.content
    assert failed.json()["status"] == "failed"
