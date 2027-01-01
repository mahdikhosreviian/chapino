"""Transactional services for the Sprint 7 Purchasing domain.

All writes are synchronous, permission-checked, idempotent (append-only
idempotency records keyed by actor/operation/key/payload) and audit-logged in
the same transaction. Goods receipts post inventory stock movements atomically;
supplier invoices create finance payables and supplier payments post outbound
finance transactions atomically.
"""

from __future__ import annotations

import re
import uuid
from decimal import Decimal
from decimal import InvalidOperation as DecimalInvalidOperation

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone as django_timezone

from apps.common.domain import (
    BIGINT_MAX,
    actor_scope,
    audit,
    clean_bool,
    clean_code,
    clean_date,
    clean_datetime,
    clean_int,
    clean_money,
    clean_quantity,
    clean_request_id,
    clean_text,
    get_or_not_found,
    hash_payload,
    iso,
    require_permission,
    require_staff,
    run_idempotent,
    validate_idempotency_key,
)
from apps.common.models import BaseModel

from .constants import (
    CANCELLABLE_PO_STATUSES,
    CURRENCY_TOMAN,
    MAX_ADDRESS_LENGTH,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_EMAIL_LENGTH,
    MAX_LEGAL_NAME_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_PHONE_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REFERENCE_TEXT_LENGTH,
    MAX_SUPPLIER_INVOICE_NUMBER_LENGTH,
    MAX_SUPPLIER_SKU_LENGTH,
    MAX_UNIT_LENGTH,
    OPERATION_CONTACT_CREATE,
    OPERATION_CONTACT_UPDATE,
    OPERATION_INQUIRY_CLOSE,
    OPERATION_INQUIRY_CREATE,
    OPERATION_INQUIRY_RESPOND,
    OPERATION_PO_CANCEL,
    OPERATION_PO_CREATE,
    OPERATION_PRODUCT_CREATE,
    OPERATION_PRODUCT_UPDATE,
    OPERATION_RECEIPT_CREATE,
    OPERATION_SUPPLIER_CREATE,
    OPERATION_SUPPLIER_INVOICE_CREATE,
    OPERATION_SUPPLIER_PAYMENT_CREATE,
    OPERATION_SUPPLIER_UPDATE,
    PURCHASING_PERMISSIONS,
    QUANTITY_DECIMAL_PLACES,
    SUPPLIER_PAYMENT_METHODS,
    InquiryStatus,
    PurchaseOrderStatus,
)
from .errors import (
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidPurchasingInput,
    InvalidPurchasingState,
    PurchasingConflict,
    PurchasingError,
    PurchasingIntegrityError,
    PurchasingNotFound,
    PurchasingPermissionDenied,
)
from .locking import (
    acquire_transaction_lock,
    acquire_transaction_locks,
    database_now,
    idempotency_scope,
    inquiry_scope,
    purchase_order_item_scope,
    purchase_order_scope,
    supplier_invoice_scope,
    supplier_scope,
)
from .models import (
    GoodsReceipt,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchasingIdempotencyRecord,
    Supplier,
    SupplierContact,
    SupplierInvoice,
    SupplierPayment,
    SupplierPriceInquiry,
    SupplierProduct,
)

_ALLOWED_SUPPLIER_UPDATES = frozenset(
    {"name", "legal_name", "phone", "email", "address", "notes", "is_active"}
)
_ALLOWED_CONTACT_UPDATES = frozenset(
    {"name", "role", "phone", "email", "is_primary", "notes", "is_active"}
)
_ALLOWED_PRODUCT_UPDATES = frozenset(
    {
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
    }
)


def _new_number(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex.upper()}"


# --- Common helpers ----------------------------------------------------------


def _clean_request_id(value) -> str:
    return clean_request_id(value, InvalidPurchasingInput)


def _check_permission(actor, permission: str):
    return require_permission(actor, permission, PurchasingPermissionDenied)


def _check_staff(actor):
    return require_staff(actor, PurchasingPermissionDenied)


def _clean_text_value(value, field, *, max_length, required=True) -> str:
    return clean_text(
        value,
        field,
        max_length=max_length,
        required=required,
        error_cls=InvalidPurchasingInput,
    )


def _clean_code_value(value, field="code") -> str:
    return clean_code(value, field, error_cls=InvalidPurchasingInput, max_length=MAX_CODE_LENGTH)


def _clean_bool_value(value, field) -> bool:
    return clean_bool(value, field, error_cls=InvalidPurchasingInput)


def _clean_int_value(value, field, *, minimum=0, maximum=BIGINT_MAX, allow_none=False):
    return clean_int(
        value,
        field,
        minimum=minimum,
        maximum=maximum,
        allow_none=allow_none,
        error_cls=InvalidPurchasingInput,
    )


def _clean_money_value(value, field, *, allow_none=False, allow_zero=True):
    return clean_money(
        value,
        field,
        allow_none=allow_none,
        allow_zero=allow_zero,
        error_cls=InvalidPurchasingInput,
    )


def _clean_qty_value(value, field, *, allow_zero=False, allow_none=False):
    return clean_quantity(
        value,
        field,
        allow_zero=allow_zero,
        allow_none=allow_none,
        error_cls=InvalidPurchasingInput,
    )


def _clean_date_value(value, field) -> object:
    return clean_date(value, field, allow_none=False, error_cls=InvalidPurchasingInput)


def _clean_dt_value(value, field) -> object:
    return clean_datetime(value, field, allow_none=False, error_cls=InvalidPurchasingInput)


def _validate_key(key) -> str:
    try:
        return validate_idempotency_key(key, InvalidPurchasingInput)
    except InvalidPurchasingInput as exc:
        raise InvalidIdempotencyKey(str(exc)) from exc


def _run_idempotent(
    *, actor, operation, key, request_hash, result_type, model, handler, response_builder, request_id=""
):
    scope = actor_scope(actor)
    return run_idempotent(
        record_model=PurchasingIdempotencyRecord,
        lock_scope=idempotency_scope(scope, operation, key),
        acquire_lock=acquire_transaction_lock,
        actor=actor,
        actor_scope_value=scope,
        operation=operation,
        key=key,
        request_hash=request_hash,
        result_type=result_type,
        result_model=model,
        handler=handler,
        response_builder=response_builder,
        request_id=request_id,
        conflict_cls=IdempotencyConflict,
        integrity_cls=PurchasingIntegrityError,
    )


def _audit(*, action, entity_type, entity_id, actor, request_id, before=None, after=None, reason=""):
    return audit(
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor=actor,
        request_id=request_id,
        reason=reason,
        before=before,
        after=after,
    )


def _supplier_snapshot(obj: Supplier) -> dict:
    return {
        "id": str(obj.pk),
        "code": obj.code,
        "name": obj.name,
        "legal_name": obj.legal_name,
        "phone": obj.phone,
        "email": obj.email,
        "address": obj.address,
        "notes": obj.notes,
        "is_active": obj.is_active,
    }


def _contact_snapshot(obj: SupplierContact) -> dict:
    return {
        "id": str(obj.pk),
        "supplier_id": str(obj.supplier_id),
        "name": obj.name,
        "role": obj.role,
        "phone": obj.phone,
        "email": obj.email,
        "is_primary": obj.is_primary,
        "notes": obj.notes,
        "is_active": obj.is_active,
    }


