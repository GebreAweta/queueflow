import uuid
from datetime import date, time
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_client_ip, require_permission
from app.core.database import get_db
from app.core.exceptions import ConflictError, NotFoundError
from app.core.utils import normalize_phone, slugify
from app.models.operations import (
    Branch,
    Customer,
    ScheduleException,
    Service,
    ServiceAssignment,
    ServiceCategory,
    ServiceCounter,
    StaffProfile,
    StaffSchedule,
    WorkingHours,
)
from app.models.scheduling import Appointment, QueueTicket
from app.schemas.common import PaginatedResponse
from app.security.rbac import Permission
from app.services.audit import record_audit_log
from app.services.billing import enforce_branch_limit, enforce_staff_limit

router = APIRouter(tags=["business"])


# --- Schemas ---
class BranchCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    address: str = ""
    city: str = "Addis Ababa"
    country: str = "Ethiopia"
    phone: str | None = None
    email: EmailStr | None = None
    timezone: str = "Africa/Addis_Ababa"


class BranchUpdate(BaseModel):
    name: str | None = None
    address: str | None = None
    city: str | None = None
    country: str | None = None
    phone: str | None = None
    email: EmailStr | None = None
    timezone: str | None = None
    is_active: bool | None = None


class ServiceCreate(BaseModel):
    branch_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=200)
    name_am: str | None = None
    description: str = ""
    duration_minutes: int = Field(default=30, ge=5, le=480)
    buffer_minutes: int = Field(default=5, ge=0, le=120)
    price: Decimal = Field(default=Decimal("0.00"), ge=0)
    currency: str = "ETB"
    capacity: int = Field(default=1, ge=1, le=50)
    ticket_prefix: str = Field(default="A", min_length=1, max_length=4)
    color: str = "#2563eb"
    allow_online_booking: bool = True
    allow_walk_in: bool = True


class ServiceUpdate(BaseModel):
    branch_id: uuid.UUID | None = None
    name: str | None = None
    name_am: str | None = None
    description: str | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=480)
    buffer_minutes: int | None = Field(default=None, ge=0, le=120)
    price: Decimal | None = Field(default=None, ge=0)
    currency: str | None = None
    capacity: int | None = Field(default=None, ge=1, le=50)
    ticket_prefix: str | None = Field(default=None, min_length=1, max_length=4)
    color: str | None = None
    allow_online_booking: bool | None = None
    allow_walk_in: bool | None = None
    is_active: bool | None = None


class StaffCreate(BaseModel):
    branch_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    display_name: str = Field(min_length=2, max_length=200)
    title: str = ""
    bio: str = ""
    email: EmailStr | None = None
    phone: str | None = None
    service_ids: list[uuid.UUID] = []


class StaffUpdate(BaseModel):
    branch_id: uuid.UUID | None = None
    display_name: str | None = None
    title: str | None = None
    bio: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    is_available_now: bool | None = None
    is_active: bool | None = None
    service_ids: list[uuid.UUID] | None = None


class WorkingHoursItem(BaseModel):
    day_of_week: int = Field(ge=0, le=6)
    start_time: time
    end_time: time
    is_closed: bool = False


class StaffScheduleItem(BaseModel):
    day_of_week: int = Field(ge=0, le=6)
    start_time: time
    end_time: time
    break_start: time | None = None
    break_end: time | None = None
    is_day_off: bool = False


class ScheduleExceptionCreate(BaseModel):
    branch_id: uuid.UUID | None = None
    staff_id: uuid.UUID | None = None
    exception_date: date
    is_closed: bool = True
    start_time: time | None = None
    end_time: time | None = None
    reason: str = ""


class CounterCreate(BaseModel):
    branch_id: uuid.UUID
    label: str = Field(min_length=1, max_length=60)
    current_staff_id: uuid.UUID | None = None


class CustomerCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    phone: str | None = None
    email: EmailStr | None = None
    preferred_language: str = Field(default="en", pattern="^(en|am)$")
    notes: str = ""


class CustomerUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = None
    email: EmailStr | None = None
    preferred_language: str | None = Field(default=None, pattern="^(en|am)$")
    notes: str | None = None


# --- Branches ---
def _branch_dict(b: Branch) -> dict:
    return {
        "id": str(b.id),
        "name": b.name,
        "slug": b.slug,
        "address": b.address,
        "city": b.city,
        "country": b.country,
        "phone": b.phone,
        "email": b.email,
        "timezone": b.timezone,
        "is_active": b.is_active,
        "is_default": b.is_default,
        "created_at": b.created_at.isoformat(),
    }


@router.get("/branches")
def list_branches(
    ctx: AuthContext = Depends(require_permission(Permission.BRANCH_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    items = db.execute(
        select(Branch).where(Branch.organization_id == ctx.org_id).order_by(Branch.is_default.desc(), Branch.name.asc())
    ).scalars().all()
    return [_branch_dict(b) for b in items]


@router.post("/branches", status_code=201)
def create_branch(
    request: Request,
    payload: BranchCreate,
    ctx: AuthContext = Depends(require_permission(Permission.BRANCH_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    enforce_branch_limit(db, ctx.org_id)
    base_slug = slugify(payload.name)
    slug = base_slug
    idx = 1
    while db.execute(
        select(Branch.id).where(Branch.organization_id == ctx.org_id, Branch.slug == slug)
    ).scalar_one_or_none():
        idx += 1
        slug = f"{base_slug}-{idx}"

    branch = Branch(
        organization_id=ctx.org_id,
        name=payload.name.strip(),
        slug=slug,
        address=payload.address,
        city=payload.city,
        country=payload.country,
        phone=payload.phone,
        email=payload.email,
        timezone=payload.timezone,
    )
    db.add(branch)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="BRANCH_CREATED",
        resource_type="branch",
        resource_id=branch.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(branch)
    return _branch_dict(branch)


@router.get("/branches/{branch_id}")
def get_branch(
    branch_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.BRANCH_READ)),
    db: Session = Depends(get_db),
) -> dict:
    branch = db.execute(
        select(Branch).where(Branch.id == branch_id, Branch.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not branch:
        raise NotFoundError("Branch not found.")
    return _branch_dict(branch)


@router.patch("/branches/{branch_id}")
def update_branch(
    branch_id: uuid.UUID,
    payload: BranchUpdate,
    ctx: AuthContext = Depends(require_permission(Permission.BRANCH_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    branch = db.execute(
        select(Branch).where(Branch.id == branch_id, Branch.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not branch:
        raise NotFoundError("Branch not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(branch, k, v)
    db.commit()
    db.refresh(branch)
    return _branch_dict(branch)


@router.get("/branches/{branch_id}/working-hours")
def get_branch_working_hours(
    branch_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.BRANCH_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    branch = db.execute(
        select(Branch.id).where(Branch.id == branch_id, Branch.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not branch:
        raise NotFoundError("Branch not found.")
    rows = db.execute(
        select(WorkingHours)
        .where(WorkingHours.organization_id == ctx.org_id, WorkingHours.branch_id == branch_id)
        .order_by(WorkingHours.day_of_week.asc())
    ).scalars().all()
    return [
        {
            "day_of_week": r.day_of_week,
            "start_time": r.start_time.strftime("%H:%M"),
            "end_time": r.end_time.strftime("%H:%M"),
            "is_closed": r.is_closed,
        }
        for r in rows
    ]


@router.put("/branches/{branch_id}/working-hours")
def set_branch_working_hours(
    branch_id: uuid.UUID,
    items: list[WorkingHoursItem],
    ctx: AuthContext = Depends(require_permission(Permission.BRANCH_MANAGE)),
    db: Session = Depends(get_db),
) -> list[dict]:
    branch = db.execute(
        select(Branch).where(Branch.id == branch_id, Branch.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not branch:
        raise NotFoundError("Branch not found.")
    for item in items:
        existing = db.execute(
            select(WorkingHours).where(
                WorkingHours.organization_id == ctx.org_id,
                WorkingHours.branch_id == branch_id,
                WorkingHours.day_of_week == item.day_of_week,
            )
        ).scalar_one_or_none()
        if existing:
            existing.start_time = item.start_time
            existing.end_time = item.end_time
            existing.is_closed = item.is_closed
        else:
            db.add(
                WorkingHours(
                    organization_id=ctx.org_id,
                    branch_id=branch_id,
                    day_of_week=item.day_of_week,
                    start_time=item.start_time,
                    end_time=item.end_time,
                    is_closed=item.is_closed,
                )
            )
    db.commit()
    return get_branch_working_hours(branch_id, ctx, db)


# --- Services ---
def _service_dict(s: Service) -> dict:
    return {
        "id": str(s.id),
        "branch_id": str(s.branch_id) if s.branch_id else None,
        "category_id": str(s.category_id) if s.category_id else None,
        "name": s.name,
        "name_am": s.name_am,
        "description": s.description,
        "duration_minutes": s.duration_minutes,
        "buffer_minutes": s.buffer_minutes,
        "price": str(s.price),
        "currency": s.currency,
        "capacity": s.capacity,
        "ticket_prefix": s.ticket_prefix,
        "color": s.color,
        "allow_online_booking": s.allow_online_booking,
        "allow_walk_in": s.allow_walk_in,
        "is_active": s.is_active,
    }


@router.get("/services")
def list_services(
    branch_id: uuid.UUID | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.SERVICE_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = select(Service).where(Service.organization_id == ctx.org_id)
    if branch_id:
        q = q.where((Service.branch_id == branch_id) | (Service.branch_id.is_(None)))
    items = db.execute(q.order_by(Service.name.asc())).scalars().all()
    return [_service_dict(s) for s in items]


@router.post("/services", status_code=201)
def create_service(
    payload: ServiceCreate,
    ctx: AuthContext = Depends(require_permission(Permission.SERVICE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    if payload.branch_id:
        b = db.execute(
            select(Branch.id).where(Branch.id == payload.branch_id, Branch.organization_id == ctx.org_id)
        ).scalar_one_or_none()
        if not b:
            raise NotFoundError("Branch not found in this organization.")
    if payload.category_id:
        cat = db.execute(
            select(ServiceCategory.id).where(
                ServiceCategory.id == payload.category_id,
                ServiceCategory.organization_id == ctx.org_id,
            )
        ).scalar_one_or_none()
        if not cat:
            raise NotFoundError("Service category not found in this organization.")
    svc = Service(
        organization_id=ctx.org_id,
        **payload.model_dump(),
    )
    svc.ticket_prefix = svc.ticket_prefix.upper()
    svc.currency = svc.currency.upper()
    db.add(svc)
    db.commit()
    db.refresh(svc)
    return _service_dict(svc)


@router.get("/services/{service_id}")
def get_service(
    service_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.SERVICE_READ)),
    db: Session = Depends(get_db),
) -> dict:
    svc = db.execute(
        select(Service).where(Service.id == service_id, Service.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not svc:
        raise NotFoundError("Service not found.")
    return _service_dict(svc)


@router.patch("/services/{service_id}")
def update_service(
    service_id: uuid.UUID,
    payload: ServiceUpdate,
    ctx: AuthContext = Depends(require_permission(Permission.SERVICE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    svc = db.execute(
        select(Service).where(Service.id == service_id, Service.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not svc:
        raise NotFoundError("Service not found.")
    updates = payload.model_dump(exclude_unset=True)
    if updates.get("branch_id"):
        b = db.execute(
            select(Branch.id).where(Branch.id == updates["branch_id"], Branch.organization_id == ctx.org_id)
        ).scalar_one_or_none()
        if not b:
            raise NotFoundError("Branch not found in this organization.")
    for k, v in updates.items():
        if k == "ticket_prefix" and v:
            v = v.upper()
        if k == "currency" and v:
            v = v.upper()
        setattr(svc, k, v)
    db.commit()
    db.refresh(svc)
    return _service_dict(svc)


@router.post("/service-categories", status_code=201)
def create_service_category(
    name: str = Query(..., min_length=2, max_length=120),
    ctx: AuthContext = Depends(require_permission(Permission.SERVICE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    cat = ServiceCategory(organization_id=ctx.org_id, name=name.strip())
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return {"id": str(cat.id), "name": cat.name}


# --- Staff ---
def _staff_dict(db: Session, st: StaffProfile) -> dict:
    assigned = db.execute(
        select(ServiceAssignment.service_id).where(ServiceAssignment.staff_id == st.id)
    ).scalars().all()
    return {
        "id": str(st.id),
        "branch_id": str(st.branch_id) if st.branch_id else None,
        "user_id": str(st.user_id) if st.user_id else None,
        "display_name": st.display_name,
        "title": st.title,
        "bio": st.bio,
        "email": st.email,
        "phone": st.phone,
        "is_available_now": st.is_available_now,
        "is_active": st.is_active,
        "service_ids": [str(sid) for sid in assigned],
    }


@router.get("/staff")
def list_staff(
    branch_id: uuid.UUID | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.STAFF_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = select(StaffProfile).where(StaffProfile.organization_id == ctx.org_id)
    if branch_id:
        q = q.where((StaffProfile.branch_id == branch_id) | (StaffProfile.branch_id.is_(None)))
    items = db.execute(q.order_by(StaffProfile.display_name.asc())).scalars().all()
    return [_staff_dict(db, st) for st in items]


@router.post("/staff", status_code=201)
def create_staff(
    request: Request,
    payload: StaffCreate,
    ctx: AuthContext = Depends(require_permission(Permission.STAFF_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    enforce_staff_limit(db, ctx.org_id)
    if payload.branch_id:
        b = db.execute(
            select(Branch.id).where(Branch.id == payload.branch_id, Branch.organization_id == ctx.org_id)
        ).scalar_one_or_none()
        if not b:
            raise NotFoundError("Branch not found.")
    st = StaffProfile(
        organization_id=ctx.org_id,
        branch_id=payload.branch_id,
        user_id=payload.user_id,
        display_name=payload.display_name.strip(),
        title=payload.title,
        bio=payload.bio,
        email=payload.email,
        phone=payload.phone,
    )
    db.add(st)
    db.flush()
    for sid in payload.service_ids:
        svc = db.execute(select(Service.id).where(Service.id == sid, Service.organization_id == ctx.org_id)).scalar_one_or_none()
        if svc:
            db.add(ServiceAssignment(organization_id=ctx.org_id, service_id=svc, staff_id=st.id))
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="STAFF_CREATED",
        resource_type="staff_profile",
        resource_id=st.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(st)
    return _staff_dict(db, st)


@router.get("/staff/{staff_id}")
def get_staff(
    staff_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.STAFF_READ)),
    db: Session = Depends(get_db),
) -> dict:
    st = db.execute(
        select(StaffProfile).where(StaffProfile.id == staff_id, StaffProfile.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not st:
        raise NotFoundError("Staff member not found.")
    return _staff_dict(db, st)


@router.patch("/staff/{staff_id}")
def update_staff(
    staff_id: uuid.UUID,
    payload: StaffUpdate,
    ctx: AuthContext = Depends(require_permission(Permission.STAFF_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    st = db.execute(
        select(StaffProfile).where(StaffProfile.id == staff_id, StaffProfile.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not st:
        raise NotFoundError("Staff member not found.")
    updates = payload.model_dump(exclude_unset=True)
    if updates.get("branch_id"):
        b = db.execute(
            select(Branch.id).where(Branch.id == updates["branch_id"], Branch.organization_id == ctx.org_id)
        ).scalar_one_or_none()
        if not b:
            raise NotFoundError("Branch not found in this organization.")
    service_ids = updates.pop("service_ids", None)
    for k, v in updates.items():
        setattr(st, k, v)
    if service_ids is not None:
        db.execute(
            ServiceAssignment.__table__.delete().where(
                ServiceAssignment.organization_id == ctx.org_id,
                ServiceAssignment.staff_id == st.id,
            )
        )
        for sid in service_ids:
            svc = db.execute(select(Service.id).where(Service.id == sid, Service.organization_id == ctx.org_id)).scalar_one_or_none()
            if svc:
                db.add(ServiceAssignment(organization_id=ctx.org_id, service_id=svc, staff_id=st.id))
    db.commit()
    db.refresh(st)
    return _staff_dict(db, st)


@router.get("/staff/{staff_id}/schedule")
def get_staff_schedule(
    staff_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.STAFF_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    st = db.execute(
        select(StaffProfile).where(StaffProfile.id == staff_id, StaffProfile.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not st:
        raise NotFoundError("Staff member not found.")
    rows = db.execute(
        select(StaffSchedule)
        .where(StaffSchedule.organization_id == ctx.org_id, StaffSchedule.staff_id == staff_id)
        .order_by(StaffSchedule.day_of_week.asc())
    ).scalars().all()
    return [
        {
            "day_of_week": r.day_of_week,
            "start_time": r.start_time.strftime("%H:%M"),
            "end_time": r.end_time.strftime("%H:%M"),
            "break_start": r.break_start.strftime("%H:%M") if r.break_start else None,
            "break_end": r.break_end.strftime("%H:%M") if r.break_end else None,
            "is_day_off": r.is_day_off,
        }
        for r in rows
    ]


@router.put("/staff/{staff_id}/schedule")
def set_staff_schedule(
    staff_id: uuid.UUID,
    items: list[StaffScheduleItem],
    ctx: AuthContext = Depends(require_permission(Permission.STAFF_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    st = db.execute(
        select(StaffProfile).where(StaffProfile.id == staff_id, StaffProfile.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not st:
        raise NotFoundError("Staff member not found.")
    for item in items:
        existing = db.execute(
            select(StaffSchedule).where(
                StaffSchedule.organization_id == ctx.org_id,
                StaffSchedule.staff_id == staff_id,
                StaffSchedule.day_of_week == item.day_of_week,
            )
        ).scalar_one_or_none()
        if existing:
            for k, v in item.model_dump().items():
                setattr(existing, k, v)
        else:
            db.add(StaffSchedule(organization_id=ctx.org_id, staff_id=staff_id, **item.model_dump()))
    db.commit()
    return {"message": "Schedule updated."}


# --- Schedule Exceptions ---
@router.get("/schedule-exceptions")
def list_exceptions(
    ctx: AuthContext = Depends(require_permission(Permission.BRANCH_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    items = db.execute(
        select(ScheduleException)
        .where(ScheduleException.organization_id == ctx.org_id)
        .order_by(ScheduleException.exception_date.desc())
    ).scalars().all()
    return [
        {
            "id": str(e.id),
            "branch_id": str(e.branch_id) if e.branch_id else None,
            "staff_id": str(e.staff_id) if e.staff_id else None,
            "exception_date": e.exception_date.isoformat(),
            "is_closed": e.is_closed,
            "start_time": e.start_time.strftime("%H:%M") if e.start_time else None,
            "end_time": e.end_time.strftime("%H:%M") if e.end_time else None,
            "reason": e.reason,
        }
        for e in items
    ]


@router.post("/schedule-exceptions", status_code=201)
def create_exception(
    payload: ScheduleExceptionCreate,
    ctx: AuthContext = Depends(require_permission(Permission.STAFF_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    if payload.branch_id:
        b = db.execute(
            select(Branch.id).where(Branch.id == payload.branch_id, Branch.organization_id == ctx.org_id)
        ).scalar_one_or_none()
        if not b:
            raise NotFoundError("Branch not found in this organization.")
    if payload.staff_id:
        st = db.execute(
            select(StaffProfile.id).where(
                StaffProfile.id == payload.staff_id, StaffProfile.organization_id == ctx.org_id
            )
        ).scalar_one_or_none()
        if not st:
            raise NotFoundError("Staff member not found in this organization.")
    exc = ScheduleException(organization_id=ctx.org_id, **payload.model_dump())
    db.add(exc)
    db.commit()
    db.refresh(exc)
    return {
        "id": str(exc.id),
        "exception_date": exc.exception_date.isoformat(),
        "is_closed": exc.is_closed,
        "reason": exc.reason,
    }


@router.delete("/schedule-exceptions/{exception_id}")
def delete_exception(
    exception_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.STAFF_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    exc = db.execute(
        select(ScheduleException).where(
            ScheduleException.id == exception_id,
            ScheduleException.organization_id == ctx.org_id,
        )
    ).scalar_one_or_none()
    if not exc:
        raise NotFoundError("Schedule exception not found.")
    db.delete(exc)
    db.commit()
    return {"message": "Schedule exception removed."}


# --- Counters ---
@router.get("/counters")
def list_counters(
    branch_id: uuid.UUID | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = select(ServiceCounter).where(ServiceCounter.organization_id == ctx.org_id)
    if branch_id:
        q = q.where(ServiceCounter.branch_id == branch_id)
    items = db.execute(q.order_by(ServiceCounter.label.asc())).scalars().all()
    return [
        {
            "id": str(c.id),
            "branch_id": str(c.branch_id),
            "label": c.label,
            "current_staff_id": str(c.current_staff_id) if c.current_staff_id else None,
            "is_active": c.is_active,
        }
        for c in items
    ]


@router.post("/counters", status_code=201)
def create_counter(
    payload: CounterCreate,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    b = db.execute(
        select(Branch.id).where(Branch.id == payload.branch_id, Branch.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not b:
        raise NotFoundError("Branch not found in this organization.")
    if payload.current_staff_id:
        st = db.execute(
            select(StaffProfile.id).where(
                StaffProfile.id == payload.current_staff_id, StaffProfile.organization_id == ctx.org_id
            )
        ).scalar_one_or_none()
        if not st:
            raise NotFoundError("Staff member not found in this organization.")
    counter = ServiceCounter(organization_id=ctx.org_id, **payload.model_dump())
    db.add(counter)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ConflictError("A counter with this label already exists in this branch.") from exc
    db.refresh(counter)
    return {"id": str(counter.id), "branch_id": str(counter.branch_id), "label": counter.label}


# --- Customers ---
@router.get("/customers")
def list_customers(
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(require_permission(Permission.CUSTOMER_READ)),
    db: Session = Depends(get_db),
):
    q = select(Customer).where(Customer.organization_id == ctx.org_id, Customer.is_deleted.is_(False))
    if search:
        pattern = f"%{search.strip()}%"
        q = q.where(or_(Customer.full_name.ilike(pattern), Customer.phone.ilike(pattern), Customer.email.ilike(pattern)))
    total = db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
    rows = db.execute(
        q.order_by(Customer.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    items = [
        {
            "id": str(c.id),
            "full_name": c.full_name,
            "phone": c.phone,
            "email": c.email,
            "preferred_language": c.preferred_language,
            "notes": c.notes,
            "created_at": c.created_at.isoformat(),
        }
        for c in rows
    ]
    return PaginatedResponse.build(items=items, total=total, page=page, page_size=page_size)


@router.post("/customers", status_code=201)
def create_customer(
    payload: CustomerCreate,
    ctx: AuthContext = Depends(require_permission(Permission.CUSTOMER_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    norm_phone = normalize_phone(payload.phone)
    if norm_phone:
        dup = db.execute(
            select(Customer.id).where(Customer.organization_id == ctx.org_id, Customer.phone == norm_phone)
        ).scalar_one_or_none()
        if dup:
            raise ConflictError("A customer with this phone number already exists.")
    cust = Customer(
        organization_id=ctx.org_id,
        full_name=payload.full_name.strip(),
        phone=norm_phone,
        email=payload.email.strip().lower() if payload.email else None,
        preferred_language=payload.preferred_language,
        notes=payload.notes,
    )
    db.add(cust)
    db.commit()
    db.refresh(cust)
    return {
        "id": str(cust.id),
        "full_name": cust.full_name,
        "phone": cust.phone,
        "email": cust.email,
        "preferred_language": cust.preferred_language,
        "notes": cust.notes,
    }


@router.patch("/customers/{customer_id}")
def update_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdate,
    ctx: AuthContext = Depends(require_permission(Permission.CUSTOMER_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    cust = db.execute(
        select(Customer).where(
            Customer.id == customer_id,
            Customer.organization_id == ctx.org_id,
            Customer.is_deleted.is_(False),
        )
    ).scalar_one_or_none()
    if not cust:
        raise NotFoundError("Customer not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "phone" in updates:
        norm_phone = normalize_phone(updates["phone"])
        if norm_phone and norm_phone != cust.phone:
            dup = db.execute(
                select(Customer.id).where(
                    Customer.organization_id == ctx.org_id,
                    Customer.phone == norm_phone,
                    Customer.id != cust.id,
                )
            ).scalar_one_or_none()
            if dup:
                raise ConflictError("Another customer already uses this phone number.")
        updates["phone"] = norm_phone
    if "email" in updates and updates["email"]:
        updates["email"] = updates["email"].strip().lower()
    for k, v in updates.items():
        setattr(cust, k, v.strip() if k == "full_name" and v else v)
    db.commit()
    db.refresh(cust)
    return {
        "id": str(cust.id),
        "full_name": cust.full_name,
        "phone": cust.phone,
        "email": cust.email,
        "preferred_language": cust.preferred_language,
        "notes": cust.notes,
    }


@router.get("/customers/{customer_id}/export")
def export_customer_data(
    request: Request,
    customer_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.CUSTOMER_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    cust = db.execute(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not cust:
        raise NotFoundError("Customer not found.")
    appts = db.execute(
        select(Appointment).where(Appointment.organization_id == ctx.org_id, Appointment.customer_id == cust.id)
    ).scalars().all()
    tickets = db.execute(
        select(QueueTicket).where(QueueTicket.organization_id == ctx.org_id, QueueTicket.customer_id == cust.id)
    ).scalars().all()
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="CUSTOMER_DATA_EXPORTED",
        resource_type="customer",
        resource_id=cust.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {
        "customer": {
            "id": str(cust.id),
            "full_name": cust.full_name,
            "phone": cust.phone,
            "email": cust.email,
            "preferred_language": cust.preferred_language,
        },
        "appointments": [
            {"reference_code": a.reference_code, "start_time": a.start_time.isoformat(), "status": a.status}
            for a in appts
        ],
        "queue_tickets": [
            {"ticket_number": t.ticket_number, "service_date": t.service_date.isoformat(), "status": t.status}
            for t in tickets
        ],
    }


@router.delete("/customers/{customer_id}")
def delete_customer(
    request: Request,
    customer_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.CUSTOMER_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    cust = db.execute(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not cust:
        raise NotFoundError("Customer not found.")
    # Soft-anonymize to preserve historical operational integrity while honoring deletion request
    cust.full_name = "Deleted Customer"
    cust.phone = None
    cust.email = None
    cust.notes = ""
    cust.is_deleted = True
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="CUSTOMER_DELETED",
        resource_type="customer",
        resource_id=cust.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"message": "Customer personal data deleted and anonymized."}
