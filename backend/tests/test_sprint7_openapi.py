"""OpenAPI coverage for Sprint 7 Purchasing, Finance and Delivery routes."""

from __future__ import annotations

import pytest
import yaml

pytestmark = pytest.mark.django_db

PURCHASING_PREFIX = "/api/v1/purchasing/"
FINANCE_PREFIX = "/api/v1/finance/"
DELIVERY_PREFIX = "/api/v1/delivery/"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}

PURCHASING = "/api/v1/purchasing/admin"
FINANCE = "/api/v1/finance/admin"
DELIVERY = "/api/v1/delivery/admin"
CALLBACK = "/api/v1/finance/gateway/callback/"

PURCHASING_PATHS = {
    f"{PURCHASING}/suppliers/": {"get", "post"},
    f"{PURCHASING}/suppliers/{{id}}/": {"get", "patch"},
    f"{PURCHASING}/suppliers/{{id}}/performance/": {"get"},
    f"{PURCHASING}/supplier-contacts/": {"get", "post"},
    f"{PURCHASING}/supplier-contacts/{{id}}/": {"get", "patch"},
    f"{PURCHASING}/supplier-products/": {"get", "post"},
    f"{PURCHASING}/supplier-products/{{id}}/": {"get", "patch"},
    f"{PURCHASING}/price-inquiries/": {"get", "post"},
    f"{PURCHASING}/price-inquiries/{{id}}/": {"get"},
    f"{PURCHASING}/price-inquiries/{{id}}/respond/": {"post"},
    f"{PURCHASING}/price-inquiries/{{id}}/close/": {"post"},
    f"{PURCHASING}/purchase-orders/": {"get", "post"},
    f"{PURCHASING}/purchase-orders/{{id}}/": {"get"},
    f"{PURCHASING}/purchase-orders/{{id}}/cancel/": {"post"},
    f"{PURCHASING}/goods-receipts/": {"get", "post"},
    f"{PURCHASING}/goods-receipts/{{id}}/": {"get"},
    f"{PURCHASING}/supplier-invoices/": {"get", "post"},
    f"{PURCHASING}/supplier-invoices/{{id}}/": {"get"},
    f"{PURCHASING}/supplier-payments/": {"get", "post"},
    f"{PURCHASING}/supplier-payments/{{id}}/": {"get"},
    f"{PURCHASING}/sourcing-comparison/": {"get"},
}

FINANCE_PATHS = {
    f"{FINANCE}/cash-accounts/": {"get", "post"},
    f"{FINANCE}/cash-accounts/{{id}}/": {"get", "patch"},
    f"{FINANCE}/cash-accounts/{{id}}/balance/": {"get"},
    f"{FINANCE}/financial-transactions/": {"get"},
    f"{FINANCE}/financial-transactions/{{id}}/": {"get"},
    f"{FINANCE}/expenses/": {"get", "post"},
    f"{FINANCE}/expenses/{{id}}/": {"get"},
    f"{FINANCE}/payments/": {"get", "post"},
    f"{FINANCE}/payments/{{id}}/": {"get"},
    f"{FINANCE}/payments/{{id}}/allocations/": {"get", "post"},
    f"{FINANCE}/payments/{{id}}/reconcile/": {"post"},
    f"{FINANCE}/refunds/": {"get", "post"},
    f"{FINANCE}/refunds/{{id}}/": {"get"},
    f"{FINANCE}/invoices/": {"get", "post"},
    f"{FINANCE}/invoices/{{id}}/": {"get"},
    f"{FINANCE}/customer-receivables/": {"get"},
    f"{FINANCE}/customer-receivables/{{id}}/": {"get"},
    f"{FINANCE}/supplier-payables/": {"get"},
    f"{FINANCE}/supplier-payables/{{id}}/": {"get"},
    f"{FINANCE}/credit-ledger/": {"get", "post"},
    f"{FINANCE}/credit-ledger/{{id}}/": {"get"},
    CALLBACK: {"post"},
}

