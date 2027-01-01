"""Bounded read-only querysets for support resources."""

from __future__ import annotations

from apps.support.models import (
    Conversation,
    ConversationMessage,
    ModerationEvent,
    SupportTicket,
    TicketMessage,
)


def _filter_ticket_params(queryset, params):
    for field in ("status", "category", "priority"):
        value = (params.get(field) or "").strip()
        if value:
            queryset = queryset.filter(**{field: value})
    assigned_to = (params.get("assigned_to") or "").strip()
    if assigned_to:
        if assigned_to.lower() == "unassigned":
            queryset = queryset.filter(assigned_to__isnull=True)
        else:
            queryset = queryset.filter(assigned_to_id=assigned_to)
    customer = (params.get("customer") or "").strip()
    if customer:
        queryset = queryset.filter(customer_id=customer)
    order = (params.get("order") or "").strip()
    if order:
        queryset = queryset.filter(order_id=order)
    return queryset


def customer_tickets_queryset(customer, params=None):
    queryset = SupportTicket.objects.filter(customer=customer).select_related(
        "order"
    )
    return _filter_ticket_params(queryset, params or {})


def customer_ticket_queryset(customer):
    return SupportTicket.objects.filter(customer=customer).select_related("order")


def customer_ticket_messages_queryset(ticket):
    return (
        TicketMessage.objects.filter(
            ticket=ticket,
            is_internal_note=False,
            moderation_status="visible",
        )
        .select_related("author")
        .prefetch_related("attachments")
        .order_by("created_at")
    )


def staff_tickets_queryset(params=None):
    queryset = SupportTicket.objects.select_related(
        "customer", "order", "assigned_to", "created_by", "closed_by"
    )
    return _filter_ticket_params(queryset, params or {})


def staff_ticket_messages_queryset(ticket):
    return (
        TicketMessage.objects.filter(ticket=ticket)
        .select_related("author")
        .prefetch_related("attachments")
        .order_by("created_at")
    )


def _filter_conversation_params(queryset, params):
    for field in ("status",):
        value = (params.get(field) or "").strip()
        if value:
            queryset = queryset.filter(**{field: value})
    assigned_to = (params.get("assigned_to") or "").strip()
    if assigned_to:
        if assigned_to.lower() == "unassigned":
            queryset = queryset.filter(assigned_to__isnull=True)
        else:
            queryset = queryset.filter(assigned_to_id=assigned_to)
    customer = (params.get("customer") or "").strip()
    if customer:
        queryset = queryset.filter(customer_id=customer)
    order = (params.get("order") or "").strip()
    if order:
        queryset = queryset.filter(order_id=order)
    return queryset


def customer_conversations_queryset(customer, params=None):
    queryset = Conversation.objects.filter(customer=customer).select_related(
        "order"
    )
    return _filter_conversation_params(queryset, params or {})


def customer_conversation_queryset(customer):
    return Conversation.objects.filter(customer=customer).select_related("order")


def customer_conversation_messages_queryset(conversation):
    return (
        ConversationMessage.objects.filter(
            conversation=conversation, moderation_status="visible"
        )
        .select_related("sender")
        .order_by("created_at")
    )


def staff_conversations_queryset(params=None):
    queryset = Conversation.objects.select_related(
        "customer", "order", "assigned_to", "created_by", "closed_by"
    )
    return _filter_conversation_params(queryset, params or {})


def staff_conversation_messages_queryset(conversation):
    return (
        ConversationMessage.objects.filter(conversation=conversation)
        .select_related("sender")
        .order_by("created_at")
    )


def moderation_events_queryset(params=None):
    params = params or {}
    queryset = ModerationEvent.objects.select_related(
        "reporter", "moderator"
    ).order_by("-created_at")
    for field in ("target_type", "action"):
        value = (params.get(field) or "").strip()
        if value:
            queryset = queryset.filter(**{field: value})
    target_id = (params.get("target_id") or "").strip()
    if target_id:
        queryset = queryset.filter(target_id=target_id)
    return queryset
