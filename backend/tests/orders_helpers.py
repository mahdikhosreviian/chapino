"""Synthetic fixtures and helpers for Sprint 4 Orders tests.

All prices, discounts, names, phones and addresses here are arbitrary
engineering test values, not operational tariffs or customer data.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.utils import timezone
from rest_framework.test import APIClient

from apps.customers.models import CustomerAddress
from apps.orders import services as order_services
from apps.orders.constants import FulfillmentMode, OrderChannel
from apps.pricing.calculation import QuoteItemInput
from apps.pricing.models import (
    AdjustmentType,
    DiscountRule,
    PricingRuleVersion,
)
from apps.pricing.services import accept_quote, issue_quote
from tests.catalog_helpers import make_product, unique_suffix
from tests.pricing_helpers import (
    make_actor,
    make_component,
    make_rule,
    make_version,
)
from tests.pricing_helpers import publish_version as publish_direct
from tests.utils import authenticate, create_customer, create_staff

ORDER_PERMISSION_CODENAMES = (
    "view_order",
    "convert_pricequote",
    "change_orderstatus",
    "revise_order",
    "add_ordernote",
    "request_order_cancellation",
    "review_order_cancellation",
)

ADDRESS_BASE = {
    "label": "test-address",
    "receiver_name": "Test Receiver",
    "receiver_phone": "09121234567",
    "province": "Tehran",
    "city": "Tehran",
    "postal_code": "1234567890",
    "address_line": "Synthetic Street, No. 1",
}

ADDRESS_INPUT = {
    key: value for key, value in ADDRESS_BASE.items() if key != "label"
}


def api_client_for(user) -> APIClient:
    client = APIClient()
    authenticate(client, user)
    return client


def _clear_perm_cache(user) -> None:
    for attr in ("_perm_cache", "_user_perm_cache", "_group_perm_cache"):
        if hasattr(user, attr):
            delattr(user, attr)


def grant_order_permissions(user, *codenames: str):
    """Attach exact order permissions; no implicit role mapping."""

    permissions = Permission.objects.filter(
        content_type__app_label="orders", codename__in=codenames
    )
    found = set(permissions.values_list("codename", flat=True))
    missing = sorted(set(codenames) - found)
    assert not missing, f"Missing order permissions: {missing}"
    user.user_permissions.add(*permissions)
    _clear_perm_cache(user)
    return user


def make_order_staff(*codenames: str, **overrides):
    staff = create_staff(
        username=f"order-staff-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
        **overrides,
    )
    if codenames:
        grant_order_permissions(staff, *codenames)
    return staff


def make_order_customer(*, with_address: bool = True, is_default: bool = True):
    phone = f"0913{uuid.uuid4().int % 10_000_000:07d}"
    customer = create_customer(phone)
    if with_address:
        make_customer_address(customer, is_default=is_default)
    return customer


def make_customer_address(customer, *, is_default: bool = False, **overrides):
    values = {
        **ADDRESS_BASE,
        "label": f"addr-{unique_suffix()}",
    }
    values.update(overrides)
    return CustomerAddress.objects.create(
        customer=customer, is_default=is_default, **values
    )


def make_published_rule(
    *,
    base_price_toman: int = 1000,
    component_rate: Decimal = Decimal("250"),
    minimum_charge_toman: int | None = None,
    discount_amount_toman: int | None = None,
    **version_overrides,
) -> PricingRuleVersion:
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=base_price_toman,
        minimum_charge_toman=minimum_charge_toman,
        **version_overrides,
    )
    if component_rate is not None:
        make_component(
            version,
            f"component-{unique_suffix()}",
            pricing_basis="fixed",
            rate_amount=component_rate,
            is_customer_visible=True,
        )
    if discount_amount_toman is not None:
        DiscountRule.objects.create(
            version=version,
            code=f"discount-{unique_suffix()}",
            label="Synthetic test discount",
            discount_type=AdjustmentType.FIXED_AMOUNT,
            amount_toman=discount_amount_toman,
            stacking_behavior="exclusive",
            is_active=True,
        )
    publish_direct(version)
    version.refresh_from_db()
    version._order_test_product = product
    return version


def issue_test_quote(
    customer,
    *,
    issuer=None,
    quantity: str = "1",
    base_price_toman: int = 1000,
    component_rate: Decimal = Decimal("250"),
    discount_amount_toman: int | None = None,
    valid_for: timedelta = timedelta(days=1),
    accept: bool = True,
    accepted_by=None,
    key: str | None = None,
    product=None,
    version: PricingRuleVersion | None = None,
):
    """Issue and optionally accept a real pricing quote for order tests."""

    if version is None:
        version = make_published_rule(
            base_price_toman=base_price_toman,
            component_rate=component_rate,
            discount_amount_toman=discount_amount_toman,
        )
        product = getattr(version, "_order_test_product", None)
    if product is None:
        # Resolve the product through the rule version relationship.
        product = version.rule.product
    issuer = issuer or make_actor()
    key = key or f"order-quote-{unique_suffix()}"
    quote = issue_quote(
        actor=issuer,
        customer=customer,
        items=[QuoteItemInput(product=product, quantity=quantity)],
        idempotency_key=key,
        valid_for=valid_for,
        request_id=f"req-{unique_suffix()}",
    )
    if accept:
        quote = accept_quote(
            quote.id,
            actor=accepted_by or customer.user,
            idempotency_key=f"order-accept-{unique_suffix()}",
            request_id=f"req-accept-{unique_suffix()}",
        )
    return quote


def make_accepted_quote(customer, **kwargs):
    return issue_test_quote(customer, accept=True, **kwargs)


def create_order_from_quote(
    quote,
    *,
    actor=None,
    channel: str = OrderChannel.ONLINE,
    fulfillment_mode: str | None = None,
    contact: dict | None = None,
    address_id=None,
    address: dict | None = None,
    key: str | None = None,
    request_id: str = "",
):
    """Call the real conversion service with sensible defaults."""

    customer = quote.customer
    actor = actor or customer.user
    if channel == OrderChannel.ONLINE:
        fulfillment_mode = None
    elif fulfillment_mode is None:
        fulfillment_mode = FulfillmentMode.DELIVERY
    return order_services.convert_quote_to_order(
        actor=actor,
        quote_id=quote.id,
        channel=channel,
        idempotency_key=key or f"order-convert-{unique_suffix()}",
        fulfillment_mode=fulfillment_mode,
        contact=contact,
        address=address,
        address_id=address_id,
        customer=customer if channel == OrderChannel.ONLINE else None,
        request_id=request_id,
    )


def make_order_for_customer(customer, **kwargs):
    quote = make_accepted_quote(customer)
    order = create_order_from_quote(quote, **kwargs)
    return order, quote


def make_order_with_address(customer, **kwargs):
    address = customer.addresses.filter(is_default=True).first()
    quote = make_accepted_quote(customer)
    order = create_order_from_quote(
        quote, address_id=address.id if address else None, **kwargs
    )
    return order, quote, address


def make_order_via_api(client, customer, *, key: str | None = None, **kwargs):
    quote = make_accepted_quote(customer)
    address = customer.addresses.filter(is_default=True).first()
    payload = {}
    if address is not None:
        payload["address_id"] = str(address.id)
    payload.update(kwargs)
    response = client.post(
        "/api/v1/orders/from-quote/",
        {"quote": str(quote.id), **payload},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key or f"order-api-convert-{unique_suffix()}",
    )
    return quote, response