DELIVERY_PATHS = {
    f"{DELIVERY}/shipping-providers/": {"get", "post"},
    f"{DELIVERY}/shipping-providers/{{id}}/": {"get", "patch"},
    f"{DELIVERY}/shipping-rates/": {"get", "post"},
    f"{DELIVERY}/shipping-rates/{{id}}/": {"get", "patch"},
    f"{DELIVERY}/shipments/": {"get", "post"},
    f"{DELIVERY}/shipments/{{id}}/": {"get"},
    f"{DELIVERY}/shipments/{{id}}/cancel/": {"post"},
    f"{DELIVERY}/shipments/{{id}}/dispatch/": {"post"},
    f"{DELIVERY}/shipments/{{id}}/in-transit/": {"post"},
    f"{DELIVERY}/shipments/{{id}}/fail/": {"post"},
    f"{DELIVERY}/shipments/{{id}}/confirm/": {"post"},
    f"{DELIVERY}/deliveries/": {"get"},
    f"{DELIVERY}/deliveries/{{id}}/": {"get"},
    f"{DELIVERY}/delivery-confirmations/": {"get"},
    f"{DELIVERY}/delivery-confirmations/{{id}}/": {"get"},
}

REQUEST_FIELDS = {
    "SupplierCreateRequest": (
        {
            "request_id",
            "code",
            "name",
            "legal_name",
            "phone",
            "email",
            "address",
            "notes",
        },
        {"code", "name"},
    ),
    "PatchedSupplierUpdateRequest": (
        {
            "request_id",
            "name",
            "legal_name",
            "phone",
            "email",
            "address",
            "notes",
            "is_active",
        },
        set(),
    ),
    "SupplierContactCreateRequest": (
        {
            "request_id",
            "supplier",
            "name",
            "role",
            "phone",
            "email",
            "is_primary",
            "notes",
            "is_active",
        },
        {"supplier", "name"},
    ),
    "PatchedSupplierContactUpdateRequest": (
        {
            "request_id",
            "name",
            "role",
            "phone",
            "email",
            "is_primary",
            "notes",
            "is_active",
        },
        set(),
    ),
    "SupplierProductCreateRequest": (
        {
            "request_id",
            "supplier",
            "material",
            "product",
            "supplier_sku",
            "description",
            "unit",
            "unit_price_toman",
            "lead_time_days",
            "minimum_order_quantity",
            "notes",
            "is_active",
        },
        {"supplier"},
    ),
    "PatchedSupplierProductUpdateRequest": (
        {
            "request_id",
            "material",
            "product",
            "supplier_sku",
            "description",
            "unit",
            "unit_price_toman",
            "lead_time_days",
            "minimum_order_quantity",
            "notes",
            "is_active",
        },
        set(),
    ),
    "PriceInquiryCreateRequest": (
        {
            "request_id",
            "supplier",
            "material",
            "product",
            "description",
            "quantity",
            "unit",
        },
        {"supplier", "description", "quantity", "unit"},
    ),
    "RespondPriceInquiryRequest": (
        {
            "request_id",
            "quoted_unit_price_toman",
            "quoted_lead_time_days",
            "valid_until",
            "response_notes",
        },
        {"quoted_unit_price_toman"},
    ),
    "ClosePriceInquiryRequest": (
        {"request_id", "close_reason"},
        {"close_reason"},
    ),
    "PurchaseOrderCreateRequest": (
        {
            "request_id",
            "supplier",
            "order",
            "expected_delivery_date",
            "notes",
            "items",
        },
        {"supplier", "items"},
    ),
    "PurchaseOrderItemInputRequest": (
        {
            "material",
            "supplier_product",
            "description",
            "quantity",
            "unit",
            "unit_price_toman",
        },
        {"description", "quantity", "unit", "unit_price_toman"},
    ),
    "CancelPurchaseOrderRequest": (
        {"request_id", "reason"},
        {"reason"},
    ),
    "GoodsReceiptCreateRequest": (
        {
            "request_id",
            "purchase_order",
            "item",
            "received_quantity",
            "accepted_quantity",
            "location",
            "lot",
            "discrepancy_reason",
            "quality_rating",
            "quality_notes",
            "notes",
        },
        {"purchase_order", "item", "received_quantity", "accepted_quantity"},
    ),
    "SupplierInvoiceCreateRequest": (
        {
            "request_id",
            "supplier",
            "purchase_order",
            "supplier_invoice_number",
            "amount_toman",
            "issue_date",
            "due_date",
            "notes",
        },
        {
            "supplier",
            "purchase_order",
            "supplier_invoice_number",
            "amount_toman",
            "issue_date",
        },
    ),
    "SupplierPaymentCreateRequest": (
        {
            "request_id",
            "supplier_invoice",
            "amount_toman",
            "method",
            "cash_account",
            "reference_text",
            "paid_at",
            "notes",
        },
        {"supplier_invoice", "amount_toman", "method", "cash_account"},
    ),
    "CashAccountCreateRequest": (
        {"request_id", "code", "name", "account_type", "notes"},
        {"code", "name", "account_type"},
    ),
    "PatchedCashAccountUpdateRequest": (
        {"request_id", "name", "account_type", "is_active", "notes"},
        set(),
    ),
    "PaymentCreateRequest": (
        {
            "request_id",
            "customer",
            "amount_toman",
            "method",
            "cash_account",
            "reference_text",
            "callback_url",
            "paid_at",
            "allocations",
        },
        {"customer", "amount_toman", "method", "cash_account"},
    ),
    "PaymentAllocationInputRequest": (
        {"order", "amount_toman", "notes"},
        {"order", "amount_toman"},
    ),
    "AllocationCreateRequest": (
        {"request_id", "order", "amount_toman", "notes"},
        {"order", "amount_toman"},
    ),
    "ReconcileCreateRequest": (
        {"request_id", "reconciliation_note"},
        set(),
    ),
    "RefundCreateRequest": (
        {
            "request_id",
            "payment",
            "amount_toman",
            "method",
            "cash_account",
            "reason",
            "refunded_at",
        },
        {"payment", "amount_toman", "method", "cash_account", "reason"},
    ),
    "InvoiceCreateRequest": (
        {"request_id", "order"},
        {"order"},
    ),
    "ExpenseCreateRequest": (
        {
            "request_id",
            "cash_account",
            "category",
            "description",
            "amount_toman",
            "incurred_at",
            "reference_text",
        },
        {"cash_account", "category", "description", "amount_toman"},
    ),
    "CreditLedgerCreateRequest": (
        {
            "request_id",
            "customer",
            "direction",
            "amount_toman",
            "reason",
            "reference_text",
        },
        {"customer", "direction", "amount_toman", "reason"},
    ),
    "ShippingProviderCreateRequest": (
        {
            "request_id",
            "code",
            "name",
            "provider_type",
            "phone",
            "email",
            "tracking_url_template",
            "notes",
        },
        {"code", "name", "provider_type"},
    ),
    "PatchedShippingProviderUpdateRequest": (
        {
            "request_id",
            "name",
            "provider_type",
            "phone",
            "email",
            "tracking_url_template",
            "is_active",
            "notes",
        },
        set(),
    ),
    "ShippingRateCreateRequest": (
        {
            "request_id",
            "provider",
            "code",
            "name",
            "price_toman",
            "notes",
        },
        {"provider", "code", "name", "price_toman"},
    ),
    "PatchedShippingRateUpdateRequest": (
        {"request_id", "name", "price_toman", "is_active", "notes"},
        set(),
    ),
    "ShipmentCreateRequest": (
        {
            "request_id",
            "order",
            "delivery_method",
            "provider",
            "rate",
            "shipping_cost_toman",
            "tracking_code",
            "notes",
        },
        {"order", "delivery_method"},
    ),
    "CancelShipmentRequest": (
        {"request_id", "cancellation_reason"},
        {"cancellation_reason"},
    ),
    "DispatchShipmentRequest": (
        {"request_id", "responsible_person_name", "tracking_code", "notes"},
        {"responsible_person_name"},
    ),
    "InTransitShipmentRequest": (
        {"request_id", "tracking_code"},
        set(),
    ),
    "FailShipmentRequest": (
        {"request_id", "failure_reason"},
        {"failure_reason"},
    ),
    "ConfirmShipmentRequest": (
        {
            "request_id",
            "recipient_name",
            "signature_recorded",
            "proof_note",
            "has_discrepancy",
            "discrepancy_notes",
            "has_damage",
            "damage_notes",
        },
        {"recipient_name"},
    ),
}

