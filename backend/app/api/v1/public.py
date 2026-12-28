import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import NotFoundError
from app.core.rate_limit import limiter
from app.models.auth import Organization
from app.models.base import AppointmentStatus, NotificationChannel, QueueTicketStatus
from app.models.operations import Branch, Service, ServiceCounter, StaffProfile
from app.models.scheduling import Appointment, DisplayToken, Queue, QueueTicket
from app.notifications.service import enqueue_notification, make_idempotency_key
from app.services.audit import record_audit_log
from app.services.platform_admin import enforce_org_not_suspended
from app.services.queue_engine import (
    build_public_display_snapshot,
    estimate_wait_minutes,
    get_ordered_waiting_tickets,
)
from app.services.scheduling import (
    calculate_available_slots,
    create_appointment,
    transition_appointment_status,
)

router = APIRouter(prefix="/public", tags=["public"])


class PublicBookingRequest(BaseModel):
    business_slug: str = Field(min_length=2, max_length=120)
    branch_id: uuid.UUID
    service_id: uuid.UUID
    staff_id: uuid.UUID | None = None
    start_time: datetime
    customer_name: str = Field(min_length=2, max_length=200)
    customer_phone: str | None = Field(default=None, max_length=40)
    customer_email: EmailStr | None = None
    customer_language: str = Field(default="en", pattern="^(en|am)$")
    notes: str = Field(default="", max_length=500)


@router.get("/businesses/{slug}")
@limiter.limit(settings.rate_limit_public_queue)
def get_public_business(request: Request, slug: str, db: Session = Depends(get_db)) -> dict:
    org = db.execute(
        select(Organization).where(Organization.slug == slug, Organization.is_active.is_(True))
    ).scalar_one_or_none()
    if not org:
        raise NotFoundError("Business not found.")

    branches = db.execute(
        select(Branch)
        .where(Branch.organization_id == org.id, Branch.is_active.is_(True))
        .order_by(Branch.is_default.desc(), Branch.name.asc())
    ).scalars().all()
    services = db.execute(
        select(Service)
        .where(
            Service.organization_id == org.id,
            Service.is_active.is_(True),
            Service.allow_online_booking.is_(True),
        )
        .order_by(Service.name.asc())
    ).scalars().all()
    staff = db.execute(
        select(StaffProfile)
        .where(StaffProfile.organization_id == org.id, StaffProfile.is_active.is_(True))
        .order_by(StaffProfile.display_name.asc())
    ).scalars().all()

    return {
        "name": org.name,
        "slug": org.slug,
        "industry": org.industry,
        "description": org.description,
        "default_timezone": org.default_timezone,
        "default_currency": org.default_currency,
        "default_language": org.default_language,
        "branches": [
            {
                "id": str(b.id),
                "name": b.name,
                "slug": b.slug,
                "address": b.address,
                "city": b.city,
                "timezone": b.timezone,
            }
            for b in branches
        ],
        "services": [
            {
                "id": str(s.id),
                "branch_id": str(s.branch_id) if s.branch_id else None,
                "name": s.name,
                "name_am": s.name_am,
                "description": s.description,
                "duration_minutes": s.duration_minutes,
                "price": str(s.price),
                "currency": s.currency,
                "color": s.color,
            }
            for s in services
        ],
        "staff": [
            {
                "id": str(st.id),
                "branch_id": str(st.branch_id) if st.branch_id else None,
                "display_name": st.display_name,
                "title": st.title,
            }
            for st in staff
        ],
    }


@router.get("/availability")
@limiter.limit(settings.rate_limit_public_queue)
def get_public_availability(
    request: Request,
    business_slug: str,
    branch_id: uuid.UUID,
    service_id: uuid.UUID,
    target_date: date = Query(..., alias="date"),
    staff_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
) -> dict:
    org = db.execute(
        select(Organization).where(Organization.slug == business_slug, Organization.is_active.is_(True))
    ).scalar_one_or_none()
    if not org:
        raise NotFoundError("Business not found.")
    slots = calculate_available_slots(
        db,
        organization_id=org.id,
        branch_id=branch_id,
        service_id=service_id,
        target_date=target_date,
        staff_id=staff_id,
        enforce_notice=True,
    )
    return {"date": target_date.isoformat(), "slots": slots}


