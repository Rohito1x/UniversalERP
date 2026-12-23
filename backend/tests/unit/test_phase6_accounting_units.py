"""Unit tests for Phase 6 accounting helpers, payment gateway HMAC, aging & exports."""

from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.accounting.ar_ap_service import _aging_bucket
from app.accounting.assets_service import compute_monthly_depreciation
from app.accounting.banking_service import _parse_csv_statement
from app.accounting.models import FixedAsset
from app.core.money import calculate_line, to_decimal
from app.payments.adapters import get_payment_gateway_adapter
from app.reports.service import export_rows_csv, export_rows_pdf, export_rows_xlsx


def test_decimal_strictness_rejects_float() -> None:
    with pytest.raises(ValueError, match="Floating-point"):
        to_decimal(12.5)  # type: ignore[arg-type]


def test_nepal_vat_exclusive_and_inclusive() -> None:
    excl = calculate_line(
        quantity=Decimal("2"),
        unit_price=Decimal("500"),
        tax_rate=Decimal("13"),
        tax_inclusive=False,
    )
    assert excl.taxable_amount == Decimal("1000.0000")
    assert excl.tax_amount == Decimal("130.0000")
    assert excl.line_total == Decimal("1130.0000")

    incl = calculate_line(
        quantity=Decimal("1"),
        unit_price=Decimal("1130"),
        tax_rate=Decimal("13"),
        tax_inclusive=True,
    )
    assert incl.taxable_amount == Decimal("1000.0000")
    assert incl.tax_amount == Decimal("130.0000")
    assert incl.line_total == Decimal("1130.0000")


def test_aging_buckets() -> None:
    assert _aging_bucket(-5) == "current"
    assert _aging_bucket(0) == "current"
    assert _aging_bucket(1) == "1_30"
    assert _aging_bucket(30) == "1_30"
    assert _aging_bucket(45) == "31_60"
    assert _aging_bucket(75) == "61_90"
    assert _aging_bucket(91) == "over_90"


def test_depreciation_straight_line_and_declining() -> None:
    asset_sl = FixedAsset(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        asset_code="FA-1",
        name="Laptop",
        acquisition_date=date(2026, 1, 1),
        acquisition_cost=Decimal("120000.0000"),
        residual_value=Decimal("0.0000"),
        useful_life_months=60,
        depreciation_method="straight_line",
        accumulated_depreciation=Decimal("0.0000"),
        book_value=Decimal("120000.0000"),
        status="active",
    )
    assert compute_monthly_depreciation(asset_sl) == Decimal("2000.0000")

    asset_db = FixedAsset(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        asset_code="FA-2",
        name="Vehicle",
        acquisition_date=date(2026, 1, 1),
        acquisition_cost=Decimal("120000.0000"),
        residual_value=Decimal("20000.0000"),
        useful_life_months=60,
        depreciation_method="declining_balance",
        accumulated_depreciation=Decimal("0.0000"),
        book_value=Decimal("120000.0000"),
        status="active",
    )
    # 2 / 5 years = 40% annual => 40%/12 * 120000 = 4000.0000
    assert compute_monthly_depreciation(asset_db) == Decimal("4000.0000")


def test_csv_statement_parser() -> None:
    sample = "date,description,reference,amount\n2026-12-01,Client deposit,REF1,1500.50\n"
    rows = _parse_csv_statement(sample)
    assert len(rows) == 1
    assert rows[0]["reference"] == "REF1"
    assert rows[0]["amount"] == "1500.50"


def test_payment_gateway_hmac_verification() -> None:
    adapter = get_payment_gateway_adapter("esewa")
    assert adapter is not None
    secret = "test_merchant_secret_only"
    payload = {"reference": "INV-001", "amount": "1130.00"}
    valid_sig = hmac.new(
        secret.encode("utf-8"), b"esewa|INV-001|1130.00", hashlib.sha256
    ).hexdigest()
    assert adapter.verify_callback(payload=payload, signature=valid_sig, secret_key=secret).verified
    assert not adapter.verify_callback(
        payload=payload, signature="bad-sig", secret_key=secret
    ).verified
    assert not adapter.verify_callback(payload=payload, signature="", secret_key=secret).verified


def test_report_exporters() -> None:
    headers = ["Code", "Amount"]
    rows = [["1000", "500.00"]]
    assert b"1000,500.00" in export_rows_csv(headers, rows)
    assert export_rows_xlsx("Trial Balance", headers, rows).startswith(b"PK")
    assert export_rows_pdf("Trial Balance", headers, rows).startswith(b"%PDF")
