"""API serializers for orders.

Customer serializers never expose internal notes, internal breakdowns, staff
actors, raw snapshots/hashes, audit data or other customers' data. Staff
serializers are permission-gated and expose operational metadata without
secrets or raw internal pricing snapshots. All monetary fields are integer
Toman; quantities are decimal strings.
"""

from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.orders.constants import (
    FulfillmentMode,
    NoteVisibility,
    OrderChannel,
    OrderStatus,
)
from apps.orders.models import (
    Order,
    OrderCancellationRequest,
    OrderItem,
    OrderNote,
    OrderRevision,
    OrderStatusHistory,
)
from apps.orders.selectors import (
    address_snapshot_for,
    contact_snapshot_for,
    current_revision_for,
    source_for,
)
from apps.pricing.api.serializers import QuoteArtworkSerializer

MAX_QUANTITY_DIGITS = 18
MAX_QUANTITY_DECIMAL_PLACES = 6


class StrictSerializerMixin:
    """Reject unknown and read-only input fields instead of ignoring them."""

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


class StrictIntegerField(serializers.IntegerField):
    """Integer input that rejects JSON booleans and floating-point numbers."""

    def to_internal_value(self, data):
        if isinstance(data, bool) or isinstance(data, float):
            raise serializers.ValidationError(
                "An integer value is required; floats are not accepted."
            )
        return super().to_internal_value(data)


# --- Request serializers ----------------------------------------------------


class RequestIdSerializer(StrictSerializer):
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class OrderContactInputSerializer(StrictSerializer):
    receiver_name = serializers.CharField(
        max_length=150, required=False, allow_blank=False
    )
    phone = serializers.CharField(
        max_length=20, required=False, allow_blank=False
    )
    email = serializers.EmailField(
        max_length=254, required=False, allow_blank=True
    )


class OrderAddressInputSerializer(StrictSerializer):
    receiver_name = serializers.CharField(max_length=150, allow_blank=False)
    receiver_phone = serializers.CharField(max_length=20, allow_blank=False)
    province = serializers.CharField(max_length=100, allow_blank=False)
    city = serializers.CharField(max_length=100, allow_blank=False)
    postal_code = serializers.CharField(max_length=20, allow_blank=False)
    address_line = serializers.CharField(max_length=4000, allow_blank=False)


