"""Base Django settings shared by every environment.

Secrets and environment-specific values are read from environment variables.
A local, git-ignored .env file at the repository root is loaded for developer
convenience; real environment variables always take precedence.
"""

import os
from datetime import timedelta
from pathlib import Path

from corsheaders.defaults import default_headers
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT = BASE_DIR.parent

load_dotenv(REPO_ROOT / ".env", override=False)


def env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ImproperlyConfigured(
        f"{name} must be a boolean value (true/false, 1/0, yes/no, on/off)."
    )


def env_int(name: str, default: int) -> int:
    raw = env(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} must be an integer.") from exc


def env_list(name: str, default: str = "") -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


# --- Core security -----------------------------------------------------------

SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set. Copy .env.example to .env for local development."
    )

DEBUG = False

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# --- Applications ------------------------------------------------------------

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "drf_spectacular",
]

LOCAL_APPS = [
    "apps.common.apps.CommonConfig",
    "apps.accounts.apps.AccountsConfig",
    "apps.customers.apps.CustomersConfig",
    "apps.catalog.apps.CatalogConfig",
    "apps.audit.apps.AuditConfig",
    "apps.pricing.apps.PricingConfig",
    "apps.orders.apps.OrdersConfig",
    "apps.files.apps.FilesConfig",
    "apps.prepress.apps.PrepressConfig",
    "apps.inventory.apps.InventoryConfig",
    "apps.machines.apps.MachinesConfig",
    "apps.production.apps.ProductionConfig",
    "apps.notifications.apps.NotificationsConfig",
    "apps.purchasing.apps.PurchasingConfig",
    "apps.finance.apps.FinanceConfig",
    "apps.delivery.apps.DeliveryConfig",
    "apps.support.apps.SupportConfig",
    "apps.reports.apps.ReportsConfig",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "apps.common.middleware.RequestIDMiddleware",
    "apps.common.middleware.RequestLoggingMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# --- Database (PostgreSQL only; SQLite is not the reference database) --------

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "chapino"),
        "USER": env("POSTGRES_USER", "chapino"),
        "PASSWORD": env("POSTGRES_PASSWORD", ""),
        "HOST": env("POSTGRES_HOST", "127.0.0.1"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": env_int("POSTGRES_CONN_MAX_AGE", 60),
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {
            "connect_timeout": env_int("POSTGRES_CONNECT_TIMEOUT", 5),
        },
    }
}

# --- Authentication and passwords --------------------------------------------

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- JWT ---------------------------------------------------------------------

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=env_int("JWT_ACCESS_MINUTES", 15)
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env_int("JWT_REFRESH_DAYS", 7)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

# --- Internationalisation and time -------------------------------------------

LANGUAGE_CODE = env("DJANGO_LANGUAGE_CODE", "fa-ir")
TIME_ZONE = env("DJANGO_TIME_ZONE", "Asia/Tehran")
USE_I18N = True
USE_TZ = True

# --- Static and media --------------------------------------------------------

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Media/private files are not exposed through public URLs. Customer files use
# a separate private root and are only served through short-lived grants.
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
PRIVATE_MEDIA_ROOT = env("PRIVATE_MEDIA_ROOT", str(BASE_DIR / "private_media"))

# --- Private files and prepress (Sprint 5) ----------------------------------

FILES_MAX_UPLOAD_BYTES = env_int("FILES_MAX_UPLOAD_BYTES", 104_857_600)
FILES_MAX_CHUNK_BYTES = env_int("FILES_MAX_CHUNK_BYTES", 1_048_576)
FILES_MAX_CHUNKS = env_int("FILES_MAX_CHUNKS", 10_000)
FILES_MAX_ACTIVE_FILES_PER_ORDER = env_int(
    "FILES_MAX_ACTIVE_FILES_PER_ORDER", 20
)
FILES_UPLOAD_SESSION_TTL_SECONDS = env_int(
    "FILES_UPLOAD_SESSION_TTL_SECONDS", 3_600
)
FILES_DOWNLOAD_GRANT_TTL_SECONDS = env_int(
    "FILES_DOWNLOAD_GRANT_TTL_SECONDS", 300
)
FILES_ALLOWED_FORMATS = [
    item.lower()
    for item in env_list("FILES_ALLOWED_FORMATS", "pdf,png,jpeg,tiff")
]
_SUPPORTED_FILE_FORMATS = frozenset({"pdf", "png", "jpeg", "tiff"})
if FILES_MAX_UPLOAD_BYTES <= 0:
    raise ImproperlyConfigured("FILES_MAX_UPLOAD_BYTES must be positive.")
