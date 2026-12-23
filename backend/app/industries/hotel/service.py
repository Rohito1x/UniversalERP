"""Sub-phase 7G: Hotel services with transaction-safe double-booking prevention & GL billing."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import round_money
from app.core.sequences import next_document_number
from app.industries.common import post_simple_gl
from app.industries.hotel.models import (
    GuestProfile,
    HotelReservation,
    HotelRoom,
    HousekeepingTask,
)


class RoomCreate(BaseModel):
    room_number: str = Field(..., min_length=1, max_length=24)
    nightly_rate: Decimal = Field(..., gt=0)


class GuestCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=160)
    phone: str | None = None
    email: str | None = None


class ReservationCreate(BaseModel):
    room_id: uuid.UUID
    guest_id: uuid.UUID
    check_in_date: date
    check_out_date: date


def create_room(session: Session, *, tenant_id: uuid.UUID, payload: RoomCreate) -> HotelRoom:
    num = payload.room_number.strip().upper()
    dup = session.execute(
        select(HotelRoom.id).where(HotelRoom.tenant_id == tenant_id, HotelRoom.room_number == num)
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="ROOM_EXISTS", message="Room number already exists.", status_code=409)
    room = HotelRoom(
        tenant_id=tenant_id, room_number=num, nightly_rate=round_money(payload.nightly_rate)
    )
    session.add(room)
    session.flush()
    session.refresh(room)
    session.commit()
    return room


def list_rooms(session: Session, tenant_id: uuid.UUID) -> list[HotelRoom]:
    return list(
        session.execute(
            select(HotelRoom)
            .where(HotelRoom.tenant_id == tenant_id)
            .order_by(HotelRoom.room_number)
        )
        .scalars()
        .all()
    )


def create_guest(session: Session, *, tenant_id: uuid.UUID, payload: GuestCreate) -> GuestProfile:
    g = GuestProfile(
        tenant_id=tenant_id,
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        email=payload.email,
    )
    session.add(g)
    session.flush()
    session.refresh(g)
    session.commit()
    return g


def create_reservation(
    session: Session, *, tenant_id: uuid.UUID, payload: ReservationCreate
) -> HotelReservation:
    """Lock the room row and reject overlapping bookings atomically."""
    if payload.check_out_date <= payload.check_in_date:
        raise AppError(
            code="INVALID_DATE_RANGE",
            message="check_out_date must be after check_in_date.",
            status_code=400,
        )
    room = session.execute(
        select(HotelRoom)
        .where(HotelRoom.id == payload.room_id, HotelRoom.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if room is None:
        raise AppError(code="ROOM_NOT_FOUND", message="Room not found.", status_code=404)
    guest = session.get(GuestProfile, payload.guest_id)
    if guest is None or guest.tenant_id != tenant_id:
        raise AppError(code="GUEST_NOT_FOUND", message="Guest not found.", status_code=404)

    overlap = session.execute(
        select(HotelReservation.id).where(
            HotelReservation.tenant_id == tenant_id,
            HotelReservation.room_id == room.id,
            HotelReservation.status.in_(("pending", "confirmed", "checked_in")),
            HotelReservation.check_in_date < payload.check_out_date,
            HotelReservation.check_out_date > payload.check_in_date,
        )
    ).scalar_one_or_none()
    if overlap is not None:
        raise AppError(
            code="ROOM_DOUBLE_BOOKED",
            message="Room is already reserved for overlapping dates.",
            status_code=409,
        )

    nights = (payload.check_out_date - payload.check_in_date).days
    total = round_money(room.nightly_rate * Decimal(nights))
    rnum = next_document_number(session, tenant_id=tenant_id, doc_type="hotel_res", prefix="RES")
    res = HotelReservation(
        tenant_id=tenant_id,
        reservation_number=rnum,
        room_id=room.id,
        guest_id=guest.id,
        check_in_date=payload.check_in_date,
        check_out_date=payload.check_out_date,
        total_amount=total,
        status="confirmed",
    )
    session.add(res)
    session.flush()
    session.refresh(res)
    session.commit()
    return res


def check_in(
    session: Session, *, tenant_id: uuid.UUID, reservation_id: uuid.UUID
) -> HotelReservation:
    res = session.get(HotelReservation, reservation_id)
    if res is None or res.tenant_id != tenant_id:
        raise AppError(
            code="RESERVATION_NOT_FOUND", message="Reservation not found.", status_code=404
        )
    res.status = "checked_in"
    room = session.get(HotelRoom, res.room_id)
    if room is not None:
        room.status = "occupied"
    session.flush()
    session.refresh(res)
    session.commit()
    return res


def check_out(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    reservation_id: uuid.UUID,
) -> HotelReservation:
    res = session.get(HotelReservation, reservation_id)
    if res is None or res.tenant_id != tenant_id:
        raise AppError(
            code="RESERVATION_NOT_FOUND", message="Reservation not found.", status_code=404
        )
    res.status = "checked_out"
    res.journal_entry_id = post_simple_gl(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        entry_date=date.today(),
        reference_number=res.reservation_number,
        description=f"Hotel stay folio {res.reservation_number}",
        source_module="hotel",
        source_id=str(res.id),
        idempotency_key=f"hotel-co:{res.id}",
        debit_code="1000",
        credit_code="4010",
        amount=res.total_amount,
    )
    room = session.get(HotelRoom, res.room_id)
    if room is not None:
        room.status = "dirty"
        session.add(HousekeepingTask(tenant_id=tenant_id, room_id=room.id, status="pending"))
    session.flush()
    session.refresh(res)
    session.commit()
    return res


def get_hotel_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    rooms = list_rooms(session, tenant_id)
    return {
        "total_rooms": len(rooms),
        "available_rooms": sum(1 for r in rooms if r.status == "available"),
        "occupied_rooms": sum(1 for r in rooms if r.status == "occupied"),
        "dirty_rooms": sum(1 for r in rooms if r.status == "dirty"),
        "active_reservations": int(
            session.execute(
                select(func.count(HotelReservation.id)).where(
                    HotelReservation.tenant_id == tenant_id,
                    HotelReservation.status.in_(("confirmed", "checked_in")),
                )
            ).scalar_one()
        ),
    }
