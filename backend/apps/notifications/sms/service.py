from .base import SMSMessage, SMSProviderError
from .factory import get_sms_provider


def send_sms(phone_number: str, body: str) -> None:
    """Send one message through the configured provider.

    Provider failures are normalised to SMSProviderError so callers can return
    a controlled 503 instead of leaking a stack trace or provider details.
    """

    provider = get_sms_provider()
    try:
        provider.send(SMSMessage(phone_number=phone_number, body=body))
    except SMSProviderError:
        raise
    except Exception as exc:  # noqa: BLE001 - provider boundaries must fail closed
        raise SMSProviderError("SMS provider raised an unexpected error.") from exc
