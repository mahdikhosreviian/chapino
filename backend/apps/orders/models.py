"""Orders domain models and database-level integrity constraints.

All models use UUID primary keys and UTC timestamps. Financial amounts are
integer Toman (``TOM``); no floating-point money fields exist. PostgreSQL
triggers in migration 0002 enforce immutability, append-only history/events,
no hard deletion and quote-reuse prevention.
"""

from __future__ import annotations

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .constants import (
    CURRENCY_TOMAN,
    HASH_REGEX,
    MAX_CITY_LENGTH,
    MAX_EMAIL_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTE_LENGTH,
    MAX_ORDER_NUMBER_LENGTH,
    MAX_PHONE_LENGTH,
    MAX_POSTAL_CODE_LENGTH,
    MAX_PROVINCE_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    ORDER_NUMBER_REGEX,
    CancellationRequestStatus,
    FulfillmentMode,
    NoteVisibility,
    OrderChannel,
    OrderItemKind,
    OrderStatus,
    RevisionType,
)
from apps.pricing.constants import MAX_QUANTITY_DECIMAL_PLACES, MAX_QUANTITY_DIGITS

MAX_IDEMPOTENCY_OPERATION_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_ID_LENGTH = 128
MAX_EVENT_TYPE_LENGTH = 100
MAX_SYSTEM_ACTOR_LENGTH = 100
MAX_ORDER_REFERENCE_LENGTH = 128
MAX_TEXT_LENGTH = 4000
MIN_QUANTITY = 1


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


def _hash_constraint(field_name: str, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__regex": HASH_REGEX}),
        name=name,
    )


class Order(BaseModel):
    order_number = models.CharField(
        max_length=MAX_ORDER_NUMBER_LENGTH, unique=True
    )
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        related_name="orders",
    )
    customer_group = models.ForeignKey(
        "customers.CustomerGroup",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    status = models.CharField(
        max_length=32,
        choices=OrderStatus.choices,
        default=OrderStatus.AWAITING_PAYMENT,
        db_index=True,
    )
    currency = models.CharField(max_length=3, default=CURRENCY_TOMAN)
    subtotal_toman = models.BigIntegerField(default=0)
    adjustments_total_toman = models.BigIntegerField(default=0)
    grand_total_toman = models.BigIntegerField(default=0)
    current_revision_number = models.PositiveIntegerField(default=1)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    on_hold_at = models.DateTimeField(null=True, blank=True)
    on_hold_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    on_hold_reason = models.TextField(blank=True, default="")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    cancellation_reason = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("convert_pricequote", "Can convert an accepted quote to an order"),
            ("change_orderstatus", "Can perform active order status transitions"),
            ("revise_order", "Can create order revisions"),
            ("add_ordernote", "Can add order notes"),
            (
                "request_order_cancellation",
                "Can request order cancellation on behalf of customers",
            ),
            (
                "review_order_cancellation",
                "Can review and decide order cancellation requests",
            ),
        ]
        indexes = [
            models.Index(
                fields=["customer", "status", "created_at"],
                name="ord_cust_status_created_idx",
            ),
            models.Index(
                fields=["status", "created_at"],
                name="ord_status_created_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(order_number__regex=ORDER_NUMBER_REGEX),
                name="orders_order_number_format",
            ),
            _enum_constraint("status", OrderStatus.choices, "orders_order_status_valid"),
            models.CheckConstraint(
                condition=Q(currency=CURRENCY_TOMAN),
                name="orders_order_currency_toman",
            ),
            models.CheckConstraint(
                condition=Q(subtotal_toman__gte=0),
                name="orders_order_subtotal_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(grand_total_toman__gte=0),
                name="orders_order_grand_total_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(
                    grand_total_toman=(
                        F("subtotal_toman") + F("adjustments_total_toman")
                    )
                ),
                name="orders_order_total_invariant",
            ),
            models.CheckConstraint(
                condition=Q(current_revision_number__gte=1),
                name="orders_order_revision_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status=OrderStatus.CANCELLED)
                    & Q(cancelled_at__isnull=False)
                    & Q(cancelled_by__isnull=False)
                    & Q(cancellation_reason__regex=r"\S")
                    | ~Q(status=OrderStatus.CANCELLED)
                    & Q(cancelled_at__isnull=True)
                    & Q(cancelled_by__isnull=True)
                    & Q(cancellation_reason="")
                ),
                name="orders_order_cancellation_metadata",
            ),
        ]

    def __str__(self) -> str:
        return self.order_number