RESPONSE_FIELDS = {
    "Supplier": {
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
    },
    "SupplierContact": {
        "id",
        "supplier_id",
        "name",
        "role",
        "phone",
        "email",
        "is_primary",
        "notes",
        "is_active",
        "created_at",
        "updated_at",
    },
    "SupplierProduct": {
        "id",
        "supplier_id",
        "material_id",
        "product_id",
        "supplier_sku",
        "description",
        "unit",
        "unit_price_toman",
        "lead_time_days",
        "minimum_order_quantity",
        "is_active",
        "notes",
        "created_at",
        "updated_at",
    },
    "SupplierPriceInquiry": {
        "id",
        "inquiry_number",
        "supplier_id",
        "material_id",
        "product_id",
        "description",
        "quantity",
        "unit",
        "status",
        "requested_at",
        "responded_at",
        "closed_at",
        "quoted_unit_price_toman",
        "quoted_lead_time_days",
        "valid_until",
        "response_notes",
        "close_reason",
        "created_by_id",
        "request_id",
        "created_at",
        "updated_at",
    },
    "PurchaseOrder": {
        "id",
        "po_number",
        "supplier_id",
        "order_id",
        "status",
        "currency",
        "ordered_at",
        "expected_delivery_date",
        "cancelled_at",
        "cancelled_by_id",
        "cancellation_reason",
        "notes",
        "created_by_id",
        "request_id",
        "created_at",
        "updated_at",
        "items",
    },
    "PurchaseOrderItem": {
        "id",
        "purchase_order_id",
        "line_number",
        "material_id",
        "supplier_product_id",
        "description",
        "quantity",
        "unit",
        "unit_price_toman",
        "line_total_toman",
        "created_at",
        "updated_at",
    },
    "GoodsReceipt": {
        "id",
        "receipt_number",
        "purchase_order_id",
        "item_id",
        "received_quantity",
        "accepted_quantity",
        "discrepancy_reason",
        "location_id",
        "lot_id",
        "stock_movement_id",
        "quality_rating",
        "quality_notes",
        "received_by_id",
        "received_at",
        "notes",
        "request_id",
        "created_at",
        "updated_at",
    },
    "SupplierInvoice": {
        "id",
        "supplier_id",
        "purchase_order_id",
        "supplier_invoice_number",
        "amount_toman",
        "issue_date",
        "due_date",
        "notes",
        "recorded_by_id",
        "recorded_at",
        "request_id",
        "created_at",
        "updated_at",
    },
    "SupplierPayment": {
        "id",
        "payment_number",
        "supplier_id",
        "supplier_invoice_id",
        "amount_toman",
        "method",
        "cash_account_id",
        "reference_text",
        "paid_at",
        "notes",
        "created_by_id",
        "request_id",
        "created_at",
        "updated_at",
    },
    "SupplierPerformanceAvailability": {
        "has_purchase_orders",
        "has_receipts",
        "has_quality_ratings",
        "has_payments",
        "has_on_time_data",
    },
    "SupplierPerformance": {
        "supplier_id",
        "supplier_code",
        "supplier_name",
        "purchase_order_count",
        "goods_receipt_count",
        "discrepancy_receipt_count",
        "on_time_eligible_receipt_count",
        "on_time_receipt_count",
        "on_time_rate_available",
        "average_quality_rating",
        "quality_rating_count",
        "total_purchase_line_value_toman",
        "total_supplier_payments_toman",
        "availability",
    },
    "SourcingProductionJob": {
        "production_job_id",
        "status",
        "actual_cost_toman",
    },
    "SourcingProduction": {
        "available",
        "jobs",
        "recorded_total_toman",
    },
    "SourcingOutsourcingRecord": {
        "outsourced_production_id",
        "production_job_id",
        "status",
        "cost_toman",
    },
    "SourcingOutsourcing": {
        "available",
        "records",
        "recorded_total_toman",
    },
    "SourcingPurchaseOrder": {
        "purchase_order_id",
        "po_number",
        "status",
        "line_total_toman",
    },
    "SourcingPurchasing": {
        "available",
        "purchase_orders",
        "recorded_total_toman",
    },
    "SourcingComparison": {
        "order_id",
        "production",
        "outsourcing",
        "purchasing",
        "recommendation",
    },
    "CashAccount": {
        "id",
        "code",
        "name",
        "account_type",
        "currency",
        "is_active",
        "notes",
        "created_at",
        "updated_at",
    },
    "CashAccountBalance": {
        "cash_account_id",
        "code",
        "currency",
        "total_in_toman",
        "total_out_toman",
        "balance_toman",
        "transaction_count",
    },
    "FinancialTransaction": {
        "id",
        "txn_number",
        "cash_account_id",
        "direction",
        "category",
        "amount_toman",
        "occurred_at",
        "reference_type",
        "reference_id",
        "description",
        "created_by_id",
        "request_id",
        "created_at",
    },
    "Payment": {
        "id",
        "payment_number",
        "customer_id",
        "amount_toman",
        "method",
        "status",
        "cash_account_id",
        "provider",
        "provider_transaction_id",
        "reference_text",
        "paid_at",
        "confirmed_at",
        "confirmed_by_id",
        "failure_reason",
        "last_reconciled_at",
        "reconciliation_note",
        "request_id",
        "created_at",
        "updated_at",
    },
    "PaymentAllocation": {
        "id",
        "payment_id",
        "order_id",
        "amount_toman",
        "allocated_by_id",
        "allocated_at",
        "notes",
        "request_id",
        "created_at",
    },
    "Refund": {
        "id",
        "refund_number",
        "payment_id",
        "customer_id",
        "amount_toman",
        "method",
        "status",
        "cash_account_id",
        "reason",
        "provider_refund_reference",
        "refunded_at",
        "created_by_id",
        "request_id",
        "created_at",
    },
    "Invoice": {
        "id",
        "invoice_number",
        "order_id",
        "customer_id",
        "currency",
        "subtotal_toman",
        "adjustments_total_toman",
        "grand_total_toman",
        "issued_by_id",
        "issued_at",
        "request_id",
        "created_at",
        "items",
    },
    "InvoiceItem": {
        "id",
        "invoice_id",
        "line_number",
        "order_item_id",
        "description",
        "quantity",
        "line_total_toman",
        "created_at",
    },
    "CustomerReceivable": {
        "id",
        "invoice_id",
        "order_id",
        "customer_id",
        "original_amount_toman",
        "paid_amount_toman",
        "outstanding_amount_toman",
        "status",
        "created_at",
        "updated_at",
    },
    "SupplierPayable": {
        "id",
        "supplier_id",
        "supplier_name",
        "supplier_invoice_id",
        "supplier_invoice_number",
        "original_amount_toman",
        "paid_amount_toman",
        "outstanding_amount_toman",
        "status",
        "created_at",
        "updated_at",
    },
    "Expense": {
        "id",
        "expense_number",
        "cash_account_id",
        "category",
        "description",
        "amount_toman",
        "incurred_at",
        "reference_text",
        "created_by_id",
        "request_id",
        "created_at",
    },
    "CreditLedger": {
        "id",
        "customer_id",
        "direction",
        "amount_toman",
        "reason",
        "reference_text",
        "recorded_by_id",
        "recorded_at",
        "request_id",
        "created_at",
    },
    "ShippingProvider": {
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
    },
    "ShippingRate": {
        "id",
        "provider_id",
        "code",
        "name",
        "price_toman",
        "is_active",
        "notes",
        "created_at",
        "updated_at",
    },
    "Shipment": {
        "id",
        "shipment_number",
        "order_id",
        "delivery_method",
        "provider_id",
        "rate_id",
        "shipping_cost_toman",
        "currency",
        "status",
        "tracking_code",
        "failure_reason",
        "cancellation_reason",
        "dispatched_at",
        "delivered_at",
        "cancelled_at",
        "notes",
        "created_by_id",
        "request_id",
        "created_at",
        "updated_at",
        "items",
        "address_snapshot",
    },
    "ShipmentItem": {
        "id",
        "shipment_id",
        "order_item_id",
        "line_number",
        "description",
        "quantity",
        "created_at",
    },
    "DeliveryAddressSnapshot": {
        "id",
        "shipment_id",
        "receiver_name",
        "receiver_phone",
        "province",
        "city",
        "postal_code",
        "address_line",
        "created_at",
    },
    "Delivery": {
        "id",
        "shipment_id",
        "responsible_person_name",
        "tracking_code",
        "dispatched_at",
        "delivered_at",
        "notes",
        "dispatched_by_id",
        "request_id",
        "created_at",
        "updated_at",
    },
    "DeliveryConfirmation": {
        "id",
        "delivery_id",
        "recipient_name",
        "signature_recorded",
        "proof_note",
        "has_discrepancy",
        "discrepancy_notes",
        "has_damage",
        "damage_notes",
        "confirmed_by_id",
        "confirmed_at",
        "request_id",
        "created_at",
    },
}

