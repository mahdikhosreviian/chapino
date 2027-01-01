from rest_framework import serializers

from apps.audit.models import AuditLog, DataAccessLog, SecurityEvent


class AuditLogSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "actor_id",
            "system_actor",
            "action",
            "entity_type",
            "entity_id",
            "reason",
            "request_id",
            "before_state",
            "after_state",
            "created_at",
        ]
        read_only_fields = fields


class SecurityEventSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = SecurityEvent
        fields = [
            "id",
            "event_type",
            "outcome",
            "actor_id",
            "identifier",
            "ip_address",
            "request_id",
            "path",
            "metadata",
            "created_at",
        ]
        read_only_fields = fields


class DataAccessLogSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = DataAccessLog
        fields = [
            "id",
            "actor_id",
            "system_actor",
            "access_type",
            "entity_type",
            "entity_id",
            "reason",
            "ip_address",
            "request_id",
            "metadata",
            "created_at",
        ]
        read_only_fields = fields
