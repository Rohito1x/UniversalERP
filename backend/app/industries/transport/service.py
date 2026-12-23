"""Sub-phase 7H: Fleet management, trip dispatch, fuel costing, maintenance & expiry alerts."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import round_money
from app.core.sequences import next_document_number
from app.industries.common import post_simple_gl
from app.industries.transport.models import Driver, FuelRecord, Trip, Vehicle, VehicleMaintenance


class VehicleCreate(BaseModel):
    registration_number: str = Field(..., min_length=1, max_length=48)
    vehicle_type: str = Field(..., min_length=1, max_length=64)
    model_name: str = Field(..., min_length=1, max_length=120)
    odometer_km: Decimal = Field(default=Decimal("0"), ge=0)
    insurance_expiry: date | None = None


class DriverCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=160)
    phone: str | None = None
    license_number: str = Field(..., min_length=1, max_length=64)
    license_expiry: date | None = None


class TripCreate(BaseModel):
    vehicle_id: uuid.UUID
    driver_id: uuid.UUID
    origin: str = Field(..., min_length=1, max_length=160)
    destination: str = Field(..., min_length=1, max_length=160)
    trip_date: date | None = None
    distance_km: Decimal = Field(default=Decimal("0"), ge=0)


class FuelRecordCreate(BaseModel):
    vehicle_id: uuid.UUID
    fill_date: date | None = None
    liters: Decimal = Field(..., gt=0)
    total_cost: Decimal = Field(..., gt=0)


class MaintenanceCreate(BaseModel):
    vehicle_id: uuid.UUID
    service_date: date
    next_due_date: date | None = None
    cost: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = None


def create_vehicle(session: Session, *, tenant_id: uuid.UUID, payload: VehicleCreate) -> Vehicle:
    v = Vehicle(
        tenant_id=tenant_id,
        registration_number=payload.registration_number.strip().upper(),
        vehicle_type=payload.vehicle_type.strip(),
        model_name=payload.model_name.strip(),
        odometer_km=payload.odometer_km,
        insurance_expiry=payload.insurance_expiry,
    )
    session.add(v)
    session.flush()
    session.refresh(v)
    session.commit()
    return v


def list_vehicles(session: Session, tenant_id: uuid.UUID) -> list[Vehicle]:
    return list(
        session.execute(select(Vehicle).where(Vehicle.tenant_id == tenant_id)).scalars().all()
    )


def create_driver(session: Session, *, tenant_id: uuid.UUID, payload: DriverCreate) -> Driver:
    d = Driver(
        tenant_id=tenant_id,
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        license_number=payload.license_number.strip().upper(),
        license_expiry=payload.license_expiry,
    )
    session.add(d)
    session.flush()
    session.refresh(d)
    session.commit()
    return d


def create_trip(session: Session, *, tenant_id: uuid.UUID, payload: TripCreate) -> Trip:
    v = session.get(Vehicle, payload.vehicle_id)
    d = session.get(Driver, payload.driver_id)
    if v is None or v.tenant_id != tenant_id:
        raise AppError(code="VEHICLE_NOT_FOUND", message="Vehicle not found.", status_code=404)
    if d is None or d.tenant_id != tenant_id:
        raise AppError(code="DRIVER_NOT_FOUND", message="Driver not found.", status_code=404)
    tnum = next_document_number(session, tenant_id=tenant_id, doc_type="trip", prefix="TRP")
    t = Trip(
        tenant_id=tenant_id,
        trip_number=tnum,
        vehicle_id=v.id,
        driver_id=d.id,
        origin=payload.origin.strip(),
        destination=payload.destination.strip(),
        trip_date=payload.trip_date or date.today(),
        distance_km=payload.distance_km,
    )
    session.add(t)
    session.flush()
    session.refresh(t)
    session.commit()
    return t


def record_fuel(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: FuelRecordCreate
) -> FuelRecord:
    v = session.get(Vehicle, payload.vehicle_id)
    if v is None or v.tenant_id != tenant_id:
        raise AppError(code="VEHICLE_NOT_FOUND", message="Vehicle not found.", status_code=404)
    cost = round_money(payload.total_cost)
    fdate = payload.fill_date or date.today()
    rec = FuelRecord(
        tenant_id=tenant_id,
        vehicle_id=v.id,
        fill_date=fdate,
        liters=payload.liters,
        total_cost=cost,
    )
    session.add(rec)
    session.flush()
    rec.journal_entry_id = post_simple_gl(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        entry_date=fdate,
        reference_number=v.registration_number,
        description=f"Fuel expense {v.registration_number} ({payload.liters}L)",
        source_module="transport",
        source_id=str(rec.id),
        idempotency_key=f"fuel:{rec.id}",
        debit_code="5500",
        credit_code="1000",
        amount=cost,
    )
    session.flush()
    session.refresh(rec)
    session.commit()
    return rec


def record_maintenance(
    session: Session, *, tenant_id: uuid.UUID, payload: MaintenanceCreate
) -> VehicleMaintenance:
    v = session.get(Vehicle, payload.vehicle_id)
    if v is None or v.tenant_id != tenant_id:
        raise AppError(code="VEHICLE_NOT_FOUND", message="Vehicle not found.", status_code=404)
    m = VehicleMaintenance(
        tenant_id=tenant_id,
        vehicle_id=v.id,
        service_date=payload.service_date,
        next_due_date=payload.next_due_date,
        cost=round_money(payload.cost),
        notes=payload.notes,
    )
    session.add(m)
    session.flush()
    session.refresh(m)
    session.commit()
    return m


def get_fleet_alerts(
    session: Session, tenant_id: uuid.UUID, *, alert_days: int = 30
) -> list[dict[str, str]]:
    cutoff = date.today() + timedelta(days=alert_days)
    alerts: list[dict[str, str]] = []
    for v in session.execute(select(Vehicle).where(Vehicle.tenant_id == tenant_id)).scalars():
        if v.insurance_expiry and v.insurance_expiry <= cutoff:
            alerts.append(
                {
                    "type": "insurance_expiry",
                    "entity": v.registration_number,
                    "due_date": v.insurance_expiry.isoformat(),
                }
            )
    for d in session.execute(select(Driver).where(Driver.tenant_id == tenant_id)).scalars():
        if d.license_expiry and d.license_expiry <= cutoff:
            alerts.append(
                {
                    "type": "license_expiry",
                    "entity": d.full_name,
                    "due_date": d.license_expiry.isoformat(),
                }
            )
    return alerts


def get_transport_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    return {
        "total_vehicles": int(
            session.execute(
                select(func.count(Vehicle.id)).where(Vehicle.tenant_id == tenant_id)
            ).scalar_one()
        ),
        "total_drivers": int(
            session.execute(
                select(func.count(Driver.id)).where(Driver.tenant_id == tenant_id)
            ).scalar_one()
        ),
        "total_trips": int(
            session.execute(
                select(func.count(Trip.id)).where(Trip.tenant_id == tenant_id)
            ).scalar_one()
        ),
        "alerts": get_fleet_alerts(session, tenant_id),
    }