def _product_snapshot(obj: SupplierProduct) -> dict:
    return {
        "id": str(obj.pk),
        "supplier_id": str(obj.supplier_id),
        "material_id": str(obj.material_id) if obj.material_id else None,
        "product_id": str(obj.product_id) if obj.product_id else None,
        "supplier_sku": obj.supplier_sku,
        "description": obj.description,
        "unit": obj.unit,
        "unit_price_toman": obj.unit_price_toman,
        "lead_time_days": obj.lead_time_days,
        "minimum_order_quantity": str(obj.minimum_order_quantity)
        if obj.minimum_order_quantity is not None
        else None,
        "is_active": obj.is_active,
        "notes": obj.notes,
    }


def _inquiry_snapshot(obj: SupplierPriceInquiry) -> dict:
    return {
        "id": str(obj.pk),
        "inquiry_number": obj.inquiry_number,
        "supplier_id": str(obj.supplier_id),
        "status": obj.status,
        "quantity": str(obj.quantity),
        "unit": obj.unit,
        "quoted_unit_price_toman": obj.quoted_unit_price_toman,
        "quoted_lead_time_days": obj.quoted_lead_time_days,
        "valid_until": iso(obj.valid_until),
        "close_reason": obj.close_reason,
    }


def _po_snapshot(obj: PurchaseOrder) -> dict:
    return {
        "id": str(obj.pk),
        "po_number": obj.po_number,
        "supplier_id": str(obj.supplier_id),
        "order_id": str(obj.order_id) if obj.order_id else None,
        "status": obj.status,
        "currency": obj.currency,
        "cancelled_at": iso(obj.cancelled_at),
        "cancellation_reason": obj.cancellation_reason,
    }


def _receipt_snapshot(obj: GoodsReceipt) -> dict:
    return {
        "id": str(obj.pk),
        "receipt_number": obj.receipt_number,
        "purchase_order_id": str(obj.purchase_order_id),
        "item_id": str(obj.item_id),
        "received_quantity": str(obj.received_quantity),
        "accepted_quantity": str(obj.accepted_quantity),
        "discrepancy_reason": obj.discrepancy_reason,
        "stock_movement_id": str(obj.stock_movement_id)
        if obj.stock_movement_id
        else None,
    }


def _invoice_snapshot(obj: SupplierInvoice) -> dict:
    return {
        "id": str(obj.pk),
        "supplier_id": str(obj.supplier_id),
        "purchase_order_id": str(obj.purchase_order_id),
        "supplier_invoice_number": obj.supplier_invoice_number,
        "amount_toman": obj.amount_toman,
        "issue_date": iso(obj.issue_date),
        "due_date": iso(obj.due_date),
    }


def _payment_snapshot(obj: SupplierPayment) -> dict:
    return {
        "id": str(obj.pk),
        "payment_number": obj.payment_number,
        "supplier_id": str(obj.supplier_id),
        "supplier_invoice_id": str(obj.supplier_invoice_id),
        "amount_toman": obj.amount_toman,
        "method": obj.method,
        "cash_account_id": str(obj.cash_account_id),
    }


# --- Supplier setup ----------------------------------------------------------


def create_supplier(
    *,
    actor,
    code,
    name,
    legal_name="",
    phone="",
    email="",
    address="",
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_code_value = _clean_code_value(code, "code")
    clean_name = _clean_text_value(name, "name", max_length=MAX_NAME_LENGTH)
    clean_legal = _clean_text_value(
        legal_name, "legal_name", max_length=MAX_LEGAL_NAME_LENGTH, required=False
    )
    clean_phone = _clean_text_value(
        phone, "phone", max_length=MAX_PHONE_LENGTH, required=False
    )
    clean_email = _clean_text_value(
        email, "email", max_length=MAX_EMAIL_LENGTH, required=False
    )
    clean_address = _clean_text_value(
        address, "address", max_length=MAX_ADDRESS_LENGTH, required=False
    )
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "code": clean_code_value,
            "name": clean_name,
            "legal_name": clean_legal,
            "phone": clean_phone,
            "email": clean_email,
            "address": clean_address,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(supplier_scope(clean_code_value))
        if Supplier.objects.filter(code=clean_code_value).exists():
            raise PurchasingConflict("A supplier with this code already exists.")
        supplier = Supplier.objects.create(
            code=clean_code_value,
            name=clean_name,
            legal_name=clean_legal,
            phone=clean_phone,
            email=clean_email,
            address=clean_address,
            notes=clean_notes,
            created_by=actor,
        )
        _audit(
            action="purchasing.supplier.created",
            entity_type="Supplier",
            entity_id=supplier.pk,
            actor=actor,
            request_id=request_id,
            after=_supplier_snapshot(supplier),
        )
        return supplier

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_SUPPLIER_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="Supplier",
        model=Supplier,
        handler=handler,
        response_builder=_supplier_snapshot,
        request_id=request_id,
    )