if FILES_MAX_CHUNK_BYTES <= 0:
    raise ImproperlyConfigured("FILES_MAX_CHUNK_BYTES must be positive.")
if FILES_MAX_CHUNKS <= 0:
    raise ImproperlyConfigured("FILES_MAX_CHUNKS must be positive.")
if FILES_MAX_ACTIVE_FILES_PER_ORDER <= 0:
    raise ImproperlyConfigured(
        "FILES_MAX_ACTIVE_FILES_PER_ORDER must be positive."
    )
if FILES_UPLOAD_SESSION_TTL_SECONDS <= 0:
    raise ImproperlyConfigured(
        "FILES_UPLOAD_SESSION_TTL_SECONDS must be positive."
    )
if FILES_DOWNLOAD_GRANT_TTL_SECONDS <= 0:
    raise ImproperlyConfigured(
        "FILES_DOWNLOAD_GRANT_TTL_SECONDS must be positive."
    )
if not FILES_ALLOWED_FORMATS or any(
    item not in _SUPPORTED_FILE_FORMATS for item in FILES_ALLOWED_FORMATS
):
    raise ImproperlyConfigured(
        "FILES_ALLOWED_FORMATS must be a non-empty subset of pdf,png,jpeg,tiff."
    )
DATA_UPLOAD_MAX_MEMORY_SIZE = max(
    10 * 1024 * 1024, FILES_MAX_CHUNK_BYTES + 1024 * 1024
)

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Email -------------------------------------------------------------------

