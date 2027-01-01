"""Delivery domain models and database constraints.

All shipping costs are integer Toman (``TOM``), never invented or computed.
PostgreSQL triggers in migration 0002 enforce immutable snapshots, controlled
status transitions, one active shipment per order and append-only
confirmations.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.common.domain import CODE_REGEX, HASH_REGEX
from apps.common.models import BaseModel

from .constants import (
    CURRENCY_TOMAN,
    MAX_ADDRESS_LINE_LENGTH,
    MAX_CITY_LENGTH,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_EMAIL_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_IDEMPOTENCY_OPERATION_LENGTH,
    MAX_IDEMPOTENCY_RESULT_ID_LENGTH,
    MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_PHONE_LENGTH,
    MAX_POSTAL_CODE_LENGTH,
    MAX_PROVINCE_LENGTH,
    MAX_REASON_LENGTH,
    MAX_TRACKING_CODE_LENGTH,
    MAX_URL_TEMPLATE_LENGTH,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
    SHIPMENT_NUMBER_REGEX,
    DeliveryMethod,
    ShipmentStatus,
    ShippingProviderType,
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


class ShippingProvider(BaseModel):
    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    provider_type = models.CharField(
        max_length=16, choices=ShippingProviderType.choices
    )
    phone = models.CharField(max_length=MAX_PHONE_LENGTH, blank=True, default="")
    email = models.EmailField(max_length=MAX_EMAIL_LENGTH, blank=True, default="")
    tracking_url_template = models.CharField(
        max_length=MAX_URL_TEMPLATE_LENGTH, blank=True, default=""
    )
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")

    class Meta:
        ordering = ["code"]
        permissions = [
            ("manage_shipping_setup", "Can manage shipping providers and rates"),
            ("manage_shipment", "Can create and manage shipments"),
            ("execute_delivery", "Can execute shipment dispatch and transit"),
            ("confirm_delivery", "Can confirm delivery completion"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="delivery_provider_code_format",
            ),
            _nonblank_constraint("name", "delivery_provider_name_nonblank"),
            _enum_constraint(
                "provider_type",
                ShippingProviderType.choices,
                "delivery_provider_type_valid",
            ),
        ]


class ShippingRate(BaseModel):
    provider = models.ForeignKey(
        ShippingProvider, on_delete=models.PROTECT, related_name="rates"
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    price_toman = models.BigIntegerField()
    is_active = models.BooleanField(default=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")

    class Meta:
        ordering = ["provider_id", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "code"],
                name="delivery_rate_provider_code_unique",
            ),
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="delivery_rate_code_format",
            ),
            _nonblank_constraint("name", "delivery_rate_name_nonblank"),
            models.CheckConstraint(
                condition=Q(price_toman__gt=0),
                name="delivery_rate_price_positive",
            ),
        ]


class Shipment(BaseModel):
    shipment_number = models.CharField(max_length=64, unique=True)
    order = models.ForeignKey(
        "orders.Order", on_delete=models.PROTECT, related_name="shipments"
    )
    delivery_method = models.CharField(
        max_length=16, choices=DeliveryMethod.choices
    )
    provider = models.ForeignKey(
        ShippingProvider,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="shipments",
    )
    rate = models.ForeignKey(
        ShippingRate,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="shipments",
    )
    shipping_cost_toman = models.BigIntegerField()
    currency = models.CharField(max_length=3, default=CURRENCY_TOMAN)
    status = models.CharField(
        max_length=16,
        choices=ShipmentStatus.choices,
        default=ShipmentStatus.PLANNED,
        db_index=True,
    )
    tracking_code = models.CharField(
        max_length=MAX_TRACKING_CODE_LENGTH, blank=True, default=""
    )
    failure_reason = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    cancellation_reason = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    dispatched_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="shipments_created",
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["order", "status"], name="del_shipment_order_status_idx"
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["order"],
                condition=~Q(status=ShipmentStatus.CANCELLED),
                name="delivery_one_active_shipment_per_order",
            ),
            models.CheckConstraint(
                condition=Q(shipment_number__regex=SHIPMENT_NUMBER_REGEX),
                name="delivery_shipment_number_format",
            ),
            _enum_constraint(
                "delivery_method",
                DeliveryMethod.choices,
                "delivery_shipment_method_valid",
            ),
            _enum_constraint(
                "status",
                ShipmentStatus.choices,
                "delivery_shipment_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(currency=CURRENCY_TOMAN),
                name="delivery_shipment_currency_toman",
            ),
            models.CheckConstraint(
                condition=Q(shipping_cost_toman__gte=0),
                name="delivery_shipment_cost_nonnegative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        delivery_method=DeliveryMethod.PICKUP,
                        provider__isnull=True,
                        rate__isnull=True,
                        shipping_cost_toman=0,
                    )
                    | Q(
                        delivery_method__in=[
                            DeliveryMethod.COURIER,
                            DeliveryMethod.FREIGHT,
                        ],
                        provider__isnull=False,
                    )
                ),
                name="delivery_shipment_method_provider_consistency",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=ShipmentStatus.PLANNED,
                        dispatched_at__isnull=True,
                        delivered_at__isnull=True,
                        cancelled_at__isnull=True,
                        failure_reason="",
                        cancellation_reason="",
                    )
                    | Q(
                        status__in=[
                            ShipmentStatus.DISPATCHED,
                            ShipmentStatus.IN_TRANSIT,
                        ],
                        dispatched_at__isnull=False,
                        delivered_at__isnull=True,
                        cancelled_at__isnull=True,
                        failure_reason="",
                        cancellation_reason="",
                    )
                    | Q(
                        status=ShipmentStatus.DELIVERED,
                        dispatched_at__isnull=False,
                        delivered_at__isnull=False,
                        cancelled_at__isnull=True,
                        failure_reason="",
                        cancellation_reason="",
                    )
                    | Q(
                        status=ShipmentStatus.FAILED,
                        dispatched_at__isnull=False,
                        delivered_at__isnull=True,
                        cancelled_at__isnull=True,
                        cancellation_reason="",
                        failure_reason__regex=r"\S",
                    )
                    | Q(
                        status=ShipmentStatus.CANCELLED,
                        dispatched_at__isnull=True,
                        delivered_at__isnull=True,
                        cancelled_at__isnull=False,
                        failure_reason="",
                        cancellation_reason__regex=r"\S",
                    )
                ),
                name="delivery_shipment_status_metadata",
            ),
        ]


class ShipmentItem(BaseModel):
    shipment = models.ForeignKey(
        Shipment, on_delete=models.PROTECT, related_name="items"
    )
    order_item = models.ForeignKey(
        "orders.OrderItem",
        on_delete=models.PROTECT,
        related_name="shipment_items",
    )
    line_number = models.PositiveIntegerField()
    description = models.TextField(max_length=MAX_DESCRIPTION_LENGTH)
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )

    class Meta:
        ordering = ["shipment", "line_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["shipment", "line_number"],
                name="delivery_shipment_item_line_unique",
            ),
            models.UniqueConstraint(
                fields=["shipment", "order_item"],
                name="delivery_shipment_item_order_item_unique",
            ),
            models.CheckConstraint(
                condition=Q(line_number__gte=1),
                name="delivery_shipment_item_line_positive",
            ),
            _nonblank_constraint(
                "description", "delivery_shipment_item_description_nonblank"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="delivery_shipment_item_quantity_positive",
            ),
        ]


class DeliveryAddressSnapshot(BaseModel):
    shipment = models.OneToOneField(
        Shipment, on_delete=models.PROTECT, related_name="address_snapshot"
    )
    receiver_name = models.CharField(max_length=MAX_NAME_LENGTH)
    receiver_phone = models.CharField(max_length=MAX_PHONE_LENGTH)
    province = models.CharField(max_length=MAX_PROVINCE_LENGTH)
    city = models.CharField(max_length=MAX_CITY_LENGTH)
    postal_code = models.CharField(max_length=MAX_POSTAL_CODE_LENGTH)
    address_line = models.TextField(max_length=MAX_ADDRESS_LINE_LENGTH)

    class Meta:
        constraints = [
            _nonblank_constraint(
                "receiver_name", "delivery_address_receiver_nonblank"
            ),
            _nonblank_constraint(
                "receiver_phone", "delivery_address_phone_nonblank"
            ),
            _nonblank_constraint("province", "delivery_address_province_nonblank"),
            _nonblank_constraint("city", "delivery_address_city_nonblank"),
            _nonblank_constraint("postal_code", "delivery_address_postal_nonblank"),
            _nonblank_constraint("address_line", "delivery_address_line_nonblank"),
        ]


class Delivery(BaseModel):
    shipment = models.OneToOneField(
        Shipment, on_delete=models.PROTECT, related_name="delivery"
    )
    responsible_person_name = models.CharField(max_length=MAX_NAME_LENGTH)
    tracking_code = models.CharField(
        max_length=MAX_TRACKING_CODE_LENGTH, blank=True, default=""
    )
    dispatched_at = models.DateTimeField()
    delivered_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    dispatched_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="deliveries_dispatched",
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-dispatched_at"]
        constraints = [
            _nonblank_constraint(
                "responsible_person_name",
                "delivery_responsible_person_nonblank",
            ),
            models.CheckConstraint(
                condition=Q(delivered_at__isnull=True)
                | Q(delivered_at__gte=F("dispatched_at")),
                name="delivery_delivered_after_dispatch",
            ),
        ]


class DeliveryConfirmation(BaseModel):
    delivery = models.OneToOneField(
        Delivery, on_delete=models.PROTECT, related_name="confirmation"
    )
    recipient_name = models.CharField(max_length=MAX_NAME_LENGTH)
    signature_recorded = models.BooleanField(default=False)
    proof_note = models.TextField(
        max_length=MAX_NOTES_LENGTH, blank=True, default=""
    )
    has_discrepancy = models.BooleanField(default=False)
    discrepancy_notes = models.TextField(
        max_length=MAX_NOTES_LENGTH, blank=True, default=""
    )
    has_damage = models.BooleanField(default=False)
    damage_notes = models.TextField(
        max_length=MAX_NOTES_LENGTH, blank=True, default=""
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="delivery_confirmations",
    )
    confirmed_at = models.DateTimeField()
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-confirmed_at"]
        constraints = [
            _nonblank_constraint(
                "recipient_name", "delivery_confirmation_recipient_nonblank"
            ),
            models.CheckConstraint(
                condition=(
                    Q(has_discrepancy=True, discrepancy_notes__regex=r"\S")
                    | Q(has_discrepancy=False, discrepancy_notes="")
                ),
                name="delivery_confirmation_discrepancy_notes",
            ),
            models.CheckConstraint(
                condition=(
                    Q(has_damage=True, damage_notes__regex=r"\S")
                    | Q(has_damage=False, damage_notes="")
                ),
                name="delivery_confirmation_damage_notes",
            ),
        ]


class DeliveryIdempotencyRecord(BaseModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="delivery_idempotency_records",
    )
    actor_scope = models.CharField(max_length=128)
    operation = models.CharField(max_length=MAX_IDEMPOTENCY_OPERATION_LENGTH)
    idempotency_key = models.CharField(max_length=MAX_IDEMPOTENCY_KEY_LENGTH)
    request_hash = models.CharField(max_length=64)
    result_type = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH)
    result_id = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_ID_LENGTH)
    response_hash = models.CharField(max_length=64)
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor_scope", "operation", "idempotency_key"],
                name="delivery_idempotency_scope_key_unique",
            ),
            models.CheckConstraint(
                condition=Q(request_hash__regex=HASH_REGEX),
                name="delivery_idempotency_request_hash_format",
            ),
            models.CheckConstraint(
                condition=Q(response_hash__regex=HASH_REGEX),
                name="delivery_idempotency_response_hash_format",
            ),
            _nonblank_constraint(
                "operation", "delivery_idempotency_operation_nonblank"
            ),
            _nonblank_constraint(
                "result_type", "delivery_idempotency_result_type_nonblank"
            ),
            _nonblank_constraint(
                "result_id", "delivery_idempotency_result_id_nonblank"
            ),
        ]