def update_supplier(
    *, actor, supplier_id, updates, idempotency_key, request_id=""
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidPurchasingInput("No updates were supplied.", field="updates")
    unknown = set(updates) - _ALLOWED_SUPPLIER_UPDATES
    if unknown:
        raise InvalidPurchasingInput(
            f"Unsupported supplier fields: {', '.join(sorted(unknown))}.",
            field="updates",
        )
    clean = {}
    if "name" in updates:
        clean["name"] = _clean_text_value(
            updates["name"], "name", max_length=MAX_NAME_LENGTH
        )
    if "legal_name" in updates:
        clean["legal_name"] = _clean_text_value(
            updates["legal_name"],
            "legal_name",
            max_length=MAX_LEGAL_NAME_LENGTH,
            required=False,
        )
    if "phone" in updates:
        clean["phone"] = _clean_text_value(
            updates["phone"], "phone", max_length=MAX_PHONE_LENGTH, required=False
        )
    if "email" in updates:
        clean["email"] = _clean_text_value(
            updates["email"], "email", max_length=MAX_EMAIL_LENGTH, required=False
        )
    if "address" in updates:
        clean["address"] = _clean_text_value(
            updates["address"], "address", max_length=MAX_ADDRESS_LENGTH, required=False
        )
    if "notes" in updates:
        clean["notes"] = _clean_text_value(
            updates["notes"], "notes", max_length=MAX_NOTES_LENGTH, required=False
        )
    if "is_active" in updates:
        clean["is_active"] = _clean_bool_value(updates["is_active"], "is_active")
    request_hash = hash_payload(
        {
            "supplier_id": str(supplier_id),
            "updates": clean,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(supplier_scope(supplier_id))
        supplier = get_or_not_found(
            Supplier, supplier_id, "supplier", PurchasingNotFound
        )
        before = _supplier_snapshot(supplier)
        for field_name, value in clean.items():
            setattr(supplier, field_name, value)
        supplier.save()
        _audit(
            action="purchasing.supplier.updated",
            entity_type="Supplier",
            entity_id=supplier.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_supplier_snapshot(supplier),
        )
        return supplier

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_SUPPLIER_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="Supplier",
        model=Supplier,
        handler=handler,
        response_builder=_supplier_snapshot,
        request_id=request_id,
    )


def create_supplier_contact(
    *,
    actor,
    supplier_id,
    name,
    role="",
    phone="",
    email="",
    is_primary=False,
    notes="",
    is_active=True,
    idempotency_key,
    request_id="",
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_name = _clean_text_value(name, "name", max_length=MAX_NAME_LENGTH)
    clean_role = _clean_text_value(
        role, "role", max_length=MAX_NAME_LENGTH, required=False
    )
    clean_phone = _clean_text_value(
        phone, "phone", max_length=MAX_PHONE_LENGTH, required=False
    )
    clean_email = _clean_text_value(
        email, "email", max_length=MAX_EMAIL_LENGTH, required=False
    )
    clean_primary = _clean_bool_value(is_primary, "is_primary")
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    clean_active = _clean_bool_value(is_active, "is_active")
    request_hash = hash_payload(
        {
            "supplier_id": str(supplier_id),
            "name": clean_name,
            "role": clean_role,
            "phone": clean_phone,
            "email": clean_email,
            "is_primary": clean_primary,
            "notes": clean_notes,
            "is_active": clean_active,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(supplier_scope(supplier_id))
        supplier = get_or_not_found(
            Supplier, supplier_id, "supplier", PurchasingNotFound
        )
        if not supplier.is_active:
            raise InvalidPurchasingState("The supplier is not active.")
        if clean_primary and clean_active:
            if SupplierContact.objects.filter(
                supplier=supplier, is_primary=True, is_active=True
            ).exists():
                raise PurchasingConflict(
                    "The supplier already has an active primary contact."
                )
        contact = SupplierContact.objects.create(
            supplier=supplier,
            name=clean_name,
            role=clean_role,
            phone=clean_phone,
            email=clean_email,
            is_primary=clean_primary,
            notes=clean_notes,
            is_active=clean_active,
        )
        _audit(
            action="purchasing.supplier_contact.created",
            entity_type="SupplierContact",
            entity_id=contact.pk,
            actor=actor,
            request_id=request_id,
            after=_contact_snapshot(contact),
        )
        return contact

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_CONTACT_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="SupplierContact",
        model=SupplierContact,
        handler=handler,
        response_builder=_contact_snapshot,
        request_id=request_id,
    )


def update_supplier_contact(
    *, actor, contact_id, updates, idempotency_key, request_id=""
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidPurchasingInput("No updates were supplied.", field="updates")
    unknown = set(updates) - _ALLOWED_CONTACT_UPDATES
    if unknown:
        raise InvalidPurchasingInput(
            f"Unsupported contact fields: {', '.join(sorted(unknown))}.",
            field="updates",
        )
    clean = {}
    if "name" in updates:
        clean["name"] = _clean_text_value(
            updates["name"], "name", max_length=MAX_NAME_LENGTH
        )
    if "role" in updates:
        clean["role"] = _clean_text_value(
            updates["role"], "role", max_length=MAX_NAME_LENGTH, required=False
        )
    if "phone" in updates:
        clean["phone"] = _clean_text_value(
            updates["phone"], "phone", max_length=MAX_PHONE_LENGTH, required=False
        )
    if "email" in updates:
        clean["email"] = _clean_text_value(
            updates["email"], "email", max_length=MAX_EMAIL_LENGTH, required=False
        )
    if "is_primary" in updates:
        clean["is_primary"] = _clean_bool_value(updates["is_primary"], "is_primary")
    if "notes" in updates:
        clean["notes"] = _clean_text_value(
            updates["notes"], "notes", max_length=MAX_NOTES_LENGTH, required=False
        )
    if "is_active" in updates:
        clean["is_active"] = _clean_bool_value(updates["is_active"], "is_active")
    request_hash = hash_payload(
        {
            "contact_id": str(contact_id),
            "updates": clean,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        contact = get_or_not_found(
            SupplierContact, contact_id, "supplier contact", PurchasingNotFound
        )
        acquire_transaction_lock(supplier_scope(contact.supplier_id))
        contact = SupplierContact.objects.select_related("supplier").get(pk=contact.pk)
        before = _contact_snapshot(contact)
        for field_name, value in clean.items():
            setattr(contact, field_name, value)
        if contact.is_primary and contact.is_active:
            if SupplierContact.objects.filter(
                supplier=contact.supplier,
                is_primary=True,
                is_active=True,
            ).exclude(pk=contact.pk).exists():
                raise PurchasingConflict(
                    "The supplier already has an active primary contact."
                )
        contact.save()
        _audit(
            action="purchasing.supplier_contact.updated",
            entity_type="SupplierContact",
            entity_id=contact.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_contact_snapshot(contact),
        )
        return contact

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_CONTACT_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="SupplierContact",
        model=SupplierContact,
        handler=handler,
        response_builder=_contact_snapshot,
        request_id=request_id,
    )


def _clean_product_fields(
    *,
    material_id,
    product_id,
    supplier_sku,
    description,
    unit,
    unit_price_toman,
    lead_time_days,
    minimum_order_quantity,
    notes,
    supplier_id,
):
    from apps.catalog.models import Product
    from apps.inventory.models import Material

    material = None
    product = None
    if material_id:
        material = get_or_not_found(
            Material, material_id, "material", PurchasingNotFound
        )
    if product_id:
        product = get_or_not_found(Product, product_id, "product", PurchasingNotFound)
    if material is None and product is None:
        raise InvalidPurchasingInput(
            "A supplier product must link a material or a catalog product.",
            field="material_id",
        )
    supplier = get_or_not_found(Supplier, supplier_id, "supplier", PurchasingNotFound)
    return {
        "supplier": supplier,
        "material": material,
        "product": product,
        "supplier_sku": _clean_text_value(
            supplier_sku,
            "supplier_sku",
            max_length=MAX_SUPPLIER_SKU_LENGTH,
            required=False,
        ),
        "description": _clean_text_value(
            description,
            "description",
            max_length=MAX_DESCRIPTION_LENGTH,
            required=False,
        ),
        "unit": _clean_text_value(
            unit, "unit", max_length=MAX_UNIT_LENGTH, required=False
        ),
        "unit_price_toman": _clean_money_value(
            unit_price_toman, "unit_price_toman", allow_none=True, allow_zero=True
        ),
        "lead_time_days": _clean_int_value(
            lead_time_days,
            "lead_time_days",
            minimum=0,
            maximum=2_147_483_647,
            allow_none=True,
        ),
        "minimum_order_quantity": _clean_qty_value(
            minimum_order_quantity,
            "minimum_order_quantity",
            allow_zero=False,
            allow_none=True,
        ),
        "notes": _clean_text_value(
            notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
        ),
    }


def create_supplier_product(
    *,
    actor,
    supplier_id,
    material_id=None,
    product_id=None,
    supplier_sku="",
    description="",
    unit="",
    unit_price_toman=None,
    lead_time_days=None,
    minimum_order_quantity=None,
    notes="",
    is_active=True,
    idempotency_key,
    request_id="",
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_active = _clean_bool_value(is_active, "is_active")
    fields = _clean_product_fields(
        material_id=material_id,
        product_id=product_id,
        supplier_sku=supplier_sku,
        description=description,
        unit=unit,
        unit_price_toman=unit_price_toman,
        lead_time_days=lead_time_days,
        minimum_order_quantity=minimum_order_quantity,
        notes=notes,
        supplier_id=supplier_id,
    )
    request_hash = hash_payload(
        {
            "supplier_id": str(supplier_id),
            "material_id": str(material_id) if material_id else None,
            "product_id": str(product_id) if product_id else None,
            "supplier_sku": fields["supplier_sku"],
            "description": fields["description"],
            "unit": fields["unit"],
            "unit_price_toman": fields["unit_price_toman"],
            "lead_time_days": fields["lead_time_days"],
            "minimum_order_quantity": str(fields["minimum_order_quantity"])
            if fields["minimum_order_quantity"] is not None
            else None,
            "notes": fields["notes"],
            "is_active": clean_active,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        supplier_id_value = fields["supplier"].pk
        acquire_transaction_lock(supplier_scope(supplier_id_value))
        supplier = get_or_not_found(
            Supplier, supplier_id_value, "supplier", PurchasingNotFound
        )
        if not supplier.is_active:
            raise InvalidPurchasingState("The supplier is not active.")
        supplier_product = SupplierProduct.objects.create(
            supplier=supplier,
            material=fields["material"],
            product=fields["product"],
            supplier_sku=fields["supplier_sku"],
            description=fields["description"],
            unit=fields["unit"],
            unit_price_toman=fields["unit_price_toman"],
            lead_time_days=fields["lead_time_days"],
            minimum_order_quantity=fields["minimum_order_quantity"],
            notes=fields["notes"],
            is_active=clean_active,
        )
        _audit(
            action="purchasing.supplier_product.created",
            entity_type="SupplierProduct",
            entity_id=supplier_product.pk,
            actor=actor,
            request_id=request_id,
            after=_product_snapshot(supplier_product),
        )
        return supplier_product

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_PRODUCT_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="SupplierProduct",
        model=SupplierProduct,
        handler=handler,
        response_builder=_product_snapshot,
        request_id=request_id,
    )


def update_supplier_product(
    *, actor, product_id, updates, idempotency_key, request_id=""
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidPurchasingInput("No updates were supplied.", field="updates")
    unknown = set(updates) - _ALLOWED_PRODUCT_UPDATES
    if unknown:
        raise InvalidPurchasingInput(
            f"Unsupported supplier product fields: {', '.join(sorted(unknown))}.",
            field="updates",
        )
    from apps.catalog.models import Product
    from apps.inventory.models import Material

    clean = {}
    computed_hash = {}
    if "material_id" in updates:
        material = None
        if updates["material_id"]:
            material = get_or_not_found(
                Material, updates["material_id"], "material", PurchasingNotFound
            )
        clean["material"] = material
        computed_hash["material_id"] = (
            str(updates["material_id"]) if updates["material_id"] else None
        )
    if "product_id" in updates:
        product = None
        if updates["product_id"]:
            product = get_or_not_found(
                Product, updates["product_id"], "product", PurchasingNotFound
            )
        clean["product"] = product
        computed_hash["product_id"] = (
            str(updates["product_id"]) if updates["product_id"] else None
        )
    if "supplier_sku" in updates:
        clean["supplier_sku"] = _clean_text_value(
            updates["supplier_sku"],
            "supplier_sku",
            max_length=MAX_SUPPLIER_SKU_LENGTH,
            required=False,
        )
        computed_hash["supplier_sku"] = clean["supplier_sku"]
    if "description" in updates:
        clean["description"] = _clean_text_value(
            updates["description"],
            "description",
            max_length=MAX_DESCRIPTION_LENGTH,
            required=False,
        )
        computed_hash["description"] = clean["description"]
    if "unit" in updates:
        clean["unit"] = _clean_text_value(
            updates["unit"], "unit", max_length=MAX_UNIT_LENGTH, required=False
        )
        computed_hash["unit"] = clean["unit"]
    if "unit_price_toman" in updates:
        clean["unit_price_toman"] = _clean_money_value(
            updates["unit_price_toman"],
            "unit_price_toman",
            allow_none=True,
            allow_zero=True,
        )
        computed_hash["unit_price_toman"] = clean["unit_price_toman"]
    if "lead_time_days" in updates:
        clean["lead_time_days"] = _clean_int_value(
            updates["lead_time_days"],
            "lead_time_days",
            minimum=0,
            maximum=2_147_483_647,
            allow_none=True,
        )
        computed_hash["lead_time_days"] = clean["lead_time_days"]
    if "minimum_order_quantity" in updates:
        clean["minimum_order_quantity"] = _clean_qty_value(
            updates["minimum_order_quantity"],
            "minimum_order_quantity",
            allow_zero=False,
            allow_none=True,
        )
        computed_hash["minimum_order_quantity"] = (
            str(clean["minimum_order_quantity"])
            if clean["minimum_order_quantity"] is not None
            else None
        )
    if "notes" in updates:
        clean["notes"] = _clean_text_value(
            updates["notes"], "notes", max_length=MAX_NOTES_LENGTH, required=False
        )
        computed_hash["notes"] = clean["notes"]
    if "is_active" in updates:
        clean["is_active"] = _clean_bool_value(updates["is_active"], "is_active")
        computed_hash["is_active"] = clean["is_active"]
    request_hash = hash_payload(
        {
            "product_id": str(product_id),
            "updates": computed_hash,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        supplier_product = get_or_not_found(
            SupplierProduct,
            product_id,
            "supplier product",
            PurchasingNotFound,
        )
        acquire_transaction_lock(supplier_scope(supplier_product.supplier_id))
        supplier_product = SupplierProduct.objects.select_related("supplier").get(
            pk=supplier_product.pk
        )
        before = _product_snapshot(supplier_product)
        for field_name, value in clean.items():
            setattr(supplier_product, field_name, value)
        if supplier_product.material is None and supplier_product.product is None:
            raise InvalidPurchasingInput(
                "A supplier product must link a material or a catalog product.",
                field="material",
            )
        supplier_product.save()
        _audit(
            action="purchasing.supplier_product.updated",
            entity_type="SupplierProduct",
            entity_id=supplier_product.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_product_snapshot(supplier_product),
        )
        return supplier_product

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_PRODUCT_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="SupplierProduct",
        model=SupplierProduct,
        handler=handler,
        response_builder=_product_snapshot,
        request_id=request_id,
    )


# --- Price inquiries ---------------------------------------------------------


def create_price_inquiry(
    *,
    actor,
    supplier_id,
    description,
    quantity,
    unit,
    material_id=None,
    product_id=None,
    idempotency_key,
    request_id="",
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_inquiry"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_description = _clean_text_value(
        description, "description", max_length=MAX_DESCRIPTION_LENGTH
    )
    clean_quantity = _clean_qty_value(quantity, "quantity")
    clean_unit = _clean_text_value(unit, "unit", max_length=MAX_UNIT_LENGTH)
    request_hash = hash_payload(
        {
            "supplier_id": str(supplier_id),
            "material_id": str(material_id) if material_id else None,
            "product_id": str(product_id) if product_id else None,
            "description": clean_description,
            "quantity": str(clean_quantity),
            "unit": clean_unit,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.catalog.models import Product
        from apps.inventory.models import Material

        acquire_transaction_lock(supplier_scope(supplier_id))
        supplier = get_or_not_found(
            Supplier, supplier_id, "supplier", PurchasingNotFound
        )
        if not supplier.is_active:
            raise InvalidPurchasingState("The supplier is not active.")
        material = None
        product = None
        if material_id:
            material = get_or_not_found(
                Material, material_id, "material", PurchasingNotFound
            )
        if product_id:
            product = get_or_not_found(
                Product, product_id, "product", PurchasingNotFound
            )
        inquiry = SupplierPriceInquiry.objects.create(
            inquiry_number=_new_number("RFQ-"),
            supplier=supplier,
            material=material,
            product=product,
            description=clean_description,
            quantity=clean_quantity,
            unit=clean_unit,
            requested_at=database_now(),
            created_by=actor,
            request_id=request_id,
        )
        _audit(
            action="purchasing.price_inquiry.created",
            entity_type="SupplierPriceInquiry",
            entity_id=inquiry.pk,
            actor=actor,
            request_id=request_id,
            after=_inquiry_snapshot(inquiry),
        )
        return inquiry

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_INQUIRY_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="SupplierPriceInquiry",
        model=SupplierPriceInquiry,
        handler=handler,
        response_builder=_inquiry_snapshot,
        request_id=request_id,
    )


def respond_price_inquiry(
    *,
    actor,
    inquiry_id,
    quoted_unit_price_toman,
    quoted_lead_time_days=None,
    valid_until=None,
    response_notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_inquiry"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_price = _clean_money_value(
        quoted_unit_price_toman, "quoted_unit_price_toman", allow_zero=True
    )
    clean_lead = _clean_int_value(
        quoted_lead_time_days,
        "quoted_lead_time_days",
        minimum=0,
        maximum=2_147_483_647,
        allow_none=True,
    )
    clean_valid_until = (
        _clean_date_value(valid_until, "valid_until") if valid_until is not None else None
    )
    clean_notes = _clean_text_value(
        response_notes, "response_notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "inquiry_id": str(inquiry_id),
            "quoted_unit_price_toman": clean_price,
            "quoted_lead_time_days": clean_lead,
            "valid_until": iso(clean_valid_until),
            "response_notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(inquiry_scope(inquiry_id))
        inquiry = get_or_not_found(
            SupplierPriceInquiry, inquiry_id, "price inquiry", PurchasingNotFound
        )
        if inquiry.status != InquiryStatus.OPEN:
            raise InvalidPurchasingState(
                "Only open price inquiries can receive a response."
            )
        before = _inquiry_snapshot(inquiry)
        inquiry.status = InquiryStatus.RESPONDED
        inquiry.responded_at = database_now()
        inquiry.quoted_unit_price_toman = clean_price
        inquiry.quoted_lead_time_days = clean_lead
        inquiry.valid_until = clean_valid_until
        inquiry.response_notes = clean_notes
        inquiry.save()
        _audit(
            action="purchasing.price_inquiry.responded",
            entity_type="SupplierPriceInquiry",
            entity_id=inquiry.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_inquiry_snapshot(inquiry),
        )
        return inquiry

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_INQUIRY_RESPOND,
        key=key,
        request_hash=request_hash,
        result_type="SupplierPriceInquiry",
        model=SupplierPriceInquiry,
        handler=handler,
        response_builder=_inquiry_snapshot,
        request_id=request_id,
    )


def close_price_inquiry(
    *, actor, inquiry_id, close_reason, idempotency_key, request_id=""
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_inquiry"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_reason = _clean_text_value(
        close_reason, "close_reason", max_length=MAX_REASON_LENGTH
    )
    request_hash = hash_payload(
        {
            "inquiry_id": str(inquiry_id),
            "close_reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(inquiry_scope(inquiry_id))
        inquiry = get_or_not_found(
            SupplierPriceInquiry, inquiry_id, "price inquiry", PurchasingNotFound
        )
        if inquiry.status != InquiryStatus.RESPONDED:
            raise InvalidPurchasingState(
                "Only responded price inquiries can be closed."
            )
        before = _inquiry_snapshot(inquiry)
        inquiry.status = InquiryStatus.CLOSED
        inquiry.closed_at = database_now()
        inquiry.close_reason = clean_reason
        inquiry.save()
        _audit(
            action="purchasing.price_inquiry.closed",
            entity_type="SupplierPriceInquiry",
            entity_id=inquiry.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            before=before,
            after=_inquiry_snapshot(inquiry),
        )
        return inquiry

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_INQUIRY_CLOSE,
        key=key,
        request_hash=request_hash,
        result_type="SupplierPriceInquiry",
        model=SupplierPriceInquiry,
        handler=handler,
        response_builder=_inquiry_snapshot,
        request_id=request_id,
    )


# --- Purchase orders ---------------------------------------------------------


def _calculate_line_total(quantity: Decimal, unit_price: int, index: int) -> int:
    product = quantity * Decimal(unit_price)
    if product != product.to_integral_value():
        raise InvalidPurchasingInput(
            f"Line {index}: quantity * unit_price must be a whole Toman amount.",
            field="items",
        )
    total = int(product)
    if total > BIGINT_MAX:
        raise InvalidPurchasingInput(
            f"Line {index}: line total is too large.", field="items"
        )
    return total


def create_purchase_order(
    *,
    actor,
    supplier_id,
    items,
    order_id=None,
    expected_delivery_date=None,
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_order"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(items, list) or not items:
        raise InvalidPurchasingInput(
            "A purchase order requires at least one item.", field="items"
        )
    clean_items = []
    for index, entry in enumerate(items, start=1):
        if not isinstance(entry, dict):
            raise InvalidPurchasingInput(
                f"Line {index}: item must be an object.", field="items"
            )
        material_id = entry.get("material_id")
        supplier_product_id = entry.get("supplier_product_id")
        description = _clean_text_value(
            entry.get("description"),
            "description",
            max_length=MAX_DESCRIPTION_LENGTH,
        )
        quantity = _clean_qty_value(entry.get("quantity"), "quantity")
        unit = _clean_text_value(entry.get("unit"), "unit", max_length=MAX_UNIT_LENGTH)
        unit_price = _clean_money_value(
            entry.get("unit_price_toman"), "unit_price_toman", allow_zero=True
        )
        line_total = _calculate_line_total(quantity, unit_price, index)
        clean_items.append(
            {
                "line_number": index,
                "material_id": str(material_id) if material_id else None,
                "supplier_product_id": (
                    str(supplier_product_id) if supplier_product_id else None
                ),
                "description": description,
                "quantity": quantity,
                "unit": unit,
                "unit_price_toman": unit_price,
                "line_total_toman": line_total,
            }
        )
    clean_expected = (
        _clean_date_value(expected_delivery_date, "expected_delivery_date")
        if expected_delivery_date is not None
        else None
    )
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "supplier_id": str(supplier_id),
            "order_id": str(order_id) if order_id else None,
            "expected_delivery_date": iso(clean_expected),
            "notes": clean_notes,
            "items": [
                {
                    "material_id": item["material_id"],
                    "supplier_product_id": item["supplier_product_id"],
                    "description": item["description"],
                    "quantity": str(item["quantity"]),
                    "unit": item["unit"],
                    "unit_price_toman": item["unit_price_toman"],
                }
                for item in clean_items
            ],
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.inventory.models import Material
        from apps.orders.models import Order

        acquire_transaction_lock(supplier_scope(supplier_id))
        supplier = get_or_not_found(
            Supplier, supplier_id, "supplier", PurchasingNotFound
        )
        if not supplier.is_active:
            raise InvalidPurchasingState("The supplier is not active.")
        order = None
        if order_id:
            order = get_or_not_found(Order, order_id, "order", PurchasingNotFound)
        resolved_items = []
        for entry in clean_items:
            material = None
            supplier_product = None
            if entry["material_id"]:
                material = get_or_not_found(
                    Material, entry["material_id"], "material", PurchasingNotFound
                )
            if entry["supplier_product_id"]:
                supplier_product = get_or_not_found(
                    SupplierProduct,
                    entry["supplier_product_id"],
                    "supplier product",
                    PurchasingNotFound,
                )
                if supplier_product.supplier_id != supplier.id:
                    raise InvalidPurchasingInput(
                        "The supplier product does not belong to this supplier.",
                        field="supplier_product_id",
                    )
                if not supplier_product.is_active:
                    raise InvalidPurchasingState(
                        "The selected supplier product is not active."
                    )
            resolved_items.append(
                {**entry, "material": material, "supplier_product": supplier_product}
            )
        po = PurchaseOrder.objects.create(
            po_number=_new_number("PO-"),
            supplier=supplier,
            order=order,
            expected_delivery_date=clean_expected,
            notes=clean_notes,
            ordered_at=database_now(),
            created_by=actor,
            request_id=request_id,
        )
        for entry in resolved_items:
            PurchaseOrderItem.objects.create(
                purchase_order=po,
                line_number=entry["line_number"],
                material=entry["material"],
                supplier_product=entry["supplier_product"],
                description=entry["description"],
                quantity=entry["quantity"],
                unit=entry["unit"],
                unit_price_toman=entry["unit_price_toman"],
                line_total_toman=entry["line_total_toman"],
            )
        _audit(
            action="purchasing.purchase_order.created",
            entity_type="PurchaseOrder",
            entity_id=po.pk,
            actor=actor,
            request_id=request_id,
            after=_po_snapshot(po),
        )
        return po

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_PO_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="PurchaseOrder",
        model=PurchaseOrder,
        handler=handler,
        response_builder=_po_snapshot,
        request_id=request_id,
    )


def cancel_purchase_order(
    *, actor, purchase_order_id, reason, idempotency_key, request_id=""
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_order"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_reason = _clean_text_value(
        reason, "reason", max_length=MAX_REASON_LENGTH
    )
    request_hash = hash_payload(
        {
            "purchase_order_id": str(purchase_order_id),
            "reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(purchase_order_scope(purchase_order_id))
        po = get_or_not_found(
            PurchaseOrder, purchase_order_id, "purchase order", PurchasingNotFound
        )
        if po.status not in CANCELLABLE_PO_STATUSES:
            raise InvalidPurchasingState(
                "Only ordered or partially received purchase orders can be cancelled."
            )
        if GoodsReceipt.objects.filter(
            purchase_order=po, accepted_quantity__gt=0
        ).exists():
            raise PurchasingConflict(
                "A purchase order with accepted goods receipts cannot be cancelled."
            )
        before = _po_snapshot(po)
        po.status = PurchaseOrderStatus.CANCELLED
        po.cancelled_at = database_now()
        po.cancelled_by = actor
        po.cancellation_reason = clean_reason
        po.save()
        _audit(
            action="purchasing.purchase_order.cancelled",
            entity_type="PurchaseOrder",
            entity_id=po.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            before=before,
            after=_po_snapshot(po),
        )
        return po

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_PO_CANCEL,
        key=key,
        request_hash=request_hash,
        result_type="PurchaseOrder",
        model=PurchaseOrder,
        handler=handler,
        response_builder=_po_snapshot,
        request_id=request_id,
    )


# --- Goods receipts ----------------------------------------------------------


def create_goods_receipt(
    *,
    actor,
    purchase_order_id,
    item_id,
    received_quantity,
    accepted_quantity,
    location_id=None,
    lot_id=None,
    discrepancy_reason="",
    quality_rating=None,
    quality_notes="",
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, PURCHASING_PERMISSIONS["receive_goods"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_received = _clean_qty_value(received_quantity, "received_quantity")
    clean_accepted = _clean_qty_value(
        accepted_quantity, "accepted_quantity", allow_zero=True
    )
    if clean_accepted > clean_received:
        raise InvalidPurchasingInput(
            "Accepted quantity cannot exceed received quantity.",
            field="accepted_quantity",
        )
    has_discrepancy = clean_accepted < clean_received
    clean_discrepancy = _clean_text_value(
        discrepancy_reason,
        "discrepancy_reason",
        max_length=MAX_REASON_LENGTH,
        required=has_discrepancy,
    )
    if not has_discrepancy and clean_discrepancy:
        raise InvalidPurchasingInput(
            "A discrepancy reason is not allowed when all goods are accepted.",
            field="discrepancy_reason",
        )
    clean_rating = _clean_int_value(
        quality_rating,
        "quality_rating",
        minimum=1,
        maximum=5,
        allow_none=True,
    )
    clean_quality_notes = _clean_text_value(
        quality_notes, "quality_notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "purchase_order_id": str(purchase_order_id),
            "item_id": str(item_id),
            "received_quantity": str(clean_received),
            "accepted_quantity": str(clean_accepted),
            "location_id": str(location_id) if location_id else None,
            "lot_id": str(lot_id) if lot_id else None,
            "discrepancy_reason": clean_discrepancy,
            "quality_rating": clean_rating,
            "quality_notes": clean_quality_notes,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.inventory.errors import InventoryError
        from apps.inventory import services as inventory_services

        acquire_transaction_locks(
            [
                purchase_order_scope(purchase_order_id),
                purchase_order_item_scope(item_id),
            ]
        )
        po = get_or_not_found(
            PurchaseOrder, purchase_order_id, "purchase order", PurchasingNotFound
        )
        item = get_or_not_found(
            PurchaseOrderItem, item_id, "purchase order item", PurchasingNotFound
        )
        if item.purchase_order_id != po.id:
            raise InvalidPurchasingInput(
                "The item does not belong to the selected purchase order.",
                field="item_id",
            )
        if po.status not in (
            PurchaseOrderStatus.ORDERED,
            PurchaseOrderStatus.PARTIALLY_RECEIVED,
        ):
            raise InvalidPurchasingState(
                "Goods cannot be received against this purchase order status."
            )
        accepted_so_far = (
            GoodsReceipt.objects.filter(item=item).aggregate(
                total=Sum("accepted_quantity")
            )["total"]
            or Decimal("0.000")
        )
        remaining = item.quantity - accepted_so_far
        if clean_received > remaining:
            raise PurchasingConflict(
                "Received quantity exceeds the remaining ordered quantity."
            )
        if clean_accepted > 0 and item.material_id is None:
            raise InvalidPurchasingInput(
                "Only material purchase order lines can accept inventory quantity.",
                field="accepted_quantity",
            )
        if clean_accepted > 0 and location_id is None:
            raise InvalidPurchasingInput(
                "A stock location is required to accept material quantity.",
                field="location_id",
            )
        if clean_accepted == 0 and (location_id or lot_id):
            raise InvalidPurchasingInput(
                "A location or lot is only valid when accepting material quantity.",
                field="location_id",
            )
        receipt_id = uuid.uuid4()
        movement = None
        if clean_accepted > 0:
            try:
                movement = inventory_services.post_purchase_receipt_movement(
                    actor=actor,
                    material_id=item.material_id,
                    location_id=location_id,
                    quantity=clean_accepted,
                    reason=clean_discrepancy
                    or f"Purchase receipt {po.po_number} line {item.line_number}",
                    reference_id=receipt_id,
                    lot_id=lot_id,
                    request_id=request_id,
                )
            except InventoryError as exc:
                raise InvalidPurchasingInput(
                    getattr(exc, "message", str(exc)),
                    field=getattr(exc, "field", None),
                ) from exc
        receipt = GoodsReceipt.objects.create(
            id=receipt_id,
            receipt_number=_new_number("GRN-"),
            purchase_order=po,
            item=item,
            received_quantity=clean_received,
            accepted_quantity=clean_accepted,
            discrepancy_reason=clean_discrepancy,
            location_id=location_id if clean_accepted > 0 else None,
            lot_id=lot_id if clean_accepted > 0 else None,
            stock_movement=movement,
            quality_rating=clean_rating,
            quality_notes=clean_quality_notes,
            received_by=actor,
            received_at=database_now(),
            notes=clean_notes,
            request_id=request_id,
        )
        _audit(
            action="purchasing.goods_receipt.created",
            entity_type="GoodsReceipt",
            entity_id=receipt.pk,
            actor=actor,
            request_id=request_id,
            after=_receipt_snapshot(receipt),
        )
        # Update PO receipt status from cumulative accepted quantities.
        items = list(PurchaseOrderItem.objects.filter(purchase_order=po))
        totals = dict(
            GoodsReceipt.objects.filter(purchase_order=po)
            .values("item_id")
            .annotate(total=Sum("accepted_quantity"))
            .values_list("item_id", "total")
        )
        fully_received = all(
            (totals.get(line.id) or Decimal("0.000")) >= line.quantity
            for line in items
        )
        any_received = any(
            (totals.get(line.id) or Decimal("0.000")) > 0 for line in items
        )
        new_status = (
            PurchaseOrderStatus.RECEIVED
            if fully_received
            else PurchaseOrderStatus.PARTIALLY_RECEIVED
            if any_received
            else po.status
        )
        if new_status != po.status:
            before_po = _po_snapshot(po)
            po.status = new_status
            po.save()
            _audit(
                action="purchasing.purchase_order.status_changed",
                entity_type="PurchaseOrder",
                entity_id=po.pk,
                actor=actor,
                request_id=request_id,
                before=before_po,
                after=_po_snapshot(po),
            )
        return receipt

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_RECEIPT_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="GoodsReceipt",
        model=GoodsReceipt,
        handler=handler,
        response_builder=_receipt_snapshot,
        request_id=request_id,
    )


# --- Supplier invoices and payments -----------------------------------------


def create_supplier_invoice(
    *,
    actor,
    supplier_id,
    purchase_order_id,
    supplier_invoice_number,
    amount_toman,
    issue_date,
    due_date=None,
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, PURCHASING_PERMISSIONS["manage_supplier_invoice"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_number = _clean_text_value(
        supplier_invoice_number,
        "supplier_invoice_number",
        max_length=MAX_SUPPLIER_INVOICE_NUMBER_LENGTH,
    )
    clean_amount = _clean_money_value(amount_toman, "amount_toman", allow_zero=False)
    clean_issue = _clean_date_value(issue_date, "issue_date")
    clean_due = _clean_date_value(due_date, "due_date") if due_date is not None else None
    if clean_due is not None and clean_due < clean_issue:
        raise InvalidPurchasingInput(
            "The due date cannot be before the issue date.", field="due_date"
        )
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "supplier_id": str(supplier_id),
            "purchase_order_id": str(purchase_order_id),
            "supplier_invoice_number": clean_number,
            "amount_toman": clean_amount,
            "issue_date": iso(clean_issue),
            "due_date": iso(clean_due),
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.finance import services as finance_services
        from apps.finance.errors import FinanceError

        acquire_transaction_locks(
            [supplier_scope(supplier_id), purchase_order_scope(purchase_order_id)]
        )
        supplier = get_or_not_found(
            Supplier, supplier_id, "supplier", PurchasingNotFound
        )
        if not supplier.is_active:
            raise InvalidPurchasingState("The supplier is not active.")
        po = get_or_not_found(
            PurchaseOrder, purchase_order_id, "purchase order", PurchasingNotFound
        )
        if po.supplier_id != supplier.id:
            raise InvalidPurchasingInput(
                "The purchase order does not belong to this supplier.",
                field="purchase_order_id",
            )
        if SupplierInvoice.objects.filter(
            supplier=supplier, supplier_invoice_number=clean_number
        ).exists():
            raise PurchasingConflict(
                "A supplier invoice with this number already exists."
            )
        invoice = SupplierInvoice.objects.create(
            supplier=supplier,
            purchase_order=po,
            supplier_invoice_number=clean_number,
            amount_toman=clean_amount,
            issue_date=clean_issue,
            due_date=clean_due,
            notes=clean_notes,
            recorded_by=actor,
            recorded_at=database_now(),
            request_id=request_id,
        )
        try:
            finance_services.create_supplier_payable(
                actor=actor,
                supplier_id=supplier.id,
                supplier_name=supplier.name,
                supplier_invoice_id=invoice.id,
                supplier_invoice_number=invoice.supplier_invoice_number,
                amount_toman=invoice.amount_toman,
                request_id=request_id,
            )
        except FinanceError as exc:
            raise PurchasingConflict(
                getattr(exc, "message", str(exc)),
                field=getattr(exc, "field", None),
            ) from exc
        _audit(
            action="purchasing.supplier_invoice.created",
            entity_type="SupplierInvoice",
            entity_id=invoice.pk,
            actor=actor,
            request_id=request_id,
            after=_invoice_snapshot(invoice),
        )
        return invoice

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_SUPPLIER_INVOICE_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="SupplierInvoice",
        model=SupplierInvoice,
        handler=handler,
        response_builder=_invoice_snapshot,
        request_id=request_id,
    )


def record_supplier_payment(
    *,
    actor,
    supplier_invoice_id,
    amount_toman,
    method,
    cash_account_id,
    reference_text="",
    paid_at=None,
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, PURCHASING_PERMISSIONS["record_supplier_payment"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(method, str) or method not in SUPPLIER_PAYMENT_METHODS:
        raise InvalidPurchasingInput("Unsupported supplier payment method.", field="method")
    clean_amount = _clean_money_value(amount_toman, "amount_toman", allow_zero=False)
    clean_reference = _clean_text_value(
        reference_text,
        "reference_text",
        max_length=MAX_REFERENCE_TEXT_LENGTH,
        required=False,
    )
    clean_paid_at = (
        _clean_dt_value(paid_at, "paid_at") if paid_at is not None else None
    )
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "supplier_invoice_id": str(supplier_invoice_id),
            "amount_toman": clean_amount,
            "method": method,
            "cash_account_id": str(cash_account_id),
            "reference_text": clean_reference,
            "paid_at": iso(clean_paid_at),
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.finance import services as finance_services
        from apps.finance.errors import FinanceError
        from apps.finance.models import SupplierPayable
        from apps.finance import locking as finance_locking

        acquire_transaction_locks(
            [
                supplier_invoice_scope(supplier_invoice_id),
                finance_locking.supplier_invoice_scope(supplier_invoice_id),
                finance_locking.cash_account_scope(cash_account_id),
            ]
        )
        invoice = get_or_not_found(
            SupplierInvoice,
            supplier_invoice_id,
            "supplier invoice",
            PurchasingNotFound,
        )
        payable = SupplierPayable.objects.filter(
            supplier_invoice_id=invoice.id
        ).first()
        if payable is None:
            raise PurchasingIntegrityError(
                "The supplier invoice has no payable record."
            )
        if clean_amount > payable.outstanding_amount_toman:
            raise PurchasingConflict(
                "The payment exceeds the outstanding payable amount."
            )
        payment_id = uuid.uuid4()
        payment_number = _new_number("SPAY-")
        occurred_at = clean_paid_at or database_now()
        payment = SupplierPayment.objects.create(
            id=payment_id,
            payment_number=payment_number,
            supplier_id=invoice.supplier_id,
            supplier_invoice=invoice,
            amount_toman=clean_amount,
            method=method,
            cash_account_id=cash_account_id,
            reference_text=clean_reference,
            paid_at=occurred_at,
            notes=clean_notes,
            created_by=actor,
            request_id=request_id,
        )
        try:
            finance_services.apply_supplier_payment_ledger(
                actor=actor,
                payment_id=payment.id,
                payment_number=payment.payment_number,
                supplier_invoice_id=invoice.id,
                amount_toman=clean_amount,
                cash_account_id=cash_account_id,
                occurred_at=occurred_at,
                request_id=request_id,
            )
        except FinanceError as exc:
            raise PurchasingConflict(
                getattr(exc, "message", str(exc)),
                field=getattr(exc, "field", None),
            ) from exc
        _audit(
            action="purchasing.supplier_payment.recorded",
            entity_type="SupplierPayment",
            entity_id=payment.pk,
            actor=actor,
            request_id=request_id,
            after=_payment_snapshot(payment),
        )
        return payment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_SUPPLIER_PAYMENT_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="SupplierPayment",
        model=SupplierPayment,
        handler=handler,
        response_builder=_payment_snapshot,
        request_id=request_id,
    )


# --- Performance and sourcing comparison ------------------------------------


def supplier_performance(*, actor, supplier_id) -> dict:
    _check_permission(actor, PURCHASING_PERMISSIONS["view"])
    supplier = get_or_not_found(Supplier, supplier_id, "supplier", PurchasingNotFound)
    orders = list(PurchaseOrder.objects.filter(supplier=supplier))
    non_cancelled = [
        po for po in orders if po.status != PurchaseOrderStatus.CANCELLED
    ]
    receipts = list(
        GoodsReceipt.objects.filter(purchase_order__supplier=supplier).select_related(
            "purchase_order", "item"
        )
    )
    discrepancy_count = sum(
        1 for receipt in receipts if receipt.accepted_quantity < receipt.received_quantity
    )
    on_time_count = 0
    on_time_eligible = 0
    for receipt in receipts:
        expected = receipt.purchase_order.expected_delivery_date
        if expected is None:
            continue
        on_time_eligible += 1
        if timezone_now_date(receipt.received_at) <= expected:
            on_time_count += 1
    ratings = [r.quality_rating for r in receipts if r.quality_rating is not None]
    average = None
    if ratings:
        avg = Decimal(sum(ratings)) / Decimal(len(ratings))
        average = str(avg.quantize(Decimal("0.001")))
    purchase_total = (
        PurchaseOrderItem.objects.filter(purchase_order__in=non_cancelled).aggregate(
            total=Sum("line_total_toman")
        )["total"]
        or 0
    )
    payment_total = (
        SupplierPayment.objects.filter(supplier=supplier).aggregate(
            total=Sum("amount_toman")
        )["total"]
        or 0
    )
    return {
        "supplier_id": str(supplier.id),
        "supplier_code": supplier.code,
        "supplier_name": supplier.name,
        "purchase_order_count": len(orders),
        "goods_receipt_count": len(receipts),
        "discrepancy_receipt_count": discrepancy_count,
        "on_time_eligible_receipt_count": on_time_eligible,
        "on_time_receipt_count": on_time_count,
        "on_time_rate_available": on_time_eligible > 0,
        "average_quality_rating": average,
        "quality_rating_count": len(ratings),
        "total_purchase_line_value_toman": purchase_total,
        "total_supplier_payments_toman": payment_total,
        "availability": {
            "has_purchase_orders": bool(orders),
            "has_receipts": bool(receipts),
            "has_quality_ratings": bool(ratings),
            "has_payments": bool(payment_total),
            "has_on_time_data": on_time_eligible > 0,
        },
    }


def timezone_now_date(value):
    return django_timezone.localtime(value).date() if django_timezone.is_aware(value) else value.date()


def sourcing_comparison(*, actor, order_id) -> dict:
    _check_permission(actor, PURCHASING_PERMISSIONS["view"])
    from apps.orders.models import Order
    from apps.production.models import OutsourcedProduction, ProductionJob

    order = get_or_not_found(Order, order_id, "order", PurchasingNotFound)
    jobs = list(ProductionJob.objects.filter(order=order).order_by("created_at", "id"))
    production_rows = []
    production_values = []
    for job in jobs:
        production_rows.append(
            {
                "production_job_id": str(job.id),
                "status": job.status,
                "actual_cost_toman": job.actual_cost_toman,
            }
        )
        if job.actual_cost_toman is not None:
            production_values.append(job.actual_cost_toman)
    outsourcing = list(
        OutsourcedProduction.objects.filter(job__order=order)
        .select_related("job")
        .order_by("created_at", "id")
    )
    outsourcing_rows = []
    outsourcing_values = []
    for record in outsourcing:
        outsourcing_rows.append(
            {
                "outsourced_production_id": str(record.id),
                "production_job_id": str(record.job_id),
                "status": record.status,
                "cost_toman": record.cost_toman,
            }
        )
        if record.cost_toman is not None:
            outsourcing_values.append(record.cost_toman)
    purchase_orders = list(
        PurchaseOrder.objects.filter(order=order)
        .prefetch_related("items")
        .order_by("created_at", "id")
    )
    purchasing_rows = []
    purchasing_total = 0
    purchasing_has_value = False
    for po in purchase_orders:
        line_total = sum(
            (item.line_total_toman for item in po.items.all()), start=0
        )
        purchasing_rows.append(
            {
                "purchase_order_id": str(po.id),
                "po_number": po.po_number,
                "status": po.status,
                "line_total_toman": line_total,
            }
        )
        if po.items.all():
            purchasing_has_value = True
            purchasing_total += line_total
    return {
        "order_id": str(order.id),
        "production": {
            "available": bool(production_values),
            "jobs": production_rows,
            "recorded_total_toman": sum(production_values)
            if production_values
            else None,
        },
        "outsourcing": {
            "available": bool(outsourcing_values),
            "records": outsourcing_rows,
            "recorded_total_toman": sum(outsourcing_values)
            if outsourcing_values
            else None,
        },
        "purchasing": {
            "available": purchasing_has_value,
            "purchase_orders": purchasing_rows,
            "recorded_total_toman": purchasing_total if purchasing_has_value else None,
        },
        "recommendation": None,
    }