class OrderSource(BaseModel):
    order = models.OneToOneField(
        Order, on_delete=models.PROTECT, related_name="source"
    )
    channel = models.CharField(max_length=16, choices=OrderChannel.choices)
    quote = models.OneToOneField(
        "pricing.PriceQuote",
        on_delete=models.PROTECT,
        related_name="order_source",
    )
    quote_request = models.ForeignKey(
        "pricing.PriceQuoteRequest",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        constraints = [
            _enum_constraint("channel", OrderChannel.choices, "orders_source_channel_valid"),
        ]

    def __str__(self) -> str:
        return f"{self.order.order_number} ({self.channel})"


class OrderRevision(BaseModel):
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="revisions"
    )
    revision_number = models.PositiveIntegerField()
    previous_revision = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="next_revision",
    )
    source_quote = models.ForeignKey(
        "pricing.PriceQuote",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="order_revisions",
    )
    revision_type = models.CharField(
        max_length=16, choices=RevisionType.choices
    )
    fulfillment_mode = models.CharField(
        max_length=16, choices=FulfillmentMode.choices
    )
    change_reason = models.TextField(blank=True, default="")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )
    snapshot = models.JSONField()
    snapshot_hash = models.CharField(max_length=64)
    diff = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["order", "revision_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "revision_number"],
                name="uniq_order_revision_number",
            ),
            models.UniqueConstraint(
                fields=["previous_revision"],
                condition=Q(previous_revision__isnull=False),
                name="uniq_order_revision_successor",
            ),
            models.UniqueConstraint(
                fields=["source_quote"],
                condition=Q(source_quote__isnull=False),
                name="uniq_order_revision_source_quote",
            ),
            models.CheckConstraint(
                condition=Q(revision_number__gte=1),
                name="orders_revision_number_positive",
            ),
            _enum_constraint(
                "revision_type", RevisionType.choices, "orders_revision_type_valid"
            ),
            _enum_constraint(
                "fulfillment_mode",
                FulfillmentMode.choices,
                "orders_revision_fulfillment_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(revision_number=1, revision_type=RevisionType.INITIAL)
                    & Q(previous_revision__isnull=True)
                    & Q(source_quote__isnull=False)
                    | Q(revision_number__gt=1)
                    & Q(previous_revision__isnull=False)
                    & (
                        Q(
                            revision_type=RevisionType.METADATA,
                            source_quote__isnull=True,
                        )
                        | Q(
                            revision_type=RevisionType.PRICED,
                            source_quote__isnull=False,
                        )
                    )
                ),
                name="orders_revision_metadata_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(revision_number=1)
                    | Q(change_reason__regex=r"\S")
                ),
                name="orders_revision_reason_required",
            ),
            _hash_constraint("snapshot_hash", "orders_revision_hash_valid"),
        ]

    def __str__(self) -> str:
        return f"{self.order.order_number} rev {self.revision_number}"


