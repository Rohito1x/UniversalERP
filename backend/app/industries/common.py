"""Shared authorization & accounting bridge helpers for Phase 7 industry modules."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounting.schemas import JournalEntryCreate, JournalLineIn
from app.accounting.service import create_journal_internal, get_account_by_code
from app.core.erp_deps import has_erp_permission
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.modules.models import ModuleRegistry, TenantModule
from app.tenants.service import resolve_authorized_tenant


def authorize_any_module(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    module_keys: tuple[str, ...],
    permission: str,
) -> tuple[uuid.UUID, str]:
    """Bind RLS context, check RBAC, and verify at least one industry module is active."""
    tenant, membership = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    if not has_erp_permission(membership.membership_role, permission):
        raise AppError(
            code="PERMISSION_DENIED",
            message=f"Role '{membership.membership_role}' lacks permission '{permission}'.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    # Strict Industry Platform Access Control check (blocks cross-industry API access even if
    # legacy tenant_modules rows exist in DB)
    from app.platforms.service import assert_platform_matches_any_module

    assert_platform_matches_any_module(
        session, tenant_id=tenant.id, module_keys=module_keys, user_id=user_id
    )

    active = session.execute(
        select(ModuleRegistry.module_key)
        .join(TenantModule, TenantModule.module_id == ModuleRegistry.id)
        .where(
            TenantModule.tenant_id == tenant.id,
            TenantModule.status == "active",
            ModuleRegistry.is_active.is_(True),
            ModuleRegistry.module_key.in_(module_keys),
        )
        .limit(1)
    ).scalar_one_or_none()
    if active is None:
        raise AppError(
            code="MODULE_NOT_ACTIVE",
            message=(
                f"None of the required industry modules ({', '.join(module_keys)}) "
                "are active for this workspace."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return tenant.id, membership.membership_role


def post_simple_gl(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    entry_date: date,
    reference_number: str,
    description: str,
    source_module: str,
    source_id: str,
    idempotency_key: str,
    debit_code: str,
    credit_code: str,
    amount: Decimal,
    customer_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
) -> uuid.UUID | None:
    """Post a simple two-line balanced GL journal idempotently when amount > 0."""
    amt = round_money(amount)
    if amt <= ZERO:
        return None
    je = create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=entry_date,
            reference_number=reference_number[:80],
            description=description[:400],
            source_module=source_module[:48],
            source_id=source_id[:80],
            idempotency_key=idempotency_key[:160],
            post_immediately=True,
            lines=[
                JournalLineIn(
                    account_id=get_account_by_code(session, tenant_id, debit_code).id,
                    debit=amt,
                    description=description[:250],
                    customer_id=customer_id,
                    supplier_id=supplier_id,
                ),
                JournalLineIn(
                    account_id=get_account_by_code(session, tenant_id, credit_code).id,
                    credit=amt,
                    description=description[:250],
                    customer_id=customer_id,
                    supplier_id=supplier_id,
                ),
            ],
        ),
    )
    return je.id
