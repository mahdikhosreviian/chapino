from .base import BaseSMSProvider, SMSMessage


class MockSMSProvider(BaseSMSProvider):
    """Test-only in-memory provider.

    Tests read the outbox to obtain the generated code. The outbox contains
    plaintext codes, so it must never be enabled outside tests/development.
    """

    outbox: list[SMSMessage] = []

    @classmethod
    def clear(cls) -> None:
        cls.outbox.clear()

    def send(self, message: SMSMessage) -> None:
        self.outbox.append(message)
