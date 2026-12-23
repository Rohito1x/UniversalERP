"""Fixed asset registration, depreciation schedule, posting & disposal services."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounting.models import AssetCategory, DepreciationEntry, FixedAsset
from app.accounting.schemas import (
    AssetCategoryCreate,
    AssetDisposeRequest,
    DepreciationPostRequest,
    FixedAssetCreate,
    JournalEntryCreate,
    JournalLineIn,
)
from app.accounting.service import (
    create_journal_internal,
    get_account_by_code,
    log_accounting_audit,
)
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money


def create_asset_category(
    session: Session, *, tenant_id: uuid.UUID, payload: AssetCategoryCreate
) -> AssetCategory:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(AssetCategory.id).where(
            AssetCategory.tenant_id == tenant_id, AssetCategory.code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="CATEGORY_EXISTS", message="Asset category code exists.", status_code=409
        )
    cat = AssetCategory(
        tenant_id=tenant_id,
        code=code,
        name=payload.name.strip(),
        default_useful_life_months=payload.default_useful_life_months,
        default_method=payload.default_method,
        asset_coa_id=get_account_by_code(session, tenant_id, "1500").id,
        accum_dep_coa_id=get_account_by_code(session, tenant_id, "1510").id,
        dep_exp_coa_id=get_account_by_code(session, tenant_id, "5600").id,
    )
    session.add(cat)
    session.flush()
    session.refresh(cat)
    session.commit()
    return cat


def list_asset_categories(session: Session, tenant_id: uuid.UUID) -> list[AssetCategory]:
    return list(
        session.execute(
            select(AssetCategory)
            .where(AssetCategory.tenant_id == tenant_id)
            .order_by(AssetCategory.code.asc())
        )
        .scalars()
        .all()
    )


def register_fixed_asset(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: FixedAssetCreate,
) -> FixedAsset:
    code = payload.asset_code.strip().upper()
    dup = session.execute(
        select(FixedAsset.id).where(
            FixedAsset.tenant_id == tenant_id, FixedAsset.asset_code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="ASSET_EXISTS", message="Asset code already exists.", status_code=409)
    cost = round_money(payload.acquisition_cost)
    residual = round_money(payload.residual_value)
    if residual > cost:
        raise AppError(
            code="INVALID_RESIDUAL_VALUE",
            message="Residual value cannot exceed acquisition cost.",
            status_code=400,
        )
    asset = FixedAsset(
        tenant_id=tenant_id,
        asset_code=code,
        name=payload.name.strip(),
        category_id=payload.category_id,
        acquisition_date=payload.acquisition_date,
        acquisition_cost=cost,
        residual_value=residual,
        useful_life_months=payload.useful_life_months,
        depreciation_method=payload.depreciation_method,
        accumulated_depreciation=ZERO,
        book_value=cost,
        status="active",
    )
    session.add(asset)
    session.flush()
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="fixed_asset.registered",
        resource_type="fixed_asset",
        resource_id=str(asset.id),
        details={"asset_code": asset.asset_code, "cost": str(cost)},
    )
    session.refresh(asset)
    session.commit()
    return asset


def list_fixed_assets(session: Session, tenant_id: uuid.UUID) -> list[FixedAsset]:
    return list(
        session.execute(
            select(FixedAsset)
            .where(FixedAsset.tenant_id == tenant_id)
            .order_by(FixedAsset.acquisition_date.desc())
        )
        .scalars()
        .all()
    )


def compute_monthly_depreciation(asset: FixedAsset) -> Decimal:
    depreciable = round_money(asset.acquisition_cost - asset.residual_value)
    remaining = round_money(asset.book_value - asset.residual_value)
    if depreciable <= ZERO or remaining <= ZERO or asset.useful_life_months <= 0:
        return ZERO
    if asset.depreciation_method == "declining_balance":
        annual_rate = Decimal("2") / (Decimal(asset.useful_life_months) / Decimal("12"))
        monthly = round_money(asset.book_value * (annual_rate / Decimal("12")))
    else:
        monthly = round_money(depreciable / Decimal(asset.useful_life_months))
    return min(monthly, remaining)


def post_depreciation(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    asset_id: uuid.UUID,
    payload: DepreciationPostRequest,
) -> DepreciationEntry:
    asset = session.execute(
        select(FixedAsset)
        .where(FixedAsset.id == asset_id, FixedAsset.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if asset is None:
        raise AppError(code="ASSET_NOT_FOUND", message="Fixed asset not found.", status_code=404)
    if asset.status != "active":
        raise AppError(
            code="ASSET_DISPOSED", message="Cannot depreciate a disposed asset.", status_code=409
        )

    amt = (
        round_money(payload.amount)
        if payload.amount is not None
        else compute_monthly_depreciation(asset)
    )
    remaining = round_money(asset.book_value - asset.residual_value)
    if amt <= ZERO or remaining <= ZERO:
        raise AppError(
            code="FULLY_DEPRECIATED",
            message="Asset is already fully depreciated to residual value.",
            status_code=409,
        )
    amt = min(amt, remaining)
    pdate = payload.period_date or date.today()

    je = create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=pdate,
            reference_number=f"DEP-{asset.asset_code}",
            description=f"Depreciation for {asset.name} ({asset.asset_code})",
            source_module="fixed_assets",
            source_id=str(asset.id),
            post_immediately=True,
            lines=[
                JournalLineIn(
                    account_id=get_account_by_code(session, tenant_id, "5600").id,
                    debit=amt,
                    description=f"Depreciation expense {asset.asset_code}",
                ),
                JournalLineIn(
                    account_id=get_account_by_code(session, tenant_id, "1510").id,
                    credit=amt,
                    description=f"Accumulated depreciation {asset.asset_code}",
                ),
            ],
        ),
    )
    asset.accumulated_depreciation = round_money(asset.accumulated_depreciation + amt)
    asset.book_value = round_money(asset.acquisition_cost - asset.accumulated_depreciation)
    dep = DepreciationEntry(
        tenant_id=tenant_id,
        asset_id=asset.id,
        period_date=pdate,
        amount=amt,
        accumulated_after=asset.accumulated_depreciation,
        book_value_after=asset.book_value,
        journal_entry_id=je.id,
    )
    session.add(dep)
    session.flush()
    session.refresh(dep)
    session.commit()
    return dep


def dispose_fixed_asset(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    asset_id: uuid.UUID,
    payload: AssetDisposeRequest,
) -> FixedAsset:
    asset = session.execute(
        select(FixedAsset)
        .where(FixedAsset.id == asset_id, FixedAsset.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if asset is None:
        raise AppError(code="ASSET_NOT_FOUND", message="Fixed asset not found.", status_code=404)
    if asset.status == "disposed":
        return asset

    proceeds = round_money(payload.disposal_proceeds)
    ddate = payload.disposal_date or date.today()
    gain_loss = round_money(proceeds - asset.book_value)

    lines: list[JournalLineIn] = []
    if proceeds > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "1010").id,
                debit=proceeds,
                description=f"Disposal proceeds {asset.asset_code}",
            )
        )
    if asset.accumulated_depreciation > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "1510").id,
                debit=asset.accumulated_depreciation,
                description=f"Clear accum dep {asset.asset_code}",
            )
        )
    if gain_loss < ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "5800").id,
                debit=abs(gain_loss),
                description=f"Loss on disposal {asset.asset_code}",
            )
        )
    elif gain_loss > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "5800").id,
                credit=gain_loss,
                description=f"Gain on disposal {asset.asset_code}",
            )
        )
    lines.append(
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "1500").id,
            credit=asset.acquisition_cost,
            description=f"Remove fixed asset {asset.asset_code}",
        )
    )
    create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=ddate,
            reference_number=f"DISP-{asset.asset_code}",
            description=f"Disposal of {asset.name} ({asset.asset_code})",
            source_module="fixed_assets",
            source_id=str(asset.id),
            idempotency_key=f"asset-dispose:{asset.id}",
            post_immediately=True,
            lines=lines,
        ),
    )
    asset.status = "disposed"
    asset.disposal_date = ddate
    asset.disposal_proceeds = proceeds
    asset.book_value = ZERO
    session.flush()
    session.refresh(asset)
    session.commit()
    return asset
