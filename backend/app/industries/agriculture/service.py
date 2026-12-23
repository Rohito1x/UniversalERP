"""Sub-phase 7I: Agriculture ERP services (farms, crop cycles, harvests & season reports)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.industries.agriculture.models import CropRecord, Farm, HarvestRecord
from app.industries.common import post_simple_gl


class FarmCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    location: str | None = None
    total_area_ropani: Decimal = Field(default=Decimal("0"), ge=0)


class CropCreate(BaseModel):
    farm_id: uuid.UUID
    crop_name: str = Field(..., min_length=1, max_length=120)
    season: str = Field(..., min_length=1, max_length=48)
    planting_date: date
    input_cost: Decimal = Field(default=Decimal("0"), ge=0)


class HarvestCreate(BaseModel):
    crop_id: uuid.UUID
    harvest_date: date | None = None
    yield_qty_kg: Decimal = Field(..., gt=0)
    estimated_value: Decimal = Field(default=Decimal("0"), ge=0)


def create_farm(session: Session, *, tenant_id: uuid.UUID, payload: FarmCreate) -> Farm:
    f = Farm(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        location=payload.location,
        total_area_ropani=payload.total_area_ropani,
    )
    session.add(f)
    session.flush()
    session.refresh(f)
    session.commit()
    return f


def list_farms(session: Session, tenant_id: uuid.UUID) -> list[Farm]:
    return list(session.execute(select(Farm).where(Farm.tenant_id == tenant_id)).scalars().all())


def create_crop(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: CropCreate
) -> CropRecord:
    farm = session.get(Farm, payload.farm_id)
    if farm is None or farm.tenant_id != tenant_id:
        raise AppError(code="FARM_NOT_FOUND", message="Farm not found.", status_code=404)
    cost = round_money(payload.input_cost)
    crop = CropRecord(
        tenant_id=tenant_id,
        farm_id=farm.id,
        crop_name=payload.crop_name.strip(),
        season=payload.season.strip(),
        planting_date=payload.planting_date,
        input_cost=cost,
    )
    session.add(crop)
    session.flush()
    if cost > ZERO:
        post_simple_gl(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            entry_date=payload.planting_date,
            reference_number=crop.season,
            description=f"Crop input cost: {crop.crop_name} ({crop.season})",
            source_module="agriculture",
            source_id=str(crop.id),
            idempotency_key=f"agri-crop:{crop.id}",
            debit_code="5010",
            credit_code="1000",
            amount=cost,
        )
    session.flush()
    session.refresh(crop)
    session.commit()
    return crop


def record_harvest(
    session: Session, *, tenant_id: uuid.UUID, payload: HarvestCreate
) -> HarvestRecord:
    crop = session.get(CropRecord, payload.crop_id)
    if crop is None or crop.tenant_id != tenant_id:
        raise AppError(code="CROP_NOT_FOUND", message="Crop record not found.", status_code=404)
    h = HarvestRecord(
        tenant_id=tenant_id,
        crop_id=crop.id,
        harvest_date=payload.harvest_date or date.today(),
        yield_qty_kg=payload.yield_qty_kg,
        estimated_value=round_money(payload.estimated_value),
    )
    crop.status = "harvested"
    session.add(h)
    session.flush()
    session.refresh(h)
    session.commit()
    return h


def get_agriculture_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    total_yield = Decimal(
        str(
            session.execute(
                select(func.coalesce(func.sum(HarvestRecord.yield_qty_kg), 0)).where(
                    HarvestRecord.tenant_id == tenant_id
                )
            ).scalar_one()
        )
    )
    return {
        "total_farms": len(list_farms(session, tenant_id)),
        "active_crops": int(
            session.execute(
                select(func.count(CropRecord.id)).where(
                    CropRecord.tenant_id == tenant_id, CropRecord.status == "growing"
                )
            ).scalar_one()
        ),
        "total_yield_kg": str(round_money(total_yield)),
    }
