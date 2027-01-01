"""Granular pricing permissions.

No role-to-permission mapping is encoded here. A caller must hold the exact
Django permission declared by the view; the underlying services repeat the
sensitive checks as defence in depth.
"""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission

from apps.accounts.api.permissions import IsStaffUser

PUBLISH_PERMISSION = "pricing.publish_pricingruleversion"
RETIRE_PERMISSION = "pricing.retire_pricingruleversion"
OVERRIDE_PERMISSION = "pricing.manual_override_pricequote"
CHANGE_QUOTE_PERMISSION = "pricing.change_pricequote"


class HasPricingPermission(BasePermission):
    """Require one or more explicit pricing permission codenames."""

    message = _("You do not have permission for this pricing operation.")

    def has_permission(self, request, view) -> bool:
        if not IsStaffUser().has_permission(request, view):
            return False
        required = getattr(view, "required_pricing_permission", None)
        if not required:
            return False
        if isinstance(required, str):
            required = (required,)
        return all(request.user.has_perm(permission) for permission in required)
