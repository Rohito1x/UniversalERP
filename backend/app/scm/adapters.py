"""Extensible third-party logistics (3PL) tracking provider interface.

Never claims real-time GPS or courier tracking without an active configured provider.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class TrackingResult:
    status: str
    provider_name: str
    detail: str


class LogisticsProviderAdapter(Protocol):
    def get_tracking_status(self, *, shipment_number: str) -> TrackingResult: ...


class UnconfiguredLogisticsAdapter:
    def get_tracking_status(self, *, shipment_number: str) -> TrackingResult:
        return TrackingResult(
            status="provider_unconfigured",
            provider_name="none",
            detail="No real-time 3PL tracking provider configured.",
        )
