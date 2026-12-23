"""Unit tests for logo/document upload security, cropping, malware scan, and country adapters."""

from __future__ import annotations

import io
import uuid

import pytest
from PIL import Image

from app.business.file_security import (
    CropRegion,
    validate_and_sanitize_document,
    validate_and_sanitize_logo,
)
from app.business.storage import StorageError, assert_key_belongs_to_tenant
from app.core.exceptions import AppError
from app.taxation.adapters import get_compliance_adapter


def _make_png(
    width: int = 200, height: int = 200, color: tuple[int, int, int] = (15, 76, 92)
) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg(width: int = 240, height: int = 180) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (30, 120, 150)).save(buf, format="JPEG")
    return buf.getvalue()


def _make_clean_pdf() -> bytes:
    return b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"


def test_valid_png_and_jpeg_logos_with_crop() -> None:
    png = validate_and_sanitize_logo(
        raw_bytes=_make_png(300, 300),
        raw_filename="brand.png",
        crop=CropRegion(x=10, y=10, width=128, height=128),
    )
    assert png.mime_type == "image/png"
    assert (png.width, png.height) == (128, 128)
    assert len(png.sha256_hex) == 64

    jpg = validate_and_sanitize_logo(raw_bytes=_make_jpeg(240, 180), raw_filename="logo.jpeg")
    assert jpg.mime_type == "image/jpeg"
    assert (jpg.width, jpg.height) == (240, 180)


def test_svg_exe_spoof_tiny_and_bad_crop_rejected() -> None:
    with pytest.raises(AppError) as svg_err:
        validate_and_sanitize_logo(
            raw_bytes=b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
            raw_filename="logo.png",
        )
    assert svg_err.value.code == "UNSUPPORTED_FILE_TYPE"

    with pytest.raises(AppError) as spoof_err:
        validate_and_sanitize_logo(raw_bytes=b"MZ\x90\x00notanimage", raw_filename="logo.jpg")
    assert spoof_err.value.code == "INVALID_FILE_SIGNATURE"

    with pytest.raises(AppError) as tiny_err:
        validate_and_sanitize_logo(raw_bytes=_make_png(32, 32), raw_filename="tiny.png")
    assert tiny_err.value.code == "INVALID_IMAGE_DIMENSIONS"

    with pytest.raises(AppError) as crop_err:
        validate_and_sanitize_logo(
            raw_bytes=_make_png(120, 120),
            raw_filename="ok.png",
            crop=CropRegion(x=100, y=0, width=80, height=80),
        )
    assert crop_err.value.code == "INVALID_CROP_REGION"


def test_eicar_and_malicious_pdf_rejected_clean_pdf_accepted() -> None:
    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    with pytest.raises(AppError) as mal_err:
        validate_and_sanitize_document(raw_bytes=_make_clean_pdf() + eicar, raw_filename="pan.pdf")
    assert mal_err.value.code == "MALICIOUS_FILE_DETECTED"

    js_pdf = b"%PDF-1.4\n1 0 obj << /JavaScript (app.alert(1)) >> endobj\n%%EOF"
    with pytest.raises(AppError) as js_err:
        validate_and_sanitize_document(raw_bytes=js_pdf, raw_filename="bad.pdf")
    assert js_err.value.code == "UNSAFE_PDF_CONTENT"

    clean = validate_and_sanitize_document(
        raw_bytes=_make_clean_pdf(), raw_filename="../../evil path/pan cert.pdf"
    )
    assert clean.mime_type == "application/pdf"
    assert ".." not in clean.original_filename
    assert "/" not in clean.original_filename


def test_storage_key_tenant_prefix_guard() -> None:
    tid_a = uuid.uuid4()
    tid_b = uuid.uuid4()
    assert_key_belongs_to_tenant(f"tenants/{tid_a}/branding/logo/abc.png", tid_a)
    with pytest.raises(StorageError):
        assert_key_belongs_to_tenant(f"tenants/{tid_b}/branding/logo/abc.png", tid_a)
    with pytest.raises(StorageError):
        assert_key_belongs_to_tenant(f"tenants/{tid_a}/../{tid_b}/secret.pdf", tid_a)


def test_nepal_and_generic_compliance_adapters() -> None:
    np_adapter = get_compliance_adapter("NP")
    assert np_adapter.defaults().currency == "NPR"
    assert np_adapter.defaults().timezone == "Asia/Kathmandu"
    assert (
        np_adapter.validate_tax_fields(
            business_type="private_limited",
            pan_number="123456789",
            vat_number=None,
            is_vat_registered=False,
        )
        == []
    )
    assert np_adapter.validate_tax_fields(
        business_type="private_limited",
        pan_number="12345",
        vat_number=None,
        is_vat_registered=True,
    )

    us_adapter = get_compliance_adapter("US", currency="USD", timezone="America/New_York")
    assert us_adapter.defaults().currency == "USD"
    assert (
        us_adapter.validate_tax_fields(
            business_type="llc", pan_number=None, vat_number=None, is_vat_registered=False
        )
        == []
    )
