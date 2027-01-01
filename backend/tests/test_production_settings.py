import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _run_production_import(**overrides):
    env = os.environ.copy()
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings.production",
            "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
            "DJANGO_ALLOWED_HOSTS": "example.com,127.0.0.1",
            "POSTGRES_PASSWORD": "test-only-db-password-not-real",
            "CORS_ALLOWED_ORIGINS": "https://app.example.com",
            "DJANGO_CSRF_TRUSTED_ORIGINS": "https://app.example.com",
            "DJANGO_SECURE_SSL_REDIRECT": "true",
            "DJANGO_SECURE_HSTS_SECONDS": "0",
            "HEALTH_CHECK_CACHE": "false",
            "SMS_PROVIDER": (
                "apps.notifications.sms.disabled.DisabledSMSProvider"
            ),
            "SMS_OTP_FIXED_CODE": "",
        }
    )
    env.update(overrides)
    return subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_production_settings_import_with_safe_configuration():
    result = _run_production_import()

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "overrides",
    [
        {"DJANGO_SECRET_KEY": "change-me-" + "aB3dE5" * 10},
        {"DJANGO_ALLOWED_HOSTS": "*.example.com"},
        {"POSTGRES_PASSWORD": "change-me"},
        {"CORS_ALLOWED_ORIGINS": "http://app.example.com"},
        {"DJANGO_CSRF_TRUSTED_ORIGINS": "null"},
        {"DJANGO_SECURE_SSL_REDIRECT": "false"},
        {"DJANGO_SECURE_HSTS_SECONDS": "not-a-number"},
        {"SMS_PROVIDER": ""},
        {"SMS_PROVIDER": "apps.notifications.sms.console.ConsoleSMSProvider"},
        {"SMS_PROVIDER": "apps.notifications.sms.mock.MockSMSProvider"},
        {"SMS_OTP_FIXED_CODE": "1234"},
    ],
)
def test_unsafe_production_settings_are_rejected(overrides):
    result = _run_production_import(**overrides)

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
