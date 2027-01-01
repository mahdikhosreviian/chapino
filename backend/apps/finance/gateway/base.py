"""Provider-neutral payment gateway contract.

A real provider implementation must:
- create an online payment with a unique provider transaction reference;
- verify server-to-server callbacks using provider-authenticated data and
  never trust browser-supplied success parameters;
- return verified amount/currency/status data from a query operation;
- execute verified refunds only when explicitly configured.

No card data (PAN, CVV, expiry, track data) may be accepted, stored, logged or
serialized by any implementation.
"""

from __future__ import annotations

from typing import Mapping, Protocol


class PaymentGateway(Protocol):
    provider_name: str
    enabled: bool

    def create_payment(
        self,
        *,
        payment_number: str,
        amount_toman: int,
        currency: str,
        callback_url: str,
        description: str,
    ) -> Mapping: ...

    def verify_callback(
        self, *, payload: Mapping, headers: Mapping
    ) -> Mapping: ...

    def query_payment(self, *, provider_transaction_id: str) -> Mapping: ...

    def create_refund(
        self,
        *,
        provider_transaction_id: str,
        amount_toman: int,
        currency: str,
        reason: str,
    ) -> Mapping: ...
