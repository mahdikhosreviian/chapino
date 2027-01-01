"""Bounded read-only querysets for the audit query APIs."""

from __future__ import annotations

import uuid

from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog, DataAccessLog, SecurityEvent


def _parse_bound(raw: str, field: str):
    # ``parse_datetime`` accepts date-only ISO strings as midnight, which would
    # make an inclusive ``created_to=YYYY-MM-DD`` bound exclude most of that
    # day. Detect date-only bounds first and compare by calendar date.
    if len(raw) == 10:
        day = parse_date(raw)
        if day is not None:
            return "date", day
    value = parse_datetime(raw)
    if value is not None:
        if timezone.is_naive(value):
            value = timezone.make_aware(
                value, timezone.get_current_timezone()
            )
        return "datetime", value
    day = parse_date(raw)
    if day is None:
        raise ValidationError({field: ["Invalid date or datetime."]})
    return "date", day


def _apply_created_range(queryset, params):
    raw_from = (params.get("created_from") or "").strip()
    raw_to = (params.get("created_to") or "").strip()
    if raw_from:
        kind, value = _parse_bound(raw_from, "created_from")
        if kind == "datetime":
            queryset = queryset.filter(created_at__gte=value)
        else:
            queryset = queryset.filter(created_at__date__gte=value)
    if raw_to:
        kind, value = _parse_bound(raw_to, "created_to")
        if kind == "datetime":
            queryset = queryset.filter(created_at__lte=value)
        else:
            queryset = queryset.filter(created_at__date__lte=value)
    return queryset


def _apply_filters(queryset, params, *, text_fields):
    for field in text_fields:
        value = params.get(field)
        if value:
            queryset = queryset.filter(**{field: value})
    actor_id = (params.get("actor") or "").strip()
    if actor_id:
        try:
            parsed_actor = uuid.UUID(actor_id)
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValidationError(
                {"actor": ["Invalid actor UUID."]}
            ) from exc
        queryset = queryset.filter(actor_id=parsed_actor)
    return _apply_created_range(queryset, params)


def audit_log_queryset(params=None):
    params = params or {}
    queryset = AuditLog.objects.select_related("actor")
    return _apply_filters(
        queryset,
        params,
        text_fields=("action", "entity_type", "entity_id", "request_id"),
    )


def security_event_queryset(params=None):
    params = params or {}
    queryset = SecurityEvent.objects.select_related("actor")
    return _apply_filters(
        queryset,
        params,
        text_fields=("event_type", "outcome", "request_id"),
    )


def data_access_queryset(params=None):
    params = params or {}
    queryset = DataAccessLog.objects.select_related("actor")
    return _apply_filters(
        queryset,
        params,
        text_fields=("access_type", "entity_type", "entity_id", "request_id"),
    )
