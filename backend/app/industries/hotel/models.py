"""Sub-phase 7G: Hotel & Hospitality models (properties, rooms, guests & reservations)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class HotelProperty(Base):
    __tablename__ = "hotel_properties"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)


class RoomCategory(Base):
    __tablename__ = "room_categories"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    base_rate: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    max_occupancy: Mapped[int] = mapped_column(Integer, nullable=False, server_default="2")


class HotelRoom(Base):
    __tablename__ = "hotel_rooms"
    __table_args__ = (
        UniqueConstraint("tenant_id", "room_number", name="uq_hotel_room_num"),
        CheckConstraint(
            "status IN ('available', 'occupied', 'dirty', 'maintenance')",
            name="ck_hotel_room_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    property_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("hotel_properties.id", ondelete="SET NULL"), nullable=True
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("room_categories.id", ondelete="SET NULL"), nullable=True
    )
    room_number: Mapped[str] = mapped_column(String(24), nullable=False)
    nightly_rate: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="available")


class GuestProfile(Base):
    __tablename__ = "guest_profiles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    id_document_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)


class HotelReservation(Base):
    __tablename__ = "hotel_reservations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "reservation_number", name="uq_hotel_res_num"),
        CheckConstraint(
            "status IN "
            "('pending', 'confirmed', 'checked_in', 'checked_out', 'cancelled', 'no_show')",
            name="ck_hotel_res_status",
        ),
        CheckConstraint("check_out_date > check_in_date", name="ck_hotel_dates"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reservation_number: Mapped[str] = mapped_column(String(64), nullable=False)
    room_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("hotel_rooms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    guest_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("guest_profiles.id", ondelete="RESTRICT"), nullable=False
    )
    check_in_date: Mapped[date] = mapped_column(Date, nullable=False)
    check_out_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="confirmed")
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class HousekeepingTask(Base):
    __tablename__ = "housekeeping_tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    room_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("hotel_rooms.id", ondelete="CASCADE"), nullable=False
    )
    assigned_to: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
