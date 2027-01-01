from zoneinfo import ZoneInfo

import pytest
from django.conf import settings
from django.db import connection


def test_reference_database_is_postgresql():
    assert settings.DATABASES["default"]["ENGINE"] == (
        "django.db.backends.postgresql"
    )


@pytest.mark.django_db
def test_database_connection_is_postgresql():
    assert connection.vendor == "postgresql"
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        assert cursor.fetchone() == (1,)


def test_custom_user_model_is_configured():
    assert settings.AUTH_USER_MODEL == "accounts.User"


def test_time_is_utc_aware():
    assert settings.USE_TZ is True
    assert ZoneInfo(settings.TIME_ZONE)
    assert settings.USE_I18N is True
    assert "django.middleware.locale.LocaleMiddleware" in settings.MIDDLEWARE


def test_security_defaults_are_not_debug_or_wildcard():
    assert settings.DEBUG is False
    assert "*" not in settings.ALLOWED_HOSTS
    assert settings.X_FRAME_OPTIONS == "DENY"
    assert settings.SECURE_CONTENT_TYPE_NOSNIFF is True
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert settings.SESSION_COOKIE_SAMESITE == "Lax"
    assert settings.CSRF_COOKIE_SAMESITE == "Lax"
    assert settings.CORS_EXPOSE_HEADERS == ["X-Request-ID"]


def test_env_bool_rejects_invalid_values(monkeypatch):
    from django.core.exceptions import ImproperlyConfigured

    from config.settings.base import env_bool

    monkeypatch.setenv("CHAPINO_TEST_BOOL", "sometimes")

    with pytest.raises(ImproperlyConfigured):
        env_bool("CHAPINO_TEST_BOOL")


def test_env_bool_accepts_documented_values(monkeypatch):
    from config.settings.base import env_bool

    monkeypatch.setenv("CHAPINO_TEST_BOOL", "YeS")
    assert env_bool("CHAPINO_TEST_BOOL") is True

    monkeypatch.setenv("CHAPINO_TEST_BOOL", "off")
    assert env_bool("CHAPINO_TEST_BOOL", True) is False


def test_env_int_rejects_non_integer_values(monkeypatch):
    from django.core.exceptions import ImproperlyConfigured

    from config.settings.base import env_int

    monkeypatch.setenv("CHAPINO_TEST_INT", "not-an-int")

    with pytest.raises(ImproperlyConfigured):
        env_int("CHAPINO_TEST_INT", 1)


def test_default_api_permission_is_authenticated():
    assert (
        "rest_framework.permissions.IsAuthenticated"
        in settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]
    )


def test_jwt_is_the_primary_api_authentication():
    classes = settings.REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]
    assert classes[0] == (
        "rest_framework_simplejwt.authentication.JWTAuthentication"
    )
    assert settings.SIMPLE_JWT["ROTATE_REFRESH_TOKENS"] is True
    assert settings.SIMPLE_JWT["BLACKLIST_AFTER_ROTATION"] is True
    assert settings.SIMPLE_JWT["UPDATE_LAST_LOGIN"] is True


def test_otp_security_defaults_are_sane():
    assert settings.SMS_OTP_CODE_LENGTH == 6
    assert settings.SMS_OTP_TTL_SECONDS > 0
    assert settings.SMS_OTP_RESEND_COOLDOWN_SECONDS >= 0
    assert settings.SMS_OTP_MAX_ATTEMPTS > 0
    assert settings.SMS_OTP_MAX_REQUESTS_PER_HOUR > 0
    assert settings.SMS_OTP_MAX_REQUESTS_PER_IP_PER_HOUR > 0
    assert settings.SMS_PROVIDER.endswith("MockSMSProvider")
    assert settings.SMS_OTP_FIXED_CODE == ""


def test_scoped_throttle_rates_exist():
    rates = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    for scope in (
        "otp_request",
        "otp_verify",
        "staff_login",
        "token",
    ):
        assert scope in rates


def test_password_validation_is_enabled():
    validators = [item["NAME"] for item in settings.AUTH_PASSWORD_VALIDATORS]
    assert (
        "django.contrib.auth.password_validation.MinimumLengthValidator"
        in validators
    )
    assert (
        "django.contrib.auth.password_validation.CommonPasswordValidator"
        in validators
    )
