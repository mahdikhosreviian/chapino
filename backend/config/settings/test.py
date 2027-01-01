import os

from django.core.exceptions import ImproperlyConfigured

# Test-only key. It is intentionally not a secret and is never used outside tests.
if not os.environ.get("DJANGO_SECRET_KEY"):
    os.environ["DJANGO_SECRET_KEY"] = (
        "test-only-insecure-key-never-use-in-production"
    )

from .base import *  # noqa: E402,F401,F403
from .base import env  # noqa: E402

DEBUG = False

ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

_test_db_name = env("POSTGRES_TEST_DB", "test_chapino")
if _test_db_name == DATABASES["default"]["NAME"]:
    raise ImproperlyConfigured(
        "POSTGRES_TEST_DB must differ from the development database name; "
        "refusing to risk destroying the development database."
    )
DATABASES["default"]["TEST"] = {"NAME": _test_db_name}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "chapino-test-cache",
    }
}

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
HEALTH_CHECK_CACHE = False

# Tests capture OTP messages instead of sending them. This provider is never
# valid in production (production settings reject it).
SMS_PROVIDER = "apps.notifications.sms.mock.MockSMSProvider"
# Never inherit a local developer fixed OTP code from .env into tests.
SMS_OTP_FIXED_CODE = ""

REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
    "anon": "10000/min",
    "user": "10000/min",
    "otp_request": "10000/min",
    "otp_verify": "10000/min",
    "staff_login": "10000/min",
    "token": "10000/min",
    "pricing_read": "10000/min",
    "pricing_request": "10000/min",
    "pricing_accept": "10000/min",
    "pricing_config": "10000/min",
    "pricing_config_write": "10000/min",
    "pricing_override": "10000/min",
    "pricing_request_review": "10000/min",
    "orders_read": "10000/min",
    "orders_convert": "10000/min",
    "orders_mutation": "10000/min",
    "orders_cancel_request": "10000/min",
    "orders_cancel_review": "10000/min",
    "files_read": "10000/min",
    "files_upload": "10000/min",
    "files_download": "10000/min",
    "prepress_read": "10000/min",
    "prepress_mutation": "10000/min",
    "prepress_approval": "10000/min",
    "inventory_read": "10000/min",
    "inventory_mutation": "10000/min",
    "inventory_adjustment": "10000/min",
    "inventory_reservation": "10000/min",
    "machines_read": "10000/min",
    "machines_mutation": "10000/min",
    "machines_downtime": "10000/min",
    "production_read": "10000/min",
    "production_mutation": "10000/min",
    "production_execution": "10000/min",
    "production_quality": "10000/min",
    "production_cost": "10000/min",
    "purchasing_read": "10000/min",
    "purchasing_mutation": "10000/min",
    "purchasing_receipt": "10000/min",
    "purchasing_payment": "10000/min",
    "finance_read": "10000/min",
    "finance_mutation": "10000/min",
    "finance_payment": "10000/min",
    "finance_refund": "10000/min",
    "finance_gateway_callback": "10000/min",
    "delivery_read": "10000/min",
    "delivery_mutation": "10000/min",
    "delivery_execution": "10000/min",
    "customers_read": "10000/min",
    "customers_write": "10000/min",
    "organizations_read": "10000/min",
    "organizations_write": "10000/min",
    "notifications_read": "10000/min",
    "notifications_write": "10000/min",
    "notifications_retry": "10000/min",
    "support_read": "10000/min",
    "support_write": "10000/min",
    "support_upload": "10000/min",
    "support_moderation": "10000/min",
    "reports_read": "10000/min",
    "reports_export": "10000/min",
    "reports_download": "10000/min",
    "audit_read": "10000/min",
}

# Keep test output readable while preserving logger configuration for assertions.
LOGGING["handlers"]["console"]["level"] = "CRITICAL"
