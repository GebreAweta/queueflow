import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_client_ip, require_permission
from app.core.database import get_db
from app.core.exceptions import ConflictError, NotFoundError
from app.core.utils import get_zoneinfo
from app.models.base import AppointmentStatus, NotificationChannel, TicketSource
from app.models.operations import Branch, Customer, Service, StaffProfile
from app.models.scheduling import Appointment, Queue
from app.notifications.service import enqueue_notification, make_idempotency_key
from app.schemas.common import PaginatedResponse
from app.security.rbac import Permission
from app.services.audit import record_audit_log
from app.services.platform_admin import enforce_org_not_suspended
from app.services.queue_engine import issue_queue_ticket
from app.services.scheduling import (
    calculate_available_slots,
    create_appointment,
    reschedule_appointment,
    transition_appointment_status,
)

router = APIRouter(tags=["appointments"])


class AppointmentCreate(BaseModel):
    branch_id: uuid.UUID
    service_id: uuid.UUID
    staff_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    customer_name: str | None = Field(default=None, max_length=200)
    customer_phone: str | None = Field(default=None, max_length=40)
    customer_email: EmailStr | None = None
    customer_language: str = Field(default="en", pattern="^(en|am)$")
    start_time: datetime
    notes: str = Field(default="", max_length=1000)


class AppointmentPatch(BaseModel):
    notes: str | None = Field(default=None, max_length=1000)
    status: AppointmentStatus | None = None


class CancelRequest(BaseModel):
    reason: str = Field(default="", max_length=255)


class RescheduleRequest(BaseModel):
    new_start_time: datetime
    new_staff_id: uuid.UUID | None = None
    reason: str = Field(default="", max_length=255)


class CheckInRequest(BaseModel):
    queue_id: uuid.UUID | None = None


def _appt_dict(db: Session, a: Appointment) -> dict:
    branch = db.get(Branch, a.branch_id)
    service = db.get(Service, a.service_id)
    staff = db.get(StaffProfile, a.staff_id)
    cust = db.get(Customer, a.customer_id)
    return {
        "id": str(a.id),
        "branch_id": str(a.branch_id),
        "branch_name": branch.name if branch else "",
        "timezone": branch.timezone if branch else "UTC",
        "service_id": str(a.service_id),
        "service_name": service.name if service else "",
        "service_color": service.color if service else "#2563eb",
        "staff_id": str(a.staff_id),
        "staff_name": staff.display_name if staff else "",
        "customer_id": str(a.customer_id),
        "customer_name": cust.full_name if cust else "",
        "customer_phone": cust.phone if cust else None,
        "reference_code": a.reference_code,
        "public_token": a.public_token,
        "start_time": a.start_time.isoformat(),
        "end_time": a.end_time.isoformat(),
        "duration_minutes": a.duration_minutes,
        "buffer_minutes": a.buffer_minutes,
        "status": a.status,
        "notes": a.notes,
        "cancellation_reason": a.cancellation_reason,
        "checked_in_at": a.checked_in_at.isoformat() if a.checked_in_at else None,
        "created_at": a.created_at.isoformat(),
    }


@router.get("/availability")
def get_availability(
    branch_id: uuid.UUID,
    service_id: uuid.UUID,
    target_date: date = Query(..., alias="date"),
    staff_id: uuid.UUID | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.APPOINTMENT_READ)),
    db: Session = Depends(get_db),
) -> dict:
    slots = calculate_available_slots(
        db,
        organization_id=ctx.org_id,
        branch_id=branch_id,
        service_id=service_id,
        target_date=target_date,
        staff_id=staff_id,
        enforce_notice=False,
    )
    return {"date": target_date.isoformat(), "slots": slots}


