import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_client_ip, require_permission
from app.core.database import get_db
from app.core.exceptions import ConflictError, NotFoundError
from app.core.utils import get_zoneinfo, slugify
from app.models.base import QueuePolicy, QueueTicketStatus, TicketSource
from app.models.operations import Branch, Customer, Service, ServiceCounter, StaffProfile
from app.models.scheduling import DisplayToken, Queue, QueueTicket
from app.security.crypto import generate_opaque_token
from app.security.rbac import Permission
from app.services.audit import record_audit_log
from app.services.platform_admin import enforce_org_not_suspended
from app.services.queue_engine import (
    call_next_ticket,
    estimate_wait_minutes,
    get_ordered_waiting_tickets,
    issue_queue_ticket,
    set_queue_paused,
    transfer_ticket,
    transition_ticket,
)
from app.services.scheduling import find_or_create_customer

router = APIRouter(tags=["queues"])


class QueueCreate(BaseModel):
    branch_id: uuid.UUID
    service_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=160)
    ticket_prefix: str = Field(default="A", min_length=1, max_length=4)
    policy: QueuePolicy = QueuePolicy.APPOINTMENT_PRIORITY
    max_capacity: int = Field(default=200, ge=1, le=2000)
    appointment_priority_weight: int = Field(default=2, ge=1, le=10)


class QueueTicketCreate(BaseModel):
    queue_id: uuid.UUID
    service_id: uuid.UUID
    customer_id: uuid.UUID | None = None
    customer_name: str | None = Field(default=None, max_length=200)
    customer_phone: str | None = Field(default=None, max_length=40)
    notes: str = Field(default="", max_length=500)
    priority_level: int = Field(default=0, ge=0, le=10)
    priority_class: str = Field(default="NORMAL", max_length=32)


class CallActionRequest(BaseModel):
    staff_id: uuid.UUID | None = None
    counter_id: uuid.UUID | None = None


class TransferRequest(BaseModel):
    target_queue_id: uuid.UUID


class PauseRequest(BaseModel):
    reason: str = Field(default="Temporary pause", max_length=255)


class DisplayTokenCreate(BaseModel):
    branch_id: uuid.UUID
    queue_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=120)


def _queue_dict(db: Session, q: Queue) -> dict:
    branch = db.get(Branch, q.branch_id)
    tz = get_zoneinfo(branch.timezone if branch else "UTC")
    today = datetime.now(timezone.utc).astimezone(tz).date()
    waiting = get_ordered_waiting_tickets(db, q, service_date=today)
    est = estimate_wait_minutes(db, queue=q, service_duration_minutes=20, ahead_count=len(waiting))
    return {
        "id": str(q.id),
        "branch_id": str(q.branch_id),
        "branch_name": branch.name if branch else "",
        "service_id": str(q.service_id) if q.service_id else None,
        "name": q.name,
        "slug": q.slug,
        "ticket_prefix": q.ticket_prefix,
        "policy": q.policy,
        "max_capacity": q.max_capacity,
        "appointment_priority_weight": q.appointment_priority_weight,
        "is_paused": q.is_paused,
        "pause_reason": q.pause_reason,
        "is_active": q.is_active,
        "event_seq": q.event_seq,
        "waiting_count": len(waiting),
        "estimated_wait": est,
    }


