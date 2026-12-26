import statistics
import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.utils import get_zoneinfo
from app.models.base import AppointmentStatus, QueueTicketStatus
from app.models.operations import Branch, Service, StaffProfile
from app.models.scheduling import Appointment, QueueTicket


def get_dashboard_overview(
    db: Session,
    *,
    organization_id: uuid.UUID,
    branch_id: uuid.UUID | None = None,
    target_date: date | None = None,
    tz_name: str = "Africa/Addis_Ababa",
) -> dict:
    tz = get_zoneinfo(tz_name)
    d = target_date or datetime.now(timezone.utc).astimezone(tz).date()
    day_start = datetime.combine(d, time.min, tzinfo=tz).astimezone(timezone.utc)
    day_end = datetime.combine(d + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)

    appt_filters = [
        Appointment.organization_id == organization_id,
        Appointment.start_time >= day_start,
        Appointment.start_time < day_end,
    ]
    ticket_filters = [
        QueueTicket.organization_id == organization_id,
        QueueTicket.service_date == d,
    ]
    if branch_id:
        appt_filters.append(Appointment.branch_id == branch_id)
        ticket_filters.append(QueueTicket.branch_id == branch_id)

    appts = list(db.execute(select(Appointment).where(*appt_filters).order_by(Appointment.start_time.asc())).scalars().all())
    tickets = list(db.execute(select(QueueTicket).where(*ticket_filters).order_by(QueueTicket.joined_at.asc())).scalars().all())

    waiting_tickets = [t for t in tickets if t.status == QueueTicketStatus.WAITING.value]
    serving_tickets = [t for t in tickets if t.status in (QueueTicketStatus.CALLED.value, QueueTicketStatus.SERVING.value)]
    completed_tickets = [t for t in tickets if t.status == QueueTicketStatus.COMPLETED.value]

    wait_durations = [
        (t.serving_started_at - t.joined_at).total_seconds() / 60.0
        for t in tickets
        if t.serving_started_at and t.joined_at and t.serving_started_at >= t.joined_at
    ]
    service_durations = [
        (t.completed_at - t.serving_started_at).total_seconds() / 60.0
        for t in completed_tickets
        if t.completed_at and t.serving_started_at and t.completed_at >= t.serving_started_at
    ]

    avg_wait = round(statistics.mean(wait_durations), 1) if wait_durations else 0.0
    avg_service = round(statistics.mean(service_durations), 1) if service_durations else 0.0

    completed_appts = sum(1 for a in appts if a.status == AppointmentStatus.COMPLETED.value)
    no_shows = sum(1 for a in appts if a.status == AppointmentStatus.NO_SHOW.value)
    cancelled_appts = sum(1 for a in appts if a.status == AppointmentStatus.CANCELLED.value)

    staff_count = db.execute(
        select(func.count(StaffProfile.id)).where(
            StaffProfile.organization_id == organization_id,
            StaffProfile.is_active.is_(True),
        )
    ).scalar_one()
    busy_staff = len({t.assigned_staff_id for t in serving_tickets if t.assigned_staff_id})
    utilization = round((busy_staff / staff_count) * 100, 1) if staff_count > 0 else 0.0

    return {
        "date": d.isoformat(),
        "timezone": tz_name,
        "todays_appointments": len(appts),
        "waiting_customers": len(waiting_tickets),
        "currently_serving": len(serving_tickets),
        "average_wait_minutes": avg_wait,
        "average_service_minutes": avg_service,
        "completed_services": len(completed_tickets) + completed_appts,
        "no_shows": no_shows,
        "cancelled_appointments": cancelled_appts,
        "staff_utilization_percent": utilization,
        "active_staff_count": staff_count,
        "queue_length": len(waiting_tickets),
        "upcoming_appointments": [
            {
                "id": str(a.id),
                "reference_code": a.reference_code,
                "start_time": a.start_time.isoformat(),
                "end_time": a.end_time.isoformat(),
                "status": a.status,
                "duration_minutes": a.duration_minutes,
                "service_id": str(a.service_id),
                "staff_id": str(a.staff_id),
                "customer_id": str(a.customer_id),
            }
            for a in appts[:12]
        ],
        "live_queue": [
            {
                "id": str(t.id),
                "ticket_number": t.ticket_number,
                "status": t.status,
                "source": t.source,
                "priority_class": t.priority_class,
                "estimated_wait_minutes": t.estimated_wait_minutes,
                "joined_at": t.joined_at.isoformat(),
            }
            for t in (serving_tickets + waiting_tickets)[:15]
        ],
    }


