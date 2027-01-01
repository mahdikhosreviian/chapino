"""Explicit order permissions.

No role-to-permission mapping or automatic grant is encoded here. Staff views
require the exact Django codename declared by the view and services repeat the
checks as defence in depth. Customers use authenticated ownership only.
"""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission

from apps.accounts.api.permissions import IsStaffUser


class HasOrderPermission(BasePermission):
    message = _("You do not have permission for this order operation.")

    def has_permission(self, request, view) -> bool:
        if not IsStaffUser().has_permission(request, view):
            return False
        required = getattr(view, "required_order_permission", None)
        if not required:
            return False
        if isinstance(required, str):
            required = (required,)
        return all(request.user.has_perm(permission) for permission in required)
