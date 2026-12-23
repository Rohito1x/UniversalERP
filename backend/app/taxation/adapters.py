"""Country compliance adapters for onboarding & tax metadata (Nepal-first, global-ready).

IMPORTANT: No government API endpoints or fabricated verification checks live here.
Adapters provide structural input guidance and sensible defaults only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class CountryDefaults:
    iso_code: str
    currency: str
    timezone: str
    fiscal_year: str
    language: str
    tax_identifier_type: str


class CountryComplianceAdapter(Protocol):
    def defaults(self) -> CountryDefaults: ...

    def validate_tax_fields(
        self,
        *,
        business_type: str,
        pan_number: str | None,
        vat_number: str | None,
        is_vat_registered: bool,
    ) -> list[str]: ...


class NepalComplianceAdapter:
    """Configurable Nepal defaults (NPR, Asia/Kathmandu, BS fiscal-year label)."""

    def defaults(self) -> CountryDefaults:
        return CountryDefaults(
            iso_code="NP",
            currency="NPR",
            timezone="Asia/Kathmandu",
            fiscal_year="2083/84",
            language="en",
            tax_identifier_type="PAN",
        )

    def validate_tax_fields(
        self,
        *,
        business_type: str,
        pan_number: str | None,
        vat_number: str | None,
        is_vat_registered: bool,
    ) -> list[str]:
        del business_type
        errors: list[str] = []
        if pan_number:
            cleaned = pan_number.strip()
            if not (cleaned.isdigit() and len(cleaned) == 9):
                errors.append("Nepal PAN number must be 9 numeric digits when provided.")
        if is_vat_registered:
            if not vat_number or not vat_number.strip():
                errors.append("VAT registration number is required when VAT-registered is enabled.")
            elif not (vat_number.strip().isdigit() and len(vat_number.strip()) == 9):
                errors.append("Nepal VAT number must be 9 numeric digits when provided.")
        return errors


class GenericComplianceAdapter:
    """Fallback adapter for international jurisdictions configured in ``countries``."""

    def __init__(self, *, iso_code: str, currency: str, timezone: str) -> None:
        self._defaults = CountryDefaults(
            iso_code=iso_code,
            currency=currency,
            timezone=timezone,
            fiscal_year="2026",
            language="en",
            tax_identifier_type="TAX_ID",
        )

    def defaults(self) -> CountryDefaults:
        return self._defaults

    def validate_tax_fields(
        self,
        *,
        business_type: str,
        pan_number: str | None,
        vat_number: str | None,
        is_vat_registered: bool,
    ) -> list[str]:
        del business_type, pan_number
        errors: list[str] = []
        if is_vat_registered and (not vat_number or not vat_number.strip()):
            errors.append("VAT / tax registration number is required when marked VAT-registered.")
        return errors


def get_compliance_adapter(
    iso_code: str, *, currency: str = "USD", timezone: str = "UTC"
) -> CountryComplianceAdapter:
    if iso_code.upper() == "NP":
        return NepalComplianceAdapter()
    return GenericComplianceAdapter(
        iso_code=iso_code.upper(),
        currency=currency,
        timezone=timezone,
    )
