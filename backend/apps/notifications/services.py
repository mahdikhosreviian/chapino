"""Notification template, provider, dispatch, delivery and retry services."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, connection, transaction
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit.services import record_audit
from apps.common.domain import clean_request_id, clean_text, require_active_actor
from apps.notifications.errors import (
    ChannelUnavailable,
    DeliveryRetryExhausted,
    InvalidNotificationInput,
    InvalidNotificationTemplate,
    NotificationConflict,
    NotificationError,
    NotificationNotFound,
    NotificationPermissionDenied,
    NotificationRecipientUnavailable,
    NotificationTemplateInUse,
)
from apps.notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationPreference,
    NotificationProvider,
    NotificationTemplate,
)
from apps.notifications.sms.base import SMSProviderError, SMSProviderNotConfigured
from apps.notifications.sms.service import send_sms

from . import constants

logger = logging.getLogger("chapino.notifications")

_PLACEHOLDER_RE = re.compile(constants.PLACEHOLDER_PATTERN)
_ALLOWED_KEY_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _require_staff_perm(actor, permission: str):
    require_active_actor(actor, NotificationPermissionDenied)
    if not getattr(actor, "is_staff", False) or not actor.has_perm(permission):
        raise NotificationPermissionDenied(
            "You do not have permission for this notification operation."
        )
    return actor


def _require_active(actor):
    return require_active_actor(actor, NotificationPermissionDenied)


def _require_bool(value, field: str) -> bool:
    if not isinstance(value, bool):
        raise InvalidNotificationInput(f"{field} must be a boolean.", field=field)
    return value


def _require_text(value, field: str, *, max_length: int, required: bool = True) -> str:
    return clean_text(
        value,
        field,
        max_length=max_length,
        required=required,
        error_cls=InvalidNotificationInput,
    )


def _require_code(value, field: str = "code") -> str:
    text = _require_text(value, field, max_length=constants.MAX_CODE_LENGTH)
    if not re.fullmatch(constants.CODE_REGEX, text):
        raise InvalidNotificationInput(
            "code must start with a lowercase letter and contain only "
            "lowercase letters, digits and underscores (max 64).",
            field=field,
        )
    return text


def _require_channel(value) -> str:
    if value not in constants.CHANNEL_VALUES:
        raise InvalidNotificationInput("channel is invalid.", field="channel")
    return value


def _require_event_type(value, *, allow_blank: bool = False) -> str:
    if value in (None, "") and allow_blank:
        return ""
    if value not in constants.EVENT_VALUES:
        raise InvalidNotificationInput("event_type is invalid.", field="event_type")
    return value


def _require_provider_kind(value) -> str:
    if value not in constants.PROVIDER_KIND_VALUES:
        raise InvalidNotificationInput(
            "provider_kind is invalid.", field="provider_kind"
        )
    return value


def _has_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in constants.SENSITIVE_KEY_PARTS)


def _validate_placeholders(
    text: str, *, event_type: str, channel: str, field: str
) -> list[str]:
    if not isinstance(text, str):
        raise InvalidNotificationTemplate(f"{field} must be a string.", field=field)
    if "{%" in text or "%}" in text or "{#" in text or "#}" in text:
        raise InvalidNotificationTemplate(
            f"{field} contains unsupported template syntax.", field=field
        )
    names = []
    for match in _PLACEHOLDER_RE.finditer(text):
        name = match.group(1)
        if _has_sensitive_key(name):
            raise InvalidNotificationTemplate(
                f"{field} contains a sensitive placeholder.", field=field
            )
        allowed = constants.ALLOWED_PLACEHOLDERS.get(event_type, frozenset())
        if name not in allowed:
            raise InvalidNotificationTemplate(
                f"{field} contains a placeholder not allowed for this event.",
                field=field,
            )
        if channel == constants.Channel.SMS and _has_sensitive_key(name):
            raise InvalidNotificationTemplate(
                f"{field} contains a sensitive SMS placeholder.", field=field
            )
        names.append(name)
    residual = _PLACEHOLDER_RE.sub("", text)
    if (
        constants.PLACEHOLDER_START in residual
        or constants.PLACEHOLDER_END in residual
    ):
        raise InvalidNotificationTemplate(
            f"{field} contains malformed placeholders.", field=field
        )
    return names


def _validate_template_values(
    *, event_type, channel, subject_template, body_template
) -> tuple[str, str]:
    event_type = _require_event_type(event_type)
    channel = _require_channel(channel)
    subject_template = _require_text(
        subject_template or "",
        "subject_template",
        max_length=constants.MAX_SUBJECT_LENGTH,
        required=False,
    )
    body_template = _require_text(
        body_template,
        "body_template",
        max_length=constants.MAX_BODY_LENGTH,
        required=True,
    )
    if channel == constants.Channel.EMAIL and not subject_template.strip():
        raise InvalidNotificationTemplate(
            "Email templates require a subject_template.",
            field="subject_template",
        )
    _validate_placeholders(
        subject_template,
        event_type=event_type,
        channel=channel,
        field="subject_template",
    )
    _validate_placeholders(
        body_template,
        event_type=event_type,
        channel=channel,
        field="body_template",
    )
    return subject_template, body_template


def validate_template_text(*, event_type, channel, subject_template, body_template):
    """Public template validation used by tests and services."""

    return _validate_template_values(
        event_type=event_type,
        channel=channel,
        subject_template=subject_template,
        body_template=body_template,
    )


def _clean_context(event_type: str, context) -> dict:
    if context is None:
        context = {}
    if not isinstance(context, dict):
        raise InvalidNotificationInput("Notification context must be an object.")
    allowed = constants.ALLOWED_PLACEHOLDERS[event_type]
    result = {}
    for key, value in context.items():
        if not isinstance(key, str) or not _ALLOWED_KEY_RE.fullmatch(key):
            raise InvalidNotificationInput("Notification context key is invalid.")
        if _has_sensitive_key(key):
            raise InvalidNotificationInput(
                "Notification context must not contain sensitive fields."
            )
        if key not in allowed:
            raise InvalidNotificationInput(
                "Notification context contains a field not allowed for this event."
            )
        if isinstance(value, bool):
            result[key] = value
        elif isinstance(value, int):
            if value < -(2**63) or value > 2**63 - 1:
                raise InvalidNotificationInput("Notification context integer is out of range.")
            result[key] = value
        elif isinstance(value, str):
            if len(value) > 1000:
                raise InvalidNotificationInput("Notification context value is too long.")
            result[key] = value
        else:
            raise InvalidNotificationInput(
                "Notification context values must be scalar integers, strings or booleans."
            )
    return result


def _scalar_text(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value
    raise InvalidNotificationTemplate("Template values must be scalar.")

def render_template_text(text: str, context: dict, *, event_type: str, channel: str) -> str:
    _validate_placeholders(
        text, event_type=event_type, channel=channel, field="template"
    )
    clean = _clean_context(event_type, context)

    def replace(match):
        name = match.group(1)
        if name not in clean:
            raise InvalidNotificationTemplate(
                "A required template placeholder is missing.",
                field="body_template",
            )
        return _scalar_text(clean[name])

    return _PLACEHOLDER_RE.sub(replace, text)


# --- Templates ---------------------------------------------------------------


def _template_snapshot(template: NotificationTemplate) -> dict:
    return {
        "code": template.code,
        "event_type": template.event_type,
        "channel": template.channel,
        "name": template.name,
        "subject_template": template.subject_template,
        "body_template": template.body_template,
        "is_active": template.is_active,
    }


def create_template(*, actor, data: dict, request_id: str = ""):
    actor = _require_staff_perm(
        actor, constants.NOTIFICATION_PERMISSIONS["add_template"]
    )
    request_id = clean_request_id(request_id, InvalidNotificationInput)
    code = _require_code(data.get("code"))
    event_type = _require_event_type(data.get("event_type"))
    channel = _require_channel(data.get("channel"))
    name = _require_text(data.get("name"), "name", max_length=constants.MAX_NAME_LENGTH)
    subject_template, body_template = _validate_template_values(
        event_type=event_type,
        channel=channel,
        subject_template=data.get("subject_template", ""),
        body_template=data.get("body_template"),
    )
    is_active = _require_bool(data.get("is_active", True), "is_active")
    with transaction.atomic():
        if NotificationTemplate.objects.filter(code=code).exists():
            raise NotificationConflict("A template with this code already exists.", field="code")
        if NotificationTemplate.objects.filter(
            event_type=event_type, channel=channel
        ).exists():
            raise NotificationConflict(
                "A template already exists for this event and channel.",
                field="channel",
            )
        template = NotificationTemplate.objects.create(
            code=code,
            event_type=event_type,
            channel=channel,
            name=name,
            subject_template=subject_template,
            body_template=body_template,
            is_active=is_active,
            created_by=actor,
            updated_by=actor,
        )
        record_audit(
            action=constants.OPERATION_TEMPLATE_CREATE,
            entity_type="NotificationTemplate",
            entity_id=str(template.id),
            actor=actor,
            request_id=request_id,
            before={},
            after=_template_snapshot(template),
        )
        return template


def update_template(*, actor, template_id, data: dict, request_id: str = ""):
    actor = _require_staff_perm(
        actor, constants.NOTIFICATION_PERMISSIONS["change_template"]
    )
    request_id = clean_request_id(request_id, InvalidNotificationInput)
    with transaction.atomic():
        try:
            template = NotificationTemplate.objects.select_for_update().get(pk=template_id)
        except (NotificationTemplate.DoesNotExist, ValueError, TypeError) as exc:
            raise NotificationNotFound("The requested template does not exist.") from exc
        before = _template_snapshot(template)
        code = _require_code(data.get("code", template.code))
        event_type = _require_event_type(data.get("event_type", template.event_type))
        channel = _require_channel(data.get("channel", template.channel))
        name = _require_text(
            data.get("name", template.name), "name", max_length=constants.MAX_NAME_LENGTH
        )
        subject_template, body_template = _validate_template_values(
            event_type=event_type,
            channel=channel,
            subject_template=data.get("subject_template", template.subject_template),
            body_template=data.get("body_template", template.body_template),
        )
        is_active = _require_bool(data.get("is_active", template.is_active), "is_active")
        if (
            code != template.code
            and NotificationTemplate.objects.filter(code=code)
            .exclude(pk=template.pk)
            .exists()
        ):
            raise NotificationConflict("A template with this code already exists.", field="code")
        if (
            (event_type, channel) != (template.event_type, template.channel)
            and NotificationTemplate.objects.filter(
                event_type=event_type, channel=channel
            )
            .exclude(pk=template.pk)
            .exists()
        ):
            raise NotificationConflict(
                "A template already exists for this event and channel.",
                field="channel",
            )
        template.code = code
        template.event_type = event_type
        template.channel = channel
        template.name = name
        template.subject_template = subject_template
        template.body_template = body_template
        template.is_active = is_active
        template.updated_by = actor
        template.save()
        after = _template_snapshot(template)
        if before != after:
            record_audit(
                action=constants.OPERATION_TEMPLATE_UPDATE,
                entity_type="NotificationTemplate",
                entity_id=str(template.id),
                actor=actor,
                request_id=request_id,
                before=before,
                after=after,
            )
        return template


def delete_template(*, actor, template_id, request_id: str = ""):
    actor = _require_staff_perm(
        actor, constants.NOTIFICATION_PERMISSIONS["delete_template"]
    )
    request_id = clean_request_id(request_id, InvalidNotificationInput)
    with transaction.atomic():
        try:
            template = NotificationTemplate.objects.select_for_update().get(pk=template_id)
        except (NotificationTemplate.DoesNotExist, ValueError, TypeError) as exc:
            raise NotificationNotFound("The requested template does not exist.") from exc
        if Notification.objects.filter(template=template).exists():
            raise NotificationTemplateInUse()
        before = _template_snapshot(template)
        template_id_value = str(template.id)
        template.delete()
        record_audit(
            action=constants.OPERATION_TEMPLATE_DELETE,
            entity_type="NotificationTemplate",
            entity_id=template_id_value,
            actor=actor,
            request_id=request_id,
            before=before,
            after={},
        )


# --- Providers ---------------------------------------------------------------


def _provider_snapshot(provider: NotificationProvider) -> dict:
    return {
        "channel": provider.channel,
        "code": provider.code,
        "name": provider.name,
        "provider_kind": provider.provider_kind,
        "is_active": provider.is_active,
        "is_default": provider.is_default,
        "notes": provider.notes,
    }


def _lock_provider_catalog() -> None:
    """Serialize provider metadata changes.

    A single catalog lock keeps the per-channel single-default rule, code
    uniqueness and channel changes consistent without row-lock/advisory-lock
    ordering cycles. It is acquired before any provider row lock.
    """

    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)",
            ["notification_provider:catalog"],
        )


def create_provider(*, actor, data: dict, request_id: str = ""):
    actor = _require_staff_perm(
        actor, constants.NOTIFICATION_PERMISSIONS["manage_provider"]
    )
    request_id = clean_request_id(request_id, InvalidNotificationInput)
    channel = _require_channel(data.get("channel"))
    code = _require_code(data.get("code"))
    name = _require_text(data.get("name"), "name", max_length=constants.MAX_NAME_LENGTH)
    provider_kind = _require_provider_kind(data.get("provider_kind"))
    is_active = _require_bool(data.get("is_active", True), "is_active")
    is_default = _require_bool(data.get("is_default", False), "is_default")
    notes = _require_text(
        data.get("notes", ""),
        "notes",
        max_length=constants.MAX_NOTES_LENGTH,
        required=False,
    )
    if provider_kind != constants.ProviderKind.DISABLED:
        expected = {
            constants.Channel.IN_APP: constants.ProviderKind.IN_APP_INTERNAL,
            constants.Channel.EMAIL: constants.ProviderKind.DJANGO_EMAIL,
            constants.Channel.SMS: constants.ProviderKind.CONFIGURED_SMS,
        }[channel]
        if provider_kind != expected:
            raise InvalidNotificationInput(
                "provider_kind does not match the channel.",
                field="provider_kind",
            )
    with transaction.atomic():
        _lock_provider_catalog()
        if NotificationProvider.objects.filter(code=code).exists():
            raise NotificationConflict("A provider with this code already exists.", field="code")
        if is_default:
            NotificationProvider.objects.filter(channel=channel, is_default=True).update(
                is_default=False
            )
        provider = NotificationProvider.objects.create(
            channel=channel,
            code=code,
            name=name,
            provider_kind=provider_kind,
            is_active=is_active,
            is_default=is_default,
            notes=notes,
        )
        record_audit(
            action=constants.OPERATION_PROVIDER_CREATE,
            entity_type="NotificationProvider",
            entity_id=str(provider.id),
            actor=actor,
            request_id=request_id,
            before={},
            after=_provider_snapshot(provider),
        )
        return provider


def update_provider(*, actor, provider_id, data: dict, request_id: str = ""):
    actor = _require_staff_perm(
        actor, constants.NOTIFICATION_PERMISSIONS["manage_provider"]
    )
    request_id = clean_request_id(request_id, InvalidNotificationInput)
    with transaction.atomic():
        _lock_provider_catalog()
        try:
            provider = NotificationProvider.objects.select_for_update().get(pk=provider_id)
        except (NotificationProvider.DoesNotExist, ValueError, TypeError) as exc:
            raise NotificationNotFound("The requested provider does not exist.") from exc
        before = _provider_snapshot(provider)
        channel = _require_channel(data.get("channel", provider.channel))
        code = _require_code(data.get("code", provider.code))
        name = _require_text(
            data.get("name", provider.name), "name", max_length=constants.MAX_NAME_LENGTH
        )
        provider_kind = _require_provider_kind(
            data.get("provider_kind", provider.provider_kind)
        )
        is_active = _require_bool(data.get("is_active", provider.is_active), "is_active")
        is_default = _require_bool(data.get("is_default", provider.is_default), "is_default")
        notes = _require_text(
            data.get("notes", provider.notes),
            "notes",
            max_length=constants.MAX_NOTES_LENGTH,
            required=False,
        )
        if provider_kind != constants.ProviderKind.DISABLED:
            expected = {
                constants.Channel.IN_APP: constants.ProviderKind.IN_APP_INTERNAL,
                constants.Channel.EMAIL: constants.ProviderKind.DJANGO_EMAIL,
                constants.Channel.SMS: constants.ProviderKind.CONFIGURED_SMS,
            }[channel]
            if provider_kind != expected:
                raise InvalidNotificationInput(
                    "provider_kind does not match the channel.",
                    field="provider_kind",
                )
        if (
            code != provider.code
            and NotificationProvider.objects.filter(code=code)
            .exclude(pk=provider.pk)
            .exists()
        ):
            raise NotificationConflict("A provider with this code already exists.", field="code")
        if is_default:
            NotificationProvider.objects.filter(
                channel=channel, is_default=True
            ).exclude(pk=provider.pk).update(is_default=False)
        provider.channel = channel
        provider.code = code
        provider.name = name
        provider.provider_kind = provider_kind
        provider.is_active = is_active
        provider.is_default = is_default
        provider.notes = notes
        provider.save()
        after = _provider_snapshot(provider)
        if before != after:
            record_audit(
                action=constants.OPERATION_PROVIDER_UPDATE,
                entity_type="NotificationProvider",
                entity_id=str(provider.id),
                actor=actor,
                request_id=request_id,
                before=before,
                after=after,
            )
        return provider


# --- Preferences -------------------------------------------------------------


def _lock_preference(user_id, channel: str, event_type: str) -> None:
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)",
            [f"notification_pref:{user_id}:{channel}:{event_type}"],
        )


def set_preference(
    *,
    actor,
    channel,
    is_enabled,
    event_type: str = "",
    request_id: str = "",
):
    actor = _require_active(actor)
    request_id = clean_request_id(request_id, InvalidNotificationInput)
    channel = _require_channel(channel)
    event_type = _require_event_type(event_type, allow_blank=True)
    is_enabled = _require_bool(is_enabled, "is_enabled")
    with transaction.atomic():
        _lock_preference(actor.pk, channel, event_type)
        preference, created = NotificationPreference.objects.get_or_create(
            user=actor,
            channel=channel,
            event_type=event_type,
            defaults={"is_enabled": is_enabled},
        )
        before = {} if created else {"is_enabled": preference.is_enabled}
        if not created and preference.is_enabled != is_enabled:
            preference.is_enabled = is_enabled
            preference.save(update_fields=["is_enabled", "updated_at"])
        if created or before.get("is_enabled") != is_enabled:
            record_audit(
                action="notifications.preference.updated",
                entity_type="NotificationPreference",
                entity_id=str(preference.id),
                actor=actor,
                request_id=request_id,
                before=before,
                after={
                    "channel": channel,
                    "event_type": event_type,
                    "is_enabled": is_enabled,
                },
            )
        return preference


def effective_preference_enabled(user_id, channel: str, event_type: str) -> bool:
    explicit = NotificationPreference.objects.filter(
        user_id=user_id, channel=channel, event_type=event_type
    ).first()
    if explicit is not None:
        return explicit.is_enabled
    default = NotificationPreference.objects.filter(
        user_id=user_id, channel=channel, event_type=""
    ).first()
    if default is not None:
        return default.is_enabled
    return constants.DEFAULT_CHANNEL_ENABLED.get(channel, False)


# --- Dispatch / rendering ----------------------------------------------------


def _hash_payload(payload) -> str:
    for_hash = payload.get("event_type", "") if isinstance(payload, dict) else ""
    if not for_hash:
        raise InvalidNotificationInput("Notification request payload is invalid.")
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _lock_dispatch(recipient_id, key: str) -> None:
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)",
            [f"notification:{recipient_id}:{key}"],
        )


def _validate_idempotency_key(key) -> str:
    if not isinstance(key, str) or not re.fullmatch(
        constants.IDEMPOTENCY_KEY_REGEX, key
    ):
        raise InvalidNotificationInput(
            "idempotency_key must be 8-128 characters of letters, digits, '.', '_', ':' or '-'.",
            field="idempotency_key",
        )
    return key


def _resolve_provider(channel: str):
    provider = (
        NotificationProvider.objects.filter(
            channel=channel, is_active=True, is_default=True
        ).first()
        or NotificationProvider.objects.filter(
            channel=channel, is_active=True
        ).order_by("-is_default", "code").first()
    )
    if provider is not None:
        return provider
    return NotificationProvider.objects.filter(
        channel=channel, is_default=True
    ).first()


def _enqueue_deliveries(delivery_ids) -> None:
    from .tasks import process_notification_delivery

    for delivery_id in delivery_ids:
        process_notification_delivery.delay(str(delivery_id))


def dispatch_event(
    *,
    recipient,
    event_type: str,
    context: dict,
    idempotency_key: str,
    customer=None,
    source_type: str = "",
    source_id: str = "",
    request_id: str = "",
    actor=None,
):
    """Create one notification and per-channel deliveries idempotently.

    Returns ``(notification, created)``. When no active template exists for an
    enabled channel, nothing is invented and ``(None, False)`` is returned.
    """

    event_type = _require_event_type(event_type)
    idempotency_key = _validate_idempotency_key(idempotency_key)
    request_id = clean_request_id(request_id, InvalidNotificationInput)
    if recipient is None or not getattr(recipient, "pk", None):
        raise NotificationRecipientUnavailable()
    if not getattr(recipient, "is_active", False):
        raise NotificationRecipientUnavailable()
    if customer is None:
        customer = getattr(recipient, "customer_profile", None)
    clean_context = _clean_context(event_type, context)
    source_type = clean_text(
        source_type or "",
        "source_type",
        max_length=constants.MAX_SOURCE_TYPE_LENGTH,
        required=False,
        error_cls=InvalidNotificationInput,
    )
    source_id = clean_text(
        source_id or "",
        "source_id",
        max_length=constants.MAX_SOURCE_ID_LENGTH,
        required=False,
        error_cls=InvalidNotificationInput,
    )
    request_payload = {
        "event_type": event_type,
        "recipient_id": str(recipient.pk),
        "customer_id": str(customer.pk) if customer is not None else None,
        "source_type": source_type,
        "source_id": source_id,
        "context": clean_context,
    }
    request_hash = _hash_payload(request_payload)
    tasks = []
    with transaction.atomic():
        _lock_dispatch(recipient.pk, idempotency_key)
        existing = Notification.objects.filter(
            recipient=recipient, idempotency_key=idempotency_key
        ).first()
        if existing is not None:
            if not hmac.compare_digest(existing.request_hash, request_hash):
                raise NotificationConflict(
                    "The idempotency key was reused with a different notification payload."
                )
            return existing, False

        templates = {
            template.channel: template
            for template in NotificationTemplate.objects.filter(
                event_type=event_type, is_active=True
            )
        }
        rendered = {}
        for channel in constants.CHANNEL_VALUES:
            template = templates.get(channel)
            if template is None:
                continue
            if not effective_preference_enabled(recipient.pk, channel, event_type):
                continue
            subject = (
                render_template_text(
                    template.subject_template,
                    clean_context,
                    event_type=event_type,
                    channel=channel,
                )
                if template.subject_template
                else ""
            )
            body = render_template_text(
                template.body_template,
                clean_context,
                event_type=event_type,
                channel=channel,
            )
            if not body.strip():
                raise InvalidNotificationTemplate(
                    "Rendered notification body is empty."
                )
            rendered[channel] = (template, subject, body)
        if not rendered:
            return None, False

        in_app = rendered.get(constants.Channel.IN_APP)
        primary_channel = (
            constants.Channel.IN_APP if in_app is not None else next(iter(rendered))
        )
        primary_template, primary_subject, primary_body = rendered[primary_channel]
        title = (primary_subject or primary_template.name).strip()[: constants.MAX_TITLE_LENGTH]
        if not title:
            raise InvalidNotificationTemplate("Rendered notification title is empty.")
        notification = Notification.objects.create(
            recipient=recipient,
            customer=customer,
            event_type=event_type,
            title=title,
            body=primary_body,
            template=primary_template,
            payload=clean_context,
            source_type=source_type,
            source_id=source_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            request_id=request_id,
        )
        max_attempts = int(settings.NOTIFICATION_MAX_ATTEMPTS)
        for channel, (template, subject, body) in rendered.items():
            delivery = NotificationDelivery.objects.create(
                notification=notification,
                channel=channel,
                provider=_resolve_provider(channel),
                status=constants.DeliveryStatus.PENDING,
                attempt_count=0,
                max_attempts=max_attempts,
                rendered_subject=subject[: constants.MAX_SUBJECT_LENGTH],
                rendered_body=body,
            )
            tasks.append(delivery.id)
        if tasks:
            transaction.on_commit(lambda ids=tuple(tasks): _enqueue_deliveries(ids))
        return notification, True


def safe_dispatch_event(**kwargs):
    """Best-effort dispatch hook that never rolls back the originating action."""

    try:
        with transaction.atomic():
            notification, _created = dispatch_event(**kwargs)
            return notification
    except Exception as exc:  # noqa: BLE001 - notification failure is isolated
        logger.warning(
            "notification.dispatch_failed",
            extra={
                "event": "notification.dispatch_failed",
                "event_type": kwargs.get("event_type", ""),
                "error_type": type(exc).__name__,
            },
        )
        return None


# --- Delivery processing -----------------------------------------------------


def _claim_delivery(delivery_id):
    now = timezone.now()
    with transaction.atomic():
        try:
            delivery = NotificationDelivery.objects.select_for_update().select_related(
                "notification", "notification__recipient"
            ).get(pk=delivery_id)
        except (
            NotificationDelivery.DoesNotExist,
            ValueError,
            TypeError,
            DjangoValidationError,
        ):
            return None
        if delivery.status in (
            constants.DeliveryStatus.SENT,
            constants.DeliveryStatus.SKIPPED,
            constants.DeliveryStatus.PROCESSING,
        ):
            return None
        if delivery.attempt_count >= delivery.max_attempts:
            if delivery.status != constants.DeliveryStatus.FAILED:
                delivery.status = constants.DeliveryStatus.FAILED
                delivery.next_retry_at = None
                delivery.last_error_code = "attempts_exhausted"
                delivery.last_error_message = "Delivery attempts are exhausted."
                delivery.save(
                    update_fields=[
                        "status",
                        "next_retry_at",
                        "last_error_code",
                        "last_error_message",
                        "updated_at",
                    ]
                )
            return None
        if (
            delivery.status == constants.DeliveryStatus.FAILED
            and delivery.next_retry_at is not None
            and delivery.next_retry_at > now
        ):
            return None
        delivery.status = constants.DeliveryStatus.PROCESSING
        delivery.next_retry_at = None
        delivery.save(update_fields=["status", "next_retry_at", "updated_at"])
        return delivery


def _perform_delivery_send(delivery: NotificationDelivery):
    """Return (status, error_code, error_message, provider_message_id)."""

    channel = delivery.channel
    notification = delivery.notification
    recipient = notification.recipient
    provider = delivery.provider or _resolve_provider(channel)
    if channel == constants.Channel.EMAIL and not settings.NOTIFICATIONS_EMAIL_ENABLED:
        return (
            constants.DeliveryStatus.SKIPPED,
            "channel_disabled",
            "Email notifications are disabled by configuration.",
            "",
        )
    if channel == constants.Channel.SMS and not settings.NOTIFICATIONS_SMS_ENABLED:
        return (
            constants.DeliveryStatus.SKIPPED,
            "channel_disabled",
            "SMS notifications are disabled by configuration.",
            "",
        )
    if provider is None:
        return (
            constants.DeliveryStatus.SKIPPED,
            "provider_unavailable",
            "No notification provider is configured.",
            "",
        )
    if not provider.is_active or provider.provider_kind == constants.ProviderKind.DISABLED:
        return (
            constants.DeliveryStatus.SKIPPED,
            "provider_disabled",
            "The notification provider is disabled.",
            "",
        )
    if channel == constants.Channel.EMAIL:
        if provider.provider_kind != constants.ProviderKind.DJANGO_EMAIL:
            return (
                constants.DeliveryStatus.SKIPPED,
                "provider_misconfigured",
                "The email provider is misconfigured.",
                "",
            )
        email = (recipient.email or "").strip()
        if not email:
            return (
                constants.DeliveryStatus.SKIPPED,
                "missing_recipient",
                "The recipient has no email address.",
                "",
            )
        try:
            sent_count = send_mail(
                delivery.rendered_subject,
                delivery.rendered_body,
                settings.DEFAULT_FROM_EMAIL,
                [email],
                fail_silently=False,
            )
            if not sent_count:
                raise NotificationError("Email backend did not accept the message.")
            return (constants.DeliveryStatus.SENT, "", "", f"email:{delivery.id}")
        except Exception as exc:  # noqa: BLE001 - provider boundary
            return (
                constants.DeliveryStatus.FAILED,
                "provider_error",
                f"{type(exc).__name__}: {str(exc)}"[: constants.MAX_ERROR_MESSAGE_LENGTH],
                "",
            )
    if channel == constants.Channel.SMS:
        if provider.provider_kind != constants.ProviderKind.CONFIGURED_SMS:
            return (
                constants.DeliveryStatus.SKIPPED,
                "provider_misconfigured",
                "The SMS provider is misconfigured.",
                "",
            )
        phone = (recipient.phone_number or "").strip()
        if not phone:
            return (
                constants.DeliveryStatus.SKIPPED,
                "missing_recipient",
                "The recipient has no phone number.",
                "",
            )
        try:
            send_sms(phone, delivery.rendered_body)
            return (constants.DeliveryStatus.SENT, "", "", f"sms:{delivery.id}")
        except (SMSProviderError, SMSProviderNotConfigured, Exception) as exc:  # noqa: BLE001
            return (
                constants.DeliveryStatus.FAILED,
                "provider_error",
                f"{type(exc).__name__}: {str(exc)}"[: constants.MAX_ERROR_MESSAGE_LENGTH],
                "",
            )
    if channel == constants.Channel.IN_APP:
        if provider.provider_kind != constants.ProviderKind.IN_APP_INTERNAL:
            return (
                constants.DeliveryStatus.SKIPPED,
                "provider_misconfigured",
                "The in-app provider is misconfigured.",
                "",
            )
        return (
            constants.DeliveryStatus.SENT,
            "",
            "",
            f"in_app:{notification.id}"[: constants.MAX_PROVIDER_MESSAGE_ID_LENGTH],
        )
    return (
        constants.DeliveryStatus.SKIPPED,
        "channel_unavailable",
        "Unknown notification channel.",
        "",
    )


def process_delivery(delivery_id) -> NotificationDelivery | None:
    """Send one claimed delivery outside the claim transaction and finalize."""

    claimed = _claim_delivery(delivery_id)
    if claimed is None:
        return None
    status, error_code, error_message, provider_message_id = _perform_delivery_send(
        claimed
    )
    now = timezone.now()
    with transaction.atomic():
        try:
            delivery = NotificationDelivery.objects.select_for_update().get(
                pk=claimed.pk
            )
        except NotificationDelivery.DoesNotExist:
            return None
        delivery.attempt_count = min(delivery.attempt_count + 1, delivery.max_attempts)
        delivery.status = status
        delivery.last_error_code = error_code
        delivery.last_error_message = error_message
        delivery.provider_message_id = provider_message_id
        if status == constants.DeliveryStatus.SENT:
            delivery.sent_at = now
            delivery.next_retry_at = None
        elif status == constants.DeliveryStatus.SKIPPED:
            delivery.next_retry_at = None
        else:
            if delivery.attempt_count < delivery.max_attempts:
                backoff = int(settings.NOTIFICATION_RETRY_BACKOFF_SECONDS) * (
                    delivery.attempt_count
                )
                delivery.next_retry_at = now + timedelta(seconds=backoff)
            else:
                delivery.next_retry_at = None
        delivery.save()
        return delivery


def retry_delivery(*, actor, delivery_id, request_id: str = ""):
    actor = _require_staff_perm(
        actor, constants.NOTIFICATION_PERMISSIONS["retry_delivery"]
    )
    request_id = clean_request_id(request_id, InvalidNotificationInput)
    with transaction.atomic():
        try:
            delivery = NotificationDelivery.objects.select_for_update().get(
                pk=delivery_id
            )
        except (NotificationDelivery.DoesNotExist, ValueError, TypeError) as exc:
            raise NotificationNotFound("The requested delivery does not exist.") from exc
        if delivery.status in (
            constants.DeliveryStatus.PENDING,
            constants.DeliveryStatus.PROCESSING,
        ):
            raise NotificationConflict("The delivery is already pending or processing.")
        if delivery.status == constants.DeliveryStatus.SENT:
            raise NotificationConflict("The delivery has already been sent.")
        before = {
            "status": delivery.status,
            "attempt_count": delivery.attempt_count,
            "last_error_code": delivery.last_error_code,
        }
        delivery.status = constants.DeliveryStatus.PENDING
        delivery.attempt_count = 0
        delivery.max_attempts = max(
            delivery.max_attempts, int(settings.NOTIFICATION_MAX_ATTEMPTS)
        )
        delivery.next_retry_at = None
        delivery.last_error_code = ""
        delivery.last_error_message = ""
        delivery.sent_at = None
        delivery.save()
        record_audit(
            action=constants.OPERATION_DELIVERY_RETRY,
            entity_type="NotificationDelivery",
            entity_id=str(delivery.id),
            actor=actor,
            request_id=request_id,
            before=before,
            after={"status": "pending", "attempt_count": 0},
        )
        transaction.on_commit(
            lambda delivery_id=delivery.id: _enqueue_deliveries((delivery_id,))
        )
        return delivery


def retry_due_deliveries(*, limit: int | None = None) -> list:
    if limit is None:
        limit = int(settings.NOTIFICATION_DUE_RETRY_LIMIT)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise InvalidNotificationInput("limit must be a positive integer.", field="limit")
    now = timezone.now()
    ids = list(
        NotificationDelivery.objects.filter(
            status=constants.DeliveryStatus.FAILED,
            next_retry_at__isnull=False,
            next_retry_at__lte=now,
            attempt_count__lt=F("max_attempts"),
        )
        .order_by("next_retry_at")
        .values_list("id", flat=True)[:limit]
    )
    for delivery_id in ids:
        transaction.on_commit(
            lambda delivery_id=delivery_id: _enqueue_deliveries((delivery_id,))
        )
    return ids


# --- Notification read-state -------------------------------------------------


def mark_notification_read(*, actor, notification_id, request_id: str = ""):
    actor = _require_active(actor)
    try:
        with transaction.atomic():
            try:
                notification = Notification.objects.select_for_update().get(
                    pk=notification_id, recipient=actor
                )
            except (Notification.DoesNotExist, ValueError, TypeError) as exc:
                raise NotificationNotFound(
                    "The requested notification does not exist."
                ) from exc
            if notification.read_at is None:
                notification.read_at = timezone.now()
                notification.save(update_fields=["read_at", "updated_at"])
            return notification
    except NotificationNotFound:
        raise


def mark_all_read(*, actor) -> int:
    actor = _require_active(actor)
    now = timezone.now()
    with transaction.atomic():
        count = Notification.objects.filter(
            recipient=actor, read_at__isnull=True
        ).update(read_at=now, updated_at=now)
    return count


def get_own_notification(*, actor, notification_id):
    actor = _require_active(actor)
    try:
        return Notification.objects.get(pk=notification_id, recipient=actor)
    except (Notification.DoesNotExist, ValueError, TypeError) as exc:
        raise NotificationNotFound("The requested notification does not exist.") from exc
