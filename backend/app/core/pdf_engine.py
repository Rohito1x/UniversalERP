"""Tenant-branded A4 PDF document engine (ReportLab) and immutable snapshot helper.

Generates quotations, sales orders, purchase orders, proforma/sales documents,
delivery notes, goods received notes, and expense receipts. Never claims
government or IRD certification.
"""

from __future__ import annotations

import html
import io
import uuid
from decimal import Decimal
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.business.models import (
    BusinessLogo,
    BusinessProfile,
    BusinessSettings,
    BusinessTaxProfile,
    TenantBranding,
)
from app.business.storage import (
    ObjectStorageBackend,
    assert_key_belongs_to_tenant,
    get_object_storage,
)
from app.core.logging import get_logger
from app.core.money import fmt_money

logger = get_logger("app.core.pdf_engine")


def _safe_color(hex_code: str | None, fallback: str) -> colors.Color:
    raw = (hex_code or fallback).strip()
    if len(raw) == 7 and raw.startswith("#"):
        try:
            return colors.HexColor(raw)
        except Exception as exc:
            logger.warning("pdf_invalid_brand_color_fallback", exc_type=type(exc).__name__)
    return colors.HexColor(fallback)


def build_business_header_snapshot(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    """Capture current business identity, tax details, currency & Phase 4 branding."""
    profile = session.execute(
        select(BusinessProfile).where(BusinessProfile.tenant_id == tenant_id)
    ).scalar_one_or_none()
    tax = session.execute(
        select(BusinessTaxProfile).where(BusinessTaxProfile.tenant_id == tenant_id)
    ).scalar_one_or_none()
    settings = session.execute(
        select(BusinessSettings).where(BusinessSettings.tenant_id == tenant_id)
    ).scalar_one_or_none()
    branding = session.execute(
        select(TenantBranding).where(TenantBranding.tenant_id == tenant_id)
    ).scalar_one_or_none()
    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == tenant_id, BusinessLogo.is_active.is_(True)
        )
    ).scalar_one_or_none()

    address_parts: list[str] = []
    if profile:
        if profile.street_address:
            address_parts.append(profile.street_address)
        if profile.ward_number:
            address_parts.append(f"Ward {profile.ward_number}")
        if profile.postal_code:
            address_parts.append(profile.postal_code)

    return {
        "legal_name": profile.legal_name if profile else "Registered Business",
        "trading_name": profile.trading_name if profile else None,
        "address": ", ".join(address_parts) if address_parts else "",
        "phone": profile.business_phone if profile else "",
        "email": profile.business_email if profile else "",
        "pan_number": tax.pan_number if tax else None,
        "vat_number": tax.vat_number if tax else None,
        "currency": settings.currency if settings else "NPR",
        "fiscal_year": settings.fiscal_year if settings else "",
        "primary_color": branding.primary_color if branding else "#0F4C5C",
        "secondary_color": branding.secondary_color if branding else "#1D6F8A",
        "logo_id": str(logo.id) if logo else None,
    }


def render_business_document_pdf(
    *,
    snapshot: dict[str, Any],
    tenant_id: uuid.UUID,
    storage_key_for_logo: str | None = None,
    storage: ObjectStorageBackend | None = None,
) -> bytes:
    """Render an immutable A4 business PDF strictly from its snapshot JSON."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=str(snapshot.get("document_number", "Business Document")),
    )

    biz = snapshot.get("business") or {}
    primary = _safe_color(biz.get("primary_color"), "#0F4C5C")
    muted = colors.HexColor("#475569")
    border_clr = colors.HexColor("#CBD5E1")
    currency = str(biz.get("currency") or "NPR")

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontSize=17,
        textColor=primary,
        spaceAfter=2,
    )
    heading_style = ParagraphStyle(
        "BizHead",
        parent=styles["Heading2"],
        fontSize=12,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=1,
    )
    small_style = ParagraphStyle(
        "SmallMuted",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=muted,
        leading=11,
    )
    normal_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#0F172A"),
        leading=12,
    )

    def _esc(val: Any) -> str:
        return html.escape(str(val or ""))

    elements: list[Any] = []

    # Header: Logo + Business identity | Document title & metadata
    logo_cell: Any = Paragraph(f"<b>{_esc(biz.get('legal_name', 'Business'))}</b>", heading_style)
    if storage_key_for_logo:
        try:
            assert_key_belongs_to_tenant(storage_key_for_logo, tenant_id)
            img_bytes = (storage or get_object_storage()).get_object(key=storage_key_for_logo)
            img_stream = io.BytesIO(img_bytes)
            rl_img = RLImage(img_stream, width=22 * mm, height=22 * mm, kind="proportional")
            logo_cell = rl_img
        except Exception as exc:
            logger.warning("pdf_logo_embed_skipped", exc_type=type(exc).__name__)

    biz_lines = [f"<b>{_esc(biz.get('legal_name', ''))}</b>"]
    if biz.get("trading_name"):
        biz_lines.append(_esc(biz["trading_name"]))
    if biz.get("address"):
        biz_lines.append(_esc(biz["address"]))
    contact_bits = [_esc(b) for b in (biz.get("phone"), biz.get("email")) if b]
    if contact_bits:
        biz_lines.append(" | ".join(contact_bits))
    tax_bits = []
    if biz.get("pan_number"):
        tax_bits.append(f"PAN: {_esc(biz['pan_number'])}")
    if biz.get("vat_number"):
        tax_bits.append(f"VAT: {_esc(biz['vat_number'])}")
    if tax_bits:
        biz_lines.append(" | ".join(tax_bits))

    doc_title = _esc(str(snapshot.get("document_title") or "BUSINESS DOCUMENT").upper())
    meta_lines = [
        f"<b>No:</b> {_esc(snapshot.get('document_number', '—'))}",
        f"<b>Date:</b> {_esc(snapshot.get('document_date', '—'))}",
        f"<b>Status:</b> {_esc(str(snapshot.get('status', '')).replace('_', ' ').title())}",
    ]
    if snapshot.get("valid_until"):
        meta_lines.append(f"<b>Valid Until:</b> {_esc(snapshot['valid_until'])}")
    if biz.get("fiscal_year"):
        meta_lines.append(f"<b>Fiscal Year:</b> {_esc(biz['fiscal_year'])}")

    header_tbl = Table(
        [
            [
                logo_cell,
                Paragraph("<br/>".join(biz_lines), small_style),
                [
                    Paragraph(doc_title, title_style),
                    Paragraph("<br/>".join(meta_lines), small_style),
                ],
            ]
        ],
        colWidths=[26 * mm, 84 * mm, 68 * mm],
    )
    header_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, 0), 1.5, primary),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
            ]
        )
    )
    elements.append(header_tbl)
    elements.append(Spacer(1, 6 * mm))

    # Counterparty section
    party = snapshot.get("party") or {}
    if party:
        party_label = _esc(party.get("label") or "Bill To")
        p_lines = [f"<b>{party_label}:</b> {_esc(party.get('name', '—'))}"]
        if party.get("address"):
            p_lines.append(_esc(party["address"]))
        p_contact = [_esc(b) for b in (party.get("phone"), party.get("email")) if b]
        if p_contact:
            p_lines.append(" | ".join(p_contact))
        if party.get("tax_id"):
            p_lines.append(f"PAN/VAT: {_esc(party['tax_id'])}")
        elements.append(Paragraph("<br/>".join(p_lines), normal_style))
        elements.append(Spacer(1, 5 * mm))

    # Line items table
    items = snapshot.get("items") or []
    rows: list[list[Any]] = [
        [
            Paragraph("<b>#</b>", small_style),
            Paragraph("<b>Description</b>", small_style),
            Paragraph("<b>Qty</b>", small_style),
            Paragraph("<b>Unit Price</b>", small_style),
            Paragraph("<b>Discount</b>", small_style),
            Paragraph("<b>Tax</b>", small_style),
            Paragraph("<b>Line Total</b>", small_style),
        ]
    ]
    for idx, item in enumerate(items, start=1):
        desc = _esc(item.get("name") or item.get("description") or "")
        sku = _esc(item.get("sku")) if item.get("sku") else ""
        label = f"{desc}<br/><font color='#64748B' size='7'>{sku}</font>" if sku else desc
        rows.append(
            [
                str(idx),
                Paragraph(label, small_style),
                str(item.get("quantity", "")),
                fmt_money(Decimal(str(item.get("unit_price", "0")))),
                fmt_money(Decimal(str(item.get("discount_amount", "0")))),
                fmt_money(Decimal(str(item.get("tax_amount", "0")))),
                fmt_money(Decimal(str(item.get("line_total", "0")))),
            ]
        )

    items_tbl = Table(
        rows,
        colWidths=[9 * mm, 64 * mm, 16 * mm, 24 * mm, 21 * mm, 20 * mm, 24 * mm],
        repeatRows=1,
    )
    items_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
                ("LINEBELOW", (0, 0), (-1, 0), 1, primary),
                ("GRID", (0, 1), (-1, -1), 0.35, border_clr),
                ("FONTSIZE", (0, 0), (-1, -1), 8.2),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(items_tbl)
    elements.append(Spacer(1, 5 * mm))

    # Totals summary
    totals = snapshot.get("totals") or {}
    t_rows = [
        ["Subtotal", f"{currency} {fmt_money(Decimal(str(totals.get('subtotal', '0'))))}"],
        ["Discount", f"{currency} {fmt_money(Decimal(str(totals.get('discount_total', '0'))))}"],
        ["Tax", f"{currency} {fmt_money(Decimal(str(totals.get('tax_total', '0'))))}"],
        [
            "Grand Total",
            f"{currency} {fmt_money(Decimal(str(totals.get('grand_total', '0'))))}",
        ],
    ]
    if totals.get("paid_amount") is not None:
        t_rows.append(
            ["Paid Amount", f"{currency} {fmt_money(Decimal(str(totals['paid_amount'])))}"]
        )
    if totals.get("balance_due") is not None:
        t_rows.append(
            ["Balance Due", f"{currency} {fmt_money(Decimal(str(totals['balance_due'])))}"]
        )

    totals_tbl = Table(t_rows, colWidths=[38 * mm, 42 * mm], hAlign="RIGHT")
    totals_tbl.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold"),
                ("LINEABOVE", (0, 3), (-1, 3), 1, primary),
                ("BACKGROUND", (0, 3), (-1, 3), colors.HexColor("#F8FAFC")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(totals_tbl)

    if snapshot.get("notes"):
        elements.append(Spacer(1, 6 * mm))
        elements.append(
            Paragraph(f"<b>Notes &amp; Terms:</b><br/>{_esc(snapshot['notes'])}", small_style)
        )

    elements.append(Spacer(1, 8 * mm))
    elements.append(
        Paragraph(
            "Generated by Universal ERP SaaS from an immutable document snapshot. "
            "Not a government-certified or IRD-approved tax invoice.",
            ParagraphStyle(
                "Disclaimer",
                parent=styles["Normal"],
                fontSize=7.2,
                textColor=colors.HexColor("#64748B"),
            ),
        )
    )

    doc.build(elements)
    return buf.getvalue()