@router.post("/appointments", status_code=201)
@limiter.limit(settings.rate_limit_public_booking)
def create_public_appointment(
    request: Request, payload: PublicBookingRequest, db: Session = Depends(get_db)
) -> dict:
    org = db.execute(
        select(Organization).where(Organization.slug == payload.business_slug, Organization.is_active.is_(True))
    ).scalar_one_or_none()
    if not org:
        raise NotFoundError("Business not found.")
    enforce_org_not_suspended(org, "disable_appointments")

    appt = create_appointment(
        db,
        organization_id=org.id,
        branch_id=payload.branch_id,
        service_id=payload.service_id,
        staff_id=payload.staff_id,
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        customer_email=payload.customer_email,
        customer_language=payload.customer_language,
        start_time=payload.start_time,
        notes=payload.notes,
        is_public=True,
    )
    svc = db.get(Service, appt.service_id)
    branch = db.get(Branch, appt.branch_id)
    staff = db.get(StaffProfile, appt.staff_id)

    recipient = payload.customer_email or payload.customer_phone
    if recipient:
        ch = NotificationChannel.EMAIL if payload.customer_email else NotificationChannel.SMS
        enqueue_notification(
            db,
            organization_id=org.id,
            event_type="APPOINTMENT_CREATED",
            channel=ch,
            recipient=str(recipient),
            language=payload.customer_language,
            context={
                "business_name": org.name,
                "customer_name": payload.customer_name,
                "service_name": svc.name if svc else "Service",
                "date_time": appt.start_time.isoformat(),
                "reference_code": appt.reference_code,
            },
            idempotency_key=make_idempotency_key("pub_appt", str(appt.id), ch.value),
            customer_id=appt.customer_id,
        )
    db.commit()

    # Return minimal confirmation with opaque token (no sequential IDs or other customers' info)
    return {
        "reference_code": appt.reference_code,
        "public_token": appt.public_token,
        "status": appt.status,
        "business_name": org.name,
        "branch_name": branch.name if branch else "",
        "service_name": svc.name if svc else "",
        "staff_name": staff.display_name if staff else "",
        "start_time": appt.start_time.isoformat(),
        "end_time": appt.end_time.isoformat(),
        "timezone": branch.timezone if branch else org.default_timezone,
    }


class PublicCancelRequest(BaseModel):
    reason: str = Field(default="Cancelled by customer", max_length=255)


