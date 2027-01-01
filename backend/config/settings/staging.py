"""Staging settings for pre-production verification.

Staging is production-hardened and fail-closed:

- no debug mode, no wildcard/leading-dot hosts, explicit HTTPS origins;
- explicit dedicated database target (never the development/default database);
- explicit private media root outside public media;
- explicit Redis-backed cache and Celery broker/result backends with readiness
  checks enabled and no eager/memory shortcuts;
- no real SMS/email/payment side effects and no unapproved credit or
  notification feature flags;
- only disabled SMS/payment providers and a dummy email backend are accepted.

Importing these settings or running ``manage.py check --deploy`` does not deploy
anything. Staging infrastructure, domain/TLS, providers, persistence and the
separate production deployment decision remain with the project owner.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .production import *  # noqa: F401,F403
from .production import env, env_bool, env_int  # noqa: F401

DEBUG = False

# --- Hosts and browser origins -------------------------------------------------

if not ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "DJANGO_ALLOWED_HOSTS must list explicit hostnames in staging."
    )
for _host in ALLOWED_HOSTS:
    if (
        "*" in _host
        or _host.startswith(".")
        or "/" in _host
        or "://" in _host
        or any(ch.isspace() for ch in _host)
    ):
        raise ImproperlyConfigured(
            "DJANGO_ALLOWED_HOSTS must contain exact hostnames only "
            "(no wildcards, leading dots, schemes or paths) in staging."
        )

if not CORS_ALLOWED_ORIGINS:
    raise ImproperlyConfigured(
        "CORS_ALLOWED_ORIGINS must be set explicitly in staging."
    )
if not CSRF_TRUSTED_ORIGINS:
    raise ImproperlyConfigured(
        "DJANGO_CSRF_TRUSTED_ORIGINS must be set explicitly in staging."
    )
for _raw_origin in CORS_ALLOWED_ORIGINS + CSRF_TRUSTED_ORIGINS:
    _origin = _raw_origin.strip().lower()
    if "*" in _origin or _origin == "null" or not _origin.startswith("https://"):
        raise ImproperlyConfigured(
            "CORS_ALLOWED_ORIGINS and DJANGO_CSRF_TRUSTED_ORIGINS must contain "
            "explicit https:// origins (no wildcards) in staging."
        )

# --- Explicit database target --------------------------------------------------

_missing_database_env = [
    name
    for name in (
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_HOST",
        "POSTGRES_PORT",
    )
    if not env(name)
]
if _missing_database_env:
    raise ImproperlyConfigured(
        "POSTGRES_DB, POSTGRES_USER, POSTGRES_HOST and POSTGRES_PORT must be "
        "set explicitly in staging."
    )
_db_name = str(DATABASES["default"]["NAME"]).strip()
_db_name_lower = _db_name.lower()
if (
    _db_name_lower in {"chapino", "chapino_dev", "postgres", "template0", "template1"}
    or _db_name_lower.startswith("test_")
    or _db_name_lower.endswith("_test")
):
    raise ImproperlyConfigured(
        "Staging must use a dedicated staging database, not a development, "
        "default or test database."
    )

# --- Private media storage -----------------------------------------------------

_private_media_env = env("PRIVATE_MEDIA_ROOT")
if not _private_media_env:
    raise ImproperlyConfigured(
        "PRIVATE_MEDIA_ROOT must be set explicitly in staging so private "
        "files are stored on a persistent private volume."
    )
_private_media_path = Path(_private_media_env)
if not _private_media_path.is_absolute():
    raise ImproperlyConfigured(
        "PRIVATE_MEDIA_ROOT must be an absolute path in staging."
    )
_private_media_resolved = _private_media_path.resolve()
_public_media_resolved = Path(MEDIA_ROOT).resolve()
if (
    _private_media_resolved == _public_media_resolved
    or _public_media_resolved in _private_media_resolved.parents
):
    raise ImproperlyConfigured(
        "PRIVATE_MEDIA_ROOT must be outside the public MEDIA_ROOT in staging."
    )

# --- Redis cache and Celery fail-closed ----------------------------------------

def _require_redis_url(setting_name: str, value: object) -> None:
    raw = str(value or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        raise ImproperlyConfigured(
            f"{setting_name} must be a valid redis:// or rediss:// URL in staging."
        )
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError as exc:
        raise ImproperlyConfigured(
            f"{setting_name} must be a valid redis:// or rediss:// URL in staging."
        ) from exc
    if parts.scheme not in {"redis", "rediss"} or not parts.hostname:
        raise ImproperlyConfigured(
            f"{setting_name} must use redis:// or rediss:// with a hostname "
            "in staging."
        )
    if port is not None and not 1 <= port <= 65535:
        raise ImproperlyConfigured(
            f"{setting_name} has an out-of-range port in staging."
        )


if not env("REDIS_URL"):
    raise ImproperlyConfigured("REDIS_URL must be set explicitly in staging.")
_require_redis_url("REDIS_URL", REDIS_URL)
_cache_config = CACHES.get("default", {})
if _cache_config.get("BACKEND") != "django.core.cache.backends.redis.RedisCache":
    raise ImproperlyConfigured(
        "Staging cache must use Django's RedisCache backend."
    )
_require_redis_url(
    "CACHES['default']['LOCATION']", _cache_config.get("LOCATION", "")
)
if not HEALTH_CHECK_CACHE:
    raise ImproperlyConfigured(
        "HEALTH_CHECK_CACHE must remain enabled in staging."
    )
if CELERY_TASK_ALWAYS_EAGER:
    raise ImproperlyConfigured(
        "CELERY_TASK_ALWAYS_EAGER must be false in staging."
    )
for _celery_setting, _celery_value in (
    ("CELERY_BROKER_URL", CELERY_BROKER_URL),
    ("CELERY_RESULT_BACKEND", CELERY_RESULT_BACKEND),
):
    if not env(_celery_setting):
        raise ImproperlyConfigured(
            f"{_celery_setting} must be set explicitly in staging."
        )
    _require_redis_url(_celery_setting, _celery_value)
if not CELERY_BEAT_SCHEDULE:
    raise ImproperlyConfigured(
        "CELERY_BEAT_SCHEDULE must keep the scheduled retry tasks in staging."
    )

# --- No real provider side effects / unapproved features -----------------------

if SMS_PROVIDER != "apps.notifications.sms.disabled.DisabledSMSProvider":
    raise ImproperlyConfigured(
        "SMS_PROVIDER must be the disabled provider in staging; no real SMS "
        "may be sent without an explicit owner decision."
    )
if FINANCE_PAYMENT_GATEWAY != "apps.finance.gateway.disabled.DisabledPaymentGateway":
    raise ImproperlyConfigured(
        "FINANCE_PAYMENT_GATEWAY must be the disabled gateway in staging."
    )
if EMAIL_BACKEND != "django.core.mail.backends.dummy.EmailBackend":
    raise ImproperlyConfigured(
        "EMAIL_BACKEND must be the dummy backend in staging so no real email "
        "is sent."
    )
if CUSTOMER_CREDIT_ENABLED:
    raise ImproperlyConfigured(
        "CUSTOMER_CREDIT_ENABLED must remain false in staging."
    )
if NOTIFICATIONS_EMAIL_ENABLED or NOTIFICATIONS_SMS_ENABLED:
    raise ImproperlyConfigured(
        "NOTIFICATIONS_EMAIL_ENABLED and NOTIFICATIONS_SMS_ENABLED must remain "
        "false in staging."
    )

# --- Transport security sanity -------------------------------------------------

if SECURE_HSTS_SECONDS < 0:
    raise ImproperlyConfigured("DJANGO_SECURE_HSTS_SECONDS cannot be negative.")
if (
    SECURE_HSTS_INCLUDE_SUBDOMAINS or SECURE_HSTS_PRELOAD
) and SECURE_HSTS_SECONDS == 0:
    raise ImproperlyConfigured(
        "HSTS include-subdomains/preload require a positive "
        "DJANGO_SECURE_HSTS_SECONDS value in staging."
    )
if not SECURE_SSL_REDIRECT:
    raise ImproperlyConfigured("DJANGO_SECURE_SSL_REDIRECT must be true in staging.")
if not (SESSION_COOKIE_SECURE and CSRF_COOKIE_SECURE):
    raise ImproperlyConfigured("Secure cookies must remain enabled in staging.")
