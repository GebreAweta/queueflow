import statistics
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import ConflictError, NotFoundError
from app.core.utils import get_zoneinfo
from app.models.base import (
    QUEUE_TICKET_TRANSITIONS,
    AppointmentStatus,
    QueuePolicy,
    QueueTicketStatus,
    TicketSource,
)
from app.models.operations import Branch, Service, ServiceCounter, StaffProfile
from app.models.scheduling import (
    Appointment,
    AppointmentHistory,
    Queue,
    QueueDailyCounter,
    QueueEvent,
    QueueTicket,
)
from app.security.crypto import generate_opaque_token
from app.services.redis_client import publish_event


def _branch_today(db: Session, branch_id: uuid.UUID) -> date:
    branch = db.get(Branch, branch_id)
    tz = get_zoneinfo(branch.timezone if branch else settings.default_timezone)
    return datetime.now(timezone.utc).astimezone(tz).date()


def allocate_next_sequence(
    db: Session, *, organization_id: uuid.UUID, queue_id: uuid.UUID, service_date: date
) -> int:
    """Atomically increment and return the daily ticket sequence for a queue.

    Uses PostgreSQL INSERT ... ON CONFLICT DO UPDATE RETURNING so concurrent
    walk-in or check-in requests never receive duplicate ticket numbers.
    """
    stmt = (
        pg_insert(QueueDailyCounter)
        .values(
            id=uuid.uuid4(),
            organization_id=organization_id,
            queue_id=queue_id,
            service_date=service_date,
            last_number=1,
        )
        .on_conflict_do_update(
            constraint="uq_queue_daily_counter",
            set_={"last_number": QueueDailyCounter.last_number + 1},
        )
        .returning(QueueDailyCounter.last_number)
    )
    return int(db.execute(stmt).scalar_one())


