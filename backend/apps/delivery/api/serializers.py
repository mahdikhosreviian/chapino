"""API serializers for the Delivery domain."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.delivery.constants import (
    MAX_CODE_LENGTH,
    MAX_EMAIL_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_PHONE_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_TRACKING_CODE_LENGTH,
    MAX_URL_TEMPLATE_LENGTH,
    DeliveryMethod,
    ShippingProviderType,
)
from apps.delivery.models import (
    Delivery,
    DeliveryAddressSnapshot,
    DeliveryConfirmation,
    Shipment,
    ShipmentItem,
    ShippingProvider,
    ShippingRate,
)

_TOMAN_MAX = 9_223_372_036_854_775_807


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


class NonNegativeTomanField(serializers.IntegerField):
    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", 0)
        kwargs.setdefault("max_value", _TOMAN_MAX)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, bool) or isinstance(data, float):
            raise serializers.ValidationError("Must be an integer Toman amount.")
        return super().to_internal_value(data)


class PositiveTomanField(serializers.IntegerField):
    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", 1)
        kwargs.setdefault("max_value", _TOMAN_MAX)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, bool) or isinstance(data, float):
            raise serializers.ValidationError("Must be an integer Toman amount.")
        return super().to_internal_value(data)


# --- Read serializers --------------------------------------------------------


class ShippingProviderSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)

    class Meta:
        model = ShippingProvider
        fields = [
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
        ]


class ShippingRateSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    provider_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = ShippingRate
        fields = [
            "id",
            "provider_id",
            "code",
            "name",
            "price_toman",
            "is_active",
            "notes",
            "created_at",
            "updated_at",
        ]


class ShipmentItemSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    shipment_id = serializers.UUIDField(read_only=True)
    order_item_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = ShipmentItem
        fields = [
            "id",
            "shipment_id",
            "order_item_id",
            "line_number",
            "description",
            "quantity",
            "created_at",
        ]


class DeliveryAddressSnapshotSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    shipment_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = DeliveryAddressSnapshot
        fields = [
            "id",
            "shipment_id",
            "receiver_name",
            "receiver_phone",
            "province",
            "city",
            "postal_code",
            "address_line",
            "created_at",
        ]


class DeliverySerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    shipment_id = serializers.UUIDField(read_only=True)
    dispatched_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Delivery
        fields = [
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
        ]


class DeliveryConfirmationSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    delivery_id = serializers.UUIDField(read_only=True)
    confirmed_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = DeliveryConfirmation
        fields = [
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
        ]


class ShipmentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    provider_id = serializers.UUIDField(read_only=True, allow_null=True)
    rate_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)
    items = ShipmentItemSerializer(many=True, read_only=True)
    address_snapshot = serializers.SerializerMethodField()

    class Meta:
        model = Shipment
        fields = [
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
        ]

    @extend_schema_field(DeliveryAddressSnapshotSerializer(allow_null=True))
    def get_address_snapshot(self, obj):
        try:
            snapshot = obj.address_snapshot
        except DeliveryAddressSnapshot.DoesNotExist:
            return None
        return DeliveryAddressSnapshotSerializer(snapshot).data


# --- Write serializers -------------------------------------------------------


class ShippingProviderCreateSerializer(RequestIdMixin):
    code = serializers.CharField(max_length=MAX_CODE_LENGTH)
    name = serializers.CharField(max_length=MAX_NAME_LENGTH)
    provider_type = serializers.ChoiceField(choices=ShippingProviderType.choices)
    phone = serializers.CharField(
        max_length=MAX_PHONE_LENGTH, required=False, allow_blank=True, default=""
    )
    email = serializers.EmailField(
        max_length=MAX_EMAIL_LENGTH, required=False, allow_blank=True, default=""
    )
    tracking_url_template = serializers.CharField(
        max_length=MAX_URL_TEMPLATE_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class ShippingProviderUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(max_length=MAX_NAME_LENGTH, required=False)
    provider_type = serializers.ChoiceField(
        choices=ShippingProviderType.choices, required=False
    )
    phone = serializers.CharField(
        max_length=MAX_PHONE_LENGTH, required=False, allow_blank=True
    )
    email = serializers.EmailField(
        max_length=MAX_EMAIL_LENGTH, required=False, allow_blank=True
    )
    tracking_url_template = serializers.CharField(
        max_length=MAX_URL_TEMPLATE_LENGTH, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True
    )


class ShippingRateCreateSerializer(RequestIdMixin):
    provider = serializers.UUIDField()
    code = serializers.CharField(max_length=MAX_CODE_LENGTH)
    name = serializers.CharField(max_length=MAX_NAME_LENGTH)
    price_toman = PositiveTomanField()
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class ShippingRateUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(max_length=MAX_NAME_LENGTH, required=False)
    price_toman = PositiveTomanField(required=False)
    is_active = serializers.BooleanField(required=False)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True
    )


class ShipmentCreateSerializer(RequestIdMixin):
    order = serializers.UUIDField()
    delivery_method = serializers.ChoiceField(choices=DeliveryMethod.choices)
    provider = serializers.UUIDField(required=False, allow_null=True, default=None)
    rate = serializers.UUIDField(required=False, allow_null=True, default=None)
    shipping_cost_toman = NonNegativeTomanField(
        required=False, allow_null=True, default=None
    )
    tracking_code = serializers.CharField(
        max_length=MAX_TRACKING_CODE_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class CancelShipmentSerializer(RequestIdMixin):
    cancellation_reason = serializers.CharField(max_length=MAX_REASON_LENGTH)


class DispatchShipmentSerializer(RequestIdMixin):
    responsible_person_name = serializers.CharField(max_length=MAX_NAME_LENGTH)
    tracking_code = serializers.CharField(
        max_length=MAX_TRACKING_CODE_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class InTransitShipmentSerializer(RequestIdMixin):
    tracking_code = serializers.CharField(
        max_length=MAX_TRACKING_CODE_LENGTH,
        required=False,
        allow_blank=True,
        allow_null=True,
        default=None,
    )


class FailShipmentSerializer(RequestIdMixin):
    failure_reason = serializers.CharField(max_length=MAX_REASON_LENGTH)


class ConfirmShipmentSerializer(RequestIdMixin):
    recipient_name = serializers.CharField(max_length=MAX_NAME_LENGTH)
    signature_recorded = serializers.BooleanField(required=False, default=False)
    proof_note = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )
    has_discrepancy = serializers.BooleanField(required=False, default=False)
    discrepancy_notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )
    has_damage = serializers.BooleanField(required=False, default=False)
    damage_notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )
