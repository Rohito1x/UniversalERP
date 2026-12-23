"""Strict logo and legal-document upload validation, image re-encoding, and malware scanning."""

from __future__ import annotations

import hashlib
import io
import os
import re
import socket
import struct
from dataclasses import dataclass
from typing import Protocol

from fastapi import status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings
from app.core.exceptions import AppError

# Cap Pillow pixel decoding to defeat decompression bombs.
Image.MAX_IMAGE_PIXELS = 16_000_000

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
_PDF_MAGIC = b"%PDF-"
_EICAR_SIG = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
_EXECUTABLE_MAGICS = (b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"#!/")
_PDF_ACTIVE_TOKENS = (b"/JavaScript", b"/JS ", b"/JS(", b"/Launch")
_UNSAFE_SVG_MARKERS = (b"<svg", b"<!doctype svg", b"<?xml")
_FILENAME_CLEAN_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class SanitizedLogo:
    data: bytes
    mime_type: str
    extension: str
    width: int
    height: int
    file_size: int
    sha256_hex: str


@dataclass(frozen=True, slots=True)
class SanitizedDocument:
    data: bytes
    mime_type: str
    extension: str
    original_filename: str
    file_size: int
    sha256_hex: str


@dataclass(frozen=True, slots=True)
class CropRegion:
    x: int
    y: int
    width: int
    height: int


class MalwareScanner(Protocol):
    def scan(self, data: bytes) -> bool:
        """Return True if clean, False if suspicious/infected."""
        ...


class DefaultMalwareScanner:
    """Checks EICAR, executable headers, and optionally forwards bytes to ClamAV daemon."""

    def __init__(self, *, clamav_host: str | None = None, clamav_port: int = 3310) -> None:
        self._host = clamav_host
        self._port = clamav_port

    def scan(self, data: bytes) -> bool:
        if _EICAR_SIG in data:
            return False
        if any(data.startswith(sig) for sig in _EXECUTABLE_MAGICS):
            return False
        if self._host:
            return self._scan_with_clamav(data)
        return True

    def _scan_with_clamav(self, data: bytes) -> bool:
        assert self._host is not None
        try:
            with socket.create_connection((self._host, self._port), timeout=5) as sock:
                sock.sendall(b"zINSTREAM\0")
                chunk_size = 65536
                for offset in range(0, len(data), chunk_size):
                    chunk = data[offset : offset + chunk_size]
                    sock.sendall(struct.pack("!I", len(chunk)) + chunk)
                sock.sendall(struct.pack("!I", 0))
                reply = sock.recv(4096).decode("utf-8", errors="ignore")
                return "OK" in reply and "FOUND" not in reply
        except OSError as exc:
            raise AppError(
                code="MALWARE_SCAN_UNAVAILABLE",
                message="File malware scanning service is temporarily unavailable.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc


def get_malware_scanner() -> MalwareScanner:
    cfg = get_settings()
    return DefaultMalwareScanner(clamav_host=cfg.clamav_host, clamav_port=cfg.clamav_port)


def sanitize_display_filename(raw_name: str | None, fallback_ext: str) -> str:
    base = os.path.basename((raw_name or f"document.{fallback_ext}").strip())
    cleaned = _FILENAME_CLEAN_RE.sub("_", base).strip("._")
    if not cleaned:
        return f"document.{fallback_ext}"
    return cleaned[:200]


def _check_not_svg(raw_bytes: bytes, raw_filename: str | None) -> None:
    ext = os.path.splitext(raw_filename or "")[1].lower()
    head = raw_bytes[:512].lstrip().lower()
    if ext == ".svg" or any(head.startswith(marker) for marker in _UNSAFE_SVG_MARKERS):
        raise AppError(
            code="UNSUPPORTED_FILE_TYPE",
            message=(
                "SVG uploads are disabled until an audited sanitizer pipeline is enabled. "
                "Please upload a PNG or JPEG image."
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
        )


def validate_and_sanitize_logo(
    *,
    raw_bytes: bytes,
    raw_filename: str | None,
    crop: CropRegion | None = None,
    scanner: MalwareScanner | None = None,
) -> SanitizedLogo:
    """Validate signature, dimensions, malware status, optional crop, and re-encode cleanly."""
    settings = get_settings()
    if not raw_bytes:
        raise AppError(code="EMPTY_FILE", message="Uploaded logo file is empty.", status_code=400)
    if len(raw_bytes) > settings.logo_max_bytes:
        raise AppError(
            code="FILE_TOO_LARGE",
            message=f"Logo file exceeds the {settings.logo_max_bytes // (1024 * 1024)} MB limit.",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )

    _check_not_svg(raw_bytes, raw_filename)

    if raw_bytes.startswith(_PNG_MAGIC):
        out_format, out_mime, out_ext = "PNG", "image/png", "png"
    elif raw_bytes.startswith(_JPEG_MAGIC):
        out_format, out_mime, out_ext = "JPEG", "image/jpeg", "jpg"
    else:
        raise AppError(
            code="INVALID_FILE_SIGNATURE",
            message="Logo must be a valid PNG or JPEG image.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    active_scanner = scanner or get_malware_scanner()
    if not active_scanner.scan(raw_bytes):
        raise AppError(
            code="MALICIOUS_FILE_DETECTED",
            message="Uploaded file failed security scanning and was rejected.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            detected_format = img.format
            if detected_format not in ("PNG", "JPEG"):
                raise AppError(
                    code="INVALID_IMAGE_FORMAT",
                    message="Only PNG and JPEG logo images are accepted.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            work_img: Image.Image = ImageOps.exif_transpose(img)
            work_img.load()
            w, h = work_img.size
            if w < 64 or h < 64 or w > 4096 or h > 4096:
                raise AppError(
                    code="INVALID_IMAGE_DIMENSIONS",
                    message="Logo dimensions must be between 64x64 and 4096x4096 pixels.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

            if crop is not None:
                if (
                    crop.x < 0
                    or crop.y < 0
                    or crop.width < 64
                    or crop.height < 64
                    or crop.x + crop.width > w
                    or crop.y + crop.height > h
                ):
                    raise AppError(
                        code="INVALID_CROP_REGION",
                        message="Crop coordinates are outside the image boundaries.",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )
                work_img = work_img.crop(
                    (crop.x, crop.y, crop.x + crop.width, crop.y + crop.height)
                )
                w, h = work_img.size

            # Re-encode stripping ALL EXIF/metadata and trailing polyglot bytes.
            buffer = io.BytesIO()
            if out_format == "JPEG":
                if work_img.mode not in ("RGB", "L"):
                    work_img = work_img.convert("RGB")
                work_img.save(buffer, format="JPEG", quality=92, optimize=True)
            else:
                if work_img.mode not in ("RGBA", "RGB", "LA", "L"):
                    work_img = work_img.convert("RGBA")
                work_img.save(buffer, format="PNG", optimize=True)
            clean_bytes = buffer.getvalue()
    except AppError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise AppError(
            code="CORRUPT_IMAGE",
            message="Uploaded logo could not be decoded as a valid image.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    return SanitizedLogo(
        data=clean_bytes,
        mime_type=out_mime,
        extension=out_ext,
        width=w,
        height=h,
        file_size=len(clean_bytes),
        sha256_hex=hashlib.sha256(clean_bytes).hexdigest(),
    )


def validate_and_sanitize_document(
    *,
    raw_bytes: bytes,
    raw_filename: str | None,
    scanner: MalwareScanner | None = None,
) -> SanitizedDocument:
    """Validate legal document upload (PDF, PNG, JPEG only) with signature & malware checks."""
    settings = get_settings()
    if not raw_bytes:
        raise AppError(
            code="EMPTY_FILE", message="Uploaded document file is empty.", status_code=400
        )
    if len(raw_bytes) > settings.document_max_bytes:
        raise AppError(
            code="FILE_TOO_LARGE",
            message=(
                f"Document exceeds the {settings.document_max_bytes // (1024 * 1024)} MB limit."
            ),
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )

    _check_not_svg(raw_bytes, raw_filename)

    active_scanner = scanner or get_malware_scanner()
    if not active_scanner.scan(raw_bytes):
        raise AppError(
            code="MALICIOUS_FILE_DETECTED",
            message="Uploaded document failed security scanning and was rejected.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if raw_bytes.startswith(_PDF_MAGIC):
        if any(token in raw_bytes for token in _PDF_ACTIVE_TOKENS):
            raise AppError(
                code="UNSAFE_PDF_CONTENT",
                message="PDF files containing active scripts or launch actions are rejected.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return SanitizedDocument(
            data=raw_bytes,
            mime_type="application/pdf",
            extension="pdf",
            original_filename=sanitize_display_filename(raw_filename, "pdf"),
            file_size=len(raw_bytes),
            sha256_hex=hashlib.sha256(raw_bytes).hexdigest(),
        )

    if raw_bytes.startswith(_PNG_MAGIC) or raw_bytes.startswith(_JPEG_MAGIC):
        sanitized = validate_and_sanitize_logo(
            raw_bytes=raw_bytes, raw_filename=raw_filename, scanner=active_scanner
        )
        return SanitizedDocument(
            data=sanitized.data,
            mime_type=sanitized.mime_type,
            extension=sanitized.extension,
            original_filename=sanitize_display_filename(raw_filename, sanitized.extension),
            file_size=sanitized.file_size,
            sha256_hex=sanitized.sha256_hex,
        )

    raise AppError(
        code="INVALID_FILE_SIGNATURE",
        message="Legal documents must be valid PDF, PNG, or JPEG files.",
        status_code=status.HTTP_400_BAD_REQUEST,
    )
