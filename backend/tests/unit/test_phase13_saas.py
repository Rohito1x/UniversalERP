"""Unit tests for Phase 13 MRR calculation, quota enforcement & HMAC webhook verification."""

from __future__ import annotations

import hashlib
import hmac
from decimal import Decimal

from app.subscriptions.payment_adapters import (
    UnconfiguredGatewayAdapter,
    verify_hmac_sha256_signature,
    verify_payment_amount_match,
)
from app.subscriptions.service import (
    check_quota_allowed,
    compute_mrr_from_subscriptions,
)


def test_mrr_calculation_monthly_and_annual() -> None:
    mrr = compute_mrr_from_subscriptions(
        [
            (Decimal("3000"), Decimal("30000"), "monthly"),
            (Decimal("5000"), Decimal("60000"), "annual"),  # 60000 / 12 = 5000
        ]
    )
    assert mrr == Decimal("8000.0000")


def test_quota_enforcement() -> None:
    assert check_quota_allowed(9, 10, 1) is True
    assert check_quota_allowed(10, 10, 1) is False
    assert check_quota_allowed(999, None, 1) is True  # Unlimited


def test_webhook_hmac_verification_fails_closed() -> None:
    body = b'{"event":"payment.succeeded","amount":"2500.00"}'
    secret = "test_webhook_secret_key"
    good_sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    assert verify_hmac_sha256_signature(body, good_sig, secret) is True
    assert verify_hmac_sha256_signature(body, "bad_sig", secret) is False
    assert verify_hmac_sha256_signature(body, good_sig, None) is False
    assert (
        UnconfiguredGatewayAdapter("esewa")
        .verify_webhook(raw_body=body, signature=None, secret=None)
        .status
        == "provider_unconfigured"
    )
    assert verify_payment_amount_match(Decimal("2500.00"), Decimal("2500.0000")) is True
    assert verify_payment_amount_match(Decimal("2500.00"), Decimal("2499.99")) is False
