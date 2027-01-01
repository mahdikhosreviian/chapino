from importlib import import_module

from django.conf import settings

from .base import BaseSMSProvider, SMSProviderNotConfigured


def get_sms_provider() -> BaseSMSProvider:
    """Resolve the configured provider lazily.

    Resolution is deliberately deferred until a message is sent. This keeps
    production startup possible with a disabled provider while still failing
    closed (503) when OTP delivery is attempted without a real integration.
    """

    dotted_path = (settings.SMS_PROVIDER or "").strip()
    if not dotted_path or "." not in dotted_path:
        raise SMSProviderNotConfigured("SMS_PROVIDER is not configured.")

    module_path, class_name = dotted_path.rsplit(".", 1)
    try:
        module = import_module(module_path)
        provider_class = getattr(module, class_name)
    except (ImportError, AttributeError) as exc:
        raise SMSProviderNotConfigured(
            "SMS_PROVIDER does not point to an importable provider class."
        ) from exc

    if not isinstance(provider_class, type) or not issubclass(
        provider_class, BaseSMSProvider
    ):
        raise SMSProviderNotConfigured(
            "SMS_PROVIDER must reference a BaseSMSProvider subclass."
        )

    return provider_class()
