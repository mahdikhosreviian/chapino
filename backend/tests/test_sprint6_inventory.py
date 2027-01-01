"""Sprint 6 Inventory domain service and API tests on PostgreSQL."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.inventory import selectors
from apps.inventory import services
from apps.inventory.constants import (
    MovementType,
    ReservationStatus,
    StockCountStatus,
)
from apps.inventory.errors import (
    IdempotencyConflict,
    InsufficientStock,
    InvalidIdempotencyKey,
    InvalidInventoryInput,
    InvalidStockState,
    InventoryConflict,
    InventoryNotFound,
    InventoryPermissionDenied,
    LotNotAllowed,
    LotRequired,
)
from apps.inventory.models import (
    StockAdjustment,
    StockCount,
    StockMovement,
    StockReservation,
)
from tests.files_helpers import make_raw_order
from tests.sprint6_helpers import (
    INVENTORY_PERMISSIONS,
    all_inventory_staff,
    api_client_for,
    key,
    make_inventory_setup,
    make_inventory_staff,
    unique_suffix,
)

pytestmark = pytest.mark.django_db


def test_inventory_setup_hierarchy_create_update_and_validation():
    actor = all_inventory_staff()
    category = services.create_material_category(
        actor=actor,
        code=f"cat-{unique_suffix()}",
        name="Paper",
        description="Initial",
        idempotency_key=key("cat"),
    )
    assert category.is_active is True
    updated = services.update_material_category(
        actor=actor,
        category_id=category.id,
        updates={"name": "Paper Updated", "description": "Updated", "is_active": False},
        idempotency_key=key("cat-up"),
    )
    assert updated.name == "Paper Updated"
    assert updated.is_active is False

    warehouse = services.create_warehouse(
        actor=actor,
        code=f"wh-{unique_suffix()}",
        name="Main Warehouse",
        address="Synthetic address",
        idempotency_key=key("wh"),
    )
    warehouse = services.update_warehouse(
        actor=actor,
        warehouse_id=warehouse.id,
        updates={"name": "Main Warehouse 2", "address": ""},
        idempotency_key=key("wh-up"),
    )
    assert warehouse.address == ""

    location = services.create_stock_location(
        actor=actor,
        warehouse_id=warehouse.id,
        code="A1",
        name="Aisle 1",
        idempotency_key=key("loc"),
    )
    location = services.update_stock_location(
        actor=actor,
        location_id=location.id,
        updates={"name": "Aisle One", "is_active": False},
        idempotency_key=key("loc-up"),
    )
    assert location.name == "Aisle One"
    assert location.is_active is False

    material = services.create_material(
        actor=actor,
        category_id=category.id,
        code=f"mat-{unique_suffix()}",
        name="Coated Paper",
        unit="sheet",
        minimum_stock_quantity="10.500",
        is_lot_tracked=True,
        description="Synthetic",
        idempotency_key=key("mat"),
    )
    assert material.minimum_stock_quantity == Decimal("10.500")
    material = services.update_material(
        actor=actor,
        material_id=material.id,
        updates={
            "name": "Coated Paper 2",
            "unit": "box",
            "minimum_stock_quantity": None,
            "is_lot_tracked": False,
            "is_active": False,
        },
        idempotency_key=key("mat-up"),
    )
    assert material.unit == "box"
    assert material.minimum_stock_quantity is None
    assert material.is_lot_tracked is False

    lot = services.create_material_lot(
        actor=actor,
        material_id=material.id,
        code="LOT-1",
        expires_on=date(2030, 1, 2),
        notes="Synthetic lot",
        idempotency_key=key("lot"),
    )
    assert str(lot.expires_on) == "2030-01-02"
    lot = services.update_material_lot(
        actor=actor,
        lot_id=lot.id,
        updates={"expires_on": None, "notes": "Updated", "is_active": False},
        idempotency_key=key("lot-up"),
    )
    assert lot.expires_on is None
    assert lot.notes == "Updated"


def test_inventory_setup_duplicates_not_found_and_permission_guards():
    actor = all_inventory_staff()
    no_perm = make_inventory_staff()
    customer = make_raw_order().customer.user

    setup = make_inventory_setup(actor, receipt=None)
    for bad_actor in (no_perm, customer):
        with pytest.raises(InventoryPermissionDenied):
            services.create_material_category(
                actor=bad_actor,
                code=f"denied-{unique_suffix()}",
                name="Denied",
                idempotency_key=key("denied"),
            )
        with pytest.raises(InventoryPermissionDenied):
            services.record_stock_receipt(
                actor=bad_actor,
                material_id=setup["material"].id,
                location_id=setup["location"].id,
                quantity="1",
                reason="Denied",
                idempotency_key=key("denied"),
            )

    with pytest.raises(InventoryConflict):
        services.create_material_category(
            actor=actor,
            code=setup["category"].code,
            name="Duplicate",
            idempotency_key=key("dup"),
        )
    with pytest.raises(InventoryConflict):
        services.create_warehouse(
            actor=actor,
            code=setup["warehouse"].code,
            name="Duplicate",
            idempotency_key=key("dup"),
        )
    with pytest.raises(InventoryConflict):
        services.create_stock_location(
            actor=actor,
            warehouse_id=setup["warehouse"].id,
            code=setup["location"].code,
            name="Duplicate",
            idempotency_key=key("dup"),
        )
    with pytest.raises(InventoryConflict):
        services.create_material(
            actor=actor,
            category_id=setup["category"].id,
            code=setup["material"].code,
            name="Duplicate",
            unit="sheet",
            idempotency_key=key("dup"),
        )
    with pytest.raises(InventoryConflict):
        services.create_material_lot(
            actor=actor,
            material_id=setup["material"].id,
            code="LOT-X",
            idempotency_key=key("lot"),
        )
        services.create_material_lot(
            actor=actor,
            material_id=setup["material"].id,
            code="LOT-X",
            idempotency_key=key("lot"),
        )

    with pytest.raises(InventoryNotFound):
        services.update_material(
            actor=actor,
            material_id=uuid.uuid4(),
            updates={"name": "Missing"},
            idempotency_key=key("missing"),
        )
    with pytest.raises(InvalidInventoryInput):
        services.update_material_category(
            actor=actor,
            category_id=setup["category"].id,
            updates={},
            idempotency_key=key("empty"),
        )
    with pytest.raises(InvalidInventoryInput):
        services.update_warehouse(
            actor=actor,
            warehouse_id=setup["warehouse"].id,
            updates={"code": "not-allowed"},
            idempotency_key=key("unknown"),
        )
    with pytest.raises(InvalidIdempotencyKey):
        services.update_stock_location(
            actor=actor,
            location_id=setup["location"].id,
            updates={"name": "Bad key"},
            idempotency_key="short",
        )


def test_inventory_material_quantity_inactive_and_lot_validation():
    actor = all_inventory_staff()
    setup = make_inventory_setup(actor, receipt=None)

    for bad_quantity in ("0", "-1", 1.5, True, "1.2345", "NaN", None):
        with pytest.raises(InvalidInventoryInput):
            services.record_stock_receipt(
                actor=actor,
                material_id=setup["material"].id,
                location_id=setup["location"].id,
                quantity=bad_quantity,
                reason="Bad qty",
                idempotency_key=key("bad"),
            )

    with pytest.raises(LotNotAllowed):
        services.record_stock_receipt(
            actor=actor,
            material_id=setup["material"].id,
            location_id=setup["location"].id,
            quantity="1",
            reason="Unexpected lot",
            lot_id=uuid.uuid4(),
            idempotency_key=key("lot"),
        )

    services.update_material(
        actor=actor,
        material_id=setup["material"].id,
        updates={"is_lot_tracked": True},
        idempotency_key=key("track"),
    )
    with pytest.raises(LotRequired):
        services.record_stock_receipt(
            actor=actor,
            material_id=setup["material"].id,
            location_id=setup["location"].id,
            quantity="1",
            reason="Missing lot",
            idempotency_key=key("lot-required"),
        )

    services.update_material(
        actor=actor,
        material_id=setup["material"].id,
        updates={"is_active": False},
        idempotency_key=key("inactive-mat"),
    )
    with pytest.raises(InvalidStockState):
        services.record_stock_receipt(
            actor=actor,
            material_id=setup["material"].id,
            location_id=setup["location"].id,
            quantity="1",
            reason="Inactive material",
            idempotency_key=key("inactive-receipt"),
        )


def test_inventory_receipt_transfer_adjustment_and_ledger_balances():
    actor = all_inventory_staff()
    setup = make_inventory_setup(actor, receipt="100.000")
    material = setup["material"]
    source = setup["location"]
    destination = setup["second_location"]

    assert services.get_physical_stock(
        actor=actor, material_id=material.id, location_id=source.id
    ) == Decimal("100.000")
    assert services.get_available_stock(
        actor=actor, material_id=material.id, location_id=source.id
    ) == Decimal("100.000")

    transfer = services.transfer_stock(
        actor=actor,
        material_id=material.id,
        from_location_id=source.id,
        to_location_id=destination.id,
        quantity="30.000",
        reason="Synthetic transfer",
        idempotency_key=key("transfer"),
    )
    assert transfer["outbound"].movement_type == MovementType.TRANSFER_OUT
    assert transfer["outbound"].quantity_delta == Decimal("-30.000")
    assert transfer["outbound"].balance_after == Decimal("70.000")
    assert transfer["outbound"].sequence_number == 2
    assert transfer["inbound"].movement_type == MovementType.TRANSFER_IN
    assert transfer["inbound"].balance_after == Decimal("30.000")
    assert transfer["inbound"].sequence_number == 1
    assert transfer["outbound"].reference_id == transfer["inbound"].reference_id

    adjustment = services.create_stock_adjustment(
        actor=actor,
        material_id=material.id,
        location_id=source.id,
        quantity_delta="5.250",
        reason="Synthetic positive adjustment",
        idempotency_key=key("adj"),
    )
    assert adjustment.quantity_delta == Decimal("5.250")
    assert adjustment.stock_movement.movement_type == MovementType.ADJUSTMENT_IN
    assert adjustment.stock_movement.balance_after == Decimal("75.250")

    with pytest.raises(InsufficientStock):
        services.create_stock_adjustment(
            actor=actor,
            material_id=material.id,
            location_id=source.id,
            quantity_delta="-1000",
            reason="Too much",
            idempotency_key=key("adj-bad"),
        )
    with pytest.raises(InvalidInventoryInput):
        services.create_stock_adjustment(
            actor=actor,
            material_id=material.id,
            location_id=source.id,
            quantity_delta="0",
            reason="Zero",
            idempotency_key=key("adj-zero"),
        )
    with pytest.raises(InvalidInventoryInput):
        services.transfer_stock(
            actor=actor,
            material_id=material.id,
            from_location_id=source.id,
            to_location_id=source.id,
            quantity="1",
            reason="Same location",
            idempotency_key=key("same-loc"),
        )

    rows = selectors.stock_balances()
    row = next(
        item
        for item in rows
        if item["material_id"] == str(material.id)
        and item["location_id"] == str(source.id)
    )
    assert row["physical_quantity"] == "75.250"
    assert row["available_quantity"] == "75.250"
    assert row["last_sequence_number"] == 3
    assert row["low_stock"] is False


def test_inventory_low_stock_filter_and_movement_selectors():
    actor = all_inventory_staff()
    setup = make_inventory_setup(
        actor, receipt="10.000", minimum_stock_quantity="10.000"
    )
    balances = selectors.stock_balances(
        {"material": str(setup["material"].id), "low_stock": "true"}
    )
    assert len(balances) == 1
    assert balances[0]["low_stock"] is True
    assert balances[0]["minimum_stock_quantity"] == "10.000"
    assert (
        selectors.stock_balances(
            {"material": str(setup["material"].id), "low_stock": "false"}
        )
        == []
    )

    movements = list(
        selectors.movement_queryset({"reference_type": "receipt"})
    )
    assert movements == []


def test_inventory_reservation_release_and_available_balance():
    actor = all_inventory_staff()
    setup = make_inventory_setup(actor, receipt="50.000")
    order = make_raw_order()
    reservation = services.reserve_stock(
        actor=actor,
        material_id=setup["material"].id,
        location_id=setup["location"].id,
        order_id=order.id,
        quantity="20.000",
        idempotency_key=key("reserve"),
    )
    assert reservation.status == ReservationStatus.ACTIVE
    assert services.get_physical_stock(
        actor=actor,
        material_id=setup["material"].id,
        location_id=setup["location"].id,
    ) == Decimal("50.000")
    assert services.get_available_stock(
        actor=actor,
        material_id=setup["material"].id,
        location_id=setup["location"].id,
    ) == Decimal("30.000")

    row = next(
        row
        for row in selectors.stock_balances({"material": str(setup["material"].id)})
        if row["location_id"] == str(setup["location"].id)
    )
    assert row["reserved_quantity"] == "20.000"
    assert row["available_quantity"] == "30.000"

    with pytest.raises(InsufficientStock):
        services.reserve_stock(
            actor=actor,
            material_id=setup["material"].id,
            location_id=setup["location"].id,
            order_id=order.id,
            quantity="40.000",
            idempotency_key=key("over"),
        )
    with pytest.raises(InsufficientStock):
        services.create_stock_adjustment(
            actor=actor,
            material_id=setup["material"].id,
            location_id=setup["location"].id,
            quantity_delta="-40.000",
            reason="Would eat reserved stock",
            idempotency_key=key("adj-reserved"),
        )

    released = services.release_stock_reservation(
        actor=actor,
        reservation_id=reservation.id,
        release_reason="No longer needed",
        idempotency_key=key("release"),
    )
    assert released.status == ReservationStatus.RELEASED
    assert released.quantity_released == Decimal("20.000")
    assert released.released_by_id == actor.id
    assert services.get_available_stock(
        actor=actor,
        material_id=setup["material"].id,
        location_id=setup["location"].id,
    ) == Decimal("50.000")
    with pytest.raises(InvalidStockState):
        services.release_stock_reservation(
            actor=actor,
            reservation_id=reservation.id,
            idempotency_key=key("release-again"),
        )


def test_inventory_consume_with_and_without_reservation_and_lot_tracking():
    actor = all_inventory_staff()
    setup = make_inventory_setup(actor, receipt="20.000", lot_tracked=True)
    order = make_raw_order()
    material = setup["material"]
    location = setup["location"]
    lot = setup["lot"]

    reservation = services.reserve_stock(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        order_id=order.id,
        quantity="5.000",
        lot_id=lot.id,
        idempotency_key=key("reserve"),
    )
    with pytest.raises(InvalidInventoryInput) as exc_info:
        services.consume_stock(
            actor=actor,
            material_id=material.id,
            location_id=location.id,
            quantity="1.000",
            unit="wrong-unit",
            reason="Unit mismatch",
            lot_id=lot.id,
            idempotency_key=key("unit"),
        )
    assert exc_info.value.field == "unit"

    first = services.consume_stock(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        quantity="2.000",
        unit="sheet",
        reason="First consumption",
        lot_id=lot.id,
        reservation_id=reservation.id,
        reference_type="production_job",
        reference_id=order.id,
        idempotency_key=key("consume1"),
    )
    reservation.refresh_from_db()
    assert first.quantity == Decimal("2.000")
    assert first.reference_type == "production_job"
    assert reservation.status == ReservationStatus.PARTIALLY_CONSUMED
    assert reservation.quantity_consumed == Decimal("2.000")
    assert services.get_available_stock(
        actor=actor, material_id=material.id, location_id=location.id
    ) == Decimal("15.000")

    second = services.consume_stock(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        quantity="3.000",
        unit="sheet",
        reason="Second consumption",
        lot_id=lot.id,
        reservation_id=reservation.id,
        idempotency_key=key("consume2"),
    )
    reservation.refresh_from_db()
    assert second.quantity == Decimal("3.000")
    assert reservation.status == ReservationStatus.CONSUMED
    assert services.get_available_stock(
        actor=actor, material_id=material.id, location_id=location.id
    ) == Decimal("15.000")

    with pytest.raises(InvalidStockState):
        services.consume_stock(
            actor=actor,
            material_id=material.id,
            location_id=location.id,
            quantity="1.000",
            unit="sheet",
            reason="Closed reservation",
            lot_id=lot.id,
            reservation_id=reservation.id,
            idempotency_key=key("consume-closed"),
        )
    with pytest.raises(InsufficientStock):
        services.consume_stock(
            actor=actor,
            material_id=material.id,
            location_id=location.id,
            quantity="16.000",
            unit="sheet",
            reason="Too much",
            lot_id=lot.id,
            idempotency_key=key("consume-over"),
        )


def test_inventory_stock_count_confirm_stale_and_reason_required():
    actor = all_inventory_staff()
    setup = make_inventory_setup(actor, receipt="12.000")
    material = setup["material"]
    location = setup["location"]

    same = services.create_stock_count(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        counted_quantity="12.000",
        idempotency_key=key("count-same"),
    )
    assert same.system_quantity == Decimal("12.000")
    assert same.difference_quantity == Decimal("0.000")
    confirmed = services.confirm_stock_count(
        actor=actor, count_id=same.id, idempotency_key=key("confirm-same")
    )
    assert confirmed.status == StockCountStatus.CONFIRMED
    assert StockAdjustment.objects.filter(stock_count=same).count() == 0
    with pytest.raises(InvalidStockState):
        services.confirm_stock_count(
            actor=actor, count_id=same.id, idempotency_key=key("confirm-again")
        )

    difference = services.create_stock_count(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        counted_quantity="9.000",
        idempotency_key=key("count-diff"),
    )
    assert difference.difference_quantity == Decimal("-3.000")
    with pytest.raises(InvalidInventoryInput):
        services.confirm_stock_count(
            actor=actor, count_id=difference.id, idempotency_key=key("confirm-noreason")
        )
    confirmed = services.confirm_stock_count(
        actor=actor,
        count_id=difference.id,
        reason="Damaged during count",
        idempotency_key=key("confirm-diff"),
    )
    assert confirmed.status == StockCountStatus.CONFIRMED
    assert confirmed.confirmed_by_id == actor.id
    adjustment = StockAdjustment.objects.get(stock_count=confirmed)
    assert adjustment.quantity_delta == Decimal("-3.000")
    assert adjustment.stock_movement.reference_type == "stock_count"
    assert adjustment.stock_movement.reference_id == confirmed.id
    assert services.get_physical_stock(
        actor=actor, material_id=material.id, location_id=location.id
    ) == Decimal("9.000")

    stale = services.create_stock_count(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        counted_quantity="8.000",
        idempotency_key=key("stale"),
    )
    services.record_stock_receipt(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        quantity="1.000",
        reason="Stock moved",
        idempotency_key=key("move"),
    )
    with pytest.raises(InventoryConflict):
        services.confirm_stock_count(
            actor=actor,
            count_id=stale.id,
            reason="Stale count",
            idempotency_key=key("confirm-stale"),
        )


def test_inventory_idempotency_replay_conflict_and_validation():
    actor = all_inventory_staff()
    setup = make_inventory_setup(actor, receipt=None)
    shared_key = key("idem")
    first = services.record_stock_receipt(
        actor=actor,
        material_id=setup["material"].id,
        location_id=setup["location"].id,
        quantity="2.000",
        reason="Idempotent receipt",
        idempotency_key=shared_key,
        request_id="req-1",
    )
    replay = services.record_stock_receipt(
        actor=actor,
        material_id=setup["material"].id,
        location_id=setup["location"].id,
        quantity="2.000",
        reason="Idempotent receipt",
        idempotency_key=shared_key,
        request_id="req-1",
    )
    assert replay.id == first.id
    assert StockMovement.objects.count() == 1
    with pytest.raises(IdempotencyConflict):
        services.record_stock_receipt(
            actor=actor,
            material_id=setup["material"].id,
            location_id=setup["location"].id,
            quantity="3.000",
            reason="Different request",
            idempotency_key=shared_key,
        )

    transfer_key = key("transfer-idem")
    first_transfer = services.transfer_stock(
        actor=actor,
        material_id=setup["material"].id,
        from_location_id=setup["location"].id,
        to_location_id=setup["second_location"].id,
        quantity="1.000",
        reason="Transfer once",
        idempotency_key=transfer_key,
    )
    replay_transfer = services.transfer_stock(
        actor=actor,
        material_id=setup["material"].id,
        from_location_id=setup["location"].id,
        to_location_id=setup["second_location"].id,
        quantity="1.000",
        reason="Transfer once",
        idempotency_key=transfer_key,
    )
    assert replay_transfer["outbound"].id == first_transfer["outbound"].id
    assert replay_transfer["inbound"].id == first_transfer["inbound"].id
    assert StockMovement.objects.count() == 3


def test_inventory_api_setup_crud_and_permissions():
    staff = all_inventory_staff()
    viewer = make_inventory_staff("view_inventory")
    no_perm = make_inventory_staff()
    setup = make_inventory_setup(staff, receipt=None)
    client = api_client_for(staff)
    viewer_client = api_client_for(viewer)
    no_perm_client = api_client_for(no_perm)

    suffix = unique_suffix()
    response = client.post(
        "/api/v1/inventory/admin/material-categories/",
        {"code": f"api-cat-{suffix}", "name": "API Category"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-cat"),
    )
    assert response.status_code == 201, response.content
    category_id = response.json()["id"]
    assert response.json()["code"] == f"api-cat-{suffix}"

    response = client.patch(
        f"/api/v1/inventory/admin/material-categories/{category_id}/",
        {"name": "API Category Updated"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-cat-patch"),
    )
    assert response.status_code == 200, response.content
    assert response.json()["name"] == "API Category Updated"

    response = viewer_client.get("/api/v1/inventory/admin/material-categories/")
    assert response.status_code == 200
    assert len(response.json()["results"]) >= 2
    response = viewer_client.post(
        "/api/v1/inventory/admin/material-categories/",
        {"code": f"denied-{suffix}", "name": "Denied"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("denied"),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
    assert no_perm_client.get("/api/v1/inventory/admin/warehouses/").status_code == 403

    response = client.post(
        "/api/v1/inventory/admin/material-categories/",
        {"code": f"nokey-{suffix}", "name": "No Key"},
        format="json",
    )
    assert response.status_code == 400
    response = client.post(
        "/api/v1/inventory/admin/material-categories/",
        {"code": f"unknown-{suffix}", "name": "Unknown", "nope": 1},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("unknown"),
    )
    assert response.status_code == 400
    assert "nope" in response.json()["error"]["details"]

    response = client.delete(
        f"/api/v1/inventory/admin/material-categories/{category_id}/"
    )
    assert response.status_code == 405
    response = client.get(
        "/api/v1/inventory/admin/materials/",
        {"category": str(setup["category"].id)},
    )
    assert response.status_code == 200
    assert len(response.json()["results"]) == 1


def test_inventory_api_ledger_adjustment_reservation_count_and_usage_flow():
    staff = all_inventory_staff()
    client = api_client_for(staff)
    setup = make_inventory_setup(staff, receipt="40.000")
    material_id = str(setup["material"].id)
    location_id = str(setup["location"].id)
    second_id = str(setup["second_location"].id)
    order = make_raw_order()

    response = client.post(
        "/api/v1/inventory/admin/movements/receipt/",
        {
            "material": material_id,
            "location": location_id,
            "quantity": "5.000",
            "reason": "API receipt",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-receipt"),
    )
    assert response.status_code == 201, response.content
    assert response.json()["movement_type"] == "receipt"
    assert response.json()["balance_after"] == "45.000"

    response = client.post(
        "/api/v1/inventory/admin/movements/transfer/",
        {
            "material": material_id,
            "from_location": location_id,
            "to_location": second_id,
            "quantity": "10.000",
            "reason": "API transfer",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-transfer"),
    )
    assert response.status_code == 201, response.content
    assert [item["movement_type"] for item in response.json()] == [
        "transfer_in",
        "transfer_out",
    ]

    response = client.post(
        "/api/v1/inventory/admin/adjustments/",
        {
            "material": material_id,
            "location": location_id,
            "quantity_delta": "-5.000",
            "reason": "API adjustment",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-adjustment"),
    )
    assert response.status_code == 201, response.content
    assert response.json()["quantity_delta"] == "-5.000"

    response = client.post(
        "/api/v1/inventory/admin/reservations/",
        {
            "material": material_id,
            "location": location_id,
            "order": str(order.id),
            "quantity": "15.000",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-reserve"),
    )
    assert response.status_code == 201, response.content
    reservation_id = response.json()["id"]
    assert response.json()["status"] == "active"

    response = client.get(
        "/api/v1/inventory/admin/balances/",
        {"material": material_id, "location": location_id},
    )
    assert response.status_code == 200
    assert response.json()[0]["reserved_quantity"] == "15.000"
    assert response.json()[0]["available_quantity"] == "15.000"

    response = client.post(
        f"/api/v1/inventory/admin/reservations/{reservation_id}/release/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-release"),
    )
    assert response.status_code == 200, response.content
    assert response.json()["status"] == "released"

    response = client.post(
        "/api/v1/inventory/admin/stock-counts/",
        {
            "material": material_id,
            "location": location_id,
            "counted_quantity": "32.000",
            "reason": "API count",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-count"),
    )
    assert response.status_code == 201, response.content
    count_id = response.json()["id"]
    assert response.json()["difference_quantity"] == "2.000"

    response = client.post(
        f"/api/v1/inventory/admin/stock-counts/{count_id}/confirm/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-count-confirm"),
    )
    assert response.status_code == 200, response.content
    assert response.json()["status"] == "confirmed"

    response = client.get("/api/v1/inventory/admin/movements/", {"material": material_id})
    assert response.status_code == 200
    assert response.json()["count"] == 6
    response = client.get("/api/v1/inventory/admin/adjustments/")
    assert response.status_code == 200
    assert response.json()["count"] == 2
    response = client.get("/api/v1/inventory/admin/stock-counts/")
    assert response.status_code == 200
    assert response.json()["count"] == 1


def test_inventory_api_error_mapping_and_strict_serializers():
    staff = all_inventory_staff()
    client = api_client_for(staff)
    setup = make_inventory_setup(staff, receipt="5.000")
    material_id = str(setup["material"].id)
    location_id = str(setup["location"].id)

    response = client.post(
        "/api/v1/inventory/admin/movements/receipt/",
        {
            "material": material_id,
            "location": location_id,
            "quantity": "1.000",
            "reason": "Missing key later",
        },
        format="json",
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_idempotency_key"

    response = client.post(
        "/api/v1/inventory/admin/movements/receipt/",
        {
            "material": material_id,
            "location": location_id,
            "quantity": "0.000",
            "reason": "Too small",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("small"),
    )
    assert response.status_code == 400
    assert "quantity" in response.json()["error"]["details"]

    response = client.post(
        "/api/v1/inventory/admin/adjustments/",
        {
            "material": material_id,
            "location": location_id,
            "quantity_delta": "-999.000",
            "reason": "Too much",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("too-much"),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "insufficient_stock"

    response = client.post(
        "/api/v1/inventory/admin/adjustments/",
        {
            "material": material_id,
            "location": location_id,
            "quantity_delta": "0.000",
            "reason": "Zero",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("zero"),
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_inventory_input"
    assert "quantity_delta" in response.json()["error"]["details"]

    response = client.post(
        "/api/v1/inventory/admin/movements/receipt/",
        {
            "material": material_id,
            "location": location_id,
            "quantity": "1.000",
            "reason": "Good",
            "idempotency_key": "read-only?",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("readonly"),
    )
    assert response.status_code == 400
    assert "idempotency_key" in response.json()["error"]["details"]

    response = client.get(f"/api/v1/inventory/admin/materials/{uuid.uuid4()}/")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"

    reservation_response = client.post(
        "/api/v1/inventory/admin/reservations/",
        {
            "material": material_id,
            "location": location_id,
            "order": str(make_raw_order().id),
            "quantity": "1.000",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("res-ok"),
    )
    assert reservation_response.status_code == 201
    reservation_id = reservation_response.json()["id"]
    response = client.post(
        f"/api/v1/inventory/admin/reservations/{reservation_id}/release/",
        {},
        format="json",
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_idempotency_key"


def test_inventory_database_trigger_blocks_direct_mutation_and_negative_ledger():
    actor = all_inventory_staff()
    setup = make_inventory_setup(actor, receipt="5.000")
    movement = setup["movement"]
    with pytest.raises((IntegrityError, Exception)):
        with transaction.atomic():
            StockMovement.objects.filter(pk=movement.pk).update(reason="Tampered")
    with pytest.raises((IntegrityError, Exception)):
        with transaction.atomic():
            StockMovement.objects.filter(pk=movement.pk).delete()
    with pytest.raises((IntegrityError, Exception)):
        with transaction.atomic():
            StockMovement.objects.create(
                material=setup["material"],
                location=setup["location"],
                movement_type=MovementType.ISSUE,
                quantity_delta=Decimal("-10.000"),
                balance_after=Decimal("-5.000"),
                sequence_number=2,
                reason="Negative direct",
                created_by=actor,
            )
