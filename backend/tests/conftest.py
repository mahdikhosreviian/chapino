import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.notifications.sms.mock import MockSMSProvider


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture(autouse=True)
def _clean_sms_cache_and_relax_limits(settings, tmp_path):
    """Keep OTP tests deterministic without hiding the security defaults.

    Individual tests override these values to exercise cooldown and rate
    limits. The module-level test settings retain the real defaults.
    """

    settings.SMS_OTP_RESEND_COOLDOWN_SECONDS = 0
    settings.SMS_OTP_MAX_REQUESTS_PER_HOUR = 1000
    settings.SMS_OTP_MAX_REQUESTS_PER_IP_PER_HOUR = 1000
    settings.SMS_OTP_MAX_ATTEMPTS = 5
    settings.PRIVATE_MEDIA_ROOT = str(tmp_path / "private_media")
    MockSMSProvider.clear()
    cache.clear()
    yield
    MockSMSProvider.clear()
    cache.clear()
