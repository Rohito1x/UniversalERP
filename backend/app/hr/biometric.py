"""Documented biometric attendance device integration adapter interface.

NOTE: No real biometric hardware SDKs or simulated device reads are implemented.
Configure an authorized vendor adapter when connecting physical devices.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class BiometricPunchEvent:
    device_id: str
    employee_code: str
    punched_at: datetime
    direction: str  # "in" | "out"


class BiometricDeviceAdapter(Protocol):
    vendor_key: str

    def fetch_punches(
        self, *, device_id: str, since: datetime, api_key: str
    ) -> list[BiometricPunchEvent]: ...