class CustomerOrderConvertSerializer(StrictSerializer):
    quote = serializers.UUIDField()
    contact = OrderContactInputSerializer(required=False)
    address_id = serializers.UUIDField(required=False, allow_null=True)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class StaffOrderConvertSerializer(StrictSerializer):
    quote = serializers.UUIDField()
    channel = serializers.ChoiceField(
        choices=[
            (OrderChannel.IN_PERSON, "In person"),
            (OrderChannel.ADMIN_CREATED, "Admin created"),
        ]
    )
    fulfillment_mode = serializers.ChoiceField(choices=FulfillmentMode.choices)
    contact = OrderContactInputSerializer(required=False)
    address_id = serializers.UUIDField(required=False, allow_null=True)
    address = OrderAddressInputSerializer(required=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class OrderTransitionSerializer(StrictSerializer):
    target_status = serializers.ChoiceField(choices=OrderStatus.choices)
    expected_status = serializers.ChoiceField(choices=OrderStatus.choices)
    expected_revision = StrictIntegerField(min_value=1)
    reason = serializers.CharField(max_length=2000, allow_blank=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class OrderRevisionCreateSerializer(StrictSerializer):
    expected_revision = StrictIntegerField(min_value=1)
    change_reason = serializers.CharField(max_length=2000, allow_blank=False)
    new_quote = serializers.UUIDField(required=False, allow_null=True)
    fulfillment_mode = serializers.ChoiceField(
        choices=FulfillmentMode.choices, required=False
    )
    contact = OrderContactInputSerializer(required=False)
    address_id = serializers.UUIDField(required=False, allow_null=True)
    address = OrderAddressInputSerializer(required=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class OrderNoteCreateSerializer(StrictSerializer):
    visibility = serializers.ChoiceField(choices=NoteVisibility.choices)
    body = serializers.CharField(max_length=4000, allow_blank=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class OrderCancellationRequestCreateSerializer(StrictSerializer):
    reason = serializers.CharField(max_length=2000, allow_blank=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class OrderCancellationWithdrawSerializer(StrictSerializer):
    reason = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


class OrderCancellationDecisionSerializer(StrictSerializer):
    decision_reason = serializers.CharField(max_length=2000, allow_blank=False)
    request_id = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )


# --- Shared output serializers ---------------------------------------------


class OrderContactSerializer(serializers.Serializer):
    receiver_name = serializers.CharField(read_only=True)
    phone = serializers.CharField(read_only=True)
    email = serializers.EmailField(read_only=True, allow_blank=True)


class OrderAddressSerializer(serializers.Serializer):
    receiver_name = serializers.CharField(read_only=True)
    receiver_phone = serializers.CharField(read_only=True)
    province = serializers.CharField(read_only=True)
    city = serializers.CharField(read_only=True)
    postal_code = serializers.CharField(read_only=True)
    address_line = serializers.CharField(read_only=True)


class OrderVisibleAmountSerializer(serializers.Serializer):
    label = serializers.CharField(read_only=True)
    amount_toman = serializers.IntegerField(read_only=True)


def _safe_visible_entries(entries) -> list[dict]:
    result = []
    if not isinstance(entries, list):
        return result
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        label = entry.get("label")
        amount = entry.get("amount_toman")
        if (
            isinstance(label, str)
            and isinstance(amount, int)
            and not isinstance(amount, bool)
        ):
            result.append({"label": label, "amount_toman": amount})
    return result


def _target_parts(item: OrderItem) -> tuple[str, str, str]:
    revision = item.revision
    mapping = getattr(revision, "_order_target_by_line", None)
    if mapping is None:
        mapping = {}
        snapshot = revision.snapshot if isinstance(revision.snapshot, dict) else {}
        quote_snapshot = snapshot.get("quote_snapshot")
        if isinstance(quote_snapshot, dict):
            entries = quote_snapshot.get("items")
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict):
                        mapping[entry.get("line_number")] = entry.get("target") or {}
        revision._order_target_by_line = mapping
    target = mapping.get(item.line_number) or {}
    kind = target.get("kind") or item.item_kind
    if kind == "product":
        name = target.get("name")
        reference = target.get("sku")
        if not name and item.product_id:
            name = item.product.name
        if not reference and item.product_id:
            reference = item.product.sku
    else:
        name = target.get("label")
        reference = target.get("code")
        if not name and item.service_code_id:
            name = item.service_code.label
        if not reference and item.service_code_id:
            reference = item.service_code.code
    return str(kind or ""), str(name or ""), str(reference or "")


class OrderItemTargetMixin:
    @extend_schema_field(OpenApiTypes.STR)
    def get_target_kind(self, obj) -> str:
        return _target_parts(obj)[0]

    @extend_schema_field(OpenApiTypes.STR)
    def get_target_name(self, obj) -> str:
        return _target_parts(obj)[1]

    @extend_schema_field(OpenApiTypes.STR)
    def get_target_reference(self, obj) -> str:
        return _target_parts(obj)[2]

    @extend_schema_field(OrderVisibleAmountSerializer(many=True))
    def get_components(self, obj):
        entries = (obj.customer_visible_breakdown or {}).get("components", [])
        return _safe_visible_entries(entries)

    @extend_schema_field(OrderVisibleAmountSerializer(many=True))
    def get_adjustments(self, obj):
        entries = (obj.customer_visible_breakdown or {}).get("adjustments", [])
        return _safe_visible_entries(entries)


class CustomerOrderItemSerializer(OrderItemTargetMixin, serializers.Serializer):
    line_number = serializers.IntegerField(read_only=True)
    kind = serializers.CharField(source="item_kind", read_only=True)
    target_kind = serializers.SerializerMethodField()
    target_name = serializers.SerializerMethodField()
    target_reference = serializers.SerializerMethodField()
    quantity = serializers.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        coerce_to_string=True,
        read_only=True,
    )
    components = serializers.SerializerMethodField()
    adjustments = serializers.SerializerMethodField()
    line_total_toman = serializers.IntegerField(read_only=True)


class StaffOrderItemSerializer(OrderItemTargetMixin, serializers.Serializer):
    line_number = serializers.IntegerField(read_only=True)
    kind = serializers.CharField(source="item_kind", read_only=True)
    target_kind = serializers.SerializerMethodField()
    target_name = serializers.SerializerMethodField()
    target_reference = serializers.SerializerMethodField()
    quantity = serializers.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        coerce_to_string=True,
        read_only=True,
    )
    selected_production_method_id = serializers.UUIDField(
        read_only=True, allow_null=True
    )
    attribute_values = serializers.JSONField(read_only=True)
    components = serializers.SerializerMethodField()
    adjustments = serializers.SerializerMethodField()
    line_total_toman = serializers.IntegerField(read_only=True)
    currency = serializers.CharField(read_only=True)


class CustomerOrderNoteSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    visibility = serializers.CharField(read_only=True)
    body = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class StaffOrderNoteSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    visibility = serializers.CharField(read_only=True)
    body = serializers.CharField(read_only=True)
    author_id = serializers.UUIDField(read_only=True)
    request_id = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class CustomerOrderStatusHistorySerializer(serializers.Serializer):
    sequence = serializers.IntegerField(read_only=True)
    from_status = serializers.CharField(read_only=True, allow_null=True)
    to_status = serializers.CharField(read_only=True)
    reason = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class StaffOrderStatusHistorySerializer(serializers.Serializer):
    sequence = serializers.IntegerField(read_only=True)
    from_status = serializers.CharField(read_only=True, allow_null=True)
    to_status = serializers.CharField(read_only=True)
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)
    system_actor = serializers.CharField(read_only=True)
    reason = serializers.CharField(read_only=True)
    request_id = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class StaffOrderRevisionSerializer(serializers.Serializer):
    revision_number = serializers.IntegerField(read_only=True)
    revision_type = serializers.CharField(read_only=True)
    fulfillment_mode = serializers.CharField(read_only=True)
    source_quote_id = serializers.UUIDField(read_only=True, allow_null=True)
    previous_revision_number = serializers.SerializerMethodField()
    change_reason = serializers.CharField(read_only=True)
    actor_id = serializers.UUIDField(read_only=True)
    diff = serializers.JSONField(read_only=True)
    request_id = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)

    @extend_schema_field(OpenApiTypes.INT)
    def get_previous_revision_number(self, obj) -> int | None:
        return (
            obj.previous_revision.revision_number
            if obj.previous_revision_id
            else None
        )


class CustomerCancellationRequestSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    order_status = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    reason = serializers.CharField(read_only=True)
    previous_order_status = serializers.CharField(read_only=True)
    decision_reason = serializers.CharField(read_only=True)
    reviewed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)

    @extend_schema_field(OpenApiTypes.STR)
    def get_order_status(self, obj) -> str:
        return obj.order.status


class StaffCancellationRequestSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    order_status = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    requester_id = serializers.UUIDField(read_only=True)
    initiated_by_staff = serializers.BooleanField(read_only=True)
    reason = serializers.CharField(read_only=True)
    previous_order_status = serializers.CharField(read_only=True)
    reviewer_id = serializers.UUIDField(read_only=True, allow_null=True)
    decision_reason = serializers.CharField(read_only=True)
    reviewed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    request_id = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)

    @extend_schema_field(OpenApiTypes.STR)
    def get_order_status(self, obj) -> str:
        return obj.order.status


# --- Order serializers ------------------------------------------------------


class CustomerOrderSummarySerializer(serializers.ModelSerializer):
    channel = serializers.SerializerMethodField()
    fulfillment_mode = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "id",
            "order_number",
            "status",
            "channel",
            "fulfillment_mode",
            "currency",
            "subtotal_toman",
            "adjustments_total_toman",
            "grand_total_toman",
            "current_revision_number",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    @extend_schema_field({"type": "string", "nullable": True})
    def get_channel(self, obj):
        source = source_for(obj)
        return source.channel if source is not None else None

    @extend_schema_field({"type": "string", "nullable": True})
    def get_fulfillment_mode(self, obj):
        revision = current_revision_for(obj)
        return revision.fulfillment_mode if revision is not None else None


class CustomerOrderDetailSerializer(CustomerOrderSummarySerializer):
    artwork = QuoteArtworkSerializer(source="source.quote_request.artwork", read_only=True, allow_null=True)
    contact = serializers.SerializerMethodField()
    address = serializers.SerializerMethodField()
    items = serializers.SerializerMethodField()
    notes = serializers.SerializerMethodField()
    status_history = serializers.SerializerMethodField()
    cancellation_requests = serializers.SerializerMethodField()
    confirmed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    cancelled_at = serializers.DateTimeField(read_only=True, allow_null=True)
    cancellation_reason = serializers.CharField(read_only=True)

    class Meta(CustomerOrderSummarySerializer.Meta):
        fields = [
            *CustomerOrderSummarySerializer.Meta.fields,
            "artwork",
            "contact",
            "address",
            "items",
            "notes",
            "status_history",
            "cancellation_requests",
            "confirmed_at",
            "cancelled_at",
            "cancellation_reason",
        ]
        read_only_fields = fields

    def _revision(self, obj):
        return current_revision_for(obj)

    @extend_schema_field(OrderContactSerializer(allow_null=True))
    def get_contact(self, obj):
        snapshot = contact_snapshot_for(self._revision(obj))
        return OrderContactSerializer(snapshot).data if snapshot is not None else None

    @extend_schema_field(OrderAddressSerializer(allow_null=True))
    def get_address(self, obj):
        snapshot = address_snapshot_for(self._revision(obj))
        return OrderAddressSerializer(snapshot).data if snapshot is not None else None

    @extend_schema_field(CustomerOrderItemSerializer(many=True))
    def get_items(self, obj):
        revision = self._revision(obj)
        if revision is None:
            return []
        return CustomerOrderItemSerializer(
            revision.items.all(), many=True
        ).data

    @extend_schema_field(CustomerOrderNoteSerializer(many=True))
    def get_notes(self, obj):
        notes = [
            note
            for note in obj.notes.all()
            if note.visibility == NoteVisibility.CUSTOMER_VISIBLE
        ]
        return CustomerOrderNoteSerializer(notes, many=True).data

    @extend_schema_field(CustomerOrderStatusHistorySerializer(many=True))
    def get_status_history(self, obj):
        return CustomerOrderStatusHistorySerializer(
            obj.status_history.all(), many=True
        ).data

    @extend_schema_field(CustomerCancellationRequestSerializer(many=True))
    def get_cancellation_requests(self, obj):
        return CustomerCancellationRequestSerializer(
            obj.cancellation_requests.all(), many=True
        ).data


