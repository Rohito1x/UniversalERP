"""Extensible provider adapter interfaces for Phase 9 CRM integrations.

No external API keys are hardcoded and no delivery/verification is ever fabricated.
When no provider is configured, adapters return an explicit unconfigured status.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class DeliveryResult:
    status: str  # "provider_unconfigured" | "queued" | "sent" | "failed"
    provider_name: str
    provider_ref: str | None = None
    detail: str | None = None


class EmailProviderAdapter(Protocol):
    def send_email(
        self,
        *,
        recipient: str,
        subject: str,
        body_html: str,
        body_text: str,
        headers: dict[str, str] | None = None,
    ) -> DeliveryResult: ...


class SmsProviderAdapter(Protocol):
    def send_sms(self, *, recipient: str, message: str) -> DeliveryResult: ...


class WhatsAppProviderAdapter(Protocol):
    def send_template(
        self, *, recipient: str, template_name: str, body_text: str
    ) -> DeliveryResult: ...


class CalendarProviderAdapter(Protocol):
    def sync_event(self, *, title: str, starts_at_iso: str, ends_at_iso: str) -> DeliveryResult: ...


class CaptchaVerifierAdapter(Protocol):
    def verify_token(self, token: str | None, *, remote_ip: str | None = None) -> bool: ...


class UnconfiguredEmailAdapter:
    def send_email(
        self,
        *,
        recipient: str,
        subject: str,
        body_html: str,
        body_text: str,
        headers: dict[str, str] | None = None,
    ) -> DeliveryResult:
        return DeliveryResult(
            status="provider_unconfigured",
            provider_name="none",
            detail="No outbound email provider configured; message recorded in log only.",
        )


class UnconfiguredSmsAdapter:
    def send_sms(self, *, recipient: str, message: str) -> DeliveryResult:
        return DeliveryResult(
            status="provider_unconfigured",
            provider_name="none",
            detail="No SMS gateway configured; message recorded in log only.",
        )


class UnconfiguredWhatsAppAdapter:
    def send_template(
        self, *, recipient: str, template_name: str, body_text: str
    ) -> DeliveryResult:
        return DeliveryResult(
            status="provider_unconfigured",
            provider_name="none",
            detail="No WhatsApp Business API configured; message recorded in log only.",
        )


class UnconfiguredCalendarAdapter:
    def sync_event(self, *, title: str, starts_at_iso: str, ends_at_iso: str) -> DeliveryResult:
        return DeliveryResult(
            status="provider_unconfigured",
            provider_name="none",
            detail="No Google Calendar or Outlook adapter configured.",
        )


class UnconfiguredCaptchaVerifier:
    def verify_token(self, token: str | None, *, remote_ip: str | None = None) -> bool:
        # Fail closed when a form explicitly enables CAPTCHA without a configured verifier.
        return False
