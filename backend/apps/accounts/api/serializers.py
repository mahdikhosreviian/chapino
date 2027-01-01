from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.accounts.phone import normalize_phone_number


class PhoneNumberField(serializers.CharField):
    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        try:
            return normalize_phone_number(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc


class CustomerOTPRequestSerializer(serializers.Serializer):
    phone_number = PhoneNumberField(max_length=20)


class StaffLoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(
        max_length=128, write_only=True, style={"input_type": "password"}
    )


class OTPVerifySerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    code = serializers.CharField(max_length=16, write_only=True)

    def validate_code(self, value: str) -> str:
        fixed_code = (
            getattr(settings, "SMS_OTP_FIXED_CODE", "") or ""
        ).strip()
        length = (
            len(fixed_code)
            if fixed_code
            else int(settings.SMS_OTP_CODE_LENGTH)
        )
        if not value.isdigit() or len(value) != length:
            raise serializers.ValidationError(
                _("Enter the %(length)s-digit verification code.")
                % {"length": length}
            )
        return value


class OTPChallengeResponseSerializer(serializers.Serializer):
    detail = serializers.CharField()
    challenge_id = serializers.UUIDField()
    expires_in = serializers.IntegerField()
    resend_after = serializers.IntegerField()


class UserSummarySerializer(serializers.ModelSerializer):
    customer_id = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "phone_number",
            "email",
            "first_name",
            "last_name",
            "is_staff",
            "customer_id",
        ]
        read_only_fields = fields

    def get_customer_id(self, user) -> str | None:
        profile = getattr(user, "customer_profile", None)
        return str(profile.id) if profile is not None else None


class UserMeSerializer(UserSummarySerializer):
    permissions = serializers.SerializerMethodField()

    class Meta(UserSummarySerializer.Meta):
        fields = [
            *UserSummarySerializer.Meta.fields,
            "is_active",
            "date_joined",
            "last_login",
            "permissions",
        ]
        read_only_fields = fields

    def get_permissions(self, user) -> list[str]:
        return sorted(user.get_all_permissions())


class AuthTokensSerializer(serializers.Serializer):
    access = serializers.CharField(read_only=True)
    refresh = serializers.CharField(read_only=True)
    token_type = serializers.CharField(read_only=True)
    expires_in = serializers.IntegerField(read_only=True)
    user = UserSummarySerializer(read_only=True)


class RefreshTokenRequestSerializer(serializers.Serializer):
    refresh = serializers.CharField(write_only=True)


class RefreshTokenResponseSerializer(serializers.Serializer):
    access = serializers.CharField(read_only=True)
    refresh = serializers.CharField(read_only=True)


class DetailSerializer(serializers.Serializer):
    detail = serializers.CharField()


def build_auth_payload(user: User) -> dict:
    refresh = RefreshToken.for_user(user)
    access_lifetime = settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"]
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "token_type": "Bearer",
        "expires_in": int(access_lifetime.total_seconds()),
        "user": UserSummarySerializer(user).data,
    }