class StaffOrderSummarySerializer(serializers.ModelSerializer):
    channel = serializers.SerializerMethodField()
    fulfillment_mode = serializers.SerializerMethodField()
    customer_id = serializers.UUIDField(read_only=True)
    customer_group_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "order_number",
            "status",
            "channel",
            "fulfillment_mode",
            "customer_id",
            "customer_group_id",
            "currency",
            "subtotal_toman",
            "adjustments_total_toman",
            "grand_total_toman",
            "current_revision_number",
            "created_by_id",
            "confirmed_at",
            "on_hold_at",
            "cancelled_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    @extend_schema_field({"type": "string", "nullable": True})
    def get_channel(self, obj):
        source = source_for(obj)
        return source.channel if source is not None else None

    @extend_schema_field({"type": "string", "nullable": True})
    def get_fulfillment_mode(self, obj):
        revision = current_revision_for(obj)
        return revision.fulfillment_mode if revision is not None else None


class StaffOrderDetailSerializer(StaffOrderSummarySerializer):
    artwork = QuoteArtworkSerializer(source="source.quote_request.artwork", read_only=True, allow_null=True)
    contact = serializers.SerializerMethodField()
    address = serializers.SerializerMethodField()
    items = serializers.SerializerMethodField()
    notes = serializers.SerializerMethodField()
    status_history = serializers.SerializerMethodField()
    cancellation_requests = serializers.SerializerMethodField()
    revisions = serializers.SerializerMethodField()
    on_hold_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    on_hold_reason = serializers.CharField(read_only=True)
    cancelled_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    cancellation_reason = serializers.CharField(read_only=True)

    class Meta(StaffOrderSummarySerializer.Meta):
        fields = [
            *StaffOrderSummarySerializer.Meta.fields,
            "artwork",
            "contact",
            "address",
            "items",
            "notes",
            "status_history",
            "cancellation_requests",
            "revisions",
            "on_hold_by_id",
            "on_hold_reason",
            "cancelled_by_id",
            "cancellation_reason",
        ]
        read_only_fields = fields

    def _revision(self, obj):
        return current_revision_for(obj)

    @extend_schema_field(OrderContactSerializer(allow_null=True))
    def get_contact(self, obj):
        snapshot = contact_snapshot_for(self._revision(obj))
        return OrderContactSerializer(snapshot).data if snapshot is not None else None

    @extend_schema_field(OrderAddressSerializer(allow_null=True))
    def get_address(self, obj):
        snapshot = address_snapshot_for(self._revision(obj))
        return OrderAddressSerializer(snapshot).data if snapshot is not None else None

    @extend_schema_field(StaffOrderItemSerializer(many=True))
    def get_items(self, obj):
        revision = self._revision(obj)
        if revision is None:
            return []
        return StaffOrderItemSerializer(revision.items.all(), many=True).data

    @extend_schema_field(StaffOrderNoteSerializer(many=True))
    def get_notes(self, obj):
        return StaffOrderNoteSerializer(obj.notes.all(), many=True).data

    @extend_schema_field(StaffOrderStatusHistorySerializer(many=True))
    def get_status_history(self, obj):
        return StaffOrderStatusHistorySerializer(
            obj.status_history.all(), many=True
        ).data

    @extend_schema_field(StaffCancellationRequestSerializer(many=True))
    def get_cancellation_requests(self, obj):
        return StaffCancellationRequestSerializer(
            obj.cancellation_requests.all(), many=True
        ).data

    @extend_schema_field(StaffOrderRevisionSerializer(many=True))
    def get_revisions(self, obj):
        return StaffOrderRevisionSerializer(obj.revisions.all(), many=True).data

