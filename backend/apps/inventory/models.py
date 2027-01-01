"""Inventory domain models and database constraints.

All inventory changes are represented by immutable StockMovement ledger rows.
PostgreSQL triggers in migration 0002 enforce ledger continuity, non-negative
balances, immutability and append-only behavior.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .constants import (
    CODE_REGEX,
    HASH_REGEX,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_IDEMPOTENCY_OPERATION_LENGTH,
    MAX_IDEMPOTENCY_RESULT_ID_LENGTH,
    MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH,
    MAX_LOT_CODE_LENGTH,
    MAX_NAME_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REFERENCE_TYPE_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_UNIT_LENGTH,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
    ReservationStatus,
    StockCountStatus,
    MovementType,
)


def _enum_constraint(field_name: str, choices, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__in": [value for value, _ in choices]}),
        name=name,
    )


def _nonblank_constraint(field_name: str, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__regex": r"\S"}),
        name=name,
    )


class MaterialCategory(BaseModel):
    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    description = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH, blank=True, default=""
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        indexes = [models.Index(fields=["is_active"], name="inv_cat_active_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="inventory_category_code_format",
            ),
            _nonblank_constraint("name", "inventory_category_name_nonblank"),
        ]


class Material(BaseModel):
    category = models.ForeignKey(
        MaterialCategory,
        on_delete=models.PROTECT,
        related_name="materials",
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    unit = models.CharField(max_length=MAX_UNIT_LENGTH)
    minimum_stock_quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    is_lot_tracked = models.BooleanField(default=False)
    description = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH, blank=True, default=""
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        permissions = [
            ("view_inventory", "Can view inventory setup, balances and ledger"),
            ("manage_inventory_setup", "Can manage inventory setup records"),
            ("move_stock", "Can transfer stock between locations"),
            ("adjust_stock", "Can adjust stock with a reason"),
            ("reserve_stock", "Can reserve and release stock"),
            ("consume_stock", "Can record stock consumption"),
        ]
        indexes = [
            models.Index(fields=["category", "is_active"], name="inv_material_cat_idx"),
            models.Index(fields=["is_active"], name="inv_material_active_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="inventory_material_code_format",
            ),
            _nonblank_constraint("name", "inventory_material_name_nonblank"),
            _nonblank_constraint("unit", "inventory_material_unit_nonblank"),
            models.CheckConstraint(
                condition=Q(minimum_stock_quantity__isnull=True)
                | Q(minimum_stock_quantity__gte=0),
                name="inventory_material_min_stock_nonnegative",
            ),
        ]


class Warehouse(BaseModel):
    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    address = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH, blank=True, default=""
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="inventory_warehouse_code_format",
            ),
            _nonblank_constraint("name", "inventory_warehouse_name_nonblank"),
        ]


class StockLocation(BaseModel):
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        related_name="locations",
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["warehouse__code", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["warehouse", "code"],
                name="inventory_location_warehouse_code_unique",
            ),
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="inventory_location_code_format",
            ),
            _nonblank_constraint("name", "inventory_location_name_nonblank"),
        ]


class MaterialLot(BaseModel):
    material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        related_name="lots",
    )
    code = models.CharField(max_length=MAX_LOT_CODE_LENGTH)
    expires_on = models.DateField(null=True, blank=True)
    notes = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH, blank=True, default=""
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["material__code", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["material", "code"],
                name="inventory_lot_material_code_unique",
            ),
            _nonblank_constraint("code", "inventory_lot_code_nonblank"),
        ]


class StockMovement(BaseModel):
    material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    location = models.ForeignKey(
        StockLocation,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    lot = models.ForeignKey(
        MaterialLot,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    movement_type = models.CharField(max_length=32, choices=MovementType.choices)
    quantity_delta = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    balance_after = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    sequence_number = models.PositiveIntegerField()
    reason = models.TextField(max_length=MAX_REASON_LENGTH)
    reference_type = models.CharField(
        max_length=MAX_REFERENCE_TYPE_LENGTH, blank=True, default=""
    )
    reference_id = models.UUIDField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inventory_movements_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at", "-sequence_number"]
        indexes = [
            models.Index(
                fields=["material", "location", "sequence_number"],
                name="inv_move_scope_seq_idx",
            ),
            models.Index(
                fields=["movement_type", "created_at"],
                name="inv_move_type_created_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["material", "location", "sequence_number"],
                name="inventory_movement_scope_sequence_unique",
            ),
            models.CheckConstraint(
                condition=~Q(quantity_delta=0),
                name="inventory_movement_delta_nonzero",
            ),
            models.CheckConstraint(
                condition=Q(balance_after__gte=0),
                name="inventory_movement_balance_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(sequence_number__gte=1),
                name="inventory_movement_sequence_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        movement_type__in=[
                            MovementType.RECEIPT,
                            MovementType.TRANSFER_IN,
                            MovementType.ADJUSTMENT_IN,
                        ]
                    )
                    & Q(quantity_delta__gt=0)
                )
                | (
                    Q(
                        movement_type__in=[
                            MovementType.ISSUE,
                            MovementType.TRANSFER_OUT,
                            MovementType.ADJUSTMENT_OUT,
                        ]
                    )
                    & Q(quantity_delta__lt=0)
                )
                | (
                    Q(movement_type=MovementType.REVERSAL)
                    & ~Q(quantity_delta=0)
                ),
                name="inventory_movement_sign_matches_type",
            ),
            _nonblank_constraint("reason", "inventory_movement_reason_nonblank"),
        ]


class StockReservation(BaseModel):
    material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        related_name="reservations",
    )
    location = models.ForeignKey(
        StockLocation,
        on_delete=models.PROTECT,
        related_name="reservations",
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        related_name="stock_reservations",
    )
    production_job_id = models.UUIDField(null=True, blank=True)
    lot = models.ForeignKey(
        MaterialLot,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reservations",
    )
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    quantity_consumed = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        default=0,
    )
    quantity_released = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        default=0,
    )
    status = models.CharField(
        max_length=32,
        choices=ReservationStatus.choices,
        default=ReservationStatus.ACTIVE,
    )
    reserved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="stock_reservations_created",
    )
    released_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="stock_reservations_released",
    )
    released_at = models.DateTimeField(null=True, blank=True)
    release_reason = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["order", "status"], name="inv_reservation_order_idx"
            ),
            models.Index(
                fields=["material", "location", "status"],
                name="inv_reservation_scope_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="inventory_reservation_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(quantity_consumed__gte=0),
                name="inventory_reservation_consumed_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(quantity_released__gte=0),
                name="inventory_reservation_released_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(quantity_consumed__lte=F("quantity")),
                name="inventory_reservation_consumed_lte_quantity",
            ),
            models.CheckConstraint(
                condition=Q(quantity_released__lte=F("quantity")),
                name="inventory_reservation_released_lte_quantity",
            ),
            _enum_constraint(
                "status", ReservationStatus.choices, "inventory_reservation_status_valid"
            ),
        ]


class StockCount(BaseModel):
    material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        related_name="stock_counts",
    )
    location = models.ForeignKey(
        StockLocation,
        on_delete=models.PROTECT,
        related_name="stock_counts",
    )
    lot = models.ForeignKey(
        MaterialLot,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="stock_counts",
    )
    system_quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    counted_quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    difference_quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    status = models.CharField(
        max_length=32,
        choices=StockCountStatus.choices,
        default=StockCountStatus.DRAFT,
    )
    reason = models.TextField(max_length=MAX_REASON_LENGTH, blank=True, default="")
    counted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="stock_counts_counted",
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="stock_counts_confirmed",
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(system_quantity__gte=0),
                name="inventory_count_system_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(counted_quantity__gte=0),
                name="inventory_count_counted_nonnegative",
            ),
            _enum_constraint(
                "status", StockCountStatus.choices, "inventory_count_status_valid"
            ),
        ]


class StockAdjustment(BaseModel):
    material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        related_name="adjustments",
    )
    location = models.ForeignKey(
        StockLocation,
        on_delete=models.PROTECT,
        related_name="adjustments",
    )
    lot = models.ForeignKey(
        MaterialLot,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="adjustments",
    )
    quantity_delta = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    reason = models.TextField(max_length=MAX_REASON_LENGTH)
    stock_movement = models.OneToOneField(
        StockMovement,
        on_delete=models.PROTECT,
        related_name="adjustment",
    )
    stock_count = models.OneToOneField(
        StockCount,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="adjustment",
    )
    adjusted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="stock_adjustments_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(quantity_delta=0),
                name="inventory_adjustment_delta_nonzero",
            ),
            _nonblank_constraint("reason", "inventory_adjustment_reason_nonblank"),
        ]


class MaterialUsage(BaseModel):
    material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        related_name="usages",
    )
    location = models.ForeignKey(
        StockLocation,
        on_delete=models.PROTECT,
        related_name="usages",
    )
    lot = models.ForeignKey(
        MaterialLot,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="usages",
    )
    reservation = models.ForeignKey(
        StockReservation,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="usages",
    )
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    unit = models.CharField(max_length=MAX_UNIT_LENGTH)
    stock_movement = models.OneToOneField(
        StockMovement,
        on_delete=models.PROTECT,
        related_name="material_usage",
    )
    reference_type = models.CharField(
        max_length=MAX_REFERENCE_TYPE_LENGTH, blank=True, default=""
    )
    reference_id = models.UUIDField(null=True, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="material_usages_recorded",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="inventory_usage_quantity_positive",
            ),
            _nonblank_constraint("unit", "inventory_usage_unit_nonblank"),
        ]


class InventoryIdempotencyRecord(BaseModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inventory_idempotency_records",
    )
    actor_scope = models.CharField(max_length=128)
    operation = models.CharField(max_length=MAX_IDEMPOTENCY_OPERATION_LENGTH)
    idempotency_key = models.CharField(max_length=MAX_IDEMPOTENCY_KEY_LENGTH)
    request_hash = models.CharField(max_length=64)
    result_type = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH)
    result_id = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_ID_LENGTH)
    response_hash = models.CharField(max_length=64)
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor_scope", "operation", "idempotency_key"],
                name="inventory_idempotency_scope_key_unique",
            ),
            models.CheckConstraint(
                condition=Q(request_hash__regex=HASH_REGEX),
                name="inventory_idempotency_request_hash_format",
            ),
            models.CheckConstraint(
                condition=Q(response_hash__regex=HASH_REGEX),
                name="inventory_idempotency_response_hash_format",
            ),
            _nonblank_constraint(
                "operation", "inventory_idempotency_operation_nonblank"
            ),
            _nonblank_constraint(
                "result_type", "inventory_idempotency_result_type_nonblank"
            ),
            _nonblank_constraint(
                "result_id", "inventory_idempotency_result_id_nonblank"
            ),
        ]
