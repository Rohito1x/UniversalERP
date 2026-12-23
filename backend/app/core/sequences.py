"""Atomic concurrency-safe document numbering per tenant, document type, and fiscal year."""

from __future__ import annotations

import uuid

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.business.models import BusinessSettings


def resolve_fiscal_year(session: Session, tenant_id: uuid.UUID) -> str:
    fy = session.execute(
        select(BusinessSettings.fiscal_year).where(BusinessSettings.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if fy and str(fy).strip():
        return str(fy).strip()[:40]
    return "2082-83"


def next_document_number(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    doc_type: str,
    prefix: str,
    fiscal_year: str | None = None,
    pad: int = 5,
) -> str:
    """Atomically increment and return ``{PREFIX}-{FY}-{SEQ}`` safe under concurrency."""
    fy = fiscal_year or resolve_fiscal_year(session, tenant_id)
    safe_type = doc_type.strip().lower()[:40]
    row_id = uuid.uuid4()

    seq = int(
        session.execute(
            text(
                """
                INSERT INTO business_document_sequences
                    (id, tenant_id, doc_type, fiscal_year, last_number)
                VALUES (:id, :tenant_id, :doc_type, :fiscal_year, 1)
                ON CONFLICT (tenant_id, doc_type, fiscal_year)
                DO UPDATE SET last_number = business_document_sequences.last_number + 1,
                              updated_at = now()
                RETURNING last_number
                """
            ),
            {
                "id": row_id,
                "tenant_id": tenant_id,
                "doc_type": safe_type,
                "fiscal_year": fy,
            },
        ).scalar_one()
    )
    clean_prefix = prefix.strip().upper()
    clean_fy = fy.replace("/", "-").replace(" ", "")
    return f"{clean_prefix}-{clean_fy}-{int(seq):0{pad}d}"
