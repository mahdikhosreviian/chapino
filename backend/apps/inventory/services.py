"""Transactional services for the Sprint 6 Inventory domain.

All stock changes go through the immutable StockMovement ledger. Service code
uses PostgreSQL advisory locks, row locks, idempotency records and audit rows;
database triggers provide a backstop for ledger continuity and immutability.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import uuid
from datetime import date
from decimal import Decimal
from decimal import InvalidOperation as DecimalInvalidOperation

from django.db import transaction

from apps.audit.services import record_audit
from apps.orders.models import Order

from .constants import (
    CODE_REGEX,
    IDEMPOTENCY_KEY_REGEX,
    INVENTORY_PERMISSIONS,
    MAX_DESCRIPTION_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_LOT_CODE_LENGTH,
    MAX_NAME_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_UNIT_LENGTH,
    NEGATIVE_MOVEMENT_TYPES,
    OPERATION_ADJUSTMENT_CREATE,
    OPERATION_CATEGORY_CREATE,
    OPERATION_CATEGORY_UPDATE,
    OPERATION_CONSUME,
    OPERATION_COUNT_CONFIRM,
    OPERATION_COUNT_CREATE,
    OPERATION_LOCATION_CREATE,
    OPERATION_LOCATION_UPDATE,
    OPERATION_LOT_CREATE,
    OPERATION_LOT_UPDATE,
    OPERATION_MATERIAL_CREATE,
    OPERATION_MATERIAL_UPDATE,
    OPERATION_RESERVATION_CREATE,
    OPERATION_RESERVATION_RELEASE,
    OPERATION_TRANSFER,
    OPERATION_WAREHOUSE_CREATE,
    OPERATION_WAREHOUSE_UPDATE,
    POSITIVE_MOVEMENT_TYPES,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
    ReservationStatus,
    StockCountStatus,
    MovementType,
)
from .errors import (
    IdempotencyConflict,
    InsufficientStock,
    InvalidIdempotencyKey,
    InvalidInventoryInput,
    InventoryConflict,
    InventoryError,
    InventoryIntegrityError,
    InventoryNotFound,
    InventoryPermissionDenied,
    InvalidStockState,
    LotNotAllowed,
    LotRequired,
)
from .locking import (
    acquire_transaction_lock,
    database_now,
    idempotency_scope,
    reservation_scope,
    stock_scope,
)
from .models import (
    InventoryIdempotencyRecord,
    Material,
    MaterialCategory,
    MaterialLot,
    MaterialUsage,
    StockAdjustment,
    StockCount,
    StockLocation,
    StockMovement,
    StockReservation,
    Warehouse,
)

_IDEMPOTENCY_KEY_RE = re.compile(IDEMPOTENCY_KEY_REGEX)
_CODE_RE = re.compile(CODE_REGEX)
_QUANTITY_STEP = Decimal(1).scaleb(-QUANTITY_DECIMAL_PLACES)
_MAX_QUANTITY = Decimal(10) ** (QUANTITY_MAX_DIGITS - QUANTITY_DECIMAL_PLACES)
_ZERO = Decimal("0.000")


# --- Common helpers ----------------------------------------------------------


def _hash_payload(payload) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _require_active_actor(actor):
    if actor is None or not getattr(actor, "pk", None):
        raise InventoryPermissionDenied("A saved authenticated actor is required.")
    if not getattr(actor, "is_active", False):
        raise InventoryPermissionDenied("The actor account is not active.")
    return actor


def _require_staff(actor):
    _require_active_actor(actor)
    if not getattr(actor, "is_staff", False):
        raise InventoryPermissionDenied("A staff actor is required.")
    return actor


def _require_permission(actor, permission: str):
    _require_staff(actor)
    if not actor.has_perm(permission):
        raise InventoryPermissionDenied(f"Missing permission: {permission}")
    return actor


def _clean_request_id(request_id) -> str:
    if request_id is None:
        return ""
    if not isinstance(request_id, str):
        raise InvalidInventoryInput(
            "request_id must be a string.", field="request_id"
        )
    request_id = request_id.strip()
    if len(request_id) > MAX_REQUEST_ID_LENGTH:
        raise InvalidInventoryInput("request_id is too long.", field="request_id")
    return request_id


def _validate_idempotency_key(key) -> str:
    if not isinstance(key, str) or not _IDEMPOTENCY_KEY_RE.fullmatch(key):
        raise InvalidIdempotencyKey(
            "Idempotency keys must be 8-128 URL-safe characters."
        )
    return key


def _actor_scope(actor) -> str:
    return f"user:{actor.pk}"


def _clean_text(
    value,
    field: str,
    *,
    max_length: int,
    required: bool = True,
    allow_empty: bool = False,
) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise InvalidInventoryInput(f"{field} must be a string.", field=field)
    value = value.strip()
    if required and not value and not allow_empty:
        raise InvalidInventoryInput(f"{field} is required.", field=field)
    if len(value) > max_length:
        raise InvalidInventoryInput(f"{field} is too long.", field=field)
    return value


def _clean_code(value, field: str = "code") -> str:
    if not isinstance(value, str):
        raise InvalidInventoryInput(f"{field} must be a string.", field=field)
    value = value.strip()
    if not _CODE_RE.fullmatch(value):
        raise InvalidInventoryInput(
            f"{field} must be 1-64 letters, digits, '.', '_' or '-'.",
            field=field,
        )
    return value


def _clean_unit(value, field: str = "unit") -> str:
    return _clean_text(value, field, max_length=MAX_UNIT_LENGTH)


def _clean_quantity(value, field: str, *, allow_zero: bool = False) -> Decimal:
    if value is None or isinstance(value, bool) or isinstance(value, float):
        raise InvalidInventoryInput(
            f"{field} must be a decimal value.", field=field
        )
    if isinstance(value, Decimal):
        quantity = value
    elif isinstance(value, (int, str)):
        try:
            quantity = Decimal(str(value))
        except DecimalInvalidOperation as exc:
            raise InvalidInventoryInput(
                f"{field} must be a decimal value.", field=field
            ) from exc
    else:
        raise InvalidInventoryInput(
            f"{field} must be a decimal value.", field=field
        )
    if not quantity.is_finite():
        raise InvalidInventoryInput(
            f"{field} must be a finite decimal value.", field=field
        )
    if quantity < 0 or (quantity == 0 and not allow_zero):
        comparator = "non-negative" if allow_zero else "positive"
        raise InvalidInventoryInput(
            f"{field} must be {comparator}.", field=field
        )
    if quantity >= _MAX_QUANTITY:
        raise InvalidInventoryInput(f"{field} is too large.", field=field)
    try:
        quantized = quantity.quantize(_QUANTITY_STEP)
    except DecimalInvalidOperation as exc:
        raise InvalidInventoryInput(
            f"{field} has too many decimal places.", field=field
        ) from exc
    if quantized != quantity:
        raise InvalidInventoryInput(
            f"{field} supports at most {QUANTITY_DECIMAL_PLACES} decimal places.",
            field=field,
        )
    return _ZERO if quantized == 0 else quantized


def _clean_optional_date(value, field: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    raise InvalidInventoryInput(f"{field} must be a date.", field=field)


def _get_or_not_found(model, pk, label: str):
    try:
        return model.objects.get(pk=pk)
    except (ValueError, TypeError, model.DoesNotExist) as exc:
        raise InventoryNotFound(f"The requested {label} does not exist.") from exc


def _lock_idempotency(actor_scope: str, operation: str, key: str) -> None:
    acquire_transaction_lock(idempotency_scope(actor_scope, operation, key))


def _existing_idempotency(
    *, actor_scope: str, operation: str, key: str, request_hash: str
):
    record = InventoryIdempotencyRecord.objects.filter(
        actor_scope=actor_scope,
        operation=operation,
        idempotency_key=key,
    ).first()
    if record is None:
        return None
    if not hmac.compare_digest(record.request_hash, request_hash):
        raise IdempotencyConflict(
            "The idempotency key was reused with a different request."
        )
    return record


def _record_idempotency(
    *,
    actor,
    actor_scope: str,
    operation: str,
    key: str,
    request_hash: str,
    result_type: str,
    result_id,
    response_hash: str,
    request_id: str = "",
):
    return InventoryIdempotencyRecord.objects.create(
        actor=actor,
        actor_scope=actor_scope,
        operation=operation,
        idempotency_key=key,
        request_hash=request_hash,
        result_type=result_type,
        result_id=str(result_id),
        response_hash=response_hash,
        request_id=request_id,
    )


def _load_result(record, *, expected_type: str, model):
    if record.result_type != expected_type:
        raise InventoryIntegrityError("The stored idempotency result type is invalid.")
    try:
        return model.objects.get(pk=record.result_id)
    except (ValueError, TypeError, model.DoesNotExist) as exc:
        raise InventoryIntegrityError(
            "The stored idempotency result could not be loaded."
        ) from exc


def _run_idempotent(
    *,
    actor,
    operation: str,
    key: str,
    request_hash: str,
    result_type: str,
    model,
    handler,
    response_builder,
    request_id: str = "",
):
    scope = _actor_scope(actor)
    with transaction.atomic():
        _lock_idempotency(scope, operation, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _load_result(existing, expected_type=result_type, model=model)
        obj = handler()
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=operation,
            key=key,
            request_hash=request_hash,
            result_type=result_type,
            result_id=obj.pk,
            response_hash=_hash_payload(response_builder(obj)),
            request_id=request_id,
        )
        return obj


def _audit(
    *,
    action: str,
    entity_type: str,
    entity_id,
    actor,
    request_id: str,
    before=None,
    after=None,
    reason: str = "",
):
    record_audit(
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        actor=actor,
        reason=reason,
        request_id=request_id,
        before=before or {},
        after=after or {},
    )


def _serialize_category(category: MaterialCategory) -> dict:
    return {
        "id": str(category.pk),
        "code": category.code,
        "name": category.name,
        "description": category.description,
        "is_active": category.is_active,
    }


def _serialize_warehouse(warehouse: Warehouse) -> dict:
    return {
        "id": str(warehouse.pk),
        "code": warehouse.code,
        "name": warehouse.name,
        "address": warehouse.address,
        "is_active": warehouse.is_active,
    }


def _serialize_location(location: StockLocation) -> dict:
    return {
        "id": str(location.pk),
        "warehouse_id": str(location.warehouse_id),
        "code": location.code,
        "name": location.name,
        "is_active": location.is_active,
    }


def _serialize_material(material: Material) -> dict:
    return {
        "id": str(material.pk),
        "category_id": str(material.category_id),
        "code": material.code,
        "name": material.name,
        "unit": material.unit,
        "minimum_stock_quantity": str(material.minimum_stock_quantity)
        if material.minimum_stock_quantity is not None
        else None,
        "is_lot_tracked": material.is_lot_tracked,
        "description": material.description,
        "is_active": material.is_active,
    }


def _serialize_lot(lot: MaterialLot) -> dict:
    return {
        "id": str(lot.pk),
        "material_id": str(lot.material_id),
        "code": lot.code,
        "expires_on": lot.expires_on.isoformat() if lot.expires_on else None,
        "notes": lot.notes,
        "is_active": lot.is_active,
    }


# --- Setup services ----------------------------------------------------------


def create_material_category(
    *, actor, code, name, description="", is_active=True, idempotency_key, request_id=""
):
    _require_permission(actor, INVENTORY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_code = _clean_code(code, "code")
    clean_name = _clean_text(name, "name", max_length=MAX_NAME_LENGTH)
    clean_description = _clean_text(
        description,
        "description",
        max_length=MAX_DESCRIPTION_LENGTH,
        required=False,
    )
    if not isinstance(is_active, bool):
        raise InvalidInventoryInput("is_active must be a boolean.", field="is_active")
    request_hash = _hash_payload(
        {
            "code": clean_code,
            "name": clean_name,
            "description": clean_description,
            "is_active": is_active,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        if MaterialCategory.objects.filter(code=clean_code).exists():
            raise InventoryConflict("A material category with this code exists.")
        category = MaterialCategory.objects.create(
            code=clean_code,
            name=clean_name,
            description=clean_description,
            is_active=is_active,
        )
        _audit(
            action="inventory.material_category.created",
            entity_type="MaterialCategory",
            entity_id=category.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_category(category),
        )
        return category

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_CATEGORY_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="MaterialCategory",
        model=MaterialCategory,
        handler=handler,
        response_builder=_serialize_category,
        request_id=request_id,
    )


def update_material_category(
    *, actor, category_id, updates, idempotency_key, request_id=""
):
    _require_permission(actor, INVENTORY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidInventoryInput("At least one field must be updated.")
    unknown = set(updates) - {"name", "description", "is_active"}
    if unknown:
        raise InvalidInventoryInput("Unknown category fields.", field="updates")
    normalized = {}
    if "name" in updates:
        normalized["name"] = _clean_text(
            updates["name"], "name", max_length=MAX_NAME_LENGTH
        )
    if "description" in updates:
        normalized["description"] = _clean_text(
            updates["description"],
            "description",
            max_length=MAX_DESCRIPTION_LENGTH,
            required=False,
        )
    if "is_active" in updates:
        if not isinstance(updates["is_active"], bool):
            raise InvalidInventoryInput(
                "is_active must be a boolean.", field="is_active"
            )
        normalized["is_active"] = updates["is_active"]
    request_hash = _hash_payload(
        {
            "category_id": str(category_id),
            "updates": normalized,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        category = _get_or_not_found(MaterialCategory, category_id, "material category")
        category = MaterialCategory.objects.select_for_update().get(pk=category.pk)
        before = _serialize_category(category)
        for field, value in normalized.items():
            setattr(category, field, value)
        category.save()
        after = _serialize_category(category)
        _audit(
            action="inventory.material_category.updated",
            entity_type="MaterialCategory",
            entity_id=category.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=after,
        )
        return category

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_CATEGORY_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="MaterialCategory",
        model=MaterialCategory,
        handler=handler,
        response_builder=_serialize_category,
        request_id=request_id,
    )


def create_warehouse(
    *, actor, code, name, address="", is_active=True, idempotency_key, request_id=""
):
    _require_permission(actor, INVENTORY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_code = _clean_code(code, "code")
    clean_name = _clean_text(name, "name", max_length=MAX_NAME_LENGTH)
    clean_address = _clean_text(
        address, "address", max_length=MAX_DESCRIPTION_LENGTH, required=False
    )
    if not isinstance(is_active, bool):
        raise InvalidInventoryInput("is_active must be a boolean.", field="is_active")
    request_hash = _hash_payload(
        {
            "code": clean_code,
            "name": clean_name,
            "address": clean_address,
            "is_active": is_active,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        if Warehouse.objects.filter(code=clean_code).exists():
            raise InventoryConflict("A warehouse with this code exists.")
        warehouse = Warehouse.objects.create(
            code=clean_code,
            name=clean_name,
            address=clean_address,
            is_active=is_active,
        )
        _audit(
            action="inventory.warehouse.created",
            entity_type="Warehouse",
            entity_id=warehouse.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_warehouse(warehouse),
        )
        return warehouse

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_WAREHOUSE_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="Warehouse",
        model=Warehouse,
        handler=handler,
        response_builder=_serialize_warehouse,
        request_id=request_id,
    )


def update_warehouse(
    *, actor, warehouse_id, updates, idempotency_key, request_id=""
):
    _require_permission(actor, INVENTORY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidInventoryInput("At least one field must be updated.")
    unknown = set(updates) - {"name", "address", "is_active"}
    if unknown:
        raise InvalidInventoryInput("Unknown warehouse fields.", field="updates")
    normalized = {}
    if "name" in updates:
        normalized["name"] = _clean_text(
            updates["name"], "name", max_length=MAX_NAME_LENGTH
        )
    if "address" in updates:
        normalized["address"] = _clean_text(
            updates["address"],
            "address",
            max_length=MAX_DESCRIPTION_LENGTH,
            required=False,
        )
    if "is_active" in updates:
        if not isinstance(updates["is_active"], bool):
            raise InvalidInventoryInput(
                "is_active must be a boolean.", field="is_active"
            )
        normalized["is_active"] = updates["is_active"]
    request_hash = _hash_payload(
        {
            "warehouse_id": str(warehouse_id),
            "updates": normalized,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        warehouse = _get_or_not_found(Warehouse, warehouse_id, "warehouse")
        warehouse = Warehouse.objects.select_for_update().get(pk=warehouse.pk)
        before = _serialize_warehouse(warehouse)
        for field, value in normalized.items():
            setattr(warehouse, field, value)
        warehouse.save()
        after = _serialize_warehouse(warehouse)
        _audit(
            action="inventory.warehouse.updated",
            entity_type="Warehouse",
            entity_id=warehouse.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=after,
        )
        return warehouse

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_WAREHOUSE_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="Warehouse",
        model=Warehouse,
        handler=handler,
        response_builder=_serialize_warehouse,
        request_id=request_id,
    )


def create_stock_location(
    *,
    actor,
    warehouse_id,
    code,
    name,
    is_active=True,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, INVENTORY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_code = _clean_code(code, "code")
    clean_name = _clean_text(name, "name", max_length=MAX_NAME_LENGTH)
    if not isinstance(is_active, bool):
        raise InvalidInventoryInput("is_active must be a boolean.", field="is_active")
    request_hash = _hash_payload(
        {
            "warehouse_id": str(warehouse_id),
            "code": clean_code,
            "name": clean_name,
            "is_active": is_active,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        warehouse = _get_or_not_found(Warehouse, warehouse_id, "warehouse")
        if StockLocation.objects.filter(warehouse=warehouse, code=clean_code).exists():
            raise InventoryConflict("A location with this code exists in the warehouse.")
        location = StockLocation.objects.create(
            warehouse=warehouse,
            code=clean_code,
            name=clean_name,
            is_active=is_active,
        )
        _audit(
            action="inventory.location.created",
            entity_type="StockLocation",
            entity_id=location.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_location(location),
        )
        return location

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_LOCATION_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="StockLocation",
        model=StockLocation,
        handler=handler,
        response_builder=_serialize_location,
        request_id=request_id,
    )


def update_stock_location(
    *, actor, location_id, updates, idempotency_key, request_id=""
):
    _require_permission(actor, INVENTORY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidInventoryInput("At least one field must be updated.")
    unknown = set(updates) - {"name", "is_active"}
    if unknown:
        raise InvalidInventoryInput("Unknown location fields.", field="updates")
    normalized = {}
    if "name" in updates:
        normalized["name"] = _clean_text(
            updates["name"], "name", max_length=MAX_NAME_LENGTH
        )
    if "is_active" in updates:
        if not isinstance(updates["is_active"], bool):
            raise InvalidInventoryInput(
                "is_active must be a boolean.", field="is_active"
            )
        normalized["is_active"] = updates["is_active"]
    request_hash = _hash_payload(
        {
            "location_id": str(location_id),
            "updates": normalized,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        location = _get_or_not_found(StockLocation, location_id, "stock location")
        location = StockLocation.objects.select_for_update().get(pk=location.pk)
        before = _serialize_location(location)
        for field, value in normalized.items():
            setattr(location, field, value)
        location.save()
        after = _serialize_location(location)
        _audit(
            action="inventory.location.updated",
            entity_type="StockLocation",
            entity_id=location.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=after,
        )
        return location

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_LOCATION_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="StockLocation",
        model=StockLocation,
        handler=handler,
        response_builder=_serialize_location,
        request_id=request_id,
    )


def create_material(
    *,
    actor,
    category_id,
    code,
    name,
    unit,
    minimum_stock_quantity=None,
    is_lot_tracked=False,
    description="",
    is_active=True,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, INVENTORY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_code = _clean_code(code, "code")
    clean_name = _clean_text(name, "name", max_length=MAX_NAME_LENGTH)
    clean_unit = _clean_unit(unit)
    min_stock = (
        None
        if minimum_stock_quantity is None
        else _clean_quantity(minimum_stock_quantity, "minimum_stock_quantity", allow_zero=True)
    )
    if not isinstance(is_lot_tracked, bool):
        raise InvalidInventoryInput(
            "is_lot_tracked must be a boolean.", field="is_lot_tracked"
        )
    if not isinstance(is_active, bool):
        raise InvalidInventoryInput("is_active must be a boolean.", field="is_active")
    clean_description = _clean_text(
        description,
        "description",
        max_length=MAX_DESCRIPTION_LENGTH,
        required=False,
    )
    request_hash = _hash_payload(
        {
            "category_id": str(category_id),
            "code": clean_code,
            "name": clean_name,
            "unit": clean_unit,
            "minimum_stock_quantity": str(min_stock) if min_stock is not None else None,
            "is_lot_tracked": is_lot_tracked,
            "description": clean_description,
            "is_active": is_active,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        category = _get_or_not_found(MaterialCategory, category_id, "material category")
        if Material.objects.filter(code=clean_code).exists():
            raise InventoryConflict("A material with this code exists.")
        material = Material.objects.create(
            category=category,
            code=clean_code,
            name=clean_name,
            unit=clean_unit,
            minimum_stock_quantity=min_stock,
            is_lot_tracked=is_lot_tracked,
            description=clean_description,
            is_active=is_active,
        )
        _audit(
            action="inventory.material.created",
            entity_type="Material",
            entity_id=material.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_material(material),
        )
        return material

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_MATERIAL_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="Material",
        model=Material,
        handler=handler,
        response_builder=_serialize_material,
        request_id=request_id,
    )


def update_material(*, actor, material_id, updates, idempotency_key, request_id=""):
    _require_permission(actor, INVENTORY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidInventoryInput("At least one field must be updated.")
    allowed = {
        "name",
        "unit",
        "minimum_stock_quantity",
        "is_lot_tracked",
        "description",
        "is_active",
    }
    unknown = set(updates) - allowed
    if unknown:
        raise InvalidInventoryInput("Unknown material fields.", field="updates")
    normalized = {}
    if "name" in updates:
        normalized["name"] = _clean_text(
            updates["name"], "name", max_length=MAX_NAME_LENGTH
        )
    if "unit" in updates:
        normalized["unit"] = _clean_unit(updates["unit"])
    if "minimum_stock_quantity" in updates:
        value = updates["minimum_stock_quantity"]
        normalized["minimum_stock_quantity"] = (
            None
            if value is None
            else _clean_quantity(value, "minimum_stock_quantity", allow_zero=True)
        )
    if "is_lot_tracked" in updates:
        if not isinstance(updates["is_lot_tracked"], bool):
            raise InvalidInventoryInput(
                "is_lot_tracked must be a boolean.", field="is_lot_tracked"
            )
        normalized["is_lot_tracked"] = updates["is_lot_tracked"]
    if "description" in updates:
        normalized["description"] = _clean_text(
            updates["description"],
            "description",
            max_length=MAX_DESCRIPTION_LENGTH,
            required=False,
        )
    if "is_active" in updates:
        if not isinstance(updates["is_active"], bool):
            raise InvalidInventoryInput(
                "is_active must be a boolean.", field="is_active"
            )
        normalized["is_active"] = updates["is_active"]
    hash_updates = {
        key_: str(value) if isinstance(value, Decimal) else value
        for key_, value in normalized.items()
    }
    request_hash = _hash_payload(
        {
            "material_id": str(material_id),
            "updates": hash_updates,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        material = _get_or_not_found(Material, material_id, "material")
        material = Material.objects.select_for_update().get(pk=material.pk)
        before = _serialize_material(material)
        for field, value in normalized.items():
            setattr(material, field, value)
        material.save()
        after = _serialize_material(material)
        _audit(
            action="inventory.material.updated",
            entity_type="Material",
            entity_id=material.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=after,
        )
        return material

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_MATERIAL_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="Material",
        model=Material,
        handler=handler,
        response_builder=_serialize_material,
        request_id=request_id,
    )


def create_material_lot(
    *,
    actor,
    material_id,
    code,
    expires_on=None,
    notes="",
    is_active=True,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, INVENTORY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_code = _clean_text(code, "code", max_length=MAX_LOT_CODE_LENGTH)
    clean_expiry = _clean_optional_date(expires_on, "expires_on")
    clean_notes = _clean_text(
        notes, "notes", max_length=MAX_DESCRIPTION_LENGTH, required=False
    )
    if not isinstance(is_active, bool):
        raise InvalidInventoryInput("is_active must be a boolean.", field="is_active")
    request_hash = _hash_payload(
        {
            "material_id": str(material_id),
            "code": clean_code,
            "expires_on": clean_expiry.isoformat() if clean_expiry else None,
            "notes": clean_notes,
            "is_active": is_active,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        material = _get_or_not_found(Material, material_id, "material")
        if MaterialLot.objects.filter(material=material, code=clean_code).exists():
            raise InventoryConflict("A lot with this code exists for the material.")
        lot = MaterialLot.objects.create(
            material=material,
            code=clean_code,
            expires_on=clean_expiry,
            notes=clean_notes,
            is_active=is_active,
        )
        _audit(
            action="inventory.material_lot.created",
            entity_type="MaterialLot",
            entity_id=lot.pk,
            actor=actor,
            request_id=request_id,
            after=_serialize_lot(lot),
        )
        return lot

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_LOT_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="MaterialLot",
        model=MaterialLot,
        handler=handler,
        response_builder=_serialize_lot,
        request_id=request_id,
    )


def update_material_lot(
    *, actor, lot_id, updates, idempotency_key, request_id=""
):
    _require_permission(actor, INVENTORY_PERMISSIONS["manage_setup"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidInventoryInput("At least one field must be updated.")
    unknown = set(updates) - {"expires_on", "notes", "is_active"}
    if unknown:
        raise InvalidInventoryInput("Unknown lot fields.", field="updates")
    normalized = {}
    if "expires_on" in updates:
        normalized["expires_on"] = _clean_optional_date(
            updates["expires_on"], "expires_on"
        )
    if "notes" in updates:
        normalized["notes"] = _clean_text(
            updates["notes"],
            "notes",
            max_length=MAX_DESCRIPTION_LENGTH,
            required=False,
        )
    if "is_active" in updates:
        if not isinstance(updates["is_active"], bool):
            raise InvalidInventoryInput(
                "is_active must be a boolean.", field="is_active"
            )
        normalized["is_active"] = updates["is_active"]
    hash_updates = {
        key_: value.isoformat() if isinstance(value, date) else value
        for key_, value in normalized.items()
    }
    request_hash = _hash_payload(
        {
            "lot_id": str(lot_id),
            "updates": hash_updates,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        lot = _get_or_not_found(MaterialLot, lot_id, "material lot")
        lot = MaterialLot.objects.select_for_update().get(pk=lot.pk)
        before = _serialize_lot(lot)
        for field, value in normalized.items():
            setattr(lot, field, value)
        lot.save()
        after = _serialize_lot(lot)
        _audit(
            action="inventory.material_lot.updated",
            entity_type="MaterialLot",
            entity_id=lot.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=after,
        )
        return lot

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_LOT_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="MaterialLot",
        model=MaterialLot,
        handler=handler,
        response_builder=_serialize_lot,
        request_id=request_id,
    )


# --- Stock ledger helpers ----------------------------------------------------


def _lock_stock(material_id, location_id) -> None:
    acquire_transaction_lock(stock_scope(material_id, location_id))


def _lock_reservation(reservation_id) -> None:
    acquire_transaction_lock(reservation_scope(reservation_id))


def _get_active_material(material_id) -> Material:
    material = _get_or_not_found(Material, material_id, "material")
    if not material.is_active:
        raise InvalidStockState("The material is not active.")
    if not material.category.is_active:
        raise InvalidStockState("The material category is not active.")
    return material


def _get_active_location(location_id) -> StockLocation:
    location = _get_or_not_found(StockLocation, location_id, "stock location")
    if not location.is_active or not location.warehouse.is_active:
        raise InvalidStockState("The stock location is not active.")
    return location


def _resolve_lot(material: Material, lot_id) -> MaterialLot | None:
    if lot_id is None or lot_id == "":
        if material.is_lot_tracked:
            raise LotRequired("A lot is required for this tracked material.")
        return None
    if not material.is_lot_tracked:
        raise LotNotAllowed("A lot is not valid for this material.")
    lot = _get_or_not_found(MaterialLot, lot_id, "material lot")
    if lot.material_id != material.id:
        raise InvalidInventoryInput(
            "The lot does not belong to the selected material.", field="lot_id"
        )
    if not lot.is_active:
        raise InvalidStockState("The selected lot is not active.")
    return lot


def _last_movement(material_id, location_id) -> StockMovement | None:
    return (
        StockMovement.objects.filter(
            material_id=material_id, location_id=location_id
        )
        .order_by("-sequence_number")
        .first()
    )


def _physical_balance(material_id, location_id) -> Decimal:
    last = _last_movement(material_id, location_id)
    return last.balance_after if last is not None else _ZERO


def _reserved_remaining(material_id, location_id) -> Decimal:
    reservations = StockReservation.objects.filter(
        material_id=material_id,
        location_id=location_id,
        status__in=[ReservationStatus.ACTIVE, ReservationStatus.PARTIALLY_CONSUMED],
    )
    total = _ZERO
    for reservation in reservations:
        total += (
            reservation.quantity
            - reservation.quantity_consumed
            - reservation.quantity_released
        )
    return total


def _available_quantity(material_id, location_id) -> Decimal:
    return _physical_balance(material_id, location_id) - _reserved_remaining(
        material_id, location_id
    )


def _create_movement_locked(
    *,
    actor,
    material: Material,
    location: StockLocation,
    movement_type: str,
    quantity_delta: Decimal,
    reason: str,
    request_id: str,
    lot: MaterialLot | None = None,
    reference_type: str = "",
    reference_id=None,
) -> StockMovement:
    if movement_type in POSITIVE_MOVEMENT_TYPES and quantity_delta <= 0:
        raise InvalidInventoryInput(
            "This movement type requires a positive quantity.", field="quantity"
        )
    if movement_type in NEGATIVE_MOVEMENT_TYPES and quantity_delta >= 0:
        raise InvalidInventoryInput(
            "This movement type requires a negative quantity.", field="quantity"
        )
    if movement_type == MovementType.REVERSAL and quantity_delta == 0:
        raise InvalidInventoryInput(
            "A reversal requires a non-zero quantity.", field="quantity"
        )
    last = _last_movement(material.id, location.id)
    previous_sequence = last.sequence_number if last is not None else 0
    previous_balance = last.balance_after if last is not None else _ZERO
    new_balance = previous_balance + quantity_delta
    if new_balance < 0:
        raise InsufficientStock("Stock cannot become negative.")
    return StockMovement.objects.create(
        material=material,
        location=location,
        lot=lot,
        movement_type=movement_type,
        quantity_delta=quantity_delta,
        balance_after=new_balance,
        sequence_number=previous_sequence + 1,
        reason=reason,
        reference_type=reference_type,
        reference_id=reference_id,
        created_by=actor,
        request_id=request_id,
    )


def _movement_dict(movement: StockMovement) -> dict:
    return {
        "id": str(movement.pk),
        "material_id": str(movement.material_id),
        "location_id": str(movement.location_id),
        "lot_id": str(movement.lot_id) if movement.lot_id else None,
        "movement_type": movement.movement_type,
        "quantity_delta": str(movement.quantity_delta),
        "balance_after": str(movement.balance_after),
        "sequence_number": movement.sequence_number,
        "reference_type": movement.reference_type,
        "reference_id": str(movement.reference_id) if movement.reference_id else None,
    }


def record_stock_receipt(
    *,
    actor,
    material_id,
    location_id,
    quantity,
    reason,
    lot_id=None,
    reference_type="",
    reference_id=None,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, INVENTORY_PERMISSIONS["move_stock"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_quantity = _clean_quantity(quantity, "quantity")
    clean_reason = _clean_text(
        reason, "reason", max_length=MAX_REASON_LENGTH
    )
    clean_reference_type = _clean_text(
        reference_type, "reference_type", max_length=64, required=False
    )
    request_hash = _hash_payload(
        {
            "material_id": str(material_id),
            "location_id": str(location_id),
            "quantity": str(clean_quantity),
            "reason": clean_reason,
            "lot_id": str(lot_id) if lot_id else None,
            "reference_type": clean_reference_type,
            "reference_id": str(reference_id) if reference_id else None,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        material = _get_active_material(material_id)
        location = _get_active_location(location_id)
        lot = _resolve_lot(material, lot_id)
        _lock_stock(material.id, location.id)
        movement = _create_movement_locked(
            actor=actor,
            material=material,
            location=location,
            lot=lot,
            movement_type=MovementType.RECEIPT,
            quantity_delta=clean_quantity,
            reason=clean_reason,
            reference_type=clean_reference_type,
            reference_id=reference_id,
            request_id=request_id,
        )
        _audit(
            action="inventory.stock.received",
            entity_type="StockMovement",
            entity_id=movement.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            after=_movement_dict(movement),
        )
        return movement

    return _run_idempotent(
        actor=actor,
        operation="inventory.movement.receipt",
        key=key,
        request_hash=request_hash,
        result_type="StockMovement",
        model=StockMovement,
        handler=handler,
        response_builder=_movement_dict,
        request_id=request_id,
    )


def transfer_stock(
    *,
    actor,
    material_id,
    from_location_id,
    to_location_id,
    quantity,
    reason,
    lot_id=None,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, INVENTORY_PERMISSIONS["move_stock"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_quantity = _clean_quantity(quantity, "quantity")
    clean_reason = _clean_text(reason, "reason", max_length=MAX_REASON_LENGTH)
    if str(from_location_id) == str(to_location_id):
        raise InvalidInventoryInput(
            "Source and destination locations must differ.", field="to_location_id"
        )
    request_hash = _hash_payload(
        {
            "material_id": str(material_id),
            "from_location_id": str(from_location_id),
            "to_location_id": str(to_location_id),
            "quantity": str(clean_quantity),
            "reason": clean_reason,
            "lot_id": str(lot_id) if lot_id else None,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )
    scope = _actor_scope(actor)
    with transaction.atomic():
        _lock_idempotency(scope, OPERATION_TRANSFER, key)
        existing = _existing_idempotency(
            actor_scope=scope,
            operation=OPERATION_TRANSFER,
            key=key,
            request_hash=request_hash,
        )
        if existing is not None:
            if existing.result_type != "StockTransfer":
                raise InventoryIntegrityError(
                    "The stored idempotency result type is invalid."
                )
            movements = list(
                StockMovement.objects.filter(
                    reference_type="stock_transfer",
                    reference_id=existing.result_id,
                ).order_by("created_at")
            )
            if len(movements) != 2:
                raise InventoryIntegrityError(
                    "The stored transfer result could not be loaded."
                )
            return {"outbound": movements[0], "inbound": movements[1]}
        material = _get_active_material(material_id)
        source = _get_active_location(from_location_id)
        destination = _get_active_location(to_location_id)
        lot = _resolve_lot(material, lot_id)
        lock_keys = sorted(
            [(str(material.id), str(source.id)), (str(material.id), str(destination.id))]
        )
        for mat_key, loc_key in lock_keys:
            acquire_transaction_lock(stock_scope(mat_key, loc_key))
        available = _available_quantity(material.id, source.id)
        if clean_quantity > available:
            raise InsufficientStock("Insufficient available stock at the source location.")
        transfer_id = uuid.uuid4()
        outbound = _create_movement_locked(
            actor=actor,
            material=material,
            location=source,
            lot=lot,
            movement_type=MovementType.TRANSFER_OUT,
            quantity_delta=-clean_quantity,
            reason=clean_reason,
            reference_type="stock_transfer",
            reference_id=transfer_id,
            request_id=request_id,
        )
        inbound = _create_movement_locked(
            actor=actor,
            material=material,
            location=destination,
            lot=lot,
            movement_type=MovementType.TRANSFER_IN,
            quantity_delta=clean_quantity,
            reason=clean_reason,
            reference_type="stock_transfer",
            reference_id=transfer_id,
            request_id=request_id,
        )
        response = {"outbound": outbound, "inbound": inbound}
        _audit(
            action="inventory.stock.transferred",
            entity_type="StockTransfer",
            entity_id=transfer_id,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            after={
                "outbound": _movement_dict(outbound),
                "inbound": _movement_dict(inbound),
            },
        )
        _record_idempotency(
            actor=actor,
            actor_scope=scope,
            operation=OPERATION_TRANSFER,
            key=key,
            request_hash=request_hash,
            result_type="StockTransfer",
            result_id=transfer_id,
            response_hash=_hash_payload(
                {
                    "outbound_id": str(outbound.pk),
                    "inbound_id": str(inbound.pk),
                }
            ),
            request_id=request_id,
        )
        return response


def _adjustment_dict(adjustment: StockAdjustment) -> dict:
    return {
        "id": str(adjustment.pk),
        "material_id": str(adjustment.material_id),
        "location_id": str(adjustment.location_id),
        "lot_id": str(adjustment.lot_id) if adjustment.lot_id else None,
        "quantity_delta": str(adjustment.quantity_delta),
        "reason": adjustment.reason,
        "stock_movement_id": str(adjustment.stock_movement_id),
        "stock_count_id": str(adjustment.stock_count_id)
        if adjustment.stock_count_id
        else None,
    }


def create_stock_adjustment(
    *,
    actor,
    material_id,
    location_id,
    quantity_delta,
    reason,
    lot_id=None,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, INVENTORY_PERMISSIONS["adjust_stock"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    if quantity_delta is None or isinstance(quantity_delta, (bool, float)):
        raise InvalidInventoryInput(
            "quantity_delta must be a decimal value.", field="quantity_delta"
        )
    if isinstance(quantity_delta, Decimal):
        delta_raw = quantity_delta
    elif isinstance(quantity_delta, (int, str)):
        try:
            delta_raw = Decimal(str(quantity_delta))
        except DecimalInvalidOperation as exc:
            raise InvalidInventoryInput(
                "quantity_delta must be a decimal value.", field="quantity_delta"
            ) from exc
    else:
        raise InvalidInventoryInput(
            "quantity_delta must be a decimal value.", field="quantity_delta"
        )
    if not delta_raw.is_finite() or delta_raw == 0:
        raise InvalidInventoryInput(
            "quantity_delta must be a non-zero finite value.", field="quantity_delta"
        )
    clean_abs = _clean_quantity(abs(delta_raw), "quantity_delta")
    clean_delta = clean_abs if delta_raw > 0 else -clean_abs
    clean_reason = _clean_text(reason, "reason", max_length=MAX_REASON_LENGTH)
    request_hash = _hash_payload(
        {
            "material_id": str(material_id),
            "location_id": str(location_id),
            "quantity_delta": str(clean_delta),
            "reason": clean_reason,
            "lot_id": str(lot_id) if lot_id else None,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        material = _get_active_material(material_id)
        location = _get_active_location(location_id)
        lot = _resolve_lot(material, lot_id)
        _lock_stock(material.id, location.id)
        movement_type = (
            MovementType.ADJUSTMENT_IN
            if clean_delta > 0
            else MovementType.ADJUSTMENT_OUT
        )
        if clean_delta < 0:
            available = _available_quantity(material.id, location.id)
            if clean_abs > available:
                raise InsufficientStock(
                    "The adjustment would consume reserved or unavailable stock."
                )
        movement = _create_movement_locked(
            actor=actor,
            material=material,
            location=location,
            lot=lot,
            movement_type=movement_type,
            quantity_delta=clean_delta,
            reason=clean_reason,
            reference_type="stock_adjustment",
            request_id=request_id,
        )
        adjustment = StockAdjustment.objects.create(
            material=material,
            location=location,
            lot=lot,
            quantity_delta=clean_delta,
            reason=clean_reason,
            stock_movement=movement,
            adjusted_by=actor,
            request_id=request_id,
        )
        _audit(
            action="inventory.stock.adjusted",
            entity_type="StockAdjustment",
            entity_id=adjustment.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            after=_adjustment_dict(adjustment),
        )
        return adjustment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_ADJUSTMENT_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="StockAdjustment",
        model=StockAdjustment,
        handler=handler,
        response_builder=_adjustment_dict,
        request_id=request_id,
    )


def _reservation_dict(reservation: StockReservation) -> dict:
    return {
        "id": str(reservation.pk),
        "material_id": str(reservation.material_id),
        "location_id": str(reservation.location_id),
        "order_id": str(reservation.order_id),
        "production_job_id": str(reservation.production_job_id)
        if reservation.production_job_id
        else None,
        "lot_id": str(reservation.lot_id) if reservation.lot_id else None,
        "quantity": str(reservation.quantity),
        "quantity_consumed": str(reservation.quantity_consumed),
        "quantity_released": str(reservation.quantity_released),
        "status": reservation.status,
    }


def reserve_stock(
    *,
    actor,
    material_id,
    location_id,
    order_id,
    quantity,
    production_job_id=None,
    lot_id=None,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, INVENTORY_PERMISSIONS["reserve_stock"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_quantity = _clean_quantity(quantity, "quantity")
    request_hash = _hash_payload(
        {
            "material_id": str(material_id),
            "location_id": str(location_id),
            "order_id": str(order_id),
            "quantity": str(clean_quantity),
            "production_job_id": str(production_job_id) if production_job_id else None,
            "lot_id": str(lot_id) if lot_id else None,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        material = _get_active_material(material_id)
        location = _get_active_location(location_id)
        lot = _resolve_lot(material, lot_id)
        order = _get_or_not_found(Order, order_id, "order")
        _lock_stock(material.id, location.id)
        available = _available_quantity(material.id, location.id)
        if clean_quantity > available:
            raise InsufficientStock("Insufficient available stock to reserve.")
        reservation = StockReservation.objects.create(
            material=material,
            location=location,
            order=order,
            production_job_id=production_job_id,
            lot=lot,
            quantity=clean_quantity,
            status=ReservationStatus.ACTIVE,
            reserved_by=actor,
            request_id=request_id,
        )
        _audit(
            action="inventory.stock.reserved",
            entity_type="StockReservation",
            entity_id=reservation.pk,
            actor=actor,
            request_id=request_id,
            after=_reservation_dict(reservation),
        )
        return reservation

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_RESERVATION_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="StockReservation",
        model=StockReservation,
        handler=handler,
        response_builder=_reservation_dict,
        request_id=request_id,
    )


def release_stock_reservation(
    *, actor, reservation_id, release_reason="", idempotency_key, request_id=""
):
    _require_permission(actor, INVENTORY_PERMISSIONS["reserve_stock"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_reason = _clean_text(
        release_reason,
        "release_reason",
        max_length=MAX_REASON_LENGTH,
        required=False,
    )
    request_hash = _hash_payload(
        {
            "reservation_id": str(reservation_id),
            "release_reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        reservation = _get_or_not_found(
            StockReservation, reservation_id, "stock reservation"
        )
        _lock_stock(reservation.material_id, reservation.location_id)
        _lock_reservation(reservation.id)
        reservation = StockReservation.objects.select_for_update().get(pk=reservation.pk)
        if reservation.status not in {
            ReservationStatus.ACTIVE,
            ReservationStatus.PARTIALLY_CONSUMED,
        }:
            raise InvalidStockState("Only active reservations can be released.")
        remaining = (
            reservation.quantity
            - reservation.quantity_consumed
            - reservation.quantity_released
        )
        if remaining <= 0:
            raise InvalidStockState("The reservation has no remaining quantity.")
        before = _reservation_dict(reservation)
        reservation.quantity_released += remaining
        reservation.status = ReservationStatus.RELEASED
        reservation.released_by = actor
        reservation.released_at = database_now()
        reservation.release_reason = clean_reason
        reservation.save()
        after = _reservation_dict(reservation)
        _audit(
            action="inventory.stock.reservation_released",
            entity_type="StockReservation",
            entity_id=reservation.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            before=before,
            after=after,
        )
        return reservation

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_RESERVATION_RELEASE,
        key=key,
        request_hash=request_hash,
        result_type="StockReservation",
        model=StockReservation,
        handler=handler,
        response_builder=_reservation_dict,
        request_id=request_id,
    )


def _usage_dict(usage: MaterialUsage) -> dict:
    return {
        "id": str(usage.pk),
        "material_id": str(usage.material_id),
        "location_id": str(usage.location_id),
        "lot_id": str(usage.lot_id) if usage.lot_id else None,
        "reservation_id": str(usage.reservation_id) if usage.reservation_id else None,
        "quantity": str(usage.quantity),
        "unit": usage.unit,
        "stock_movement_id": str(usage.stock_movement_id),
        "reference_type": usage.reference_type,
        "reference_id": str(usage.reference_id) if usage.reference_id else None,
    }


def consume_stock(
    *,
    actor,
    material_id,
    location_id,
    quantity,
    unit,
    reason,
    lot_id=None,
    reservation_id=None,
    reference_type="",
    reference_id=None,
    idempotency_key,
    request_id="",
):
    _require_permission(actor, INVENTORY_PERMISSIONS["consume_stock"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_quantity = _clean_quantity(quantity, "quantity")
    clean_unit = _clean_unit(unit)
    clean_reason = _clean_text(reason, "reason", max_length=MAX_REASON_LENGTH)
    clean_reference_type = _clean_text(
        reference_type, "reference_type", max_length=64, required=False
    )
    request_hash = _hash_payload(
        {
            "material_id": str(material_id),
            "location_id": str(location_id),
            "quantity": str(clean_quantity),
            "unit": clean_unit,
            "reason": clean_reason,
            "lot_id": str(lot_id) if lot_id else None,
            "reservation_id": str(reservation_id) if reservation_id else None,
            "reference_type": clean_reference_type,
            "reference_id": str(reference_id) if reference_id else None,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        material = _get_active_material(material_id)
        location = _get_active_location(location_id)
        if clean_unit != material.unit:
            raise InvalidInventoryInput(
                "The usage unit must match the material unit.", field="unit"
            )
        lot = _resolve_lot(material, lot_id)
        _lock_stock(material.id, location.id)
        reservation = None
        if reservation_id:
            reservation = _get_or_not_found(
                StockReservation, reservation_id, "stock reservation"
            )
            _lock_reservation(reservation.id)
            reservation = StockReservation.objects.select_for_update().get(
                pk=reservation.pk
            )
            if reservation.material_id != material.id or (
                reservation.location_id != location.id
            ):
                raise InvalidStockState(
                    "The reservation does not match the material/location."
                )
            if reservation.status not in {
                ReservationStatus.ACTIVE,
                ReservationStatus.PARTIALLY_CONSUMED,
            }:
                raise InvalidStockState("The reservation is not consumable.")
            if reservation.lot_id and lot and reservation.lot_id != lot.id:
                raise InvalidStockState("The lot does not match the reservation.")
            remaining = (
                reservation.quantity
                - reservation.quantity_consumed
                - reservation.quantity_released
            )
            if clean_quantity > remaining:
                raise InsufficientStock(
                    "The quantity exceeds the remaining reservation."
                )
        else:
            available = _available_quantity(material.id, location.id)
            if clean_quantity > available:
                raise InsufficientStock("Insufficient available stock for consumption.")
        movement = _create_movement_locked(
            actor=actor,
            material=material,
            location=location,
            lot=lot,
            movement_type=MovementType.ISSUE,
            quantity_delta=-clean_quantity,
            reason=clean_reason,
            reference_type=clean_reference_type,
            reference_id=reference_id,
            request_id=request_id,
        )
        if reservation is not None:
            reservation.quantity_consumed += clean_quantity
            total_closed = (
                reservation.quantity_consumed + reservation.quantity_released
            )
            if total_closed == reservation.quantity:
                reservation.status = (
                    ReservationStatus.RELEASED
                    if reservation.quantity_released > 0
                    else ReservationStatus.CONSUMED
                )
            elif reservation.quantity_consumed > 0:
                reservation.status = ReservationStatus.PARTIALLY_CONSUMED
            reservation.save()
        usage = MaterialUsage.objects.create(
            material=material,
            location=location,
            lot=lot,
            reservation=reservation,
            quantity=clean_quantity,
            unit=clean_unit,
            stock_movement=movement,
            reference_type=clean_reference_type,
            reference_id=reference_id,
            recorded_by=actor,
            request_id=request_id,
        )
        _audit(
            action="inventory.stock.consumed",
            entity_type="MaterialUsage",
            entity_id=usage.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            after={
                **_usage_dict(usage),
                "balance_after": str(movement.balance_after),
            },
        )
        return usage

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_CONSUME,
        key=key,
        request_hash=request_hash,
        result_type="MaterialUsage",
        model=MaterialUsage,
        handler=handler,
        response_builder=_usage_dict,
        request_id=request_id,
    )


def _stock_count_dict(count: StockCount) -> dict:
    return {
        "id": str(count.pk),
        "material_id": str(count.material_id),
        "location_id": str(count.location_id),
        "lot_id": str(count.lot_id) if count.lot_id else None,
        "system_quantity": str(count.system_quantity),
        "counted_quantity": str(count.counted_quantity),
        "difference_quantity": str(count.difference_quantity),
        "status": count.status,
        "reason": count.reason,
    }


def create_stock_count(
    *,
    actor,
    material_id,
    location_id,
    counted_quantity,
    lot_id=None,
    reason="",
    idempotency_key,
    request_id="",
):
    _require_permission(actor, INVENTORY_PERMISSIONS["adjust_stock"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_counted = _clean_quantity(
        counted_quantity, "counted_quantity", allow_zero=True
    )
    clean_reason = _clean_text(
        reason, "reason", max_length=MAX_REASON_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "material_id": str(material_id),
            "location_id": str(location_id),
            "counted_quantity": str(clean_counted),
            "lot_id": str(lot_id) if lot_id else None,
            "reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        material = _get_active_material(material_id)
        location = _get_active_location(location_id)
        lot = _resolve_lot(material, lot_id)
        _lock_stock(material.id, location.id)
        system_quantity = _physical_balance(material.id, location.id)
        difference = clean_counted - system_quantity
        count = StockCount.objects.create(
            material=material,
            location=location,
            lot=lot,
            system_quantity=system_quantity,
            counted_quantity=clean_counted,
            difference_quantity=difference,
            status=StockCountStatus.DRAFT,
            reason=clean_reason,
            counted_by=actor,
            request_id=request_id,
        )
        _audit(
            action="inventory.stock_count.created",
            entity_type="StockCount",
            entity_id=count.pk,
            actor=actor,
            request_id=request_id,
            after=_stock_count_dict(count),
        )
        return count

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_COUNT_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="StockCount",
        model=StockCount,
        handler=handler,
        response_builder=_stock_count_dict,
        request_id=request_id,
    )


def confirm_stock_count(
    *, actor, count_id, reason="", idempotency_key, request_id=""
):
    _require_permission(actor, INVENTORY_PERMISSIONS["adjust_stock"])
    request_id = _clean_request_id(request_id)
    key = _validate_idempotency_key(idempotency_key)
    clean_reason = _clean_text(
        reason, "reason", max_length=MAX_REASON_LENGTH, required=False
    )
    request_hash = _hash_payload(
        {
            "count_id": str(count_id),
            "reason": clean_reason,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        count = _get_or_not_found(StockCount, count_id, "stock count")
        _lock_stock(count.material_id, count.location_id)
        count = StockCount.objects.select_for_update().get(pk=count.pk)
        if count.status != StockCountStatus.DRAFT:
            raise InvalidStockState("Only draft stock counts can be confirmed.")
        material = count.material
        location = count.location
        current_balance = _physical_balance(material.id, location.id)
        if current_balance != count.system_quantity:
            raise InventoryConflict(
                "Stock changed after the count was created; recount before confirming."
            )
        effective_reason = clean_reason or count.reason
        if count.difference_quantity != 0 and not effective_reason.strip():
            raise InvalidInventoryInput(
                "A reason is required to adjust stock from a count.", field="reason"
            )
        adjustment = None
        if count.difference_quantity != 0:
            movement_type = (
                MovementType.ADJUSTMENT_IN
                if count.difference_quantity > 0
                else MovementType.ADJUSTMENT_OUT
            )
            if count.difference_quantity < 0:
                available = _available_quantity(material.id, location.id)
                if abs(count.difference_quantity) > available:
                    raise InsufficientStock(
                        "The count adjustment would consume reserved or unavailable stock."
                    )
            movement = _create_movement_locked(
                actor=actor,
                material=material,
                location=location,
                lot=count.lot,
                movement_type=movement_type,
                quantity_delta=count.difference_quantity,
                reason=effective_reason,
                reference_type="stock_count",
                reference_id=count.id,
                request_id=request_id,
            )
            adjustment = StockAdjustment.objects.create(
                material=material,
                location=location,
                lot=count.lot,
                quantity_delta=count.difference_quantity,
                reason=effective_reason,
                stock_movement=movement,
                stock_count=count,
                adjusted_by=actor,
                request_id=request_id,
            )
        before = _stock_count_dict(count)
        count.status = StockCountStatus.CONFIRMED
        count.reason = effective_reason
        count.confirmed_by = actor
        count.confirmed_at = database_now()
        count.save()
        after = _stock_count_dict(count)
        _audit(
            action="inventory.stock_count.confirmed",
            entity_type="StockCount",
            entity_id=count.pk,
            actor=actor,
            request_id=request_id,
            reason=effective_reason,
            before=before,
            after={
                **after,
                "adjustment_id": str(adjustment.pk) if adjustment else None,
            },
        )
        return count

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_COUNT_CONFIRM,
        key=key,
        request_hash=request_hash,
        result_type="StockCount",
        model=StockCount,
        handler=handler,
        response_builder=_stock_count_dict,
        request_id=request_id,
    )


# --- Internal helpers for other apps (production) ---------------------------


def get_available_stock(*, actor, material_id, location_id) -> Decimal:
    _require_permission(actor, INVENTORY_PERMISSIONS["view"])
    material = _get_or_not_found(Material, material_id, "material")
    location = _get_or_not_found(StockLocation, location_id, "stock location")
    return _available_quantity(material.id, location.id)


def get_physical_stock(*, actor, material_id, location_id) -> Decimal:
    _require_permission(actor, INVENTORY_PERMISSIONS["view"])
    material = _get_or_not_found(Material, material_id, "material")
    location = _get_or_not_found(StockLocation, location_id, "stock location")
    return _physical_balance(material.id, location.id)


def assert_inventory_error(exc: Exception):
    if isinstance(exc, InventoryError):
        raise exc
    raise exc


def post_purchase_receipt_movement(
    *,
    actor,
    material_id,
    location_id,
    quantity,
    reason,
    reference_id,
    lot_id=None,
    request_id="",
):
    """Post an inbound stock movement for a purchasing goods receipt.

    This is an internal integration entry point; the purchasing service
    enforces its own permission and idempotency before calling it inside the
    same transaction. Inventory lot/material/location rules still apply.
    """
    material = _get_active_material(material_id)
    location = _get_active_location(location_id)
    lot = _resolve_lot(material, lot_id)
    _lock_stock(material.id, location.id)
    return _create_movement_locked(
        actor=actor,
        material=material,
        location=location,
        lot=lot,
        movement_type=MovementType.RECEIPT,
        quantity_delta=quantity,
        reason=reason,
        reference_type="purchase_receipt",
        reference_id=reference_id,
        request_id=request_id,
    )