def _ticket_dict(db: Session, t: QueueTicket) -> dict:
    cust = db.get(Customer, t.customer_id) if t.customer_id else None
    svc = db.get(Service, t.service_id)
    counter = db.get(ServiceCounter, t.counter_id) if t.counter_id else None
    return {
        "id": str(t.id),
        "branch_id": str(t.branch_id),
        "queue_id": str(t.queue_id),
        "service_id": str(t.service_id),
        "service_name": svc.name if svc else "",
        "customer_id": str(t.customer_id) if t.customer_id else None,
        "customer_name": cust.full_name if cust else "Walk-in Guest",
        "counter_id": str(t.counter_id) if t.counter_id else None,
        "counter_label": counter.label if counter else None,
        "assigned_staff_id": str(t.assigned_staff_id) if t.assigned_staff_id else None,
        "service_date": t.service_date.isoformat(),
        "sequence_number": t.sequence_number,
        "ticket_number": t.ticket_number,
        "public_token": t.public_token,
        "source": t.source,
        "priority_level": t.priority_level,
        "priority_class": t.priority_class,
        "status": t.status,
        "called_count": t.called_count,
        "estimated_wait_minutes": t.estimated_wait_minutes,
        "joined_at": t.joined_at.isoformat(),
        "called_at": t.called_at.isoformat() if t.called_at else None,
        "serving_started_at": t.serving_started_at.isoformat() if t.serving_started_at else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
    }


