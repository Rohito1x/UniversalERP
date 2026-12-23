"""Brevo (formerly Sendinblue) transactional email API adapter for OTP & auth emails.

Uses Brevo's official REST API: POST https://api.brevo.com/v3/smtp/email
Never logs plaintext OTP codes, verification tokens, or API keys.
"""

from __future__ import annotations

import html
from dataclasses import dataclass

import httpx
from fastapi import status

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger

logger = get_logger("app.auth.brevo")


@dataclass(frozen=True, slots=True)
class EmailDispatchResult:
    delivered: bool
    provider: str
    message_id: str | None = None
    detail: str | None = None


def is_brevo_configured(settings: Settings | None = None) -> bool:
    cfg = settings or get_settings()
    key = cfg.brevo_api_key.get_secret_value().strip() if cfg.brevo_api_key else ""
    sender = (cfg.brevo_sender_email or "").strip()
    return bool(key and sender and "@" in sender)


class BrevoAuthEmailDispatcher:
    """Transactional email dispatcher backed by Brevo's v3 REST API."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._transport = transport

    def _send(
        self,
        *,
        to_email: str,
        subject: str,
        text_content: str,
        html_content: str,
        event_tag: str,
    ) -> EmailDispatchResult:
        if not is_brevo_configured(self._settings):
            if self._settings.environment == "production":
                raise AppError(
                    code="BREVO_NOT_CONFIGURED",
                    message="Email delivery provider (Brevo) is not configured.",
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            logger.info(
                "brevo_unconfigured_skip",
                email_tag=event_tag,
                recipient_domain=to_email.split("@")[-1],
            )
            return EmailDispatchResult(
                delivered=False,
                provider="unconfigured",
                detail="Brevo API key or sender email is not configured.",
            )

        assert self._settings.brevo_api_key is not None
        assert self._settings.brevo_sender_email is not None
        api_key = self._settings.brevo_api_key.get_secret_value().strip()
        payload = {
            "sender": {
                "name": self._settings.brevo_sender_name,
                "email": self._settings.brevo_sender_email.strip(),
            },
            "to": [{"email": to_email}],
            "subject": subject,
            "textContent": text_content,
            "htmlContent": html_content,
            "tags": ["universal-erp", event_tag],
        }
        headers = {
            "api-key": api_key,
            "accept": "application/json",
            "content-type": "application/json",
        }
        try:
            with httpx.Client(
                timeout=self._settings.brevo_timeout_seconds,
                transport=self._transport,
            ) as client:
                resp = client.post(
                    self._settings.brevo_api_url,
                    json=payload,
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            logger.error(
                "brevo_network_error",
                email_tag=event_tag,
                recipient_domain=to_email.split("@")[-1],
                exc_type=type(exc).__name__,
            )
            raise AppError(
                code="EMAIL_DELIVERY_FAILED",
                message="Unable to reach email delivery service. Please try again shortly.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if resp.status_code >= 400:
            logger.error(
                "brevo_api_rejected",
                email_tag=event_tag,
                status_code=resp.status_code,
                recipient_domain=to_email.split("@")[-1],
            )
            raise AppError(
                code="EMAIL_DELIVERY_FAILED",
                message="Email delivery service rejected the request.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        message_id: str | None = None
        try:
            body = resp.json()
            raw_id = body.get("messageId")
            message_id = str(raw_id)[:128] if raw_id else None
        except ValueError:
            message_id = None

        logger.info(
            "brevo_email_sent",
            email_tag=event_tag,
            recipient_domain=to_email.split("@")[-1],
            has_message_id=bool(message_id),
        )
        return EmailDispatchResult(delivered=True, provider="brevo", message_id=message_id)

    def send_otp_code(
        self,
        *,
        to_email: str,
        otp_code: str,
        purpose: str,
        expires_minutes: int,
    ) -> EmailDispatchResult:
        label_map = {
            "login": "Sign-In Verification",
            "verify_email": "Email Verification",
            "password_reset": "Password Reset",
            "step_up": "Security Verification",
        }
        purpose_label = label_map.get(purpose, "Verification")
        app_name = html.escape(self._settings.app_name)
        safe_code = html.escape(otp_code)
        safe_purpose = html.escape(purpose_label)
        subject = f"{self._settings.app_name} — {purpose_label} Code"
        text_content = (
            f"Your {self._settings.app_name} {purpose_label.lower()} code is: {otp_code}\n\n"
            f"This code expires in {expires_minutes} minutes and can only be used once.\n"
            "If you did not request this code, you can safely ignore this email."
        )
        html_content = (
            "<div style=\"font-family:Arial,sans-serif;max-width:520px;margin:0 auto;"
            "padding:24px;border:1px solid #e2e8f0;border-radius:12px;\">"
            f"<h2 style=\"margin:0 0 8px;color:#0f172a;\">{app_name}</h2>"
            f"<p style=\"margin:0 0 16px;color:#475569;font-size:14px;\">{safe_purpose}</p>"
            "<div style=\"background:#f1f5f9;border-radius:8px;padding:18px;text-align:center;"
            "letter-spacing:8px;font-size:28px;font-weight:700;color:#0f172a;\">"
            f"{safe_code}</div>"
            f"<p style=\"margin:16px 0 0;color:#64748b;font-size:12px;\">"
            f"Expires in {expires_minutes} minutes. Single-use only. "
            "Never share this code with anyone.</p></div>"
        )
        return self._send(
            to_email=to_email,
            subject=subject,
            text_content=text_content,
            html_content=html_content,
            event_tag=f"otp_{purpose}",
        )

    def send_email_verification(self, *, to_email: str, raw_token: str) -> None:
        safe_app = html.escape(self._settings.app_name)
        safe_tok = html.escape(raw_token)
        self._send(
            to_email=to_email,
            subject=f"Verify your {self._settings.app_name} email",
            text_content=f"Use this token to verify your email: {raw_token}",
            html_content=(
                f"<p>Use this single-use token to verify your {safe_app} email address:</p>"
                "<pre style=\"background:#f1f5f9;padding:12px;border-radius:6px;\">"
                f"{safe_tok}</pre>"
            ),
            event_tag="email_verification",
        )

    def send_password_reset(self, *, to_email: str, raw_token: str) -> None:
        safe_app = html.escape(self._settings.app_name)
        safe_tok = html.escape(raw_token)
        self._send(
            to_email=to_email,
            subject=f"Reset your {self._settings.app_name} password",
            text_content=f"Use this token to reset your password: {raw_token}",
            html_content=(
                f"<p>Use this single-use token to reset your {safe_app} password:</p>"
                "<pre style=\"background:#f1f5f9;padding:12px;border-radius:6px;\">"
                f"{safe_tok}</pre>"
            ),
            event_tag="password_reset",
        )
