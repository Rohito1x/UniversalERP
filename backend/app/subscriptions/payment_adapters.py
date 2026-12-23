"""Extensible SaaS payment provider adapters (Nepal-first & international).

No provider credentials are hardcoded. Never trusts frontend success messages.
All callbacks must be verified server-side via HMAC/signature & amount checks.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

SUPPORTED_PROVIDERS = frozenset({"esewa", "khalti", "connectips", "fonepay", "stripe", "paypal"})


@dataclass(frozen=True)
class ProviderVerifyResult:
    verified: bool
    status: str  # "provider_unconfigured" | "verified" | "rejected"
    detail: str


class PaymentGatewayAdapter(Protocol):
    def verify_webhook(
        self, *, raw_body: bytes, signature: str | None, secret: str | None
    ) -> ProviderVerifyResult: ...


def verify_hmac_sha256_signature(
    raw_body: bytes, signature: str | None, secret: str | None
) -> bool:
    """Constant-time HMAC-SHA256 verification; fails closed if secret or signature missing."""
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip().lower())


def verify_payment_amount_match(expected_amount: Decimal, received_amount: Decimal) -> bool:
    return Decimal(str(expected_amount)).quantize(Decimal("0.0001")) == Decimal(
        str(received_amount)
    ).quantize(Decimal("0.0001"))


class UnconfiguredGatewayAdapter:
    def __init__(self, provider: str) -> None:
        self.provider = provider

    def verify_webhook(
        self, *, raw_body: bytes, signature: str | None, secret: str | None
    ) -> ProviderVerifyResult:
        if not secret:
            return ProviderVerifyResult(
                verified=False,
                status="provider_unconfigured",
                detail=f"Provider '{self.provider}' webhook secret is not configured.",
            )
        ok = verify_hmac_sha256_signature(raw_body, signature, secret)
        return ProviderVerifyResult(
            verified=ok,
            status="verified" if ok else "rejected",
            detail="Signature valid." if ok else "Invalid webhook signature.",
        )
