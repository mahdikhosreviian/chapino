"""Explicit production permissions; no role-to-permission mapping is encoded."""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission

from apps.accounts.api.permissions import IsStaffUser


class HasProductionPermission(BasePermission):
    message = _("You do not have permission for this production operation.")

    def has_permission(self, request, view) -> bool:
        if not IsStaffUser().has_permission(request, view):
            return False
        required = getattr(view, "required_production_permission", None)
        if not required:
            return False
        if isinstance(required, str):
            required = (required,)
        return all(request.user.has_perm(permission) for permission in required)
