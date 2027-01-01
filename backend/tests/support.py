from apps.notifications.sms.base import (
    BaseSMSProvider,
    SMSMessage,
    SMSProviderError,
)


class FailingSMSProvider(BaseSMSProvider):
    def send(self, message: SMSMessage) -> None:
        raise SMSProviderError("provider is down")


class ExplodingSMSProvider(BaseSMSProvider):
    def send(self, message: SMSMessage) -> None:
        raise RuntimeError("unexpected provider bug")


class NotAProvider:
    pass
