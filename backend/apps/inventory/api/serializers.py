"""API serializers for the Inventory domain."""

from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers

from apps.inventory.constants import (
    CODE_REGEX,
    IDEMPOTENCY_KEY_REGEX,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_LOT_CODE_LENGTH,
    MAX_NAME_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REFERENCE_TYPE_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_UNIT_LENGTH,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
    MovementType,
)
from apps.inventory.models import (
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

_QUANTITY_KWARGS = {
    "max_digits": QUANTITY_MAX_DIGITS,
    "decimal_places": QUANTITY_DECIMAL_PLACES,
}


class StrictSerializerMixin:
    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError(
                    {name: ["Unknown field."] for name in unknown}
                )
            read_only = sorted(
                name for name in data if self.fields[name].read_only
            )
            if read_only:
                raise serializers.ValidationError(
                    {name: ["This field is read-only."] for name in read_only}
                )
        return super().to_internal_value(data)


class StrictSerializer(StrictSerializerMixin, serializers.Serializer):
    pass


class RequestIdMixin(StrictSerializer):
    request_id = serializers.CharField(
        max_length=MAX_REQUEST_ID_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )


# --- Read serializers --------------------------------------------------------


class MaterialCategorySerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)

    class Meta:
        model = MaterialCategory
        fields = [
            "id",
            "code",
            "name",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]


class WarehouseSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Warehouse
        fields = [
            "id",
            "code",
            "name",
            "address",
            "is_active",
            "created_at",
            "updated_at",
        ]


class StockLocationSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    warehouse_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = StockLocation
        fields = [
            "id",
            "warehouse_id",
            "code",
            "name",
            "is_active",
            "created_at",
            "updated_at",
        ]


class MaterialSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    category_id = serializers.UUIDField(read_only=True)
    minimum_stock_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        allow_null=True,
        read_only=True,
    )

    class Meta:
        model = Material
        fields = [
            "id",
            "category_id",
            "code",
            "name",
            "unit",
            "minimum_stock_quantity",
            "is_lot_tracked",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]


class MaterialLotSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    material_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = MaterialLot
        fields = [
            "id",
            "material_id",
            "code",
            "expires_on",
            "notes",
            "is_active",
            "created_at",
            "updated_at",
        ]


class StockMovementSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    material_id = serializers.UUIDField(read_only=True)
    location_id = serializers.UUIDField(read_only=True)
    lot_id = serializers.UUIDField(read_only=True, allow_null=True)
    reference_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)
    quantity_delta = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )
    balance_after = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "material_id",
            "location_id",
            "lot_id",
            "movement_type",
            "quantity_delta",
            "balance_after",
            "sequence_number",
            "reason",
            "reference_type",
            "reference_id",
            "created_by_id",
            "request_id",
            "created_at",
        ]


class StockReservationSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    material_id = serializers.UUIDField(read_only=True)
    location_id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    production_job_id = serializers.UUIDField(read_only=True, allow_null=True)
    lot_id = serializers.UUIDField(read_only=True, allow_null=True)
    reserved_by_id = serializers.UUIDField(read_only=True)
    released_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )
    quantity_consumed = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )
    quantity_released = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )

    class Meta:
        model = StockReservation
        fields = [
            "id",
            "material_id",
            "location_id",
            "order_id",
            "production_job_id",
            "lot_id",
            "quantity",
            "quantity_consumed",
            "quantity_released",
            "status",
            "reserved_by_id",
            "released_by_id",
            "released_at",
            "release_reason",
            "request_id",
            "created_at",
            "updated_at",
        ]


class StockAdjustmentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    material_id = serializers.UUIDField(read_only=True)
    location_id = serializers.UUIDField(read_only=True)
    lot_id = serializers.UUIDField(read_only=True, allow_null=True)
    stock_movement_id = serializers.UUIDField(read_only=True)
    stock_count_id = serializers.UUIDField(read_only=True, allow_null=True)
    adjusted_by_id = serializers.UUIDField(read_only=True)
    quantity_delta = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )

    class Meta:
        model = StockAdjustment
        fields = [
            "id",
            "material_id",
            "location_id",
            "lot_id",
            "quantity_delta",
            "reason",
            "stock_movement_id",
            "stock_count_id",
            "adjusted_by_id",
            "request_id",
            "created_at",
        ]


class StockCountSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    material_id = serializers.UUIDField(read_only=True)
    location_id = serializers.UUIDField(read_only=True)
    lot_id = serializers.UUIDField(read_only=True, allow_null=True)
    counted_by_id = serializers.UUIDField(read_only=True)
    confirmed_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    system_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )
    counted_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )
    difference_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )

    class Meta:
        model = StockCount
        fields = [
            "id",
            "material_id",
            "location_id",
            "lot_id",
            "system_quantity",
            "counted_quantity",
            "difference_quantity",
            "status",
            "reason",
            "counted_by_id",
            "confirmed_by_id",
            "confirmed_at",
            "request_id",
            "created_at",
            "updated_at",
        ]


class MaterialUsageSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    material_id = serializers.UUIDField(read_only=True)
    location_id = serializers.UUIDField(read_only=True)
    lot_id = serializers.UUIDField(read_only=True, allow_null=True)
    reservation_id = serializers.UUIDField(read_only=True, allow_null=True)
    stock_movement_id = serializers.UUIDField(read_only=True)
    reference_id = serializers.UUIDField(read_only=True, allow_null=True)
    recorded_by_id = serializers.UUIDField(read_only=True)
    quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )

    class Meta:
        model = MaterialUsage
        fields = [
            "id",
            "material_id",
            "location_id",
            "lot_id",
            "reservation_id",
            "quantity",
            "unit",
            "stock_movement_id",
            "reference_type",
            "reference_id",
            "recorded_by_id",
            "request_id",
            "created_at",
        ]


class StockBalanceSerializer(serializers.Serializer):
    material_id = serializers.UUIDField()
    material_code = serializers.CharField()
    material_name = serializers.CharField()
    unit = serializers.CharField()
    location_id = serializers.UUIDField()
    location_code = serializers.CharField()
    warehouse_id = serializers.UUIDField()
    warehouse_code = serializers.CharField()
    physical_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    reserved_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    available_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    minimum_stock_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        allow_null=True,
    )
    low_stock = serializers.BooleanField()
    last_sequence_number = serializers.IntegerField()


# --- Input serializers -------------------------------------------------------


class MaterialCategoryCreateSerializer(RequestIdMixin):
    code = serializers.RegexField(
        CODE_REGEX, max_length=MAX_CODE_LENGTH, allow_blank=False
    )
    name = serializers.CharField(max_length=MAX_NAME_LENGTH, allow_blank=False)
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True, default=""
    )
    is_active = serializers.BooleanField(required=False, default=True)


class MaterialCategoryUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(
        max_length=MAX_NAME_LENGTH, allow_blank=False, required=False
    )
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(key in attrs for key in ("name", "description", "is_active")):
            raise serializers.ValidationError(
                "At least one of name, description or is_active is required."
            )
        return attrs


class WarehouseCreateSerializer(RequestIdMixin):
    code = serializers.RegexField(
        CODE_REGEX, max_length=MAX_CODE_LENGTH, allow_blank=False
    )
    name = serializers.CharField(max_length=MAX_NAME_LENGTH, allow_blank=False)
    address = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True, default=""
    )
    is_active = serializers.BooleanField(required=False, default=True)


class WarehouseUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(
        max_length=MAX_NAME_LENGTH, allow_blank=False, required=False
    )
    address = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(key in attrs for key in ("name", "address", "is_active")):
            raise serializers.ValidationError(
                "At least one of name, address or is_active is required."
            )
        return attrs


class LocationCreateSerializer(RequestIdMixin):
    warehouse = serializers.UUIDField()
    code = serializers.RegexField(
        CODE_REGEX, max_length=MAX_CODE_LENGTH, allow_blank=False
    )
    name = serializers.CharField(max_length=MAX_NAME_LENGTH, allow_blank=False)
    is_active = serializers.BooleanField(required=False, default=True)


class LocationUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(
        max_length=MAX_NAME_LENGTH, allow_blank=False, required=False
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(key in attrs for key in ("name", "is_active")):
            raise serializers.ValidationError(
                "At least one of name or is_active is required."
            )
        return attrs


class MaterialCreateSerializer(RequestIdMixin):
    category = serializers.UUIDField()
    code = serializers.RegexField(
        CODE_REGEX, max_length=MAX_CODE_LENGTH, allow_blank=False
    )
    name = serializers.CharField(max_length=MAX_NAME_LENGTH, allow_blank=False)
    unit = serializers.CharField(max_length=MAX_UNIT_LENGTH, allow_blank=False)
    minimum_stock_quantity = serializers.DecimalField(
        min_value=Decimal("0"), required=False, allow_null=True, **_QUANTITY_KWARGS
    )
    is_lot_tracked = serializers.BooleanField(required=False, default=False)
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True, default=""
    )
    is_active = serializers.BooleanField(required=False, default=True)


class MaterialUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(
        max_length=MAX_NAME_LENGTH, allow_blank=False, required=False
    )
    unit = serializers.CharField(
        max_length=MAX_UNIT_LENGTH, allow_blank=False, required=False
    )
    minimum_stock_quantity = serializers.DecimalField(
        min_value=Decimal("0"), required=False, allow_null=True, **_QUANTITY_KWARGS
    )
    is_lot_tracked = serializers.BooleanField(required=False)
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(
            key in attrs
            for key in (
                "name",
                "unit",
                "minimum_stock_quantity",
                "is_lot_tracked",
                "description",
                "is_active",
            )
        ):
            raise serializers.ValidationError("At least one field must be updated.")
        return attrs


class LotCreateSerializer(RequestIdMixin):
    material = serializers.UUIDField()
    code = serializers.CharField(max_length=MAX_LOT_CODE_LENGTH, allow_blank=False)
    expires_on = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True, default=""
    )
    is_active = serializers.BooleanField(required=False, default=True)


class LotUpdateSerializer(RequestIdMixin):
    expires_on = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(key in attrs for key in ("expires_on", "notes", "is_active")):
            raise serializers.ValidationError(
                "At least one of expires_on, notes or is_active is required."
            )
        return attrs


class StockReceiptCreateSerializer(RequestIdMixin):
    material = serializers.UUIDField()
    location = serializers.UUIDField()
    quantity = serializers.DecimalField(
        min_value=Decimal("0.001"), **_QUANTITY_KWARGS
    )
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH, allow_blank=False)
    lot = serializers.UUIDField(required=False, allow_null=True)
    reference_type = serializers.CharField(
        max_length=MAX_REFERENCE_TYPE_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    reference_id = serializers.UUIDField(required=False, allow_null=True)


class StockTransferCreateSerializer(RequestIdMixin):
    material = serializers.UUIDField()
    from_location = serializers.UUIDField()
    to_location = serializers.UUIDField()
    quantity = serializers.DecimalField(
        min_value=Decimal("0.001"), **_QUANTITY_KWARGS
    )
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH, allow_blank=False)
    lot = serializers.UUIDField(required=False, allow_null=True)


class StockAdjustmentCreateSerializer(RequestIdMixin):
    material = serializers.UUIDField()
    location = serializers.UUIDField()
    quantity_delta = serializers.DecimalField(**_QUANTITY_KWARGS)
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH, allow_blank=False)
    lot = serializers.UUIDField(required=False, allow_null=True)


class StockReservationCreateSerializer(RequestIdMixin):
    material = serializers.UUIDField()
    location = serializers.UUIDField()
    order = serializers.UUIDField()
    quantity = serializers.DecimalField(
        min_value=Decimal("0.001"), **_QUANTITY_KWARGS
    )
    production_job_id = serializers.UUIDField(required=False, allow_null=True)
    lot = serializers.UUIDField(required=False, allow_null=True)


class StockReservationReleaseSerializer(RequestIdMixin):
    release_reason = serializers.CharField(
        max_length=MAX_REASON_LENGTH, required=False, allow_blank=True, default=""
    )


class StockCountCreateSerializer(RequestIdMixin):
    material = serializers.UUIDField()
    location = serializers.UUIDField()
    counted_quantity = serializers.DecimalField(
        min_value=Decimal("0"), **_QUANTITY_KWARGS
    )
    lot = serializers.UUIDField(required=False, allow_null=True)
    reason = serializers.CharField(
        max_length=MAX_REASON_LENGTH, required=False, allow_blank=True, default=""
    )


class StockCountConfirmSerializer(RequestIdMixin):
    reason = serializers.CharField(
        max_length=MAX_REASON_LENGTH, required=False, allow_blank=True, default=""
    )