class OrderItem(BaseModel):
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="items"
    )
    revision = models.ForeignKey(
        OrderRevision, on_delete=models.PROTECT, related_name="items"
    )
    line_number = models.PositiveIntegerField()
    item_kind = models.CharField(max_length=16, choices=OrderItemKind.choices)
    product = models.ForeignKey(
        "catalog.Product",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    service_code = models.ForeignKey(
        "pricing.PricingServiceCode",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    source_quote_item = models.ForeignKey(
        "pricing.PriceQuoteItem",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    quantity = models.DecimalField(
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        validators=[MinValueValidator(MIN_QUANTITY)],
    )
    selected_production_method = models.ForeignKey(
        "catalog.ProductionMethod",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    attribute_values = models.JSONField(default=dict, blank=True)
    attribute_schema_snapshot = models.JSONField(default=dict, blank=True)
    input_snapshot = models.JSONField(default=dict, blank=True)
    rate_formula_snapshot = models.JSONField(default=dict, blank=True)
    customer_visible_breakdown = models.JSONField(default=dict, blank=True)
    line_total_toman = models.BigIntegerField(default=0)
    currency = models.CharField(max_length=3, default=CURRENCY_TOMAN)

    class Meta:
        ordering = ["revision", "line_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["revision", "line_number"],
                name="uniq_order_item_line_number",
            ),
            models.CheckConstraint(
                condition=Q(line_number__gte=1),
                name="orders_item_line_number_positive",
            ),
            _enum_constraint(
                "item_kind", OrderItemKind.choices, "orders_item_kind_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        item_kind=OrderItemKind.PRODUCT,
                        product__isnull=False,
                        service_code__isnull=True,
                    )
                    | Q(
                        item_kind=OrderItemKind.SERVICE,
                        product__isnull=True,
                        service_code__isnull=False,
                    )
                ),
                name="orders_item_target_matches_kind",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=MIN_QUANTITY),
                name="orders_item_quantity_minimum",
            ),
            models.CheckConstraint(
                condition=Q(line_total_toman__gte=0),
                name="orders_item_total_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(currency=CURRENCY_TOMAN),
                name="orders_item_currency_toman",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.order.order_number} line {self.line_number}"


class OrderContactSnapshot(BaseModel):
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="contact_snapshots"
    )
    revision = models.OneToOneField(
        OrderRevision, on_delete=models.PROTECT, related_name="contact_snapshot"
    )
    receiver_name = models.CharField(max_length=MAX_NAME_LENGTH)
    phone = models.CharField(max_length=MAX_PHONE_LENGTH)
    email = models.EmailField(max_length=MAX_EMAIL_LENGTH, blank=True, default="")

    class Meta:
        constraints = [
            _nonblank_constraint(
                "receiver_name", "orders_contact_receiver_not_blank"
            ),
            _nonblank_constraint("phone", "orders_contact_phone_not_blank"),
        ]


class OrderAddressSnapshot(BaseModel):
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="address_snapshots"
    )
    revision = models.OneToOneField(
        OrderRevision, on_delete=models.PROTECT, related_name="address_snapshot"
    )
    receiver_name = models.CharField(max_length=MAX_NAME_LENGTH)
    receiver_phone = models.CharField(max_length=MAX_PHONE_LENGTH)
    province = models.CharField(max_length=MAX_PROVINCE_LENGTH)
    city = models.CharField(max_length=MAX_CITY_LENGTH)
    postal_code = models.CharField(max_length=MAX_POSTAL_CODE_LENGTH)
    address_line = models.TextField()

    class Meta:
        constraints = [
            _nonblank_constraint(
                "receiver_name", "orders_address_receiver_not_blank"
            ),
            _nonblank_constraint(
                "receiver_phone", "orders_address_phone_not_blank"
            ),
            _nonblank_constraint("province", "orders_address_province_not_blank"),
            _nonblank_constraint("city", "orders_address_city_not_blank"),
            _nonblank_constraint(
                "postal_code", "orders_address_postal_not_blank"
            ),
            _nonblank_constraint(
                "address_line", "orders_address_line_not_blank"
            ),
        ]


class OrderStatusHistory(BaseModel):
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="status_history"
    )
    sequence = models.PositiveIntegerField()
    from_status = models.CharField(
        max_length=32, choices=OrderStatus.choices, null=True, blank=True
    )
    to_status = models.CharField(max_length=32, choices=OrderStatus.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    system_actor = models.CharField(
        max_length=MAX_SYSTEM_ACTOR_LENGTH, blank=True, default=""
    )
    reason = models.TextField(blank=True, default="")
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["order", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "sequence"],
                name="uniq_order_status_history_sequence",
            ),
            models.CheckConstraint(
                condition=Q(sequence__gte=1),
                name="orders_status_history_sequence_positive",
            ),
            _enum_constraint(
                "to_status", OrderStatus.choices, "orders_status_history_to_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(from_status__isnull=True)
                    | Q(from_status__in=[v for v, _ in OrderStatus.choices])
                ),
                name="orders_status_history_from_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(from_status__isnull=True, sequence=1)
                    | Q(from_status__isnull=False)
                ),
                name="orders_status_history_initial_sequence",
            ),
            models.CheckConstraint(
                condition=(
                    Q(actor__isnull=False)
                    | Q(system_actor__regex=r"\S")
                ),
                name="orders_status_history_actor_required",
            ),
        ]