EMAIL_BACKEND = env(
    "EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "no-reply@chapino.local")

# --- Cache and Celery --------------------------------------------------------

REDIS_URL = env("REDIS_URL", "redis://127.0.0.1:6379/0")

CACHES = {
    "default": {
        "BACKEND": env(
            "CACHE_BACKEND", "django.core.cache.backends.redis.RedisCache"
        ),
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "chapino",
    }
}

CELERY_BROKER_URL = env("CELERY_BROKER_URL", "redis://127.0.0.1:6379/1")
CELERY_RESULT_BACKEND = env(
    "CELERY_RESULT_BACKEND", "redis://127.0.0.1:6379/2"
)
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_ENABLE_UTC = True
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = env_int("CELERY_TASK_TIME_LIMIT", 600)
CELERY_TASK_SOFT_TIME_LIMIT = env_int("CELERY_TASK_SOFT_TIME_LIMIT", 540)
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BEAT_SCHEDULE: dict = {}

# --- CORS --------------------------------------------------------------------

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = (*default_headers, "x-request-id")
CORS_EXPOSE_HEADERS = ["X-Request-ID"]

# --- Security defaults -------------------------------------------------------

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# --- OTP and SMS -------------------------------------------------------------

# Console/mock providers are development/test only. Production settings
# require an explicit provider and reject console/mock (fail closed).
SMS_PROVIDER = env(
    "SMS_PROVIDER",
    "apps.notifications.sms.console.ConsoleSMSProvider",
)
SMS_OTP_CODE_LENGTH = env_int("SMS_OTP_CODE_LENGTH", 6)
SMS_OTP_TTL_SECONDS = env_int("SMS_OTP_TTL_SECONDS", 300)
SMS_OTP_RESEND_COOLDOWN_SECONDS = env_int(
    "SMS_OTP_RESEND_COOLDOWN_SECONDS", 60
)
SMS_OTP_MAX_ATTEMPTS = env_int("SMS_OTP_MAX_ATTEMPTS", 5)
SMS_OTP_MAX_REQUESTS_PER_HOUR = env_int(
    "SMS_OTP_MAX_REQUESTS_PER_HOUR", 5
)
SMS_OTP_MAX_REQUESTS_PER_IP_PER_HOUR = env_int(
    "SMS_OTP_MAX_REQUESTS_PER_IP_PER_HOUR", 20
)
# Development-only convenience: pin OTP codes to a fixed value (for example
# 1234 in local development). Empty by default so real codes are generated;
# production settings reject a non-empty value.
SMS_OTP_FIXED_CODE = env("SMS_OTP_FIXED_CODE", "")

if not 4 <= SMS_OTP_CODE_LENGTH <= 10:
    raise ImproperlyConfigured("SMS_OTP_CODE_LENGTH must be between 4 and 10.")
if SMS_OTP_TTL_SECONDS <= 0:
    raise ImproperlyConfigured("SMS_OTP_TTL_SECONDS must be positive.")
if SMS_OTP_RESEND_COOLDOWN_SECONDS < 0:
    raise ImproperlyConfigured(
        "SMS_OTP_RESEND_COOLDOWN_SECONDS cannot be negative."
    )
if SMS_OTP_MAX_ATTEMPTS <= 0:
    raise ImproperlyConfigured("SMS_OTP_MAX_ATTEMPTS must be positive.")
if SMS_OTP_MAX_REQUESTS_PER_HOUR <= 0:
    raise ImproperlyConfigured(
        "SMS_OTP_MAX_REQUESTS_PER_HOUR must be positive."
    )
if SMS_OTP_MAX_REQUESTS_PER_IP_PER_HOUR <= 0:
    raise ImproperlyConfigured(
        "SMS_OTP_MAX_REQUESTS_PER_IP_PER_HOUR must be positive."
    )
if SMS_OTP_FIXED_CODE:
    if not SMS_OTP_FIXED_CODE.isdigit():
        raise ImproperlyConfigured(
            "SMS_OTP_FIXED_CODE must contain digits only."
        )
    if not 4 <= len(SMS_OTP_FIXED_CODE) <= 10:
        raise ImproperlyConfigured(
            "SMS_OTP_FIXED_CODE must be between 4 and 10 digits."
        )
if env_int("JWT_ACCESS_MINUTES", 15) <= 0:
    raise ImproperlyConfigured("JWT_ACCESS_MINUTES must be positive.")
if env_int("JWT_REFRESH_DAYS", 7) <= 0:
    raise ImproperlyConfigured("JWT_REFRESH_DAYS must be positive.")

# --- Finance payment gateway (Sprint 7) --------------------------------------

# Default fails closed. Production settings reject any non-disabled path until
# the owner approves and configures a verified payment provider.
FINANCE_PAYMENT_GATEWAY = env(
    "FINANCE_PAYMENT_GATEWAY",
    "apps.finance.gateway.disabled.DisabledPaymentGateway",
)

# --- Sprint 8: CRM, notifications, support, reports -------------------------

# Policy-dependent features are fail-closed by default and rejected in
# production until explicitly approved by the owner.
CUSTOMER_CREDIT_ENABLED = env_bool("CUSTOMER_CREDIT_ENABLED", False)
NOTIFICATIONS_EMAIL_ENABLED = env_bool("NOTIFICATIONS_EMAIL_ENABLED", False)
NOTIFICATIONS_SMS_ENABLED = env_bool("NOTIFICATIONS_SMS_ENABLED", False)

NOTIFICATION_MAX_ATTEMPTS = env_int("NOTIFICATION_MAX_ATTEMPTS", 3)
NOTIFICATION_RETRY_BACKOFF_SECONDS = env_int(
    "NOTIFICATION_RETRY_BACKOFF_SECONDS", 300
)
NOTIFICATION_DUE_RETRY_LIMIT = env_int("NOTIFICATION_DUE_RETRY_LIMIT", 100)
if NOTIFICATION_MAX_ATTEMPTS <= 0:
    raise ImproperlyConfigured("NOTIFICATION_MAX_ATTEMPTS must be positive.")
if NOTIFICATION_RETRY_BACKOFF_SECONDS <= 0:
    raise ImproperlyConfigured(
        "NOTIFICATION_RETRY_BACKOFF_SECONDS must be positive."
    )
if NOTIFICATION_DUE_RETRY_LIMIT <= 0:
    raise ImproperlyConfigured(
        "NOTIFICATION_DUE_RETRY_LIMIT must be positive."
    )

REPORTS_DEFAULT_RANGE_DAYS = env_int("REPORTS_DEFAULT_RANGE_DAYS", 30)
REPORTS_MAX_RANGE_DAYS = env_int("REPORTS_MAX_RANGE_DAYS", 366)
if REPORTS_DEFAULT_RANGE_DAYS <= 0:
    raise ImproperlyConfigured("REPORTS_DEFAULT_RANGE_DAYS must be positive.")
if REPORTS_MAX_RANGE_DAYS <= 0:
    raise ImproperlyConfigured("REPORTS_MAX_RANGE_DAYS must be positive.")
if REPORTS_DEFAULT_RANGE_DAYS > REPORTS_MAX_RANGE_DAYS:
    raise ImproperlyConfigured(
        "REPORTS_DEFAULT_RANGE_DAYS cannot exceed REPORTS_MAX_RANGE_DAYS."
    )

SUPPORT_ATTACHMENT_MAX_BYTES = env_int(
    "SUPPORT_ATTACHMENT_MAX_BYTES", FILES_MAX_UPLOAD_BYTES
)
if SUPPORT_ATTACHMENT_MAX_BYTES <= 0:
    raise ImproperlyConfigured("SUPPORT_ATTACHMENT_MAX_BYTES must be positive.")
SUPPORT_ATTACHMENT_FORMATS = [
    item.lower()
    for item in env_list(
        "SUPPORT_ATTACHMENT_FORMATS", ",".join(FILES_ALLOWED_FORMATS)
    )
]
if not SUPPORT_ATTACHMENT_FORMATS or any(
    item not in _SUPPORTED_FILE_FORMATS
    for item in SUPPORT_ATTACHMENT_FORMATS
):
    raise ImproperlyConfigured(
        "SUPPORT_ATTACHMENT_FORMATS must be a non-empty subset of "
        "pdf,png,jpeg,tiff."
    )

CELERY_BEAT_SCHEDULE = {
    "retry-due-notification-deliveries": {
        "task": "apps.notifications.tasks.retry_due_notification_deliveries",
        "schedule": 60.0,
    },
}

# --- Health check policy -----------------------------------------------------

# Database readiness is always checked. Cache/Redis readiness is opt-in so that
# local development can run without Redis; production should enable it.
HEALTH_CHECK_CACHE = env_bool("HEALTH_CHECK_CACHE", False)

# --- Django REST Framework ---------------------------------------------------

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": env_int("API_PAGE_SIZE", 20),
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("DRF_THROTTLE_ANON", "60/min"),
        "user": env("DRF_THROTTLE_USER", "600/min"),
        "otp_request": env("DRF_THROTTLE_OTP_REQUEST", "10/min"),
        "otp_verify": env("DRF_THROTTLE_OTP_VERIFY", "20/min"),
        "staff_login": env("DRF_THROTTLE_STAFF_LOGIN", "10/min"),
        "token": env("DRF_THROTTLE_TOKEN", "30/min"),
        "pricing_read": env("DRF_THROTTLE_PRICING_READ", "120/min"),
        "pricing_request": env("DRF_THROTTLE_PRICING_REQUEST", "20/min"),
        "pricing_accept": env("DRF_THROTTLE_PRICING_ACCEPT", "20/min"),
        "pricing_config": env("DRF_THROTTLE_PRICING_CONFIG", "120/min"),
        "pricing_config_write": env(
            "DRF_THROTTLE_PRICING_CONFIG_WRITE", "30/min"
        ),
        "pricing_override": env("DRF_THROTTLE_PRICING_OVERRIDE", "10/min"),
        "pricing_request_review": env(
            "DRF_THROTTLE_PRICING_REQUEST_REVIEW", "30/min"
        ),
        "orders_read": env("DRF_THROTTLE_ORDERS_READ", "120/min"),
        "orders_convert": env("DRF_THROTTLE_ORDERS_CONVERT", "20/min"),
        "orders_mutation": env("DRF_THROTTLE_ORDERS_MUTATION", "60/min"),
        "orders_cancel_request": env(
            "DRF_THROTTLE_ORDERS_CANCEL_REQUEST", "20/min"
        ),
        "orders_cancel_review": env(
            "DRF_THROTTLE_ORDERS_CANCEL_REVIEW", "30/min"
        ),
        "files_read": env("DRF_THROTTLE_FILES_READ", "120/min"),
        "files_upload": env("DRF_THROTTLE_FILES_UPLOAD", "30/min"),
        "files_download": env("DRF_THROTTLE_FILES_DOWNLOAD", "60/min"),
        "prepress_read": env("DRF_THROTTLE_PREPRESS_READ", "120/min"),
        "prepress_mutation": env(
            "DRF_THROTTLE_PREPRESS_MUTATION", "60/min"
        ),
        "prepress_approval": env(
            "DRF_THROTTLE_PREPRESS_APPROVAL", "20/min"
        ),
        "inventory_read": env("DRF_THROTTLE_INVENTORY_READ", "120/min"),
        "inventory_mutation": env(
            "DRF_THROTTLE_INVENTORY_MUTATION", "60/min"
        ),
        "inventory_adjustment": env(
            "DRF_THROTTLE_INVENTORY_ADJUSTMENT", "20/min"
        ),
        "inventory_reservation": env(
            "DRF_THROTTLE_INVENTORY_RESERVATION", "30/min"
        ),
        "machines_read": env("DRF_THROTTLE_MACHINES_READ", "120/min"),
        "machines_mutation": env(
            "DRF_THROTTLE_MACHINES_MUTATION", "60/min"
        ),
        "machines_downtime": env(
            "DRF_THROTTLE_MACHINES_DOWNTIME", "30/min"
        ),
        "production_read": env("DRF_THROTTLE_PRODUCTION_READ", "120/min"),
        "production_mutation": env(
            "DRF_THROTTLE_PRODUCTION_MUTATION", "60/min"
        ),
        "production_execution": env(
            "DRF_THROTTLE_PRODUCTION_EXECUTION", "60/min"
        ),
        "production_quality": env(
            "DRF_THROTTLE_PRODUCTION_QUALITY", "30/min"
        ),
        "production_cost": env("DRF_THROTTLE_PRODUCTION_COST", "20/min"),
        "purchasing_read": env("DRF_THROTTLE_PURCHASING_READ", "120/min"),
        "purchasing_mutation": env(
            "DRF_THROTTLE_PURCHASING_MUTATION", "60/min"
        ),
        "purchasing_receipt": env(
            "DRF_THROTTLE_PURCHASING_RECEIPT", "30/min"
        ),
        "purchasing_payment": env(
            "DRF_THROTTLE_PURCHASING_PAYMENT", "20/min"
        ),
        "finance_read": env("DRF_THROTTLE_FINANCE_READ", "120/min"),
        "finance_mutation": env(
            "DRF_THROTTLE_FINANCE_MUTATION", "60/min"
        ),
        "finance_payment": env("DRF_THROTTLE_FINANCE_PAYMENT", "30/min"),
        "finance_refund": env("DRF_THROTTLE_FINANCE_REFUND", "20/min"),
        "finance_gateway_callback": env(
            "DRF_THROTTLE_FINANCE_GATEWAY_CALLBACK", "120/min"
        ),
        "delivery_read": env("DRF_THROTTLE_DELIVERY_READ", "120/min"),
        "delivery_mutation": env(
            "DRF_THROTTLE_DELIVERY_MUTATION", "60/min"
        ),
        "delivery_execution": env(
            "DRF_THROTTLE_DELIVERY_EXECUTION", "30/min"
        ),
        "customers_read": env("DRF_THROTTLE_CUSTOMERS_READ", "120/min"),
        "customers_write": env("DRF_THROTTLE_CUSTOMERS_WRITE", "60/min"),
        "organizations_read": env(
            "DRF_THROTTLE_ORGANIZATIONS_READ", "120/min"
        ),
        "organizations_write": env(
            "DRF_THROTTLE_ORGANIZATIONS_WRITE", "60/min"
        ),
        "notifications_read": env(
            "DRF_THROTTLE_NOTIFICATIONS_READ", "120/min"
        ),
        "notifications_write": env(
            "DRF_THROTTLE_NOTIFICATIONS_WRITE", "60/min"
        ),
        "notifications_retry": env(
            "DRF_THROTTLE_NOTIFICATIONS_RETRY", "20/min"
        ),
        "support_read": env("DRF_THROTTLE_SUPPORT_READ", "120/min"),
        "support_write": env("DRF_THROTTLE_SUPPORT_WRITE", "60/min"),
        "support_upload": env("DRF_THROTTLE_SUPPORT_UPLOAD", "30/min"),
        "support_moderation": env(
            "DRF_THROTTLE_SUPPORT_MODERATION", "30/min"
        ),
        "reports_read": env("DRF_THROTTLE_REPORTS_READ", "120/min"),
        "reports_export": env("DRF_THROTTLE_REPORTS_EXPORT", "20/min"),
        "reports_download": env("DRF_THROTTLE_REPORTS_DOWNLOAD", "60/min"),
        "audit_read": env("DRF_THROTTLE_AUDIT_READ", "120/min"),
    },
    "EXCEPTION_HANDLER": "apps.common.api.exceptions.api_exception_handler",
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Chapino API",
    "DESCRIPTION": (
        "Chapino printing-house backend API. Sprint 1 provides authentication "
        "and customer APIs, Sprint 2 adds the public catalog and "
        "permission-gated staff catalog management, and Sprint 3 Phase 4 adds "
        "permission-gated pricing configuration, quotes, quote requests and "
        "audited manual overrides."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": "/api/v1",
    "COMPONENT_SPLIT_REQUEST": True,
    "SORT_OPERATIONS": False,
    "ENUM_NAME_OVERRIDES": {
        "QuoteArtworkModeEnum": "apps.pricing.models.QuoteArtworkMode",
        "AdjustmentTypeEnum": "apps.pricing.models.AdjustmentType",
        "QuoteStatusEnum": "apps.pricing.models.QuoteStatus",
        "QuoteRequestStatusEnum": "apps.pricing.models.QuoteRequestStatus",
        "RuleVersionStatusEnum": "apps.pricing.models.RuleVersionStatus",
        "OrderStatusEnum": "apps.orders.constants.OrderStatus",
        "OrderChannelEnum": "apps.orders.constants.OrderChannel",
        "FulfillmentModeEnum": "apps.orders.constants.FulfillmentMode",
        "OrderItemKindEnum": "apps.orders.constants.OrderItemKind",
        "RevisionTypeEnum": "apps.orders.constants.RevisionType",
        "CancellationRequestStatusEnum": (
            "apps.orders.constants.CancellationRequestStatus"
        ),
        "NoteVisibilityEnum": "apps.orders.constants.NoteVisibility",
        "SeverityOnFailEnum": "apps.prepress.constants.IssueSeverity",
        "MovementTypeEnum": "apps.inventory.constants.MovementType",
        "ReservationStatusEnum": "apps.inventory.constants.ReservationStatus",
        "StockCountStatusEnum": "apps.inventory.constants.StockCountStatus",
        "MachineStatusEnum": "apps.machines.constants.MachineStatus",
        "MaintenanceTypeEnum": "apps.machines.constants.MaintenanceType",
        "MaintenanceStatusEnum": "apps.machines.constants.MaintenanceStatus",
        "DowntimeTypeEnum": "apps.machines.constants.DowntimeType",
        "JobStatusEnum": "apps.production.constants.JobStatus",
        "StageStatusEnum": "apps.production.constants.StageStatus",
        "IssueStatusEnum": "apps.production.constants.IssueStatus",
        "QualityCheckStatusEnum": (
            "apps.production.constants.QualityCheckStatus"
        ),
        "OutsourcingStatusEnum": (
            "apps.production.constants.OutsourcingStatus"
        ),
        "InquiryStatusEnum": "apps.purchasing.constants.InquiryStatus",
        "PurchaseOrderStatusEnum": (
            "apps.purchasing.constants.PurchaseOrderStatus"
        ),
        "SupplierPaymentMethodEnum": (
            "apps.purchasing.constants.SupplierPaymentMethod"
        ),
        "ShippingProviderTypeEnum": (
            "apps.delivery.constants.ShippingProviderType"
        ),
        "DeliveryMethodEnum": "apps.delivery.constants.DeliveryMethod",
        "ShipmentStatusEnum": "apps.delivery.constants.ShipmentStatus",
        "CashAccountTypeEnum": "apps.finance.constants.CashAccountType",
        "TransactionDirectionEnum": (
            "apps.finance.constants.TransactionDirection"
        ),
        "TransactionCategoryEnum": (
            "apps.finance.constants.TransactionCategory"
        ),
        "PaymentMethodEnum": "apps.finance.constants.PaymentMethod",
        "PaymentStatusEnum": "apps.finance.constants.PaymentStatus",
        "ReceivableStatusEnum": "apps.finance.constants.ReceivableStatus",
        "PayableStatusEnum": "apps.finance.constants.PayableStatus",
        "RefundStatusEnum": "apps.finance.constants.RefundStatus",
        "CreditDirectionEnum": "apps.finance.constants.CreditDirection",
        "CustomerGroupCodeEnum": "apps.customers.models.CustomerGroup.Code",
        "CustomerTypeEnum": "apps.customers.models.Customer.Type",
        "CustomerDiscountTypeEnum": (
            "apps.customers.models.CustomerDiscount.DiscountType"
        ),
        "SecurityEventOutcomeEnum": "apps.audit.models.SecurityEvent.Outcome",
        "NotificationChannelEnum": "apps.notifications.constants.Channel",
        "NotificationEventTypeEnum": "apps.notifications.constants.EventType",
        "NotificationProviderKindEnum": (
            "apps.notifications.constants.ProviderKind"
        ),
        "NotificationDeliveryStatusEnum": (
            "apps.notifications.constants.DeliveryStatus"
        ),
        "SupportTicketCategoryEnum": "apps.support.constants.TicketCategory",
        "SupportTicketPriorityEnum": "apps.support.constants.TicketPriority",
        "SupportTicketStatusEnum": "apps.support.constants.TicketStatus",
        "SupportModerationStatusEnum": (
            "apps.support.constants.ModerationStatus"
        ),
        "SupportParticipantTypeEnum": "apps.support.constants.ParticipantType",
        "SupportModerationTargetTypeEnum": (
            "apps.support.constants.ModerationTargetType"
        ),
        "SupportModerationActionEnum": "apps.support.constants.ModerationAction",
        "ReportExportFormatEnum": "apps.reports.constants.ExportFormat",
        "ReportExportStatusEnum": "apps.reports.constants.ExportStatus",
    },
}

# --- Structured logging ------------------------------------------------------

LOG_LEVEL = env("DJANGO_LOG_LEVEL", "INFO")
LOG_FORMAT = env("DJANGO_LOG_FORMAT", "json")
if LOG_FORMAT not in {"json", "plain"}:
    LOG_FORMAT = "json"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "apps.common.logging.JsonFormatter"},
        "plain": {
            "format": "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"
        },
    },
    "filters": {
        "request_id": {"()": "apps.common.logging.RequestIDFilter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": LOG_FORMAT,
            "filters": ["request_id"],
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "django.request": {
            "handlers": ["console"],
            "level": "ERROR",
            "propagate": False,
        },
        # RequestLoggingMiddleware emits structured access logs with request IDs;
        # silence the runserver's duplicate context-free access logger.
        "django.server": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
        "chapino": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
    },
}