def _record_queue_event(
    db: Session,
    *,
    queue: Queue,
    event_type: str,
    ticket: QueueTicket | None = None,
    actor_id: uuid.UUID | None = None,
    payload: dict | None = None,
) -> QueueEvent:
    # Increment queue monotonic sequence atomically
    locked_q = db.execute(
        select(Queue).where(Queue.id == queue.id).with_for_update()
    ).scalar_one()
    locked_q.event_seq += 1
    seq = locked_q.event_seq

    # Never put PII (names, phones, emails) into broadcast queue events!
    safe_payload = {
        "queue_id": str(queue.id),
        "branch_id": str(queue.branch_id),
        "sequence_number": seq,
        **(payload or {}),
    }
    if ticket:
        safe_payload.update({
            "ticket_id": str(ticket.id),
            "ticket_number": ticket.ticket_number,
            "status": ticket.status,
            "priority_class": ticket.priority_class,
        })

    evt = QueueEvent(
        organization_id=queue.organization_id,
        branch_id=queue.branch_id,
        queue_id=queue.id,
        ticket_id=ticket.id if ticket else None,
        actor_id=actor_id,
        event_type=event_type,
        sequence_number=seq,
        payload=safe_payload,
    )
    db.add(evt)
    db.flush()

    message = {
        "type": event_type,
        "seq": seq,
        "organization_id": str(queue.organization_id),
        "branch_id": str(queue.branch_id),
        "queue_id": str(queue.id),
        "data": safe_payload,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    # Private org/branch channel
    publish_event(f"org:{queue.organization_id}:branch:{queue.branch_id}", message)
    # Public anonymized display channel (strictly zero PII)
    publish_event(f"display:branch:{queue.branch_id}", message)
    return evt


def estimate_wait_minutes(
    db: Session,
    *,
    queue: Queue,
    service_duration_minutes: int,
    ahead_count: int,
) -> dict:
    """Estimate waiting time using active staff, historical service times, and queue depth.

    Always returned as an approximate range labeled as an estimate.
    """
    available_staff_count = db.execute(
        select(func.count(StaffProfile.id)).where(
            StaffProfile.organization_id == queue.organization_id,
            StaffProfile.is_active.is_(True),
            StaffProfile.is_available_now.is_(True),
            (StaffProfile.branch_id == queue.branch_id) | (StaffProfile.branch_id.is_(None)),
        )
    ).scalar_one()
    effective_staff = max(1, available_staff_count)

    # Historical average from recently completed tickets in this queue
    recent_completed = db.execute(
        select(QueueTicket.serving_started_at, QueueTicket.completed_at)
        .where(
            QueueTicket.queue_id == queue.id,
            QueueTicket.status == QueueTicketStatus.COMPLETED.value,
            QueueTicket.serving_started_at.is_not(None),
            QueueTicket.completed_at.is_not(None),
        )
        .order_by(QueueTicket.completed_at.desc())
        .limit(30)
    ).all()

    durations = [
        (row.completed_at - row.serving_started_at).total_seconds() / 60.0
        for row in recent_completed
        if row.completed_at and row.serving_started_at and row.completed_at > row.serving_started_at
    ]
    if durations:
        # Blend historical median with configured service duration for stability
        avg_service = (statistics.median(durations) * 0.6) + (service_duration_minutes * 0.4)
    else:
        avg_service = float(service_duration_minutes)

    base_wait = max(0, int(round((ahead_count * avg_service) / effective_staff)))
    low = max(0, int(base_wait * 0.8))
    high = max(low + (5 if ahead_count > 0 else 0), int(round(base_wait * 1.25)))
    return {
        "estimated_minutes": base_wait,
        "range_min_minutes": low,
        "range_max_minutes": high,
        "available_staff": available_staff_count,
        "ahead_count": ahead_count,
        "is_estimate": True,
    }


def issue_queue_ticket(
    db: Session,
    *,
    queue: Queue,
    service: Service,
    customer_id: uuid.UUID | None = None,
    appointment_id: uuid.UUID | None = None,
    source: TicketSource = TicketSource.WALK_IN,
    priority_level: int = 0,
    priority_class: str = "NORMAL",
    actor_id: uuid.UUID | None = None,
    notes: str = "",
) -> QueueTicket:
    if queue.is_paused:
        raise ConflictError(
            f"Queue '{queue.name}' is currently paused: {queue.pause_reason or 'temporary hold'}.",
            code="QUEUE_PAUSED",
        )

    service_date = _branch_today(db, queue.branch_id)
    active_count = db.execute(
        select(func.count(QueueTicket.id)).where(
            QueueTicket.queue_id == queue.id,
            QueueTicket.service_date == service_date,
            QueueTicket.status.in_([QueueTicketStatus.WAITING.value, QueueTicketStatus.CALLED.value]),
        )
    ).scalar_one()
    if active_count >= queue.max_capacity:
        raise ConflictError("Queue has reached maximum capacity.", code="QUEUE_FULL")

    seq_num = allocate_next_sequence(
        db,
        organization_id=queue.organization_id,
        queue_id=queue.id,
        service_date=service_date,
    )
    prefix = (service.ticket_prefix or queue.ticket_prefix or "A").upper()[:4]
    ticket_number = f"{prefix}-{seq_num:03d}"

    now = datetime.now(timezone.utc)
    est = estimate_wait_minutes(
        db,
        queue=queue,
        service_duration_minutes=service.duration_minutes,
        ahead_count=active_count,
    )

    ticket = QueueTicket(
        organization_id=queue.organization_id,
        branch_id=queue.branch_id,
        queue_id=queue.id,
        service_id=service.id,
        customer_id=customer_id,
        appointment_id=appointment_id,
        service_date=service_date,
        sequence_number=seq_num,
        ticket_number=ticket_number,
        public_token=generate_opaque_token(24),
        public_token_expires_at=now + timedelta(hours=settings.public_ticket_ttl_hours),
        source=source.value,
        priority_level=priority_level,
        priority_class=priority_class,
        status=QueueTicketStatus.WAITING.value,
        joined_at=now,
        estimated_wait_minutes=est["estimated_minutes"],
        notes=notes[:500],
    )
    db.add(ticket)
    db.flush()

    _record_queue_event(
        db,
        queue=queue,
        event_type="QUEUE_TICKET_CREATED",
        ticket=ticket,
        actor_id=actor_id,
        payload={"estimated_wait_minutes": est["estimated_minutes"], "source": source.value},
    )
    return ticket


def get_ordered_waiting_tickets(db: Session, queue: Queue, service_date: date | None = None) -> list[QueueTicket]:
    sdate = service_date or _branch_today(db, queue.branch_id)
    waiting = list(
        db.execute(
            select(QueueTicket)
            .where(
                QueueTicket.queue_id == queue.id,
                QueueTicket.service_date == sdate,
                QueueTicket.status == QueueTicketStatus.WAITING.value,
            )
            .order_by(QueueTicket.joined_at.asc(), QueueTicket.sequence_number.asc())
        ).scalars().all()
    )
    if queue.policy == QueuePolicy.FIFO.value:
        return waiting

    if queue.policy == QueuePolicy.APPOINTMENT_PRIORITY.value:
        return sorted(
            waiting,
            key=lambda t: (
                0 if t.source == TicketSource.APPOINTMENT.value else 1,
                -t.priority_level,
                t.joined_at,
                t.sequence_number,
            ),
        )

    # WEIGHTED_PRIORITY with anti-starvation
    priority_group = [t for t in waiting if t.priority_level > 0 or t.source == TicketSource.APPOINTMENT.value]
    normal_group = [t for t in waiting if t not in priority_group]
    priority_group.sort(key=lambda t: (-t.priority_level, t.joined_at, t.sequence_number))

    weight = max(1, queue.appointment_priority_weight)
    ordered: list[QueueTicket] = []
    pi = 0
    ni = 0
    streak = queue.priority_served_streak
    while pi < len(priority_group) or ni < len(normal_group):
        if pi < len(priority_group) and (streak < weight or ni >= len(normal_group)):
            ordered.append(priority_group[pi])
            pi += 1
            streak += 1
        elif ni < len(normal_group):
            ordered.append(normal_group[ni])
            ni += 1
            streak = 0
    return ordered


def call_next_ticket(
    db: Session,
    *,
    queue: Queue,
    staff_id: uuid.UUID | None = None,
    counter_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
) -> QueueTicket:
    locked_queue = db.execute(select(Queue).where(Queue.id == queue.id).with_for_update()).scalar_one()
    if locked_queue.is_paused:
        raise ConflictError("Queue is paused. Resume queue before calling the next customer.", code="QUEUE_PAUSED")

    ordered = get_ordered_waiting_tickets(db, locked_queue)
    if not ordered:
        raise NotFoundError("No waiting customers in this queue.", code="QUEUE_EMPTY")

    next_ticket = ordered[0]
    # Re-fetch with row lock to avoid two counters calling the same ticket
    ticket = db.execute(
        select(QueueTicket)
        .where(QueueTicket.id == next_ticket.id, QueueTicket.status == QueueTicketStatus.WAITING.value)
        .with_for_update()
    ).scalar_one_or_none()
    if not ticket:
        raise ConflictError("Selected ticket was already called. Please retry.", code="TICKET_RACE")

    now = datetime.now(timezone.utc)
    ticket.status = QueueTicketStatus.CALLED.value
    ticket.called_at = now
    ticket.called_count += 1
    if staff_id:
        ticket.assigned_staff_id = staff_id
    if counter_id:
        ticket.counter_id = counter_id

    if ticket.priority_level > 0 or ticket.source == TicketSource.APPOINTMENT.value:
        locked_queue.priority_served_streak += 1
    else:
        locked_queue.priority_served_streak = 0

    db.flush()
    counter_label = None
    if counter_id:
        c = db.get(ServiceCounter, counter_id)
        counter_label = c.label if c else None

    _record_queue_event(
        db,
        queue=locked_queue,
        event_type="QUEUE_TICKET_CALLED",
        ticket=ticket,
        actor_id=actor_id,
        payload={"counter_label": counter_label, "called_count": ticket.called_count},
    )
    return ticket


def transition_ticket(
    db: Session,
    *,
    ticket: QueueTicket,
    target_status: QueueTicketStatus,
    actor_id: uuid.UUID | None = None,
    staff_id: uuid.UUID | None = None,
    counter_id: uuid.UUID | None = None,
) -> QueueTicket:
    locked_ticket = db.execute(
        select(QueueTicket).where(QueueTicket.id == ticket.id).with_for_update()
    ).scalar_one()
    current = QueueTicketStatus(locked_ticket.status)
    if target_status not in QUEUE_TICKET_TRANSITIONS.get(current, frozenset()):
        raise ConflictError(
            f"Cannot transition queue ticket from {current.value} to {target_status.value}.",
            code="INVALID_QUEUE_TRANSITION",
        )
    now = datetime.now(timezone.utc)
    locked_ticket.status = target_status.value
    if staff_id:
        locked_ticket.assigned_staff_id = staff_id
    if counter_id:
        locked_ticket.counter_id = counter_id

    if target_status == QueueTicketStatus.CALLED:
        locked_ticket.called_at = now
        locked_ticket.called_count += 1
        evt_type = "QUEUE_TICKET_CALLED"
    elif target_status == QueueTicketStatus.SERVING:
        locked_ticket.serving_started_at = now
        evt_type = "QUEUE_TICKET_UPDATED"
        # Keep linked appointment lifecycle in sync
        if locked_ticket.appointment_id:
            appt = db.get(Appointment, locked_ticket.appointment_id)
            if appt and appt.status in (AppointmentStatus.CONFIRMED.value, AppointmentStatus.CHECKED_IN.value):
                prev_status = appt.status
                appt.status = AppointmentStatus.IN_SERVICE.value
                appt.started_at = now
                db.add(
                    AppointmentHistory(
                        organization_id=appt.organization_id,
                        appointment_id=appt.id,
                        from_status=prev_status,
                        to_status=appt.status,
                        changed_by_id=actor_id,
                        reason="Queue ticket service started",
                    )
                )
    elif target_status == QueueTicketStatus.COMPLETED:
        locked_ticket.completed_at = now
        evt_type = "QUEUE_TICKET_COMPLETED"
        if locked_ticket.appointment_id:
            appt = db.get(Appointment, locked_ticket.appointment_id)
            if appt and appt.status in (
                AppointmentStatus.CONFIRMED.value,
                AppointmentStatus.CHECKED_IN.value,
                AppointmentStatus.IN_SERVICE.value,
            ):
                prev_status = appt.status
                appt.status = AppointmentStatus.COMPLETED.value
                appt.completed_at = now
                db.add(
                    AppointmentHistory(
                        organization_id=appt.organization_id,
                        appointment_id=appt.id,
                        from_status=prev_status,
                        to_status=appt.status,
                        changed_by_id=actor_id,
                        reason="Queue ticket completed",
                    )
                )
    elif target_status == QueueTicketStatus.CANCELLED:
        locked_ticket.cancelled_at = now
        evt_type = "QUEUE_TICKET_CANCELLED"
    else:
        evt_type = "QUEUE_TICKET_UPDATED"

    queue = db.get(Queue, locked_ticket.queue_id)
    db.flush()
    if queue:
        _record_queue_event(
            db, queue=queue, event_type=evt_type, ticket=locked_ticket, actor_id=actor_id
        )
    return locked_ticket


def transfer_ticket(
    db: Session,
    *,
    ticket: QueueTicket,
    target_queue: Queue,
    actor_id: uuid.UUID | None = None,
) -> QueueTicket:
    if ticket.organization_id != target_queue.organization_id:
        raise ConflictError("Cannot transfer ticket across organizations.")
    if ticket.status not in (QueueTicketStatus.WAITING.value, QueueTicketStatus.CALLED.value, QueueTicketStatus.SKIPPED.value):
        raise ConflictError("Only waiting, called, or skipped tickets can be transferred.")

    old_queue = db.get(Queue, ticket.queue_id)
    service_date = _branch_today(db, target_queue.branch_id)
    new_seq = allocate_next_sequence(
        db,
        organization_id=target_queue.organization_id,
        queue_id=target_queue.id,
        service_date=service_date,
    )
    prefix = (target_queue.ticket_prefix or "A").upper()[:4]
    ticket.queue_id = target_queue.id
    ticket.branch_id = target_queue.branch_id
    ticket.service_date = service_date
    ticket.sequence_number = new_seq
    ticket.ticket_number = f"{prefix}-{new_seq:03d}"
    ticket.status = QueueTicketStatus.WAITING.value
    ticket.called_at = None
    db.flush()

    if old_queue:
        _record_queue_event(
            db,
            queue=old_queue,
            event_type="QUEUE_TICKET_UPDATED",
            ticket=ticket,
            actor_id=actor_id,
            payload={"transferred_to_queue_id": str(target_queue.id)},
        )
    _record_queue_event(
        db,
        queue=target_queue,
        event_type="QUEUE_TICKET_CREATED",
        ticket=ticket,
        actor_id=actor_id,
        payload={"transferred_from_queue_id": str(old_queue.id) if old_queue else None},
    )
    return ticket


def set_queue_paused(
    db: Session, *, queue: Queue, paused: bool, reason: str | None = None, actor_id: uuid.UUID | None = None
) -> Queue:
    queue.is_paused = paused
    queue.pause_reason = reason[:255] if (paused and reason) else None
    db.flush()
    _record_queue_event(
        db,
        queue=queue,
        event_type="QUEUE_PAUSED" if paused else "QUEUE_RESUMED",
        actor_id=actor_id,
        payload={"reason": queue.pause_reason},
    )
    return queue


def build_public_display_snapshot(
    db: Session, *, organization_id: uuid.UUID, branch_id: uuid.UUID, queue_id: uuid.UUID | None = None
) -> dict:
    """Strictly anonymized queue snapshot for public waiting-room TV displays.

    NEVER includes customer names, phone numbers, emails, or appointment notes.
    """
    branch = db.get(Branch, branch_id)
    q_query = select(Queue).where(
        Queue.organization_id == organization_id,
        Queue.branch_id == branch_id,
        Queue.is_active.is_(True),
    )
    if queue_id:
        q_query = q_query.where(Queue.id == queue_id)
    queues = list(db.execute(q_query).scalars().all())

    sdate = _branch_today(db, branch_id)
    counters = {
        c.id: c.label
        for c in db.execute(
            select(ServiceCounter).where(
                ServiceCounter.organization_id == organization_id,
                ServiceCounter.branch_id == branch_id,
            )
        ).scalars().all()
    }

    queue_views = []
    for q in queues:
        tickets = list(
            db.execute(
                select(QueueTicket).where(
                    QueueTicket.queue_id == q.id,
                    QueueTicket.service_date == sdate,
                    QueueTicket.status.in_([
                        QueueTicketStatus.WAITING.value,
                        QueueTicketStatus.CALLED.value,
                        QueueTicketStatus.SERVING.value,
                    ]),
                )
            ).scalars().all()
        )
        serving = [t for t in tickets if t.status == QueueTicketStatus.SERVING.value]
        called = sorted(
            [t for t in tickets if t.status == QueueTicketStatus.CALLED.value],
            key=lambda t: t.called_at or t.joined_at,
            reverse=True,
        )
        waiting = get_ordered_waiting_tickets(db, q, service_date=sdate)
        default_dur = 20
        if q.service_id:
            svc = db.get(Service, q.service_id)
            if svc:
                default_dur = svc.duration_minutes
        est = estimate_wait_minutes(
            db, queue=q, service_duration_minutes=default_dur, ahead_count=len(waiting)
        )
        queue_views.append({
            "queue_id": str(q.id),
            "name": q.name,
            "is_paused": q.is_paused,
            "pause_reason": q.pause_reason,
            "event_seq": q.event_seq,
            "serving": [
                {
                    "ticket_number": t.ticket_number,
                    "counter": counters.get(t.counter_id, "Counter") if t.counter_id else "Counter",
                }
                for t in serving
            ],
            "recently_called": [
                {
                    "ticket_number": t.ticket_number,
                    "counter": counters.get(t.counter_id, "Counter") if t.counter_id else "Counter",
                    "called_at": t.called_at.isoformat() if t.called_at else None,
                }
                for t in called[:5]
            ],
            "waiting_numbers": [t.ticket_number for t in waiting[:12]],
            "waiting_count": len(waiting),
            "estimated_wait": est,
        })

    return {
        "branch_name": branch.name if branch else "",
        "timezone": branch.timezone if branch else settings.default_timezone,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "queues": queue_views,
    }
