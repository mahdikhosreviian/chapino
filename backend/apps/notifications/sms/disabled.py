from .base import BaseSMSProvider, SMSMessage, SMSProviderNotConfigured


class DisabledSMSProvider(BaseSMSProvider):
    """Fail-closed production placeholder.

    Production may start with this provider so non-OTP functionality remains
    available, but every OTP delivery attempt fails with a 503 until the owner
    selects and configures a real provider.
    """

    def send(self, message: SMSMessage) -> None:
        raise SMSProviderNotConfigured(
            "No real SMS provider is configured; OTP delivery is disabled."
        )
