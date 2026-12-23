"""Email verification and password reset dispatch abstraction.

Live SMTP/SES/notification provider delivery lands in Phase 8-9.
The default dispatcher logs only non-sensitive metadata (NEVER plaintext tokens).
Automated tests inject a capture implementation to read generated tokens without
exposing tokens in HTTP API responses.
"""

from __future__ import annotations

from typing import Protocol

from app.auth.brevo import BrevoAuthEmailDispatcher, EmailDispatchResult, is_brevo_configured
from app.core.logging import get_logger

logger = get_logger("app.auth.dispatcher")


class AuthEmailDispatcher(Protocol):
    def send_email_verification(self, *, to_email: str, raw_token: str) -> None: ...

    def send_password_reset(self, *, to_email: str, raw_token: str) -> None: ...

    def send_otp_code(
        self,
        *,
        to_email: str,
        otp_code: str,
        purpose: str,
        expires_minutes: int,
    ) -> EmailDispatchResult: ...


class NullAuthEmailDispatcher:
    """Safe default dispatcher when Brevo/provider credentials are not configured."""

    def send_email_verification(self, *, to_email: str, raw_token: str) -> None:
        del raw_token  # Explicitly never log plaintext tokens.
        logger.info("auth_email_verification_queued", recipient_domain=to_email.split("@")[-1])

    def send_password_reset(self, *, to_email: str, raw_token: str) -> None:
        del raw_token  # Explicitly never log plaintext tokens.
        logger.info("auth_password_reset_queued", recipient_domain=to_email.split("@")[-1])

    def send_otp_code(
        self,
        *,
        to_email: str,
        otp_code: str,
        purpose: str,
        expires_minutes: int,
    ) -> EmailDispatchResult:
        del otp_code, expires_minutes  # Explicitly never log plaintext OTPs.
        logger.info(
            "auth_otp_unconfigured_skip",
            purpose=purpose,
            recipient_domain=to_email.split("@")[-1],
        )
        return EmailDispatchResult(
            delivered=False,
            provider="unconfigured",
            detail="Brevo API key or sender email is not configured.",
        )


_null_dispatcher: AuthEmailDispatcher = NullAuthEmailDispatcher()


def get_auth_email_dispatcher() -> AuthEmailDispatcher:
    if is_brevo_configured():
        return BrevoAuthEmailDispatcher()
    return _null_dispatcher
