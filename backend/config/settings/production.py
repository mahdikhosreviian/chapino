from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import env, env_bool, env_int, env_list

DEBUG = False

SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY or len(SECRET_KEY) < 50:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to at least 50 characters in production."
    )
_lower_secret = SECRET_KEY.lower()
if (
    "change-me" in _lower_secret
    or _lower_secret.startswith("test-only")
    or _lower_secret.startswith("django-insecure-")
    or len(set(SECRET_KEY)) < 5
):
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY looks like a placeholder or weak test key; "
        "generate a long random secret for production."
    )

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
if not ALLOWED_HOSTS or any("*" in host for host in ALLOWED_HOSTS):
    raise ImproperlyConfigured(
        "DJANGO_ALLOWED_HOSTS must list explicit hostnames in production."
    )

CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")

for _raw_origin in CORS_ALLOWED_ORIGINS + CSRF_TRUSTED_ORIGINS:
    _origin = _raw_origin.strip().lower()
    if _origin in {"*", "null"} or not _origin.startswith("https://"):
        raise ImproperlyConfigured(
            "CORS_ALLOWED_ORIGINS and DJANGO_CSRF_TRUSTED_ORIGINS must contain "
            "explicit https:// origins in production."
        )

_db_password = DATABASES["default"]["PASSWORD"]
if (
    not _db_password
    or not _db_password.strip()
    or _db_password.strip().lower() in {"change-me", "changeme", "password"}
):
    raise ImproperlyConfigured(
        "POSTGRES_PASSWORD must be set to a real database password in production."
    )

# OTP delivery must fail closed until the owner selects a real SMS provider.
# A DisabledSMSProvider is allowed so non-OTP functionality can run; console
# and mock providers must never be active in production.
SMS_PROVIDER = env("SMS_PROVIDER", "")
if not SMS_PROVIDER:
    raise ImproperlyConfigured(
        "SMS_PROVIDER must be set explicitly in production "
        "(use the disabled provider until a real integration is approved)."
    )
_lower_sms_provider = SMS_PROVIDER.lower()
if "console" in _lower_sms_provider or "mock" in _lower_sms_provider:
    raise ImproperlyConfigured(
        "Console and mock SMS providers are development/test only; "
        "production must use a real provider or the disabled provider."
    )
if SMS_OTP_FIXED_CODE:
    raise ImproperlyConfigured(
        "SMS_OTP_FIXED_CODE is development-only and must not be set in production."
    )

# Online payment/refund operations must fail closed until the owner approves
# and configures a verified provider. No non-disabled gateway may be active in
# production settings.
FINANCE_PAYMENT_GATEWAY = env(
    "FINANCE_PAYMENT_GATEWAY",
    "apps.finance.gateway.disabled.DisabledPaymentGateway",
)
if (
    FINANCE_PAYMENT_GATEWAY
    != "apps.finance.gateway.disabled.DisabledPaymentGateway"
):
    raise ImproperlyConfigured(
        "FINANCE_PAYMENT_GATEWAY must use the disabled gateway in production "
        "until an approved provider is configured."
    )

# Sprint 8 policy-dependent features fail closed in production until the
# owner approves explicit providers/credit rules.
if CUSTOMER_CREDIT_ENABLED:
    raise ImproperlyConfigured(
        "CUSTOMER_CREDIT_ENABLED must remain false in production until "
        "customer credit policy is approved."
    )
if NOTIFICATIONS_EMAIL_ENABLED:
    raise ImproperlyConfigured(
        "NOTIFICATIONS_EMAIL_ENABLED must remain false in production until "
        "an email provider is approved."
    )
if NOTIFICATIONS_SMS_ENABLED:
    raise ImproperlyConfigured(
        "NOTIFICATIONS_SMS_ENABLED must remain false in production until "
        "an SMS provider is approved."
    )

# HTTPS / cookies / proxy. Nginx terminates TLS and forwards X-Forwarded-Proto.
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
if not SECURE_SSL_REDIRECT:
    raise ImproperlyConfigured(
        "DJANGO_SECURE_SSL_REDIRECT must be true in production."
    )
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Internal container/proxy health checks use plain HTTP. Health endpoints expose
# only a generic status and no infrastructure or business data.
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/"]

# HSTS is opt-in via environment after TLS is verified on the real domain.
SECURE_HSTS_SECONDS = env_int("DJANGO_SECURE_HSTS_SECONDS", 0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool(
    "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", False
)
SECURE_HSTS_PRELOAD = env_bool("DJANGO_SECURE_HSTS_PRELOAD", False)

SECURE_REFERRER_POLICY = "same-origin"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# Production API serves JSON only; browsable API is a development aid.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}

# SMTP settings are read from environment; the provider is still undecided.
EMAIL_BACKEND = env(
    "EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend"
)
EMAIL_HOST = env("EMAIL_HOST", "localhost")
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "no-reply@chapino.example")

HEALTH_CHECK_CACHE = env_bool("HEALTH_CHECK_CACHE", True)
