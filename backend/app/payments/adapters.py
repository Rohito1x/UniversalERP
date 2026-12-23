"""Extensible payment gateway adapter interfaces (Nepal providers: eSewa, Khalti, Fonepay).

IMPORTANT: This module NEVER simulates successful payments or calls external
gateways without valid authorized merchant credentials and verified HMAC/signature
callbacks.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class GatewayCallbackResult:
    verified: bool
    provider: str
    transaction_reference: str | None
    amount: Decimal | None
    reason: str


class PaymentGatewayAdapter(Protocol):
    provider_key: str

    def verify_callback(
        self, *, payload: dict[str, Any], signature: str, secret_key: str
    ) -> GatewayCallbackResult: ...


class HmacGatewayAdapter:
    """Base adapter enforcing constant-time HMAC-SHA256 signature verification."""

    def __init__(self, provider_key: str) -> None:
        self.provider_key = provider_key

    def verify_callback(
        self, *, payload: dict[str, Any], signature: str, secret_key: str
    ) -> GatewayCallbackResult:
        if not secret_key or not signature:
            return GatewayCallbackResult(
                verified=False,
                provider=self.provider_key,
                transaction_reference=None,
                amount=None,
                reason="Missing merchant secret key or callback signature.",
            )
        ref = str(payload.get("reference") or payload.get("transaction_uuid") or "").strip()
        amt_raw = payload.get("amount") or payload.get("total_amount")
        if not ref or amt_raw is None:
            return GatewayCallbackResult(
                verified=False,
                provider=self.provider_key,
                transaction_reference=None,
                amount=None,
                reason="Missing required callback fields (reference/amount).",
            )
        canonical = f"{self.provider_key}|{ref}|{amt_raw}".encode()
        expected = hmac.new(secret_key.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature.strip()):
            return GatewayCallbackResult(
                verified=False,
                provider=self.provider_key,
                transaction_reference=ref,
                amount=None,
                reason="Invalid callback signature.",
            )
        return GatewayCallbackResult(
            verified=True,
            provider=self.provider_key,
            transaction_reference=ref,
            amount=Decimal(str(amt_raw)),
            reason="Signature verified.",
        )


PAYMENT_GATEWAY_ADAPTERS: dict[str, PaymentGatewayAdapter] = {
    "esewa": HmacGatewayAdapter("esewa"),
    "khalti": HmacGatewayAdapter("khalti"),
    "fonepay": HmacGatewayAdapter("fonepay"),
}


def get_payment_gateway_adapter(provider: str) -> PaymentGatewayAdapter | None:
    return PAYMENT_GATEWAY_ADAPTERS.get(provider.strip().lower())
