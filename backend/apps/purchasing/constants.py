"""Constants for the Sprint 7 Purchasing domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

CURRENCY_TOMAN = "TOM"
MAX_CODE_LENGTH = 64
MAX_NAME_LENGTH = 200
MAX_LEGAL_NAME_LENGTH = 255
MAX_PHONE_LENGTH = 32
MAX_EMAIL_LENGTH = 254
MAX_ADDRESS_LENGTH = 1000
MAX_DESCRIPTION_LENGTH = 4000
MAX_NOTES_LENGTH = 4000
MAX_REASON_LENGTH = 4000
MAX_REFERENCE_TEXT_LENGTH = 255
MAX_SUPPLIER_SKU_LENGTH = 128
MAX_SUPPLIER_INVOICE_NUMBER_LENGTH = 128
MAX_UNIT_LENGTH = 64
MAX_REQUEST_ID_LENGTH = 64
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MAX_IDEMPOTENCY_OPERATION_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_ID_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8

HASH_REGEX = r"^[0-9a-f]{64}$"
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)
INQUIRY_NUMBER_REGEX = r"^RFQ-[0-9A-F]{32}$"
PURCHASE_ORDER_NUMBER_REGEX = r"^PO-[0-9A-F]{32}$"
GOODS_RECEIPT_NUMBER_REGEX = r"^GRN-[0-9A-F]{32}$"
SUPPLIER_PAYMENT_NUMBER_REGEX = r"^SPAY-[0-9A-F]{32}$"
QUANTITY_MAX_DIGITS = 18
QUANTITY_DECIMAL_PLACES = 3

PURCHASING_PERMISSIONS = {
    "view": "purchasing.view_supplier",
    "manage_setup": "purchasing.manage_supplier_setup",
    "manage_inquiry": "purchasing.manage_priceinquiry",
    "manage_order": "purchasing.manage_purchaseorder",
    "receive_goods": "purchasing.receive_goods",
    "manage_supplier_invoice": "purchasing.manage_supplierinvoice",
    "record_supplier_payment": "purchasing.record_supplierpayment",
}

OPERATION_SUPPLIER_CREATE = "purchasing.supplier.create"
OPERATION_SUPPLIER_UPDATE = "purchasing.supplier.update"
OPERATION_CONTACT_CREATE = "purchasing.contact.create"
OPERATION_CONTACT_UPDATE = "purchasing.contact.update"
OPERATION_PRODUCT_CREATE = "purchasing.product.create"
OPERATION_PRODUCT_UPDATE = "purchasing.product.update"
OPERATION_INQUIRY_CREATE = "purchasing.inquiry.create"
OPERATION_INQUIRY_RESPOND = "purchasing.inquiry.respond"
OPERATION_INQUIRY_CLOSE = "purchasing.inquiry.close"
OPERATION_PO_CREATE = "purchasing.purchase_order.create"
OPERATION_PO_CANCEL = "purchasing.purchase_order.cancel"
OPERATION_RECEIPT_CREATE = "purchasing.goods_receipt.create"
OPERATION_SUPPLIER_INVOICE_CREATE = "purchasing.supplier_invoice.create"
OPERATION_SUPPLIER_PAYMENT_CREATE = "purchasing.supplier_payment.create"


class InquiryStatus(models.TextChoices):
    OPEN = "open", _("Open")
    RESPONDED = "responded", _("Responded")
    CLOSED = "closed", _("Closed")


class PurchaseOrderStatus(models.TextChoices):
    ORDERED = "ordered", _("Ordered")
    PARTIALLY_RECEIVED = "partially_received", _("Partially received")
    RECEIVED = "received", _("Received")
    CANCELLED = "cancelled", _("Cancelled")


class SupplierPaymentMethod(models.TextChoices):
    CASH = "cash", _("Cash")
    CARD_READER = "card_reader", _("Card reader")
    BANK_TRANSFER = "bank_transfer", _("Bank transfer")
    OTHER = "other", _("Other")


SUPPLIER_PAYMENT_METHODS = frozenset(
    {
        SupplierPaymentMethod.CASH,
        SupplierPaymentMethod.CARD_READER,
        SupplierPaymentMethod.BANK_TRANSFER,
        SupplierPaymentMethod.OTHER,
    }
)
CANCELLABLE_PO_STATUSES = frozenset(
    {
        PurchaseOrderStatus.ORDERED,
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
    }
)