ENUMS = {
    "InquiryStatusEnum": {"open", "responded", "closed"},
    "PurchaseOrderStatusEnum": {
        "ordered",
        "partially_received",
        "received",
        "cancelled",
    },
    "SupplierPaymentMethodEnum": {"cash", "card_reader", "bank_transfer", "other"},
    "CashAccountTypeEnum": {"cash", "card_reader", "bank", "online_gateway"},
    "TransactionDirectionEnum": {"in", "out"},
    "TransactionCategoryEnum": {
        "customer_payment",
        "refund",
        "expense",
        "supplier_payment",
    },
    "PaymentMethodEnum": {
        "cash",
        "card_reader",
        "bank_transfer",
        "online_gateway",
    },
    "PaymentStatusEnum": {"pending", "confirmed", "failed", "cancelled"},
    "ReceivableStatusEnum": {"open", "partial", "settled"},
    "PayableStatusEnum": {"open", "partial", "paid"},
    "RefundStatusEnum": {"recorded"},
    "CreditDirectionEnum": {"credit", "debit"},
    "ShippingProviderTypeEnum": {"courier", "freight", "postal", "other"},
    "DeliveryMethodEnum": {"pickup", "courier", "freight"},
    "ShipmentStatusEnum": {
        "planned",
        "dispatched",
        "in_transit",
        "delivered",
        "failed",
        "cancelled",
    },
}