def get_analytics_report(
    db: Session,
    *,
    organization_id: uuid.UUID,
    start_date: date,
    end_date: date,
    branch_id: uuid.UUID | None = None,
    tz_name: str = "Africa/Addis_Ababa",
) -> dict:
    tz = get_zoneinfo(tz_name)
    start_utc = datetime.combine(start_date, time.min, tzinfo=tz).astimezone(timezone.utc)
    end_utc = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)

    appt_q = select(Appointment).where(
        Appointment.organization_id == organization_id,
        Appointment.start_time >= start_utc,
        Appointment.start_time < end_utc,
    )
    ticket_q = select(QueueTicket).where(
        QueueTicket.organization_id == organization_id,
        QueueTicket.service_date >= start_date,
        QueueTicket.service_date <= end_date,
    )
    if branch_id:
        appt_q = appt_q.where(Appointment.branch_id == branch_id)
        ticket_q = ticket_q.where(QueueTicket.branch_id == branch_id)

    appts = list(db.execute(appt_q).scalars().all())
    tickets = list(db.execute(ticket_q).scalars().all())

    wait_mins = [
        (t.serving_started_at - t.joined_at).total_seconds() / 60.0
        for t in tickets
        if t.serving_started_at and t.serving_started_at >= t.joined_at
    ]
    svc_mins = [
        (t.completed_at - t.serving_started_at).total_seconds() / 60.0
        for t in tickets
        if t.completed_at and t.serving_started_at and t.completed_at >= t.serving_started_at
    ]

    total_tickets = len(tickets)
    abandoned = sum(1 for t in tickets if t.status in (QueueTicketStatus.CANCELLED.value, QueueTicketStatus.SKIPPED.value))
    total_appts = len(appts)
    completed_appts = sum(1 for a in appts if a.status == AppointmentStatus.COMPLETED.value)
    no_shows = sum(1 for a in appts if a.status == AppointmentStatus.NO_SHOW.value)

    # Peak hours histogram (in configured local timezone)
    hour_counts: dict[int, int] = {h: 0 for h in range(7, 21)}
    for a in appts:
        h = a.start_time.astimezone(tz).hour
        hour_counts[h] = hour_counts.get(h, 0) + 1
    for t in tickets:
        h = t.joined_at.astimezone(tz).hour
        hour_counts[h] = hour_counts.get(h, 0) + 1

    # Daily booking trend
    daily: dict[str, dict] = {}
    cur = start_date
    while cur <= end_date:
        key = cur.isoformat()
        daily[key] = {"date": key, "appointments": 0, "walk_ins": 0, "completed": 0}
        cur += timedelta(days=1)
    for a in appts:
        key = a.start_time.astimezone(tz).date().isoformat()
        if key in daily:
            daily[key]["appointments"] += 1
            if a.status == AppointmentStatus.COMPLETED.value:
                daily[key]["completed"] += 1
    for t in tickets:
        key = t.service_date.isoformat()
        if key in daily:
            if t.source == "WALK_IN":
                daily[key]["walk_ins"] += 1
            if t.status == QueueTicketStatus.COMPLETED.value:
                daily[key]["completed"] += 1

    # Service demand
    services = {
        s.id: s.name
        for s in db.execute(select(Service).where(Service.organization_id == organization_id)).scalars().all()
    }
    demand: dict[str, int] = {}
    for a in appts:
        name = services.get(a.service_id, "Unknown")
        demand[name] = demand.get(name, 0) + 1
    for t in tickets:
        if not t.appointment_id:
            name = services.get(t.service_id, "Unknown")
            demand[name] = demand.get(name, 0) + 1

    # Branch performance
    branches = {
        b.id: b.name
        for b in db.execute(select(Branch).where(Branch.organization_id == organization_id)).scalars().all()
    }
    branch_perf: dict[str, dict] = {}
    for b_id, b_name in branches.items():
        b_appts = [a for a in appts if a.branch_id == b_id]
        b_tickets = [t for t in tickets if t.branch_id == b_id]
        branch_perf[b_name] = {
            "branch": b_name,
            "appointments": len(b_appts),
            "tickets": len(b_tickets),
            "completed": sum(1 for t in b_tickets if t.status == QueueTicketStatus.COMPLETED.value),
        }

    return {
        "range": {"start": start_date.isoformat(), "end": end_date.isoformat(), "timezone": tz_name},
        "metrics": {
            "average_wait_minutes": round(statistics.mean(wait_mins), 1) if wait_mins else 0.0,
            "median_wait_minutes": round(statistics.median(wait_mins), 1) if wait_mins else 0.0,
            "average_service_minutes": round(statistics.mean(svc_mins), 1) if svc_mins else 0.0,
            "queue_abandonment_rate": round((abandoned / total_tickets) * 100, 1) if total_tickets else 0.0,
            "appointment_completion_rate": round((completed_appts / total_appts) * 100, 1) if total_appts else 0.0,
            "no_show_rate": round((no_shows / total_appts) * 100, 1) if total_appts else 0.0,
            "total_appointments": total_appts,
            "total_tickets": total_tickets,
        },
        "metric_definitions": {
            "average_wait_minutes": "Mean minutes between ticket joined_at and serving_started_at.",
            "median_wait_minutes": "Median minutes between ticket joined_at and serving_started_at.",
            "average_service_minutes": "Mean minutes between ticket serving_started_at and completed_at.",
            "queue_abandonment_rate": "(Cancelled + Skipped tickets) / Total tickets * 100.",
            "appointment_completion_rate": "Completed appointments / Total appointments * 100.",
            "no_show_rate": "No-show appointments / Total appointments * 100.",
        },
        "peak_hours": [{"hour": f"{h:02d}:00", "count": c} for h, c in sorted(hour_counts.items())],
        "daily_trends": list(daily.values()),
        "service_demand": [
            {"service": k, "count": v} for k, v in sorted(demand.items(), key=lambda x: x[1], reverse=True)
        ],
        "branch_performance": list(branch_perf.values()),
    }