class OrderEvent(BaseModel):
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="events"
    )
    sequence = models.PositiveIntegerField()
    event_type = models.CharField(max_length=MAX_EVENT_TYPE_LENGTH)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    system_actor = models.CharField(
        max_length=MAX_SYSTEM_ACTOR_LENGTH, blank=True, default=""
    )
    payload = models.JSONField(default=dict, blank=True)
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["order", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "sequence"],
                name="uniq_order_event_sequence",
            ),
            models.CheckConstraint(
                condition=Q(sequence__gte=1),
                name="orders_event_sequence_positive",
            ),
            _nonblank_constraint("event_type", "orders_event_type_not_blank"),
            models.CheckConstraint(
                condition=(
                    Q(actor__isnull=False)
                    | Q(system_actor__regex=r"\S")
                ),
                name="orders_event_actor_required",
            ),
        ]


class OrderNote(BaseModel):
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="notes"
    )
    visibility = models.CharField(
        max_length=20, choices=NoteVisibility.choices
    )
    body = models.TextField()
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="order_notes",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            _enum_constraint(
                "visibility", NoteVisibility.choices, "orders_note_visibility_valid"
            ),
            _nonblank_constraint("body", "orders_note_body_not_blank"),
        ]


class OrderCancellationRequest(BaseModel):
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="cancellation_requests"
    )
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="order_cancellation_requests",
    )
    initiated_by_staff = models.BooleanField(default=False)
    status = models.CharField(
        max_length=16,
        choices=CancellationRequestStatus.choices,
        default=CancellationRequestStatus.PENDING,
        db_index=True,
    )
    reason = models.TextField()
    previous_order_status = models.CharField(
        max_length=32, choices=OrderStatus.choices
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    decision_reason = models.TextField(blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["order"],
                condition=Q(status=CancellationRequestStatus.PENDING),
                name="uniq_pending_cancellation_request_per_order",
            ),
            _enum_constraint(
                "status",
                CancellationRequestStatus.choices,
                "orders_cancellation_status_valid",
            ),
            _nonblank_constraint(
                "reason", "orders_cancellation_reason_not_blank"
            ),
            models.CheckConstraint(
                condition=Q(
                    previous_order_status__in=[
                        OrderStatus.AWAITING_PAYMENT,
                        OrderStatus.ON_HOLD,
                    ]
                ),
                name="orders_cancellation_previous_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=CancellationRequestStatus.PENDING,
                        reviewer__isnull=True,
                        reviewed_at__isnull=True,
                        decision_reason="",
                    )
                    | Q(
                        status__in=[
                            CancellationRequestStatus.APPROVED,
                            CancellationRequestStatus.REJECTED,
                        ],
                        reviewer__isnull=False,
                        reviewed_at__isnull=False,
                        decision_reason__regex=r"\S",
                    )
                    | Q(
                        status=CancellationRequestStatus.WITHDRAWN,
                        reviewer__isnull=True,
                        reviewed_at__isnull=False,
                    )
                ),
                name="orders_cancellation_decision_metadata",
            ),
        ]


class OrderIdempotencyRecord(BaseModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="order_idempotency_records",
    )
    actor_scope = models.CharField(max_length=128)
    operation = models.CharField(max_length=MAX_IDEMPOTENCY_OPERATION_LENGTH)
    idempotency_key = models.CharField(max_length=MAX_IDEMPOTENCY_KEY_LENGTH)
    request_hash = models.CharField(max_length=64)
    result_type = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH)
    result_id = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_ID_LENGTH)
    response_hash = models.CharField(max_length=64)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor_scope", "operation", "idempotency_key"],
                name="uniq_order_idempotency_scope_operation_key",
            ),
            _nonblank_constraint(
                "actor_scope", "orders_idempotency_scope_not_blank"
            ),
            _nonblank_constraint(
                "operation", "orders_idempotency_operation_not_blank"
            ),
            _nonblank_constraint(
                "idempotency_key", "orders_idempotency_key_not_blank"
            ),
            _nonblank_constraint(
                "result_type", "orders_idempotency_result_type_not_blank"
            ),
            _nonblank_constraint(
                "result_id", "orders_idempotency_result_id_not_blank"
            ),
            _hash_constraint(
                "request_hash", "orders_idempotency_request_hash_valid"
            ),
            _hash_constraint(
                "response_hash", "orders_idempotency_response_hash_valid"
            ),
        ]
