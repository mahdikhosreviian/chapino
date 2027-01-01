from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission, DjangoModelPermissions


class IsStaffUser(BasePermission):
    message = _("Staff access required.")

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_active
            and request.user.is_staff
        )


class DjangoModelPermissionsWithView(DjangoModelPermissions):
    """Require the model's view permission for safe methods.

    DRF's default DjangoModelPermissions intentionally leaves GET open to any
    authenticated user. Customer data is permission-gated, so read access must
    also be explicit.
    """

    perms_map = {
        **DjangoModelPermissions.perms_map,
        "GET": ["%(app_label)s.view_%(model_name)s"],
        "HEAD": ["%(app_label)s.view_%(model_name)s"],
        "OPTIONS": [],
    }


class HasExplicitPermissions(BasePermission):
    """Require explicit staff permissions declared by the view.

    Supports ``required_permissions`` and optional method-specific overrides via
    ``required_permissions_by_method``. No role-to-permission mapping exists.
    """

    message = _("You do not have permission for this operation.")

    def has_permission(self, request, view) -> bool:
        if not IsStaffUser().has_permission(request, view):
            return False
        required = getattr(view, "required_permissions", None)
        mapping = getattr(view, "required_permissions_by_method", None)
        if isinstance(mapping, dict):
            method = request.method.upper()
            if method in mapping:
                required = mapping[method]
            elif method in ("HEAD", "OPTIONS") and "GET" in mapping:
                required = mapping["GET"]
        if not required:
            return False
        if isinstance(required, str):
            required = (required,)
        return all(request.user.has_perm(permission) for permission in required)


class HasCustomerProfile(BasePermission):
    message = _("A customer profile is required.")

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and hasattr(user, "customer_profile")
        )
