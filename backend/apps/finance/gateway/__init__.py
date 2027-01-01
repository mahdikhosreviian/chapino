"""Payment gateway abstraction and provider selection.

The default configured gateway is ``DisabledPaymentGateway``. Production
settings reject any other gateway path; tests may override the setting with a
test-only verified double that lives under the test package.
"""

from __future__ import annotations

from django.conf import settings
from django.utils.module_loading import import_string

from apps.finance.errors import PaymentGatewayUnavailable

DEFAULT_GATEWAY_PATH = "apps.finance.gateway.disabled.DisabledPaymentGateway"


def get_payment_gateway():
    path = (
        getattr(settings, "FINANCE_PAYMENT_GATEWAY", DEFAULT_GATEWAY_PATH)
        or DEFAULT_GATEWAY_PATH
    )
    try:
        gateway_class = import_string(path)
        gateway = gateway_class()
    except Exception as exc:  # pragma: no cover - defensive fail closed
        raise PaymentGatewayUnavailable(
            "The configured payment gateway could not be initialized."
        ) from exc
    if not getattr(gateway, "enabled", False):
        return gateway
    required = (
        "create_payment",
        "verify_callback",
        "query_payment",
        "create_refund",
    )
    if not all(callable(getattr(gateway, name, None)) for name in required):
        raise PaymentGatewayUnavailable(
            "The configured payment gateway is incomplete."
        )
    return gateway
