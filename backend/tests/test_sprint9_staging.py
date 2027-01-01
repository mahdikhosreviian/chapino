"""Fail-closed staging settings tests (Sprint 9).

Each case imports ``config.settings.staging`` in an isolated subprocess and
overrides every staging-sensitive environment variable explicitly so the
developer's local ``.env`` values cannot mask an unsafe configuration.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
PRIVATE_MEDIA_ROOT = str(BACKEND_DIR / "var" / "staging-private-media")


def _safe_staging_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings.staging",
            "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
            "DJANGO_ALLOWED_HOSTS": "staging.chapino.example",
            "CORS_ALLOWED_ORIGINS": "https://staging.chapino.example",
            "DJANGO_CSRF_TRUSTED_ORIGINS": "https://staging.chapino.example",
            "POSTGRES_DB": "chapino_staging",
            "POSTGRES_USER": "chapino_staging",
            "POSTGRES_PASSWORD": "test-only-staging-db-password-not-real",
            "POSTGRES_HOST": "db-staging.internal",
            "POSTGRES_PORT": "5432",
            "PRIVATE_MEDIA_ROOT": PRIVATE_MEDIA_ROOT,
            "REDIS_URL": "rediss://redis.staging.internal:6379/0",
            "CACHE_BACKEND": "django.core.cache.backends.redis.RedisCache",
            "CELERY_BROKER_URL": "rediss://redis.staging.internal:6379/1",
            "CELERY_RESULT_BACKEND": "rediss://redis.staging.internal:6379/2",
            "HEALTH_CHECK_CACHE": "true",
            "SMS_PROVIDER": (
                "apps.notifications.sms.disabled.DisabledSMSProvider"
            ),
            "SMS_OTP_FIXED_CODE": "",
            "FINANCE_PAYMENT_GATEWAY": (
                "apps.finance.gateway.disabled.DisabledPaymentGateway"
            ),
            "EMAIL_BACKEND": "django.core.mail.backends.dummy.EmailBackend",
            "CUSTOMER_CREDIT_ENABLED": "false",
            "NOTIFICATIONS_EMAIL_ENABLED": "false",
            "NOTIFICATIONS_SMS_ENABLED": "false",
            "DJANGO_SECURE_SSL_REDIRECT": "true",
            "DJANGO_SECURE_HSTS_SECONDS": "0",
            "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS": "false",
            "DJANGO_SECURE_HSTS_PRELOAD": "false",
        }
    )
    return env


def _run_staging_import(**overrides):
    env = _safe_staging_env()
    env.update(overrides)
    return subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _run_staging_probe(probe: str, **overrides):
    env = _safe_staging_env()
    env.update(overrides)
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import django; django.setup(); from django.conf import settings; "
            + probe,
        ],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_staging_settings_import_with_safe_configuration():
    result = _run_staging_import()

    assert result.returncode == 0, result.stderr


def test_safe_staging_probe_resolves_hardened_values():
    probe = (
        "assert settings.DEBUG is False; "
        "assert settings.ALLOWED_HOSTS == ['staging.chapino.example']; "
        "assert settings.DATABASES['default']['NAME'] == 'chapino_staging'; "
        "assert settings.CACHES['default']['BACKEND'] == "
        "'django.core.cache.backends.redis.RedisCache'; "
        "assert settings.HEALTH_CHECK_CACHE is True; "
        "assert settings.CELERY_TASK_ALWAYS_EAGER is False; "
        "assert settings.SMS_PROVIDER.endswith('DisabledSMSProvider'); "
        "assert settings.EMAIL_BACKEND == "
        "'django.core.mail.backends.dummy.EmailBackend'; "
        "assert settings.CUSTOMER_CREDIT_ENABLED is False; "
        "assert settings.SECURE_SSL_REDIRECT is True; "
        "print('staging-probe-ok')"
    )
    result = _run_staging_probe(probe)

    assert result.returncode == 0, result.stderr
    assert "staging-probe-ok" in result.stdout


@pytest.mark.parametrize(
    "overrides",
    [
        {"DJANGO_ALLOWED_HOSTS": ""},
        {"DJANGO_ALLOWED_HOSTS": ".chapino.example"},
        {"DJANGO_ALLOWED_HOSTS": "staging.chapino.example/path"},
        {"DJANGO_ALLOWED_HOSTS": "https://staging.chapino.example"},
        {"DJANGO_ALLOWED_HOSTS": "staging chapino.example"},
        {"CORS_ALLOWED_ORIGINS": ""},
        {"CORS_ALLOWED_ORIGINS": "http://staging.chapino.example"},
        {"CORS_ALLOWED_ORIGINS": "https://*.chapino.example"},
        {"CORS_ALLOWED_ORIGINS": "null"},
        {"DJANGO_CSRF_TRUSTED_ORIGINS": ""},
        {"DJANGO_CSRF_TRUSTED_ORIGINS": "null"},
        {"DJANGO_CSRF_TRUSTED_ORIGINS": "https://*.chapino.example"},
    ],
)
def test_staging_rejects_unsafe_hosts_and_origins(overrides):
    result = _run_staging_import(**overrides)

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr


@pytest.mark.parametrize(
    "db_name",
    ["chapino", "chapino_dev", "postgres", "template0", "template1", "test_chapino", "chapino_test"],
)
def test_staging_rejects_development_default_and_test_databases(db_name):
    result = _run_staging_import(POSTGRES_DB=db_name)

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr


@pytest.mark.parametrize(
    "overrides",
    [
        {"POSTGRES_DB": ""},
        {"POSTGRES_USER": ""},
        {"POSTGRES_HOST": ""},
        {"POSTGRES_PORT": ""},
        {"POSTGRES_DB": "CHAPINO_DEV"},
    ],
)
def test_staging_requires_explicit_database_configuration(overrides):
    result = _run_staging_import(**overrides)

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr


@pytest.mark.parametrize(
    "overrides",
    [
        {"PRIVATE_MEDIA_ROOT": ""},
        {"PRIVATE_MEDIA_ROOT": "relative/private-media"},
        {"PRIVATE_MEDIA_ROOT": str(BACKEND_DIR / "media")},
        {"PRIVATE_MEDIA_ROOT": str(BACKEND_DIR / "media" / "private")},
    ],
)
def test_staging_requires_private_media_root_outside_public_media(overrides):
    result = _run_staging_import(**overrides)

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr


@pytest.mark.parametrize(
    "overrides",
    [
        {"REDIS_URL": ""},
        {"REDIS_URL": "memory://"},
        {"REDIS_URL": "redis://"},
        {"REDIS_URL": "http://redis.staging.internal:6379/0"},
        {"CACHE_BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        {
            "CACHE_BACKEND": (
                "django.core.cache.backends.dummy.DummyCache"
            )
        },
        {"HEALTH_CHECK_CACHE": "false"},
        {"CELERY_BROKER_URL": ""},
        {"CELERY_BROKER_URL": "memory://"},
        {"CELERY_BROKER_URL": "amqp://guest@rabbitmq//"},
        {"CELERY_RESULT_BACKEND": ""},
        {"CELERY_RESULT_BACKEND": "cache+memory://"},
    ],
)
def test_staging_requires_redis_cache_and_celery_with_readiness(overrides):
    result = _run_staging_import(**overrides)

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr


@pytest.mark.parametrize(
    "overrides",
    [
        {"SMS_PROVIDER": ""},
        {"SMS_PROVIDER": "apps.notifications.sms.console.ConsoleSMSProvider"},
        {"SMS_PROVIDER": "apps.notifications.sms.mock.MockSMSProvider"},
        {"SMS_PROVIDER": "apps.notifications.sms.custom.CustomProvider"},
        {"SMS_OTP_FIXED_CODE": "1234"},
        {"EMAIL_BACKEND": "django.core.mail.backends.console.EmailBackend"},
        {"EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend"},
        {
            "FINANCE_PAYMENT_GATEWAY": (
                "apps.finance.gateway.custom.CustomGateway"
            )
        },
        {"CUSTOMER_CREDIT_ENABLED": "true"},
        {"NOTIFICATIONS_EMAIL_ENABLED": "true"},
        {"NOTIFICATIONS_SMS_ENABLED": "true"},
    ],
)
def test_staging_blocks_real_or_unapproved_providers_and_features(overrides):
    result = _run_staging_import(**overrides)

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr


@pytest.mark.parametrize(
    "overrides",
    [
        {"DJANGO_SECURE_SSL_REDIRECT": "false"},
        {"DJANGO_SECURE_HSTS_SECONDS": "-1"},
        {"DJANGO_SECURE_HSTS_SECONDS": "0", "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS": "true"},
        {"DJANGO_SECURE_HSTS_SECONDS": "0", "DJANGO_SECURE_HSTS_PRELOAD": "true"},
        {"DJANGO_SECURE_HSTS_SECONDS": "not-a-number"},
    ],
)
def test_staging_transport_security_fails_closed(overrides):
    result = _run_staging_import(**overrides)

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
