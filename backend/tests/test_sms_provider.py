import logging

import pytest
from django.test import override_settings

from apps.notifications.sms.base import (
    SMSProviderError,
    SMSProviderNotConfigured,
)
from apps.notifications.sms.console import ConsoleSMSProvider
from apps.notifications.sms.disabled import DisabledSMSProvider
from apps.notifications.sms.factory import get_sms_provider
from apps.notifications.sms.mock import MockSMSProvider
from apps.notifications.sms.service import send_sms

pytestmark = pytest.mark.django_db


def test_test_settings_use_mock_provider():
    assert isinstance(get_sms_provider(), MockSMSProvider)


def test_mock_provider_captures_messages():
    send_sms("09120000601", "hello")

    assert len(MockSMSProvider.outbox) == 1
    assert MockSMSProvider.outbox[0].phone_number == "09120000601"
    assert MockSMSProvider.outbox[0].body == "hello"

    MockSMSProvider.clear()
    assert MockSMSProvider.outbox == []


@override_settings(
    SMS_PROVIDER="apps.notifications.sms.console.ConsoleSMSProvider"
)
def test_console_provider_prints_to_stdout(capsys):
    send_sms("09120000602", "console message")

    captured = capsys.readouterr()
    assert "console message" in captured.out
    assert isinstance(get_sms_provider(), ConsoleSMSProvider)


@override_settings(
    SMS_PROVIDER="apps.notifications.sms.disabled.DisabledSMSProvider"
)
def test_disabled_provider_raises_controlled_error():
    assert isinstance(get_sms_provider(), DisabledSMSProvider)
    with pytest.raises(SMSProviderNotConfigured):
        send_sms("09120000603", "message")


@override_settings(SMS_PROVIDER="missing.module.Provider")
def test_unimportable_provider_fails_closed():
    with pytest.raises(SMSProviderNotConfigured):
        get_sms_provider()


@override_settings(SMS_PROVIDER="tests.support.NotAProvider")
def test_non_provider_class_fails_closed():
    with pytest.raises(SMSProviderNotConfigured):
        get_sms_provider()


@override_settings(SMS_PROVIDER="tests.support.ExplodingSMSProvider")
def test_unexpected_provider_exception_is_normalised():
    with pytest.raises(SMSProviderError):
        send_sms("09120000604", "message")


def test_mock_provider_does_not_log_messages(caplog):
    caplog.set_level(logging.DEBUG)
    send_sms("09120000605", "secret body")

    assert "secret body" not in caplog.text
