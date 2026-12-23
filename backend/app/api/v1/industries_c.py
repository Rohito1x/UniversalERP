"""Phase 7 industry routes: 7G Hotel, 7H Transport, 7I Agriculture & 7J IT/Consultancy."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.database.session import get_db
from app.industries.agriculture import service as agri_svc
from app.industries.common import authorize_any_module
from app.industries.consultancy import service as cons_svc
from app.industries.hotel import service as hotel_svc
from app.industries.transport import service as trans_svc

hotel_router = APIRouter(prefix="/hotel", tags=["Industry: Hotel & Hospitality"])
trans_router = APIRouter(prefix="/transport", tags=["Industry: Transportation & Fleet"])
agri_router = APIRouter(prefix="/agriculture", tags=["Industry: Agriculture"])
cons_router = APIRouter(prefix="/consultancy", tags=["Industry: IT & Consultancy"])

_HOTEL_MODS = (
    "room_management",
    "reservations",
    "guest_management",
    "housekeeping",
    "hotel_billing",
)
_TRANS_MODS = (
    "fleet_management",
    "vehicle_management",
    "driver_management",
    "trip_management",
    "fuel_management",
    "fleet_maintenance",
)
_AGRI_MODS = ("farm_management", "crop_management", "harvest_records")
_CONS_MODS = (
    "it_projects",
    "client_management",
    "timesheets",
    "service_tickets",
    "contract_management",
    "service_billing",
)


def _auth(db: Session, auth: AuthenticatedContext, mods: tuple[str, ...], perm: str) -> uuid.UUID:
    tid, _ = authorize_any_module(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_keys=mods,
        permission=perm,
    )
    return tid


# --- 7G Hotel ---
@hotel_router.get("/dashboard")
def hotel_dash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    return hotel_svc.get_hotel_dashboard(db, _auth(db, auth, _HOTEL_MODS, "hotel:read"))


@hotel_router.get("/rooms")
def hotel_list_rooms(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(r.id),
            "room_number": r.room_number,
            "nightly_rate": str(r.nightly_rate),
            "status": r.status,
        }
        for r in hotel_svc.list_rooms(db, _auth(db, auth, _HOTEL_MODS, "hotel:read"))
    ]


@hotel_router.post("/rooms", status_code=status.HTTP_201_CREATED)
def hotel_create_room(
    payload: hotel_svc.RoomCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    r = hotel_svc.create_room(
        db, tenant_id=_auth(db, auth, _HOTEL_MODS, "hotel:write"), payload=payload
    )
    return {"id": str(r.id), "room_number": r.room_number}


@hotel_router.post("/guests", status_code=status.HTTP_201_CREATED)
def hotel_create_guest(
    payload: hotel_svc.GuestCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    g = hotel_svc.create_guest(
        db, tenant_id=_auth(db, auth, _HOTEL_MODS, "hotel:write"), payload=payload
    )
    return {"id": str(g.id), "full_name": g.full_name}


@hotel_router.post("/reservations", status_code=status.HTTP_201_CREATED)
def hotel_create_res(
    payload: hotel_svc.ReservationCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    res = hotel_svc.create_reservation(
        db, tenant_id=_auth(db, auth, _HOTEL_MODS, "hotel:write"), payload=payload
    )
    return {
        "id": str(res.id),
        "reservation_number": res.reservation_number,
        "total_amount": str(res.total_amount),
        "status": res.status,
    }


@hotel_router.post("/reservations/{reservation_id}/check-in")
def hotel_check_in(
    reservation_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    res = hotel_svc.check_in(
        db, tenant_id=_auth(db, auth, _HOTEL_MODS, "hotel:write"), reservation_id=reservation_id
    )
    return {"id": str(res.id), "status": res.status}


@hotel_router.post("/reservations/{reservation_id}/check-out")
def hotel_check_out(
    reservation_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, _HOTEL_MODS, "hotel:write")
    res = hotel_svc.check_out(
        db, tenant_id=tid, actor_user_id=auth.user.id, reservation_id=reservation_id
    )
    return {"id": str(res.id), "status": res.status, "total_amount": str(res.total_amount)}


# --- 7H Transport ---
@trans_router.get("/dashboard")
def trans_dash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    return trans_svc.get_transport_dashboard(db, _auth(db, auth, _TRANS_MODS, "transport:read"))


@trans_router.get("/vehicles")
def trans_list_vehicles(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(v.id),
            "registration_number": v.registration_number,
            "model_name": v.model_name,
            "status": v.status,
        }
        for v in trans_svc.list_vehicles(db, _auth(db, auth, _TRANS_MODS, "transport:read"))
    ]


@trans_router.post("/vehicles", status_code=status.HTTP_201_CREATED)
def trans_create_vehicle(
    payload: trans_svc.VehicleCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    v = trans_svc.create_vehicle(
        db, tenant_id=_auth(db, auth, _TRANS_MODS, "transport:write"), payload=payload
    )
    return {"id": str(v.id), "registration_number": v.registration_number}


@trans_router.post("/drivers", status_code=status.HTTP_201_CREATED)
def trans_create_driver(
    payload: trans_svc.DriverCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    d = trans_svc.create_driver(
        db, tenant_id=_auth(db, auth, _TRANS_MODS, "transport:write"), payload=payload
    )
    return {"id": str(d.id), "full_name": d.full_name}


@trans_router.post("/trips", status_code=status.HTTP_201_CREATED)
def trans_create_trip(
    payload: trans_svc.TripCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    t = trans_svc.create_trip(
        db, tenant_id=_auth(db, auth, _TRANS_MODS, "transport:write"), payload=payload
    )
    return {"id": str(t.id), "trip_number": t.trip_number}


@trans_router.post("/fuel", status_code=status.HTTP_201_CREATED)
def trans_record_fuel(
    payload: trans_svc.FuelRecordCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, _TRANS_MODS, "transport:write")
    f = trans_svc.record_fuel(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(f.id), "total_cost": str(f.total_cost)}


@trans_router.post("/maintenance", status_code=status.HTTP_201_CREATED)
def trans_record_maint(
    payload: trans_svc.MaintenanceCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    m = trans_svc.record_maintenance(
        db, tenant_id=_auth(db, auth, _TRANS_MODS, "transport:write"), payload=payload
    )
    return {"id": str(m.id)}


# --- 7I Agriculture ---
@agri_router.get("/dashboard")
def agri_dash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    return agri_svc.get_agriculture_dashboard(db, _auth(db, auth, _AGRI_MODS, "agriculture:read"))


@agri_router.get("/farms")
def agri_list_farms(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(f.id),
            "name": f.name,
            "location": f.location,
            "total_area_ropani": str(f.total_area_ropani),
        }
        for f in agri_svc.list_farms(db, _auth(db, auth, _AGRI_MODS, "agriculture:read"))
    ]


@agri_router.post("/farms", status_code=status.HTTP_201_CREATED)
def agri_create_farm(
    payload: agri_svc.FarmCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    f = agri_svc.create_farm(
        db, tenant_id=_auth(db, auth, _AGRI_MODS, "agriculture:write"), payload=payload
    )
    return {"id": str(f.id), "name": f.name}


@agri_router.post("/crops", status_code=status.HTTP_201_CREATED)
def agri_create_crop(
    payload: agri_svc.CropCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, _AGRI_MODS, "agriculture:write")
    c = agri_svc.create_crop(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(c.id), "crop_name": c.crop_name, "season": c.season}


@agri_router.post("/harvests", status_code=status.HTTP_201_CREATED)
def agri_record_harvest(
    payload: agri_svc.HarvestCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    h = agri_svc.record_harvest(
        db, tenant_id=_auth(db, auth, _AGRI_MODS, "agriculture:write"), payload=payload
    )
    return {"id": str(h.id), "yield_qty_kg": str(h.yield_qty_kg)}


# --- 7J Consultancy ---
@cons_router.get("/dashboard")
def cons_dash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    return cons_svc.get_consultancy_dashboard(db, _auth(db, auth, _CONS_MODS, "consultancy:read"))


@cons_router.get("/projects")
def cons_list_projects(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(p.id),
            "project_code": p.project_code,
            "name": p.name,
            "hourly_rate": str(p.hourly_rate),
            "status": p.status,
        }
        for p in cons_svc.list_service_projects(db, _auth(db, auth, _CONS_MODS, "consultancy:read"))
    ]


@cons_router.post("/projects", status_code=status.HTTP_201_CREATED)
def cons_create_project(
    payload: cons_svc.ServiceProjectCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    p = cons_svc.create_service_project(
        db, tenant_id=_auth(db, auth, _CONS_MODS, "consultancy:write"), payload=payload
    )
    return {"id": str(p.id), "project_code": p.project_code, "name": p.name}


@cons_router.post("/timesheets", status_code=status.HTTP_201_CREATED)
def cons_log_ts(
    payload: cons_svc.TimesheetCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, _CONS_MODS, "consultancy:write")
    ts = cons_svc.log_timesheet(db, tenant_id=tid, user_id=auth.user.id, payload=payload)
    return {"id": str(ts.id), "hours": str(ts.hours)}


@cons_router.post("/projects/{project_id}/bill")
def cons_bill_project(
    project_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, _CONS_MODS, "consultancy:bill")
    return cons_svc.bill_project_timesheets(
        db, tenant_id=tid, actor_user_id=auth.user.id, project_id=project_id
    )


@cons_router.post("/tickets", status_code=status.HTTP_201_CREATED)
def cons_create_ticket(
    payload: cons_svc.TicketCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tk = cons_svc.create_ticket(
        db, tenant_id=_auth(db, auth, _CONS_MODS, "consultancy:write"), payload=payload
    )
    return {"id": str(tk.id), "ticket_number": tk.ticket_number, "status": tk.status}
