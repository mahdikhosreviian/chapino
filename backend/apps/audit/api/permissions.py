"""Explicit audit query permissions; no role-to-permission mapping."""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission

from apps.accounts.api.permissions import IsStaffUser


class HasAuditPermission(BasePermission):
    message = _("You do not have permission to read audit records.")

    def has_permission(self, request, view) -> bool:
        if not IsStaffUser().has_permission(request, view):
            return False
        required = getattr(view, "required_audit_permission", None)
        if not required:
            return False
        if isinstance(required, str):
            required = (required,)
        return all(request.user.has_perm(permission) for permission in required)
