"""Test-only payment gateway double for Sprint 7 protocol verification.

This module is never referenced by production settings. Production settings
reject any FINANCE_PAYMENT_GATEWAY other than the fail-closed disabled gateway.
Tests opt in by overriding the setting to this class; no credentials, network
calls or real provider behavior are involved.
"""

from __future__ import annotations

from copy import deepcopy

DEFAULT_STATE = {
    "enabled": True,
    "provider_name": "synthetic_gateway",
    "create_payment_result": None,
    "verify_callback_result": None,
    "query_payment_result": None,
    "create_refund_result": None,
    "calls": [],
}


class SyntheticPaymentGateway:
    provider_name = "synthetic_gateway"
    enabled = True

    @classmethod
    def state(cls):
        if not hasattr(cls, "_state"):
            cls._state = deepcopy(DEFAULT_STATE)
        return cls._state

    @classmethod
    def reset(cls):
        cls._state = deepcopy(DEFAULT_STATE)
        cls.enabled = True
        cls.provider_name = "synthetic_gateway"

    @classmethod
    def configure(cls, **values):
        state = cls.state()
        state.update(values)

    def __init__(self):
        state = type(self).state()
        self.enabled = bool(state.get("enabled", True))
        self.provider_name = state.get("provider_name", "synthetic_gateway")

    def _record(self, name, kwargs):
        type(self).state().setdefault("calls", []).append((name, kwargs))

    def create_payment(self, **kwargs):
        self._record("create_payment", kwargs)
        state = type(self).state()
        result = state.get("create_payment_result")
        if callable(result):
            return result(**kwargs)
        if result is not None:
            return deepcopy(result)
        return {
            "provider_transaction_id": f"SYN-{kwargs['payment_number']}",
            "provider": self.provider_name,
        }

    def verify_callback(self, *, payload, headers):
        self._record("verify_callback", {"payload": payload, "headers": headers})
        state = type(self).state()
        result = state.get("verify_callback_result")
        if callable(result):
            return result(payload=payload, headers=headers)
        if result is not None:
            return deepcopy(result)
        return {"verified": True, "status": "pending"}

    def query_payment(self, *, provider_transaction_id):
        self._record("query_payment", {"provider_transaction_id": provider_transaction_id})
        state = type(self).state()
        result = state.get("query_payment_result")
        if callable(result):
            return result(provider_transaction_id=provider_transaction_id)
        if result is not None:
            return deepcopy(result)
        return {"status": "pending"}

    def create_refund(self, **kwargs):
        self._record("create_refund", kwargs)
        state = type(self).state()
        result = state.get("create_refund_result")
        if callable(result):
            return result(**kwargs)
        if result is not None:
            return deepcopy(result)
        return {"provider_refund_reference": "SYN-REFUND-1"}
