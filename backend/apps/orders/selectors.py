"""Read-side query helpers for the Orders domain.

Selectors keep complex prefetching out of views and serializers. Ownership
filtering for customer routes is always applied in the queryset, so missing and
cross-customer resources produce the same generic 404 response.
"""

from __future__ import annotations

import django_filters
from django.db.models import Prefetch

from .constants import OrderChannel, OrderStatus
from .models import (
    Order,
    OrderAddressSnapshot,
    OrderCancellationRequest,
    OrderContactSnapshot,
    OrderItem,
    OrderNote,
    OrderRevision,
    OrderSource,
    OrderStatusHistory,
)


class OrderFilter(django_filters.FilterSet):
    status = django_filters.ChoiceFilter(choices=OrderStatus.choices)
    created_after = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="gte"
    )
    created_before = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="lte"
    )
    customer = django_filters.UUIDFilter(field_name="customer_id")
    channel = django_filters.ChoiceFilter(
        field_name="source__channel", choices=OrderChannel.choices
    )

    class Meta:
        model = Order
        fields = ["status", "created_after", "created_before", "customer", "channel"]


class CustomerOrderFilter(django_filters.FilterSet):
    status = django_filters.ChoiceFilter(choices=OrderStatus.choices)
    created_after = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="gte"
    )
    created_before = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="lte"
    )

    class Meta:
        model = Order
        fields = ["status", "created_after", "created_before"]


def order_list_queryset():
    """Order list queryset with lightweight current-revision prefetch."""

    revision_summaries = OrderRevision.objects.only(
        "id",
        "order_id",
        "revision_number",
        "revision_type",
        "fulfillment_mode",
        "source_quote_id",
        "created_at",
    ).order_by("revision_number")
    return Order.objects.select_related(
        "customer__user",
        "customer_group",
        "created_by",
        "on_hold_by",
        "cancelled_by",
        "source__quote",
    ).prefetch_related(
        Prefetch(
            "revisions",
            queryset=revision_summaries,
            to_attr="revision_summaries",
        )
    )


def order_detail_queryset():
    """Order detail queryset with revisions, items, snapshots and history."""

    revisions = (
        OrderRevision.objects.select_related(
            "source_quote", "actor", "previous_revision", "order"
        )
        .prefetch_related(
            Prefetch(
                "items",
                queryset=OrderItem.objects.select_related(
                    "product",
                    "service_code",
                    "selected_production_method",
                    "revision",
                ).order_by("line_number"),
            ),
            "contact_snapshot",
            "address_snapshot",
        )
        .order_by("revision_number")
    )
    notes = OrderNote.objects.select_related("author").order_by("-created_at")
    history = OrderStatusHistory.objects.select_related("actor").order_by(
        "sequence"
    )
    cancellations = OrderCancellationRequest.objects.select_related(
        "requester", "reviewer"
    ).order_by("-created_at")
    return Order.objects.select_related(
        "customer__user",
        "customer_group",
        "created_by",
        "on_hold_by",
        "cancelled_by",
        "source__quote",
        "source__quote_request__artwork",
    ).prefetch_related(
        Prefetch("revisions", queryset=revisions),
        Prefetch("notes", queryset=notes),
        Prefetch("status_history", queryset=history),
        Prefetch("cancellation_requests", queryset=cancellations),
    )


def customer_order_queryset(user):
    if user is None or not getattr(user, "pk", None):
        return Order.objects.none()
    return order_list_queryset().filter(customer__user=user)


def customer_order_detail_queryset(user):
    if user is None or not getattr(user, "pk", None):
        return Order.objects.none()
    return order_detail_queryset().filter(customer__user=user)


def staff_order_queryset():
    return order_list_queryset()


def staff_order_detail_queryset():
    return order_detail_queryset()


def current_revision_for(order) -> OrderRevision | None:
    """Return the order's current revision using prefetched data when present."""

    summaries = getattr(order, "revision_summaries", None)
    if summaries is not None:
        for revision in summaries:
            if revision.revision_number == order.current_revision_number:
                return revision
        return None
    prefetched = getattr(order, "_prefetched_objects_cache", {})
    revisions = prefetched.get("revisions")
    if revisions is not None:
        for revision in revisions:
            if revision.revision_number == order.current_revision_number:
                return revision
        return None
    return OrderRevision.objects.filter(
        order=order, revision_number=order.current_revision_number
    ).first()


def source_for(order) -> OrderSource | None:
    try:
        return order.source
    except OrderSource.DoesNotExist:
        return None


def contact_snapshot_for(revision) -> OrderContactSnapshot | None:
    if revision is None:
        return None
    try:
        return revision.contact_snapshot
    except OrderContactSnapshot.DoesNotExist:
        return None


def address_snapshot_for(revision) -> OrderAddressSnapshot | None:
    if revision is None:
        return None
    try:
        return revision.address_snapshot
    except OrderAddressSnapshot.DoesNotExist:
        return None