@router.get("/appointments")
def list_appointments(
    branch_id: uuid.UUID | None = None,
    service_id: uuid.UUID | None = None,
    staff_id: uuid.UUID | None = None,
    status: str | None = None,
    target_date: date | None = Query(default=None, alias="date"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(require_permission(Permission.APPOINTMENT_READ)),
    db: Session = Depends(get_db),
):
    q = select(Appointment).where(Appointment.organization_id == ctx.org_id)
    if branch_id:
        q = q.where(Appointment.branch_id == branch_id)
    if service_id:
        q = q.where(Appointment.service_id == service_id)
    if staff_id:
        q = q.where(Appointment.staff_id == staff_id)
    if status:
        q = q.where(Appointment.status == status.upper())
    if target_date:
        tz = get_zoneinfo(ctx.organization.default_timezone if ctx.organization else "UTC")
        day_start = datetime.combine(target_date, time.min, tzinfo=tz).astimezone(timezone.utc)
        day_end = datetime.combine(target_date + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
        q = q.where(Appointment.start_time >= day_start, Appointment.start_time < day_end)

    total = db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
    rows = db.execute(
        q.order_by(Appointment.start_time.asc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return PaginatedResponse.build(
        items=[_appt_dict(db, a) for a in rows], total=total, page=page, page_size=page_size
    )


@router.post("/appointments", status_code=201)
def create_staff_appointment(
    request: Request,
    payload: AppointmentCreate,
    ctx: AuthContext = Depends(require_permission(Permission.APPOINTMENT_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    if ctx.organization:
        enforce_org_not_suspended(ctx.organization, "disable_appointments")
    appt = create_appointment(
        db,
        organization_id=ctx.org_id,
        branch_id=payload.branch_id,
        service_id=payload.service_id,
        staff_id=payload.staff_id,
        customer_id=payload.customer_id,
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        customer_email=payload.customer_email,
        customer_language=payload.customer_language,
        start_time=payload.start_time,
        notes=payload.notes,
        created_by_id=ctx.user.id,
        is_public=False,
    )
    cust = db.get(Customer, appt.customer_id)
    svc = db.get(Service, appt.service_id)
    if cust and (cust.email or cust.phone):
        ch = NotificationChannel.EMAIL if cust.email else NotificationChannel.SMS
        enqueue_notification(
            db,
            organization_id=ctx.org_id,
            event_type="APPOINTMENT_CREATED",
            channel=ch,
            recipient=cust.email or cust.phone or "",
            language=cust.preferred_language,
            context={
                "business_name": ctx.organization.name if ctx.organization else "QueueFlow",
                "customer_name": cust.full_name,
                "service_name": svc.name if svc else "Service",
                "date_time": appt.start_time.isoformat(),
                "reference_code": appt.reference_code,
            },
            idempotency_key=make_idempotency_key("appt_created", str(appt.id), ch.value),
            customer_id=cust.id,
        )
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="APPOINTMENT_CREATED",
        resource_type="appointment",
        resource_id=appt.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(appt)
    return _appt_dict(db, appt)


@router.get("/appointments/{appointment_id}")
def get_appointment(
    appointment_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.APPOINTMENT_READ)),
    db: Session = Depends(get_db),
) -> dict:
    appt = db.execute(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not appt:
        raise NotFoundError("Appointment not found.")
    return _appt_dict(db, appt)


@router.patch("/appointments/{appointment_id}")
def update_appointment(
    appointment_id: uuid.UUID,
    payload: AppointmentPatch,
    ctx: AuthContext = Depends(require_permission(Permission.APPOINTMENT_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    appt = db.execute(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not appt:
        raise NotFoundError("Appointment not found.")
    if payload.notes is not None:
        appt.notes = payload.notes
    if payload.status is not None and payload.status.value != appt.status:
        transition_appointment_status(db, appt, payload.status, actor_id=ctx.user.id)
    db.commit()
    db.refresh(appt)
    return _appt_dict(db, appt)


@router.post("/appointments/{appointment_id}/cancel")
def cancel_appointment(
    request: Request,
    appointment_id: uuid.UUID,
    payload: CancelRequest,
    ctx: AuthContext = Depends(require_permission(Permission.APPOINTMENT_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    appt = db.execute(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not appt:
        raise NotFoundError("Appointment not found.")
    transition_appointment_status(
        db, appt, AppointmentStatus.CANCELLED, actor_id=ctx.user.id, reason=payload.reason
    )
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="APPOINTMENT_CANCELLED",
        resource_type="appointment",
        resource_id=appt.id,
        ip_address=get_client_ip(request),
        details={"reason": payload.reason},
    )
    db.commit()
    db.refresh(appt)
    return _appt_dict(db, appt)


@router.post("/appointments/{appointment_id}/reschedule")
def reschedule(
    appointment_id: uuid.UUID,
    payload: RescheduleRequest,
    ctx: AuthContext = Depends(require_permission(Permission.APPOINTMENT_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    appt = db.execute(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not appt:
        raise NotFoundError("Appointment not found.")
    reschedule_appointment(
        db,
        appt,
        new_start_time=payload.new_start_time,
        new_staff_id=payload.new_staff_id,
        actor_id=ctx.user.id,
        reason=payload.reason,
    )
    db.commit()
    db.refresh(appt)
    return _appt_dict(db, appt)


@router.post("/appointments/{appointment_id}/check-in")
def check_in_appointment(
    appointment_id: uuid.UUID,
    payload: CheckInRequest | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.APPOINTMENT_CHECKIN)),
    db: Session = Depends(get_db),
) -> dict:
    appt = db.execute(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not appt:
        raise NotFoundError("Appointment not found.")
    transition_appointment_status(
        db, appt, AppointmentStatus.CHECKED_IN, actor_id=ctx.user.id, reason="Customer checked in"
    )

    queue: Queue | None = None
    if payload and payload.queue_id:
        queue = db.execute(
            select(Queue).where(Queue.id == payload.queue_id, Queue.organization_id == ctx.org_id)
        ).scalar_one_or_none()
    if not queue:
        queue = db.execute(
            select(Queue).where(
                Queue.organization_id == ctx.org_id,
                Queue.branch_id == appt.branch_id,
                Queue.is_active.is_(True),
            )
        ).scalars().first()
    if not queue:
        raise ConflictError("No active queue found for this branch.")

    svc = db.get(Service, appt.service_id)
    ticket = issue_queue_ticket(
        db,
        queue=queue,
        service=svc,
        customer_id=appt.customer_id,
        appointment_id=appt.id,
        source=TicketSource.APPOINTMENT,
        priority_level=2,
        priority_class="APPOINTMENT",
        actor_id=ctx.user.id,
    )
    db.commit()
    return {
        "appointment": _appt_dict(db, appt),
        "queue_ticket": {
            "id": str(ticket.id),
            "ticket_number": ticket.ticket_number,
            "public_token": ticket.public_token,
            "status": ticket.status,
            "estimated_wait_minutes": ticket.estimated_wait_minutes,
        },
    }


@router.post("/appointments/{appointment_id}/no-show")
def mark_no_show(
    appointment_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.APPOINTMENT_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    appt = db.execute(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not appt:
        raise NotFoundError("Appointment not found.")
    transition_appointment_status(db, appt, AppointmentStatus.NO_SHOW, actor_id=ctx.user.id)
    db.commit()
    db.refresh(appt)
    return _appt_dict(db, appt)
