from django.contrib import admin

from .models import AuditLog, DataAccessLog, SecurityEvent


class ReadOnlyAuditAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAuditAdmin):
    list_display = (
        "action",
        "entity_type",
        "entity_id",
        "actor",
        "system_actor",
        "created_at",
    )
    list_filter = ("action", "entity_type", "created_at")
    search_fields = ("entity_id", "request_id", "action")


@admin.register(SecurityEvent)
class SecurityEventAdmin(ReadOnlyAuditAdmin):
    list_display = (
        "event_type",
        "outcome",
        "actor",
        "identifier",
        "ip_address",
        "created_at",
    )
    list_filter = ("outcome", "event_type", "created_at")
    search_fields = ("event_type", "identifier", "request_id")


@admin.register(DataAccessLog)
class DataAccessLogAdmin(ReadOnlyAuditAdmin):
    list_display = (
        "access_type",
        "entity_type",
        "entity_id",
        "actor",
        "system_actor",
        "created_at",
    )
    list_filter = ("access_type", "entity_type", "created_at")
    search_fields = ("entity_id", "request_id", "access_type")