@router.get("/queues")
def list_queues(
    branch_id: uuid.UUID | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = select(Queue).where(Queue.organization_id == ctx.org_id)
    if branch_id:
        q = q.where(Queue.branch_id == branch_id)
    items = db.execute(q.order_by(Queue.name.asc())).scalars().all()
    return [_queue_dict(db, item) for item in items]


@router.post("/queues", status_code=201)
def create_queue(
    payload: QueueCreate,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    branch = db.execute(
        select(Branch).where(Branch.id == payload.branch_id, Branch.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not branch:
        raise NotFoundError("Branch not found.")
    if payload.service_id:
        svc = db.execute(
            select(Service.id).where(Service.id == payload.service_id, Service.organization_id == ctx.org_id)
        ).scalar_one_or_none()
        if not svc:
            raise NotFoundError("Service not found in this organization.")
    base_slug = slugify(payload.name)
    slug = base_slug
    idx = 1
    while db.execute(
        select(Queue.id).where(
            Queue.organization_id == ctx.org_id,
            Queue.branch_id == payload.branch_id,
            Queue.slug == slug,
        )
    ).scalar_one_or_none():
        idx += 1
        slug = f"{base_slug}-{idx}"

    queue = Queue(
        organization_id=ctx.org_id,
        branch_id=payload.branch_id,
        service_id=payload.service_id,
        name=payload.name.strip(),
        slug=slug,
        ticket_prefix=payload.ticket_prefix.upper(),
        policy=payload.policy.value,
        max_capacity=payload.max_capacity,
        appointment_priority_weight=payload.appointment_priority_weight,
    )
    db.add(queue)
    db.commit()
    db.refresh(queue)
    return _queue_dict(db, queue)


@router.get("/queues/{queue_id}")
def get_queue(
    queue_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_READ)),
    db: Session = Depends(get_db),
) -> dict:
    queue = db.execute(
        select(Queue).where(Queue.id == queue_id, Queue.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not queue:
        raise NotFoundError("Queue not found.")
    return _queue_dict(db, queue)


@router.get("/queues/{queue_id}/tickets")
def list_queue_tickets(
    queue_id: uuid.UUID,
    status: str | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    queue = db.execute(
        select(Queue).where(Queue.id == queue_id, Queue.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not queue:
        raise NotFoundError("Queue not found.")
    q = select(QueueTicket).where(
        QueueTicket.organization_id == ctx.org_id,
        QueueTicket.queue_id == queue_id,
    )
    if status:
        q = q.where(QueueTicket.status == status.upper())
    else:
        q = q.where(
            QueueTicket.status.in_([
                QueueTicketStatus.WAITING.value,
                QueueTicketStatus.CALLED.value,
                QueueTicketStatus.SERVING.value,
            ])
        )
    rows = db.execute(q.order_by(QueueTicket.priority_level.desc(), QueueTicket.joined_at.asc())).scalars().all()
    return [_ticket_dict(db, t) for t in rows]


def _validate_staff_and_counter(
    db: Session, org_id: uuid.UUID, payload: CallActionRequest | None
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    if not payload:
        return None, None
    staff_id = payload.staff_id
    counter_id = payload.counter_id
    if staff_id:
        exists = db.execute(
            select(StaffProfile.id).where(StaffProfile.id == staff_id, StaffProfile.organization_id == org_id)
        ).scalar_one_or_none()
        if not exists:
            raise NotFoundError("Staff member not found in this organization.")
    if counter_id:
        exists = db.execute(
            select(ServiceCounter.id).where(
                ServiceCounter.id == counter_id, ServiceCounter.organization_id == org_id
            )
        ).scalar_one_or_none()
        if not exists:
            raise NotFoundError("Service counter not found in this organization.")
    return staff_id, counter_id


@router.post("/queues/{queue_id}/call-next")
def call_next(
    queue_id: uuid.UUID,
    payload: CallActionRequest | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_OPERATE)),
    db: Session = Depends(get_db),
) -> dict:
    queue = db.execute(
        select(Queue).where(Queue.id == queue_id, Queue.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not queue:
        raise NotFoundError("Queue not found.")
    staff_id, counter_id = _validate_staff_and_counter(db, ctx.org_id, payload)
    ticket = call_next_ticket(
        db,
        queue=queue,
        staff_id=staff_id,
        counter_id=counter_id,
        actor_id=ctx.user.id,
    )
    db.commit()
    db.refresh(ticket)
    return _ticket_dict(db, ticket)


@router.post("/queues/{queue_id}/pause")
def pause_queue(
    request: Request,
    queue_id: uuid.UUID,
    payload: PauseRequest,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_OPERATE)),
    db: Session = Depends(get_db),
) -> dict:
    queue = db.execute(
        select(Queue).where(Queue.id == queue_id, Queue.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not queue:
        raise NotFoundError("Queue not found.")
    set_queue_paused(db, queue=queue, paused=True, reason=payload.reason, actor_id=ctx.user.id)
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="QUEUE_PAUSED",
        resource_type="queue",
        resource_id=queue.id,
        ip_address=get_client_ip(request),
        details={"reason": payload.reason},
    )
    db.commit()
    return _queue_dict(db, queue)


@router.post("/queues/{queue_id}/resume")
def resume_queue(
    request: Request,
    queue_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_OPERATE)),
    db: Session = Depends(get_db),
) -> dict:
    queue = db.execute(
        select(Queue).where(Queue.id == queue_id, Queue.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not queue:
        raise NotFoundError("Queue not found.")
    set_queue_paused(db, queue=queue, paused=False, actor_id=ctx.user.id)
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="QUEUE_RESUMED",
        resource_type="queue",
        resource_id=queue.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return _queue_dict(db, queue)


@router.post("/queue-tickets", status_code=201)
def create_walkin_ticket(
    request: Request,
    payload: QueueTicketCreate,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_OPERATE)),
    db: Session = Depends(get_db),
) -> dict:
    if ctx.organization:
        enforce_org_not_suspended(ctx.organization, "disable_queue")
    queue = db.execute(
        select(Queue).where(Queue.id == payload.queue_id, Queue.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not queue:
        raise NotFoundError("Queue not found.")
    svc = db.execute(
        select(Service).where(Service.id == payload.service_id, Service.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not svc:
        raise NotFoundError("Service not found.")

    # Priority override requires explicit permission + audit record
    priority_level = 0
    priority_class = "NORMAL"
    if payload.priority_level > 0 or payload.priority_class.upper() != "NORMAL":
        ctx.require_permission(Permission.QUEUE_PRIORITY_OVERRIDE)
        priority_level = payload.priority_level
        priority_class = payload.priority_class.upper()
        record_audit_log(
            db,
            organization_id=ctx.org_id,
            actor_id=ctx.user.id,
            action="QUEUE_PRIORITY_OVERRIDDEN",
            resource_type="queue_ticket",
            ip_address=get_client_ip(request),
            details={"priority_level": priority_level, "priority_class": priority_class},
        )

    customer_id = payload.customer_id
    if customer_id:
        cust_exists = db.execute(
            select(Customer.id).where(
                Customer.id == customer_id,
                Customer.organization_id == ctx.org_id,
                Customer.is_deleted.is_(False),
            )
        ).scalar_one_or_none()
        if not cust_exists:
            raise NotFoundError("Customer not found in this organization.")
    elif payload.customer_name:
        cust = find_or_create_customer(
            db,
            organization_id=ctx.org_id,
            full_name=payload.customer_name,
            phone=payload.customer_phone,
            email=None,
        )
        customer_id = cust.id

    ticket = issue_queue_ticket(
        db,
        queue=queue,
        service=svc,
        customer_id=customer_id,
        source=TicketSource.WALK_IN,
        priority_level=priority_level,
        priority_class=priority_class,
        actor_id=ctx.user.id,
        notes=payload.notes,
    )
    db.commit()
    db.refresh(ticket)
    return _ticket_dict(db, ticket)


@router.get("/queue-tickets/{ticket_id}")
def get_ticket(
    ticket_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_READ)),
    db: Session = Depends(get_db),
) -> dict:
    ticket = db.execute(
        select(QueueTicket).where(QueueTicket.id == ticket_id, QueueTicket.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not ticket:
        raise NotFoundError("Queue ticket not found.")
    return _ticket_dict(db, ticket)


def _get_ticket_for_action(db: Session, ctx: AuthContext, ticket_id: uuid.UUID) -> QueueTicket:
    ticket = db.execute(
        select(QueueTicket).where(QueueTicket.id == ticket_id, QueueTicket.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not ticket:
        raise NotFoundError("Queue ticket not found.")
    return ticket


@router.post("/queue-tickets/{ticket_id}/call")
def call_ticket(
    ticket_id: uuid.UUID,
    payload: CallActionRequest | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_OPERATE)),
    db: Session = Depends(get_db),
) -> dict:
    t = _get_ticket_for_action(db, ctx, ticket_id)
    staff_id, counter_id = _validate_staff_and_counter(db, ctx.org_id, payload)
    transition_ticket(
        db,
        ticket=t,
        target_status=QueueTicketStatus.CALLED,
        actor_id=ctx.user.id,
        staff_id=staff_id,
        counter_id=counter_id,
    )
    db.commit()
    db.refresh(t)
    return _ticket_dict(db, t)


@router.post("/queue-tickets/{ticket_id}/start")
def start_ticket(
    ticket_id: uuid.UUID,
    payload: CallActionRequest | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_OPERATE)),
    db: Session = Depends(get_db),
) -> dict:
    t = _get_ticket_for_action(db, ctx, ticket_id)
    staff_id, counter_id = _validate_staff_and_counter(db, ctx.org_id, payload)
    transition_ticket(
        db,
        ticket=t,
        target_status=QueueTicketStatus.SERVING,
        actor_id=ctx.user.id,
        staff_id=staff_id,
        counter_id=counter_id,
    )
    db.commit()
    db.refresh(t)
    return _ticket_dict(db, t)


@router.post("/queue-tickets/{ticket_id}/complete")
def complete_ticket(
    ticket_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_OPERATE)),
    db: Session = Depends(get_db),
) -> dict:
    t = _get_ticket_for_action(db, ctx, ticket_id)
    transition_ticket(db, ticket=t, target_status=QueueTicketStatus.COMPLETED, actor_id=ctx.user.id)
    db.commit()
    db.refresh(t)
    return _ticket_dict(db, t)


@router.post("/queue-tickets/{ticket_id}/skip")
def skip_ticket(
    ticket_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_OPERATE)),
    db: Session = Depends(get_db),
) -> dict:
    t = _get_ticket_for_action(db, ctx, ticket_id)
    transition_ticket(db, ticket=t, target_status=QueueTicketStatus.SKIPPED, actor_id=ctx.user.id)
    db.commit()
    db.refresh(t)
    return _ticket_dict(db, t)


@router.post("/queue-tickets/{ticket_id}/cancel")
def cancel_ticket(
    ticket_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_OPERATE)),
    db: Session = Depends(get_db),
) -> dict:
    t = _get_ticket_for_action(db, ctx, ticket_id)
    transition_ticket(db, ticket=t, target_status=QueueTicketStatus.CANCELLED, actor_id=ctx.user.id)
    db.commit()
    db.refresh(t)
    return _ticket_dict(db, t)


@router.post("/queue-tickets/{ticket_id}/transfer")
def transfer(
    ticket_id: uuid.UUID,
    payload: TransferRequest,
    ctx: AuthContext = Depends(require_permission(Permission.QUEUE_OPERATE)),
    db: Session = Depends(get_db),
) -> dict:
    t = _get_ticket_for_action(db, ctx, ticket_id)
    target_q = db.execute(
        select(Queue).where(Queue.id == payload.target_queue_id, Queue.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not target_q:
        raise NotFoundError("Target queue not found.")
    transfer_ticket(db, ticket=t, target_queue=target_q, actor_id=ctx.user.id)
    db.commit()
    db.refresh(t)
    return _ticket_dict(db, t)


# --- Public Display Tokens ---
@router.get("/display-tokens")
def list_display_tokens(
    ctx: AuthContext = Depends(require_permission(Permission.DISPLAY_MANAGE)),
    db: Session = Depends(get_db),
) -> list[dict]:
    items = db.execute(
        select(DisplayToken).where(DisplayToken.organization_id == ctx.org_id).order_by(DisplayToken.created_at.desc())
    ).scalars().all()
    return [
        {
            "id": str(d.id),
            "branch_id": str(d.branch_id),
            "queue_id": str(d.queue_id) if d.queue_id else None,
            "name": d.name,
            "token": d.token,
            "is_active": d.is_active,
            "revoked_at": d.revoked_at.isoformat() if d.revoked_at else None,
        }
        for d in items
    ]


@router.post("/display-tokens", status_code=201)
def create_display_token(
    request: Request,
    payload: DisplayTokenCreate,
    ctx: AuthContext = Depends(require_permission(Permission.DISPLAY_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    branch = db.execute(
        select(Branch).where(Branch.id == payload.branch_id, Branch.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not branch:
        raise NotFoundError("Branch not found.")
    if payload.queue_id:
        q = db.execute(
            select(Queue.id).where(Queue.id == payload.queue_id, Queue.organization_id == ctx.org_id)
        ).scalar_one_or_none()
        if not q:
            raise NotFoundError("Queue not found in this organization.")
    dt = DisplayToken(
        organization_id=ctx.org_id,
        branch_id=payload.branch_id,
        queue_id=payload.queue_id,
        name=payload.name.strip(),
        token=generate_opaque_token(24),
        is_active=True,
    )
    db.add(dt)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="DISPLAY_TOKEN_CREATED",
        resource_type="display_token",
        resource_id=dt.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {
        "id": str(dt.id),
        "name": dt.name,
        "token": dt.token,
        "is_active": dt.is_active,
        "display_url": f"/display/{dt.token}",
    }


@router.post("/display-tokens/{token_id}/revoke")
def revoke_display_token(
    request: Request,
    token_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.DISPLAY_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    dt = db.execute(
        select(DisplayToken).where(DisplayToken.id == token_id, DisplayToken.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not dt:
        raise NotFoundError("Display token not found.")
    dt.is_active = False
    dt.revoked_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="DISPLAY_TOKEN_REVOKED",
        resource_type="display_token",
        resource_id=dt.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"message": "Display token revoked."}