def test_sprint7_openapi_paths_methods_tags_headers_and_schemas(api_client):
    response = api_client.get("/api/v1/schema/")
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    assert schema["openapi"].startswith("3.0")
    paths = schema["paths"]

    purchasing_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(PURCHASING_PREFIX)
    }
    finance_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(FINANCE_PREFIX)
    }
    delivery_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(DELIVERY_PREFIX)
    }
    assert set(purchasing_paths) == set(PURCHASING_PATHS)
    assert set(finance_paths) == set(FINANCE_PATHS)
    assert set(delivery_paths) == set(DELIVERY_PATHS)
    assert len(purchasing_paths) == 21
    assert len(finance_paths) == 22
    assert len(delivery_paths) == 15
    assert not any(
        token in path
        for path in (
            list(purchasing_paths) + list(finance_paths) + list(delivery_paths)
        )
        for token in (
            "public",
            "guest",
            "/customer/",
            "signed-url",
            "storage-key",
            "download",
        )
    )

    operation_count = 0
    idempotent_mutations = 0
    for expected, actual, tag in (
        (PURCHASING_PATHS, purchasing_paths, "Purchasing"),
        (FINANCE_PATHS, finance_paths, "Finance"),
        (DELIVERY_PATHS, delivery_paths, "Delivery"),
    ):
        for path, expected_methods in expected.items():
            operations = actual[path]
            actual_methods = {
                method for method in operations if method in HTTP_METHODS
            }
            assert actual_methods == expected_methods, path
            for method in actual_methods:
                operation = operations[method]
                assert operation.get("tags") == [tag], (path, method)
                operation_count += 1

                parameters = operation.get("parameters", [])
                idempotency = [
                    parameter
                    for parameter in parameters
                    if parameter.get("in") == "header"
                    and parameter.get("name") == "Idempotency-Key"
                ]
                if path == CALLBACK:
                    assert method == "post"
                    assert idempotency == []
                    assert operation.get("requestBody") is None
                    assert operation.get("security") in (None, [])
                    assert operation["responses"]["200"]["content"][
                        "application/json"
                    ]["schema"] == {"$ref": "#/components/schemas/Payment"}
                elif method in {"post", "patch"}:
                    idempotent_mutations += 1
                    assert len(idempotency) == 1, (path, method)
                    assert idempotency[0]["required"] is True
                    assert idempotency[0]["schema"]["type"] == "string"
                    assert operation.get("security") == [
                        {"jwtAuth": []},
                        {"cookieAuth": []},
                    ]
                else:
                    assert idempotency == [], (path, method)
                    assert operation.get("security") == [
                        {"jwtAuth": []},
                        {"cookieAuth": []},
                    ]
                    assert method == "get"
    assert operation_count == 82
    assert idempotent_mutations == 33

    # Sourcing comparison requires the explicit order query parameter.
    sourcing_params = purchasing_paths[f"{PURCHASING}/sourcing-comparison/"][
        "get"
    ].get("parameters", [])
    order_param = [
        parameter
        for parameter in sourcing_params
        if parameter.get("in") == "query" and parameter.get("name") == "order"
    ]
    assert len(order_param) == 1
    assert order_param[0].get("required") is True

    # Representative exact response shapes.
    def _response(path, method, status="200"):
        return paths[path][method]["responses"][status]["content"][
            "application/json"
        ]["schema"]

    assert _response(f"{PURCHASING}/suppliers/", "get") == {
        "$ref": "#/components/schemas/PaginatedSupplierList"
    }
    assert _response(f"{PURCHASING}/suppliers/{{id}}/performance/", "get") == {
        "$ref": "#/components/schemas/SupplierPerformance"
    }
    assert _response(f"{PURCHASING}/purchase-orders/", "post", "201") == {
        "$ref": "#/components/schemas/PurchaseOrder"
    }
    assert _response(f"{PURCHASING}/sourcing-comparison/", "get") == {
        "$ref": "#/components/schemas/SourcingComparison"
    }
    assert _response(f"{FINANCE}/cash-accounts/{{id}}/balance/", "get") == {
        "$ref": "#/components/schemas/CashAccountBalance"
    }
    assert _response(f"{FINANCE}/payments/{{id}}/allocations/", "post", "201") == {
        "$ref": "#/components/schemas/PaymentAllocation"
    }
    assert _response(f"{FINANCE}/payments/{{id}}/reconcile/", "post", "200") == {
        "$ref": "#/components/schemas/Payment"
    }
    assert _response(f"{DELIVERY}/shipments/", "get") == {
        "$ref": "#/components/schemas/PaginatedShipmentList"
    }
    assert _response(f"{DELIVERY}/shipments/{{id}}/dispatch/", "post", "200") == {
        "$ref": "#/components/schemas/Shipment"
    }

    schemas = schema["components"]["schemas"]
    for name, (expected_fields, required_fields) in REQUEST_FIELDS.items():
        properties = set(schemas[name]["properties"])
        assert properties == expected_fields, name
        assert set(schemas[name].get("required", [])) == required_fields, name
        assert not (
            {
                "id",
                "created_by",
                "created_by_id",
                "recorded_by",
                "recorded_by_id",
                "issued_by",
                "issued_by_id",
                "allocated_by",
                "allocated_by_id",
                "confirmed_by",
                "confirmed_by_id",
                "dispatched_by",
                "dispatched_by_id",
                "storage_key",
                "card_number",
                "cvv",
            }
            & properties
        ), name

    for name, expected_fields in RESPONSE_FIELDS.items():
        properties = set(schemas[name]["properties"])
        assert properties == expected_fields, name
        assert not (
            {
                "storage_key",
                "token_hash",
                "password",
                "password_hash",
                "secret",
                "card_number",
                "cvv",
                "internal_notes",
            }
            & properties
        ), name

    assert schemas["PurchaseOrder"]["properties"]["items"]["items"] == {
        "$ref": "#/components/schemas/PurchaseOrderItem"
    }
    assert schemas["Invoice"]["properties"]["items"]["items"] == {
        "$ref": "#/components/schemas/InvoiceItem"
    }
    assert schemas["Shipment"]["properties"]["items"]["items"] == {
        "$ref": "#/components/schemas/ShipmentItem"
    }
    assert schemas["Shipment"]["properties"]["address_snapshot"] == {
        "allOf": [{"$ref": "#/components/schemas/DeliveryAddressSnapshot"}],
        "nullable": True,
        "readOnly": True,
    }
    assert schemas["SupplierPerformance"]["properties"]["availability"] == {
        "allOf": [
            {"$ref": "#/components/schemas/SupplierPerformanceAvailability"}
        ],
        "readOnly": True,
    }
    for name in ENUMS:
        assert set(schemas[name]["enum"]) == ENUMS[name], name

    # No secrets, card data or private storage internals leak through schemas.
    serialized = yaml.safe_dump(schema)
    for forbidden in (
        "card_number",
        "cvv",
        "PRIVATE_MEDIA_ROOT",
        "HMAC_SECRET",
        "payment_gateway_secret",
        "gateway_api_key",
    ):
        assert forbidden not in serialized, forbidden
    for name in RESPONSE_FIELDS:
        properties = set(schemas[name]["properties"])
        assert not (
            {
                "password",
                "password_hash",
                "secret",
                "card_number",
                "cvv",
            }
            & properties
        ), name
