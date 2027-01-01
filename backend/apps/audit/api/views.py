"""Read-only, permission-gated audit query APIs."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics

from apps.audit.api.permissions import HasAuditPermission
from apps.audit.api.selectors import (
    audit_log_queryset,
    data_access_queryset,
    security_event_queryset,
)
from apps.audit.api.serializers import (
    AuditLogSerializer,
    DataAccessLogSerializer,
    SecurityEventSerializer,
)
from apps.audit.models import AuditLog, DataAccessLog, SecurityEvent


class AuditListBase(generics.ListAPIView):
    permission_classes = [HasAuditPermission]
    throttle_scope = "audit_read"
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.get_model().objects.none()
        return self.selector(self.request.query_params)

    def get_model(self):
        raise NotImplementedError

    def selector(self, params):
        raise NotImplementedError


class AuditDetailBase(generics.RetrieveAPIView):
    permission_classes = [HasAuditPermission]
    throttle_scope = "audit_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.get_model().objects.none()
        return self.selector()

    def get_model(self):
        raise NotImplementedError

    def selector(self, params=None):
        raise NotImplementedError


@extend_schema(tags=["audit"])
class AuditLogListView(AuditListBase):
    serializer_class = AuditLogSerializer
    required_audit_permission = "audit.view_auditlog"
    ordering_fields = ["created_at", "action", "entity_type"]
    search_fields = ["action", "entity_type", "entity_id", "request_id"]

    def get_model(self):
        return AuditLog

    def selector(self, params):
        return audit_log_queryset(params)


@extend_schema(tags=["audit"])
class AuditLogDetailView(AuditDetailBase):
    serializer_class = AuditLogSerializer
    required_audit_permission = "audit.view_auditlog"

    def get_model(self):
        return AuditLog

    def selector(self, params=None):
        return AuditLog.objects.select_related("actor")


@extend_schema(tags=["audit"])
class SecurityEventListView(AuditListBase):
    serializer_class = SecurityEventSerializer
    required_audit_permission = "audit.view_securityevent"
    ordering_fields = ["created_at", "event_type", "outcome"]
    search_fields = ["event_type", "identifier", "path", "request_id"]

    def get_model(self):
        return SecurityEvent

    def selector(self, params):
        return security_event_queryset(params)


@extend_schema(tags=["audit"])
class SecurityEventDetailView(AuditDetailBase):
    serializer_class = SecurityEventSerializer
    required_audit_permission = "audit.view_securityevent"

    def get_model(self):
        return SecurityEvent

    def selector(self, params=None):
        return SecurityEvent.objects.select_related("actor")


@extend_schema(tags=["audit"])
class DataAccessLogListView(AuditListBase):
    serializer_class = DataAccessLogSerializer
    required_audit_permission = "audit.view_dataaccesslog"
    ordering_fields = ["created_at", "access_type", "entity_type"]
    search_fields = ["access_type", "entity_type", "entity_id", "request_id"]

    def get_model(self):
        return DataAccessLog

    def selector(self, params):
        return data_access_queryset(params)


@extend_schema(tags=["audit"])
class DataAccessLogDetailView(AuditDetailBase):
    serializer_class = DataAccessLogSerializer
    required_audit_permission = "audit.view_dataaccesslog"

    def get_model(self):
        return DataAccessLog

    def selector(self, params=None):
        return DataAccessLog.objects.select_related("actor")
