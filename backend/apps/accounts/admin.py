import ipaddress

from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as DjangoGroupAdmin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import Group

from apps.audit.services import safe_record_security_event

from .models import EmployeeProfile, User, VerificationChallenge


def _admin_client_ip(request) -> str | None:
    value = request.META.get("REMOTE_ADDR")
    if not value:
        return None
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return None
    return value


def _record_admin_security_event(
    request,
    *,
    event_type: str,
    identifier: str,
    metadata: dict,
) -> None:
    actor = getattr(request, "user", None)
    actor = actor if getattr(actor, "pk", None) else None
    safe_record_security_event(
        event_type=event_type,
        outcome="success",
        actor=actor,
        identifier=(identifier or "admin")[:128],
        ip_address=_admin_client_ip(request),
        request_id=getattr(request, "request_id", ""),
        path=getattr(request, "path", ""),
        metadata=metadata,
    )


def _user_security_snapshot(user_id) -> dict:
    return {
        "is_staff": bool(User.objects.filter(pk=user_id).values_list("is_staff", flat=True).first()),
        "is_superuser": bool(
            User.objects.filter(pk=user_id).values_list("is_superuser", flat=True).first()
        ),
        "is_active": bool(User.objects.filter(pk=user_id).values_list("is_active", flat=True).first()),
        "group_ids": sorted(
            User.groups.through.objects.filter(user_id=user_id).values_list(
                "group_id", flat=True
            )
        ),
        "permission_ids": sorted(
            User.user_permissions.through.objects.filter(user_id=user_id).values_list(
                "permission_id", flat=True
            )
        ),
    }


def _security_changes(before: dict | None, after: dict) -> dict:
    changed = []
    for field in ("is_staff", "is_superuser", "is_active"):
        if before is None:
            if after[field]:
                changed.append(field)
        elif before[field] != after[field]:
            changed.append(field)
    before_groups = set(before["group_ids"]) if before else set()
    before_permissions = set(before["permission_ids"]) if before else set()
    after_groups = set(after["group_ids"])
    after_permissions = set(after["permission_ids"])
    metadata = {
        "changed_fields": changed,
        "is_staff": after["is_staff"],
        "is_superuser": after["is_superuser"],
        "is_active": after["is_active"],
        "groups_added": sorted(after_groups - before_groups),
        "groups_removed": sorted(before_groups - after_groups),
        "permissions_added": sorted(after_permissions - before_permissions),
        "permissions_removed": sorted(before_permissions - after_permissions),
    }
    has_change = bool(
        changed
        or metadata["groups_added"]
        or metadata["groups_removed"]
        or metadata["permissions_added"]
        or metadata["permissions_removed"]
    )
    return metadata if has_change else {}


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("Chapino", {"fields": ("phone_number",)}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        (
            "Chapino",
            {
                "classes": ("wide",),
                "fields": ("email", "phone_number"),
            },
        ),
    )
    list_display = (
        "username",
        "email",
        "phone_number",
        "is_staff",
        "is_active",
    )
    search_fields = (
        "username",
        "email",
        "phone_number",
        "first_name",
        "last_name",
    )

    def save_model(self, request, obj, form, change):
        request._chapino_security_before = (
            _user_security_snapshot(obj.pk) if change and obj.pk else None
        )
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        obj = form.instance
        before = getattr(request, "_chapino_security_before", None)
        after = _user_security_snapshot(obj.pk)
        metadata = _security_changes(before, after)
        if metadata:
            metadata["created"] = not change
            _record_admin_security_event(
                request,
                event_type="admin.user_security_changed",
                identifier=obj.get_username(),
                metadata=metadata,
            )

    def delete_model(self, request, obj):
        snapshot = _user_security_snapshot(obj.pk)
        username = obj.get_username()
        super().delete_model(request, obj)
        _record_admin_security_event(
            request,
            event_type="admin.user_security_deleted",
            identifier=username,
            metadata=snapshot,
        )

    def delete_queryset(self, request, queryset):
        usernames = list(queryset.values_list("username", flat=True)[:100])
        count = queryset.count()
        super().delete_queryset(request, queryset)
        _record_admin_security_event(
            request,
            event_type="admin.users_security_deleted",
            identifier="admin_bulk_users",
            metadata={"count": count, "usernames": usernames},
        )


@admin.register(VerificationChallenge)
class VerificationChallengeAdmin(admin.ModelAdmin):
    list_display = (
        "phone_number",
        "purpose",
        "sent_at",
        "expires_at",
        "attempts",
        "consumed_at",
        "invalidated_at",
    )
    list_filter = ("purpose", "created_at")
    search_fields = ("phone_number", "id")
    readonly_fields = (
        "phone_number",
        "purpose",
        "user",
        "code_hash",
        "expires_at",
        "attempts",
        "max_attempts",
        "sent_at",
        "consumed_at",
        "invalidated_at",
        "request_ip",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False


@admin.register(EmployeeProfile)
class EmployeeProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "employee_code", "position", "department")
    search_fields = (
        "user__username",
        "user__phone_number",
        "employee_code",
        "position",
        "department",
    )
    list_filter = ("department",)


def _group_security_snapshot(group_id) -> dict:
    return {
        "permission_ids": sorted(
            Group.permissions.through.objects.filter(group_id=group_id).values_list(
                "permission_id", flat=True
            )
        ),
    }


class GroupSecurityAdmin(DjangoGroupAdmin):
    def save_model(self, request, obj, form, change):
        request._chapino_group_security_before = (
            {
                "name": Group.objects.filter(pk=obj.pk)
                .values_list("name", flat=True)
                .first(),
                **_group_security_snapshot(obj.pk),
            }
            if change and obj.pk
            else None
        )
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        obj = form.instance
        before = getattr(request, "_chapino_group_security_before", None)
        after = _group_security_snapshot(obj.pk)
        before_permissions = (
            set(before["permission_ids"]) if before is not None else set()
        )
        after_permissions = set(after["permission_ids"])
        name_changed = before is not None and before["name"] != obj.name
        metadata = {
            "created": before is None,
            "name_changed": name_changed,
            "permissions_added": sorted(after_permissions - before_permissions),
            "permissions_removed": sorted(before_permissions - after_permissions),
        }
        if (
            before is None
            or name_changed
            or metadata["permissions_added"]
            or metadata["permissions_removed"]
        ):
            _record_admin_security_event(
                request,
                event_type="admin.group_security_changed",
                identifier=obj.name,
                metadata=metadata,
            )

    def delete_model(self, request, obj):
        snapshot = _group_security_snapshot(obj.pk)
        name = obj.name
        super().delete_model(request, obj)
        _record_admin_security_event(
            request,
            event_type="admin.group_security_deleted",
            identifier=name,
            metadata=snapshot,
        )

    def delete_queryset(self, request, queryset):
        names = list(queryset.values_list("name", flat=True)[:100])
        count = queryset.count()
        super().delete_queryset(request, queryset)
        _record_admin_security_event(
            request,
            event_type="admin.groups_security_deleted",
            identifier="admin_bulk_groups",
            metadata={"count": count, "names": names},
        )


try:
    admin.site.unregister(Group)
except admin.sites.NotRegistered:
    pass
admin.site.register(Group, GroupSecurityAdmin)