class ContactInquiryRequest(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    organization: str | None = Field(default=None, max_length=150)
    phone: str | None = Field(default=None, max_length=40)
    message: str = Field(min_length=5, max_length=2000)


@router.post("/contact", status_code=201)
@limiter.limit(settings.rate_limit_public_booking)
def submit_contact_inquiry(
    request: Request,
    payload: ContactInquiryRequest,
    db: Session = Depends(get_db),
) -> dict:
    ref = f"INQ-{uuid.uuid4().hex[:8].upper()}"
    record_audit_log(
        db,
        organization_id=None,
        actor_id=None,
        action="CONTACT_INQUIRY",
        resource_type="inquiry",
        resource_id=ref,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        details={
            "name": payload.name.strip(),
            "organization": (payload.organization or "").strip(),
            "message_preview": payload.message.strip()[:500],
            "has_phone": bool(payload.phone),
        },
    )
    db.commit()
    return {
        "reference": ref,
        "message": "Your inquiry has been received and logged. Our team will follow up shortly.",
    }


@router.get("/appointments/{public_token}")
@limiter.limit(settings.rate_limit_public_queue)
def get_public_appointment(request: Request, public_token: str, db: Session = Depends(get_db)) -> dict:
    appt = db.execute(
        select(Appointment).where(Appointment.public_token == public_token)
    ).scalar_one_or_none()
    if not appt:
        raise NotFoundError("Appointment not found.")
    org = db.get(Organization, appt.organization_id)
    branch = db.get(Branch, appt.branch_id)
    svc = db.get(Service, appt.service_id)
    staff = db.get(StaffProfile, appt.staff_id)
    return {
        "reference_code": appt.reference_code,
        "status": appt.status,
        "business_name": org.name if org else "",
        "branch_name": branch.name if branch else "",
        "service_name": svc.name if svc else "",
        "staff_name": staff.display_name if staff else "",
        "start_time": appt.start_time.isoformat(),
        "end_time": appt.end_time.isoformat(),
        "duration_minutes": appt.duration_minutes,
        "timezone": branch.timezone if branch else "UTC",
    }


@router.post("/appointments/{public_token}/cancel")
@limiter.limit(settings.rate_limit_public_booking)
def cancel_public_appointment(
    request: Request,
    public_token: str,
    payload: PublicCancelRequest,
    db: Session = Depends(get_db),
) -> dict:
    appt = db.execute(
        select(Appointment).where(Appointment.public_token == public_token)
    ).scalar_one_or_none()
    if not appt:
        raise NotFoundError("Appointment not found.")
    transition_appointment_status(
        db, appt, AppointmentStatus.CANCELLED, actor_id=None, reason=payload.reason
    )
    db.commit()
    return {"reference_code": appt.reference_code, "status": appt.status}


@router.get("/queue-tickets/{token}")
@limiter.limit(settings.rate_limit_public_queue)
def get_public_queue_ticket(request: Request, token: str, db: Session = Depends(get_db)) -> dict:
    """Lookup live queue position using opaque, expiring public ticket token. Zero PII exposed."""
    ticket = db.execute(
        select(QueueTicket).where(QueueTicket.public_token == token)
    ).scalar_one_or_none()
    if not ticket:
        raise NotFoundError("Queue ticket not found.")
    now = datetime.now(timezone.utc)
    if ticket.public_token_expires_at < now:
        raise NotFoundError("Queue ticket link has expired.", code="TICKET_TOKEN_EXPIRED")

    queue = db.get(Queue, ticket.queue_id)
    branch = db.get(Branch, ticket.branch_id)
    svc = db.get(Service, ticket.service_id)
    counter = db.get(ServiceCounter, ticket.counter_id) if ticket.counter_id else None

    ahead = 0
    if queue and ticket.status == QueueTicketStatus.WAITING.value:
        ordered = get_ordered_waiting_tickets(db, queue, service_date=ticket.service_date)
        for idx, t in enumerate(ordered):
            if t.id == ticket.id:
                ahead = idx
                break

    est = (
        estimate_wait_minutes(
            db,
            queue=queue,
            service_duration_minutes=svc.duration_minutes if svc else 20,
            ahead_count=ahead,
        )
        if queue and ticket.status == QueueTicketStatus.WAITING.value
        else {"estimated_minutes": 0, "range_min_minutes": 0, "range_max_minutes": 0, "is_estimate": True}
    )

    return {
        "ticket_number": ticket.ticket_number,
        "status": ticket.status,
        "queue_name": queue.name if queue else "",
        "branch_name": branch.name if branch else "",
        "service_name": svc.name if svc else "",
        "counter_label": counter.label if counter else None,
        "people_ahead": ahead,
        "estimated_wait": est,
        "is_queue_paused": queue.is_paused if queue else False,
        "joined_at": ticket.joined_at.isoformat(),
        "called_at": ticket.called_at.isoformat() if ticket.called_at else None,
        "event_seq": queue.event_seq if queue else 0,
    }


@router.get("/displays/{display_token}")
@limiter.limit(settings.rate_limit_public_queue)
def get_public_display(request: Request, display_token: str, db: Session = Depends(get_db)) -> dict:
    dt = db.execute(
        select(DisplayToken).where(
            DisplayToken.token == display_token,
            DisplayToken.is_active.is_(True),
            DisplayToken.revoked_at.is_(None),
        )
    ).scalar_one_or_none()
    if not dt:
        raise NotFoundError("Display not found or token revoked.", code="INVALID_DISPLAY_TOKEN")
    dt.last_accessed_at = datetime.now(timezone.utc)
    db.commit()
    return build_public_display_snapshot(
        db,
        organization_id=dt.organization_id,
        branch_id=dt.branch_id,
        queue_id=dt.queue_id,
    )
