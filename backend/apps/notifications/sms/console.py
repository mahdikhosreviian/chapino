from .base import BaseSMSProvider, SMSMessage


class ConsoleSMSProvider(BaseSMSProvider):
    """Development-only provider that prints messages to stdout.

    This deliberately uses print() rather than logging: OTP codes must not
    enter the structured application log stream. Production settings reject
    this provider.
    """

    def send(self, message: SMSMessage) -> None:
        print(f"[SMS:console] to={message.phone_number} body={message.body}")
