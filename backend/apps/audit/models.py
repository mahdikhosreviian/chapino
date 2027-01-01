"""Append-only audit, security-event and data-access records.

All three models are written synchronously by services inside the same
database transaction as the sensitive action (or in the request flow for
failed authentication). PostgreSQL triggers reject UPDATE and DELETE.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel


class AuditLog(BaseModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    system_actor = models.CharField(max_length=100, blank=True, default="")
    action = models.CharField(max_length=100, db_index=True)
    entity_type = models.CharField(max_length=100, db_index=True)
    entity_id = models.CharField(max_length=128, db_index=True)
    reason = models.TextField(blank=True, default="")
    request_id = models.CharField(max_length=64, blank=True, default="")
    before_state = models.JSONField(default=dict, blank=True)
    after_state = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["entity_type", "entity_id", "created_at"],
                name="audit_entity_created_idx",
            ),
            models.Index(
                fields=["action", "created_at"],
                name="audit_action_created_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(action=""),
                name="audit_action_not_blank",
            ),
            models.CheckConstraint(
                condition=~Q(entity_type="") & ~Q(entity_id=""),
                name="audit_entity_reference_not_blank",
            ),
            models.CheckConstraint(
                condition=Q(actor__isnull=False) | ~Q(system_actor=""),
                name="audit_actor_or_system_required",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.action} {self.entity_type}:{self.entity_id}"


class SecurityEvent(BaseModel):
    class Outcome(models.TextChoices):
        SUCCESS = "success", _("Success")
        FAILURE = "failure", _("Failure")
        DENIED = "denied", _("Denied")
        RATE_LIMITED = "rate_limited", _("Rate limited")

    event_type = models.CharField(max_length=100, db_index=True)
    outcome = models.CharField(
        max_length=16, choices=Outcome.choices, db_index=True
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    identifier = models.CharField(max_length=128, blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    request_id = models.CharField(max_length=64, blank=True, default="")
    path = models.CharField(max_length=255, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["event_type", "created_at"],
                name="secevt_type_created_idx",
            ),
            models.Index(
                fields=["outcome", "created_at"],
                name="secevt_outcome_created_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(event_type=""),
                name="security_event_type_not_blank",
            ),
            models.CheckConstraint(
                condition=Q(outcome__in=["success", "failure", "denied", "rate_limited"]),
                name="security_event_outcome_valid",
            ),
            models.CheckConstraint(
                condition=Q(actor__isnull=False) | ~Q(identifier=""),
                name="security_event_actor_or_identifier_required",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.event_type}:{self.outcome}"


class DataAccessLog(BaseModel):
    class AccessType(models.TextChoices):
        FILE_GRANT_CREATED = "file_grant_created", _("File grant created")
        FILE_GRANT_USED = "file_grant_used", _("File grant used")
        FILE_OPENED = "file_opened", _("File opened")
        SUPPORT_TICKET_VIEWED = "support_ticket_viewed", _("Support ticket viewed")
        SUPPORT_TICKET_MESSAGES_VIEWED = (
            "support_ticket_messages_viewed",
            _("Support ticket messages viewed"),
        )
        SUPPORT_CONVERSATION_VIEWED = (
            "support_conversation_viewed",
            _("Support conversation viewed"),
        )
        SUPPORT_CONVERSATION_MESSAGES_VIEWED = (
            "support_conversation_messages_viewed",
            _("Support conversation messages viewed"),
        )
        SUPPORT_ATTACHMENT_DOWNLOADED = (
            "support_attachment_downloaded",
            _("Support attachment downloaded"),
        )
        REPORT_EXPORT_DOWNLOADED = (
            "report_export_downloaded",
            _("Report export downloaded"),
        )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    system_actor = models.CharField(max_length=100, blank=True, default="")
    access_type = models.CharField(max_length=64, db_index=True)
    entity_type = models.CharField(max_length=100, db_index=True)
    entity_id = models.CharField(max_length=128, db_index=True)
    reason = models.TextField(blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    request_id = models.CharField(max_length=64, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["entity_type", "entity_id", "created_at"],
                name="data_access_entity_created_idx",
            ),
            models.Index(
                fields=["access_type", "created_at"],
                name="data_access_type_created_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(access_type="")
                & ~Q(entity_type="")
                & ~Q(entity_id=""),
                name="data_access_reference_not_blank",
            ),
            models.CheckConstraint(
                condition=Q(actor__isnull=False) | ~Q(system_actor=""),
                name="data_access_actor_or_system_required",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.access_type} {self.entity_type}:{self.entity_id}"
