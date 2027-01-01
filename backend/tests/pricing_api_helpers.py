"""API helpers for Phase 4 pricing tests (synthetic, non-operational data)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, Permission
from django.utils import timezone
from rest_framework.test import APIClient

from tests.catalog_helpers import make_product, unique_suffix
from tests.pricing_helpers import (
    grant_pricing_permissions,
    make_component,
    make_rule,
    make_version,
)
from tests.pricing_helpers import publish_version as publish_direct
from tests.utils import authenticate, create_staff

SECRET_MARKER = "SECRET-INTERNAL-COST-NOTE"
INTERNAL_LABEL = "Internal production cost"


def api_client_for(user) -> APIClient:
    client = APIClient()
    authenticate(client, user)
    return client


def make_pricing_staff(*codenames: str):
    """Create a staff actor with only the named pricing permissions."""

    staff = create_staff(
        username=f"pricing-api-staff-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
    )
    if codenames:
        grant_pricing_permissions(staff, *codenames)
    return staff


def make_all_pricing_staff():
    staff = create_staff(
        username=f"pricing-api-all-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
    )
    return grant_all_pricing_permissions(staff)


def _clear_perm_cache(user) -> None:
    for attr in ("_perm_cache", "_user_perm_cache", "_group_perm_cache"):
        if hasattr(user, attr):
            delattr(user, attr)


def grant_pricing_permission_rows(user, *codenames: str):
    """Attach exact pricing permissions (no role mapping is implied)."""

    permissions = Permission.objects.filter(
        content_type__app_label="pricing", codename__in=codenames
    )
    found = set(permissions.values_list("codename", flat=True))
    missing = sorted(set(codenames) - found)
    assert not missing, f"Missing pricing permissions: {missing}"
    user.user_permissions.add(*permissions)
    _clear_perm_cache(user)
    return user


def grant_all_pricing_permissions(user):
    group = Group.objects.create(name=f"pricing-all-{unique_suffix()}")
    group.permissions.set(
        Permission.objects.filter(content_type__app_label="pricing")
    )
    user.groups.add(group)
    _clear_perm_cache(user)
    return user


def make_published_catalog(*, base_price_toman: int = 1000, minimum_charge_toman: int = 800):
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=base_price_toman,
        minimum_charge_toman=minimum_charge_toman,
        minimum_quantity=Decimal("1"),
    )
    make_component(
        version,
        "internal-cost",
        label=INTERNAL_LABEL,
        component_type="outsourced_supplier",
        pricing_basis="fixed",
        rate_amount=Decimal("250"),
        is_customer_visible=False,
        internal_notes=SECRET_MARKER,
    )
    make_component(
        version,
        "visible-design",
        label="Visible design",
        component_type="design",
        pricing_basis="fixed",
        rate_amount=Decimal("50"),
        is_customer_visible=True,
    )
    publish_direct(version)
    return product, rule, version


def quote_issue_body(product, customer, *, request_id: str = "req-issue-1"):
    return {
        "customer": str(customer.id),
        "items": [
            {
                "product": str(product.id),
                "quantity": "1",
                "attributes": {},
            }
        ],
        "request_id": request_id,
    }


def post_quote_issue(
    client,
    product,
    customer,
    *,
    key: str = "quote-issue-key-01",
    request_id: str = "req-issue-1",
    quantity: str = "1",
):
    body = quote_issue_body(product, customer, request_id=request_id)
    body["items"][0]["quantity"] = quantity
    return client.post(
        "/api/v1/pricing/admin/quotes/",
        body,
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
