"""Email verification and password reset dispatch abstraction.

Live SMTP/SES/notification provider delivery lands in Phase 8-9.
The default dispatcher logs only non-sensitive metadata (NEVER plaintext tokens).
Automated tests inject a capture implementation to read generated tokens without
exposing tokens in HTTP API responses.
"""

from __future__ import annotations

from typing import Protocol

from app.core.logging import get_logger

logger = get_logger("app.auth.dispatcher")


class AuthEmailDispatcher(Protocol):
    def send_email_verification(self, *, to_email: str, raw_token: str) -> None: ...

    def send_password_reset(self, *, to_email: str, raw_token: str) -> None: ...


class NullAuthEmailDispatcher:
    """Safe default dispatcher until SMTP/provider integration is configured."""

    def send_email_verification(self, *, to_email: str, raw_token: str) -> None:
        del raw_token  # Explicitly never log plaintext tokens.
        logger.info("auth_email_verification_queued", recipient_domain=to_email.split("@")[-1])

    def send_password_reset(self, *, to_email: str, raw_token: str) -> None:
        del raw_token  # Explicitly never log plaintext tokens.
        logger.info("auth_password_reset_queued", recipient_domain=to_email.split("@")[-1])


_default_dispatcher: AuthEmailDispatcher = NullAuthEmailDispatcher()


def get_auth_email_dispatcher() -> AuthEmailDispatcher:
    return _default_dispatcher
