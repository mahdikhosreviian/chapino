from abc import ABC, abstractmethod
from dataclasses import dataclass


class SMSProviderError(Exception):
    """A configured SMS provider failed to deliver a message."""


class SMSProviderNotConfigured(SMSProviderError):
    """No usable SMS provider is configured (production fail-closed state)."""


@dataclass(frozen=True)
class SMSMessage:
    phone_number: str
    body: str


class BaseSMSProvider(ABC):
    """Provider-independent SMS contract.

    Implementations must not log message bodies: OTP messages contain a
    short-lived secret. Providers should raise SMSProviderError (or a
    subclass) on delivery failure so callers can fail closed.
    """

    @abstractmethod
    def send(self, message: SMSMessage) -> None:
        raise NotImplementedError
