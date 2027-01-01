"""Bounded read-only querysets for notifications."""

from __future__ import annotations

from django.db.models import Count, Q

from apps.notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationPreference,
    NotificationProvider,
    NotificationTemplate,
)


def own_notifications_queryset(user, params=None):
    params = params or {}
    queryset = Notification.objects.filter(recipient=user)
    event_type = (params.get("event_type") or "").strip()
    if event_type:
        queryset = queryset.filter(event_type=event_type)
    source_type = (params.get("source_type") or "").strip()
    if source_type:
        queryset = queryset.filter(source_type=source_type)
    unread = (params.get("unread") or "").strip().lower()
    if unread in {"1", "true", "yes"}:
        queryset = queryset.filter(read_at__isnull=True)
    elif unread in {"0", "false", "no"}:
        queryset = queryset.filter(read_at__isnull=False)
    return queryset


def own_preferences_queryset(user):
    return NotificationPreference.objects.filter(user=user)


def templates_queryset(params=None):
    params = params or {}
    queryset = NotificationTemplate.objects.all()
    for field in ("event_type", "channel"):
        value = (params.get(field) or "").strip()
        if value:
            queryset = queryset.filter(**{field: value})
    is_active = (params.get("is_active") or "").strip().lower()
    if is_active in {"1", "true", "yes"}:
        queryset = queryset.filter(is_active=True)
    elif is_active in {"0", "false", "no"}:
        queryset = queryset.filter(is_active=False)
    return queryset


def providers_queryset(params=None):
    params = params or {}
    queryset = NotificationProvider.objects.all()
    channel = (params.get("channel") or "").strip()
    if channel:
        queryset = queryset.filter(channel=channel)
    return queryset


def deliveries_queryset(params=None):
    params = params or {}
    queryset = NotificationDelivery.objects.select_related(
        "notification", "notification__recipient", "provider"
    )
    for field in ("channel", "status"):
        value = (params.get(field) or "").strip()
        if value:
            queryset = queryset.filter(**{field: value})
    notification_id = (params.get("notification") or "").strip()
    if notification_id:
        queryset = queryset.filter(notification_id=notification_id)
    return queryset


def unread_notification_count(user) -> int:
    return Notification.objects.filter(
        recipient=user, read_at__isnull=True
    ).count()
