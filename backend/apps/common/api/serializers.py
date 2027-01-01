"""Shared strict API serializer helpers for Sprint 8 domains."""

from __future__ import annotations

from django.utils import timezone as django_timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

TOMAN_MAX = 9_223_372_036_854_775_807
MAX_REQUEST_ID_LENGTH = 64


class StatusSerializer(serializers.Serializer):
    """Schema documentation for health status responses."""

    status = serializers.CharField()


class ApiRootSerializer(serializers.Serializer):
    """Schema documentation for the API v1 root response."""

    name = serializers.CharField()
    version = serializers.CharField()
    status = serializers.CharField()


class StrictSerializerMixin:
    """Reject unknown fields and attempts to write read-only fields."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError(
                    {name: ["Unknown field."] for name in unknown}
                )
            read_only = sorted(
                name for name in data if self.fields[name].read_only
            )
            if read_only:
                raise serializers.ValidationError(
                    {name: ["This field is read-only."] for name in read_only}
                )
        return super().to_internal_value(data)


class StrictSerializer(StrictSerializerMixin, serializers.Serializer):
    pass


class RequestIdMixin(StrictSerializer):
    request_id = serializers.CharField(
        max_length=MAX_REQUEST_ID_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )


class AwareDateTimeField(serializers.DateTimeField):
    def to_internal_value(self, value):
        if isinstance(value, str):
            parsed = parse_datetime(value)
            if parsed is None or django_timezone.is_naive(parsed):
                raise serializers.ValidationError(
                    "Datetime must include a timezone offset."
                )
        elif hasattr(value, "tzinfo"):
            if django_timezone.is_naive(value):
                raise serializers.ValidationError(
                    "Datetime must include a timezone offset."
                )
        return super().to_internal_value(value)


class TomanAmountField(serializers.IntegerField):
    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", 1)
        kwargs.setdefault("max_value", TOMAN_MAX)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, (bool, float)):
            raise serializers.ValidationError("Must be an integer Toman amount.")
        return super().to_internal_value(data)
