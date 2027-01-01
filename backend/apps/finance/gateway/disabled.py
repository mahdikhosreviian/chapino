"""Fail-closed default payment gateway.

No real provider, credentials, card data or callback secrets are shipped.
Every operation raises ``PaymentGatewayUnavailable`` (HTTP 503) so online
payments, callbacks and online refunds remain unavailable until the owner
approves and configures a verified provider.
"""

from __future__ import annotations

from apps.finance.errors import PaymentGatewayUnavailable


class DisabledPaymentGateway:
    provider_name = "disabled"
    enabled = False

    def create_payment(self, **kwargs):
        raise PaymentGatewayUnavailable()

    def verify_callback(self, *, payload, headers):
        raise PaymentGatewayUnavailable()

    def query_payment(self, *, provider_transaction_id):
        raise PaymentGatewayUnavailable()

    def create_refund(self, **kwargs):
        raise PaymentGatewayUnavailable()
