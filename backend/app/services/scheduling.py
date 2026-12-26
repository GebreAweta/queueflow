import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.utils import generate_reference_code, get_zoneinfo, normalize_phone, to_utc
from app.models.auth import BusinessSettings
from app.models.base import (
    ACTIVE_APPOINTMENT_STATUSES,
    APPOINTMENT_TRANSITIONS,
    AppointmentStatus,
)
from app.models.operations import (
    Branch,
    Customer,
    ScheduleException,
    Service,
    ServiceAssignment,
    StaffProfile,
    StaffSchedule,
    WorkingHours,
)
from app.models.scheduling import Appointment, AppointmentHistory
from app.security.crypto import generate_opaque_token
from app.services.billing import enforce_and_increment_appointment_usage
from app.services.redis_client import publish_event


def _overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


def _get_org_settings(db: Session, organization_id: uuid.UUID) -> BusinessSettings:
    bs = db.execute(
        select(BusinessSettings).where(BusinessSettings.organization_id == organization_id)
    ).scalar_one_or_none()
    if not bs:
        bs = BusinessSettings(organization_id=organization_id)
        db.add(bs)
        db.flush()
    return bs


def _get_candidate_staff(
    db: Session,
    *,
    organization_id: uuid.UUID,
    branch_id: uuid.UUID,
    service_id: uuid.UUID,
    staff_id: uuid.UUID | None = None,
) -> list[StaffProfile]:
    assigned_ids = db.execute(
        select(ServiceAssignment.staff_id).where(
            ServiceAssignment.organization_id == organization_id,
            ServiceAssignment.service_id == service_id,
        )
    ).scalars().all()

    query = select(StaffProfile).where(
        StaffProfile.organization_id == organization_id,
        StaffProfile.is_active.is_(True),
    )
    if staff_id:
        query = query.where(StaffProfile.id == staff_id)
    else:
        query = query.where(
            (StaffProfile.branch_id == branch_id) | (StaffProfile.branch_id.is_(None))
        )
    if assigned_ids:
        query = query.where(StaffProfile.id.in_(assigned_ids))
    return list(db.execute(query).scalars().all())


def _get_branch_window(
    db: Session, organization_id: uuid.UUID, branch_id: uuid.UUID, target_date: date
) -> tuple[time, time] | None:
    # Check branch-level exception first
    exc = db.execute(
        select(ScheduleException).where(
            ScheduleException.organization_id == organization_id,
            ScheduleException.branch_id == branch_id,
            ScheduleException.staff_id.is_(None),
            ScheduleException.exception_date == target_date,
        )
    ).scalars().first()
    if exc:
        if exc.is_closed or not exc.start_time or not exc.end_time:
            return None
        return exc.start_time, exc.end_time

    dow = target_date.weekday()
    wh = db.execute(
        select(WorkingHours).where(
            WorkingHours.organization_id == organization_id,
            WorkingHours.branch_id == branch_id,
            WorkingHours.day_of_week == dow,
        )
    ).scalar_one_or_none()
    if wh:
        if wh.is_closed:
            return None
        return wh.start_time, wh.end_time
    # Default business hours if none configured yet: Mon-Sat 08:30-17:30
    if dow == 6:
        return None
    return time(8, 30), time(17, 30)


def _get_staff_window_and_break(
    db: Session,
    organization_id: uuid.UUID,
    staff_id: uuid.UUID,
    target_date: date,
    branch_window: tuple[time, time],
) -> tuple[time, time, time | None, time | None] | None:
    exc = db.execute(
        select(ScheduleException).where(
            ScheduleException.organization_id == organization_id,
            ScheduleException.staff_id == staff_id,
            ScheduleException.exception_date == target_date,
        )
    ).scalars().first()
    if exc:
        if exc.is_closed or not exc.start_time or not exc.end_time:
            return None
        start = max(exc.start_time, branch_window[0])
        end = min(exc.end_time, branch_window[1])
        return (start, end, None, None) if start < end else None

    ss = db.execute(
        select(StaffSchedule).where(
            StaffSchedule.organization_id == organization_id,
            StaffSchedule.staff_id == staff_id,
            StaffSchedule.day_of_week == target_date.weekday(),
        )
    ).scalar_one_or_none()
    if ss:
        if ss.is_day_off:
            return None
        start = max(ss.start_time, branch_window[0])
        end = min(ss.end_time, branch_window[1])
        return (start, end, ss.break_start, ss.break_end) if start < end else None

    return branch_window[0], branch_window[1], None, None


def calculate_available_slots(
    db: Session,
    *,
    organization_id: uuid.UUID,
    branch_id: uuid.UUID,
    service_id: uuid.UUID,
    target_date: date,
    staff_id: uuid.UUID | None = None,
    enforce_notice: bool = True,
) -> list[dict]:
    branch = db.execute(
        select(Branch).where(
            Branch.id == branch_id,
            Branch.organization_id == organization_id,
            Branch.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if not branch:
        raise NotFoundError("Branch not found.")

    service = db.execute(
        select(Service).where(
            Service.id == service_id,
            Service.organization_id == organization_id,
            Service.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if not service:
        raise NotFoundError("Service not found.")

    bs = _get_org_settings(db, organization_id)
    tz = get_zoneinfo(branch.timezone)
    now_utc = datetime.now(timezone.utc)
    today_local = now_utc.astimezone(tz).date()

    if target_date < today_local:
        return []
    if enforce_notice and target_date > today_local + timedelta(days=bs.max_booking_horizon_days):
        return []

    branch_window = _get_branch_window(db, organization_id, branch_id, target_date)
    if not branch_window:
        return []

    staff_members = _get_candidate_staff(
        db,
        organization_id=organization_id,
        branch_id=branch_id,
        service_id=service_id,
        staff_id=staff_id,
    )
    if not staff_members:
        return []

    day_start_utc = datetime.combine(target_date, time.min, tzinfo=tz).astimezone(timezone.utc)
    day_end_utc = datetime.combine(target_date + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)

    staff_ids = [s.id for s in staff_members]
    existing_appts = db.execute(
        select(Appointment).where(
            Appointment.organization_id == organization_id,
            Appointment.staff_id.in_(staff_ids),
            Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
            Appointment.start_time < day_end_utc,
            Appointment.end_time > day_start_utc,
        )
    ).scalars().all()

    appts_by_staff: dict[uuid.UUID, list[Appointment]] = {sid: [] for sid in staff_ids}
    for appt in existing_appts:
        appts_by_staff[appt.staff_id].append(appt)

    interval = timedelta(minutes=max(5, bs.slot_interval_minutes))
    duration = timedelta(minutes=service.duration_minutes)
    buffer_delta = timedelta(minutes=service.buffer_minutes)
    earliest_allowed = now_utc + (timedelta(minutes=bs.booking_notice_minutes) if enforce_notice else timedelta(0))

    slots: list[dict] = []
    for staff in staff_members:
        window = _get_staff_window_and_break(db, organization_id, staff.id, target_date, branch_window)
        if not window:
            continue
        w_start, w_end, b_start, b_end = window
        cursor_local = datetime.combine(target_date, w_start, tzinfo=tz)
        end_local = datetime.combine(target_date, w_end, tzinfo=tz)
        break_start_utc = datetime.combine(target_date, b_start, tzinfo=tz).astimezone(timezone.utc) if b_start else None
        break_end_utc = datetime.combine(target_date, b_end, tzinfo=tz).astimezone(timezone.utc) if b_end else None

        while cursor_local + duration <= end_local:
            slot_start_utc = cursor_local.astimezone(timezone.utc)
            slot_end_utc = (cursor_local + duration).astimezone(timezone.utc)
            slot_end_with_buffer = (cursor_local + duration + buffer_delta).astimezone(timezone.utc)

            if slot_start_utc >= earliest_allowed:
                in_break = (
                    break_start_utc is not None
                    and break_end_utc is not None
                    and _overlaps(slot_start_utc, slot_end_utc, break_start_utc, break_end_utc)
                )
                conflict = any(
                    _overlaps(
                        slot_start_utc,
                        slot_end_with_buffer,
                        a.start_time,
                        a.end_time + timedelta(minutes=a.buffer_minutes),
                    )
                    for a in appts_by_staff[staff.id]
                )
                if not in_break and not conflict:
                    slots.append({
                        "start_time": slot_start_utc.isoformat(),
                        "end_time": slot_end_utc.isoformat(),
                        "local_start": cursor_local.strftime("%H:%M"),
                        "local_end": (cursor_local + duration).strftime("%H:%M"),
                        "timezone": branch.timezone,
                        "staff_id": str(staff.id),
                        "staff_name": staff.display_name,
                    })
            cursor_local += interval

    slots.sort(key=lambda s: (s["start_time"], s["staff_name"]))
    return slots


def find_or_create_customer(
    db: Session,
    *,
    organization_id: uuid.UUID,
    full_name: str,
    phone: str | None,
    email: str | None,
    preferred_language: str = "en",
    user_id: uuid.UUID | None = None,
) -> Customer:
    norm_phone = normalize_phone(phone)
    norm_email = email.strip().lower() if email else None

    customer: Customer | None = None
    if norm_phone:
        customer = db.execute(
            select(Customer).where(
                Customer.organization_id == organization_id,
                Customer.phone == norm_phone,
            )
        ).scalar_one_or_none()
    if not customer and norm_email:
        customer = db.execute(
            select(Customer).where(
                Customer.organization_id == organization_id,
                Customer.email == norm_email,
            )
        ).scalar_one_or_none()

    if customer:
        if customer.is_deleted:
            customer.is_deleted = False
        if full_name and not customer.full_name:
            customer.full_name = full_name
        if norm_email and not customer.email:
            customer.email = norm_email
        if user_id and not customer.user_id:
            customer.user_id = user_id
        db.flush()
        return customer

    customer = Customer(
        organization_id=organization_id,
        user_id=user_id,
        full_name=full_name.strip(),
        phone=norm_phone,
        email=norm_email,
        preferred_language=preferred_language or "en",
    )
    db.add(customer)
    db.flush()
    return customer


def create_appointment(
    db: Session,
    *,
    organization_id: uuid.UUID,
    branch_id: uuid.UUID,
    service_id: uuid.UUID,
    start_time: datetime,
    staff_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    customer_name: str | None = None,
    customer_phone: str | None = None,
    customer_email: str | None = None,
    customer_language: str = "en",
    notes: str = "",
    created_by_id: uuid.UUID | None = None,
    is_public: bool = False,
) -> Appointment:
    start_utc = to_utc(start_time)

    branch = db.execute(
        select(Branch).where(
            Branch.id == branch_id, Branch.organization_id == organization_id, Branch.is_active.is_(True)
        )
    ).scalar_one_or_none()
    if not branch:
        raise NotFoundError("Branch not found.")

    service = db.execute(
        select(Service).where(
            Service.id == service_id, Service.organization_id == organization_id, Service.is_active.is_(True)
        )
    ).scalar_one_or_none()
    if not service:
        raise NotFoundError("Service not found.")
    if is_public and not service.allow_online_booking:
        raise ValidationError("This service is not available for online booking.")

    bs = _get_org_settings(db, organization_id)
    now_utc = datetime.now(timezone.utc)
    if is_public:
        if start_utc < now_utc + timedelta(minutes=bs.booking_notice_minutes):
            raise ValidationError(
                f"Bookings require at least {bs.booking_notice_minutes} minutes advance notice."
            )
        if start_utc > now_utc + timedelta(days=bs.max_booking_horizon_days):
            raise ValidationError(
                f"Bookings cannot be made more than {bs.max_booking_horizon_days} days in advance."
            )

    end_utc = start_utc + timedelta(minutes=service.duration_minutes)
    tz = get_zoneinfo(branch.timezone)
    local_start = start_utc.astimezone(tz)
    local_end = end_utc.astimezone(tz)
    target_date = local_start.date()

    branch_window = _get_branch_window(db, organization_id, branch_id, target_date)
    if not branch_window:
        raise ConflictError("The selected branch is closed on this date.", code="BRANCH_CLOSED")

    candidates = _get_candidate_staff(
        db,
        organization_id=organization_id,
        branch_id=branch_id,
        service_id=service_id,
        staff_id=staff_id,
    )
    if not candidates:
        raise ConflictError("No eligible staff member is available for this service.", code="NO_STAFF_AVAILABLE")

    selected_staff: StaffProfile | None = None
    for candidate in candidates:
        # Serialize concurrent booking attempts per staff member using a transaction-scoped row lock
        db.execute(
            select(StaffProfile.id).where(StaffProfile.id == candidate.id).with_for_update()
        ).scalar_one()

        window = _get_staff_window_and_break(db, organization_id, candidate.id, target_date, branch_window)
        if not window:
            continue
        w_start, w_end, b_start, b_end = window
        if local_start.date() != local_end.date():
            continue
        if local_start.time() < w_start or local_end.time() > w_end:
            continue
        if b_start and b_end and (local_start.time() < b_end and b_start < local_end.time()):
            continue

        conflict_exists = db.execute(
            select(Appointment.id).where(
                and_(
                    Appointment.organization_id == organization_id,
                    Appointment.staff_id == candidate.id,
                    Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
                    Appointment.start_time < end_utc,
                    Appointment.end_time > start_utc,
                )
            )
        ).scalars().first()
        if not conflict_exists:
            selected_staff = candidate
            break

    if not selected_staff:
        raise ConflictError(
            "The selected time slot is no longer available. Please choose another time.",
            code="SLOT_UNAVAILABLE",
        )

    enforce_and_increment_appointment_usage(db, organization_id)

    if customer_id:
        customer = db.execute(
            select(Customer).where(
                Customer.id == customer_id,
                Customer.organization_id == organization_id,
                Customer.is_deleted.is_(False),
            )
        ).scalar_one_or_none()
        if not customer:
            raise NotFoundError("Customer not found.")
    else:
        if not customer_name:
            raise ValidationError("Customer name is required.")
        if is_public and bs.require_phone_for_booking and not customer_phone:
            raise ValidationError("Phone number is required for booking.")
        if is_public and bs.require_email_for_booking and not customer_email:
            raise ValidationError("Email address is required for booking.")
        customer = find_or_create_customer(
            db,
            organization_id=organization_id,
            full_name=customer_name,
            phone=customer_phone,
            email=customer_email,
            preferred_language=customer_language,
            user_id=created_by_id if not is_public else None,
        )

    initial_status = (
        AppointmentStatus.CONFIRMED.value
        if bs.auto_confirm_appointments
        else AppointmentStatus.REQUESTED.value
    )
    appointment = Appointment(
        organization_id=organization_id,
        branch_id=branch_id,
        service_id=service_id,
        staff_id=selected_staff.id,
        customer_id=customer.id,
        public_token=generate_opaque_token(24),
        reference_code=generate_reference_code("QF"),
        start_time=start_utc,
        end_time=end_utc,
        duration_minutes=service.duration_minutes,
        buffer_minutes=service.buffer_minutes,
        status=initial_status,
        notes=notes[:1000],
        created_by_id=created_by_id,
    )
    db.add(appointment)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "This time slot was just booked by another customer. Please pick another slot.",
            code="DOUBLE_BOOKING_PREVENTED",
        ) from exc

    db.add(
        AppointmentHistory(
            organization_id=organization_id,
            appointment_id=appointment.id,
            from_status=None,
            to_status=initial_status,
            changed_by_id=created_by_id,
            reason="Appointment created",
        )
    )
    db.flush()

    publish_event(
        f"org:{organization_id}:branch:{branch_id}",
        {
            "type": "APPOINTMENT_CREATED",
            "organization_id": str(organization_id),
            "branch_id": str(branch_id),
            "appointment_id": str(appointment.id),
            "status": appointment.status,
            "start_time": appointment.start_time.isoformat(),
        },
    )
    return appointment


def transition_appointment_status(
    db: Session,
    appointment: Appointment,
    target_status: AppointmentStatus,
    *,
    actor_id: uuid.UUID | None = None,
    reason: str = "",
) -> Appointment:
    current = AppointmentStatus(appointment.status)
    if target_status not in APPOINTMENT_TRANSITIONS.get(current, frozenset()):
        raise ConflictError(
            f"Cannot transition appointment from {current.value} to {target_status.value}.",
            code="INVALID_APPOINTMENT_TRANSITION",
        )
    now = datetime.now(timezone.utc)
    appointment.status = target_status.value
    if target_status == AppointmentStatus.CHECKED_IN:
        appointment.checked_in_at = now
    elif target_status == AppointmentStatus.IN_SERVICE:
        appointment.started_at = now
    elif target_status == AppointmentStatus.COMPLETED:
        appointment.completed_at = now
    elif target_status == AppointmentStatus.CANCELLED:
        appointment.cancelled_at = now
        appointment.cancellation_reason = reason[:255] if reason else None

    db.add(
        AppointmentHistory(
            organization_id=appointment.organization_id,
            appointment_id=appointment.id,
            from_status=current.value,
            to_status=target_status.value,
            changed_by_id=actor_id,
            reason=reason[:255],
        )
    )
    db.flush()

    event_type = "APPOINTMENT_CANCELLED" if target_status == AppointmentStatus.CANCELLED else "APPOINTMENT_UPDATED"
    publish_event(
        f"org:{appointment.organization_id}:branch:{appointment.branch_id}",
        {
            "type": event_type,
            "organization_id": str(appointment.organization_id),
            "branch_id": str(appointment.branch_id),
            "appointment_id": str(appointment.id),
            "status": appointment.status,
        },
    )
    return appointment


def reschedule_appointment(
    db: Session,
    appointment: Appointment,
    *,
    new_start_time: datetime,
    new_staff_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    reason: str = "",
) -> Appointment:
    current = AppointmentStatus(appointment.status)
    if current in (AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED):
        raise ConflictError("Completed or cancelled appointments cannot be rescheduled.")

    start_utc = to_utc(new_start_time)
    end_utc = start_utc + timedelta(minutes=appointment.duration_minutes)
    staff_id = new_staff_id or appointment.staff_id

    # Lock staff row
    staff = db.execute(
        select(StaffProfile)
        .where(
            StaffProfile.id == staff_id,
            StaffProfile.organization_id == appointment.organization_id,
            StaffProfile.is_active.is_(True),
        )
        .with_for_update()
    ).scalar_one_or_none()
    if not staff:
        raise NotFoundError("Selected staff member not found.")

    conflict = db.execute(
        select(Appointment.id).where(
            Appointment.organization_id == appointment.organization_id,
            Appointment.staff_id == staff_id,
            Appointment.id != appointment.id,
            Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
            Appointment.start_time < end_utc,
            Appointment.end_time > start_utc,
        )
    ).scalars().first()
    if conflict:
        raise ConflictError("The requested time slot is not available.", code="SLOT_UNAVAILABLE")

    old_start = appointment.start_time
    appointment.start_time = start_utc
    appointment.end_time = end_utc
    appointment.staff_id = staff_id
    if current == AppointmentStatus.NO_SHOW:
        appointment.status = AppointmentStatus.CONFIRMED.value
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("The requested time slot conflicts with another booking.", code="SLOT_UNAVAILABLE") from exc

    db.add(
        AppointmentHistory(
            organization_id=appointment.organization_id,
            appointment_id=appointment.id,
            from_status=current.value,
            to_status=appointment.status,
            changed_by_id=actor_id,
            reason=reason or "Rescheduled",
            meta={"old_start": old_start.isoformat(), "new_start": start_utc.isoformat()},
        )
    )
    db.flush()

    publish_event(
        f"org:{appointment.organization_id}:branch:{appointment.branch_id}",
        {
            "type": "APPOINTMENT_UPDATED",
            "organization_id": str(appointment.organization_id),
            "branch_id": str(appointment.branch_id),
            "appointment_id": str(appointment.id),
            "status": appointment.status,
            "start_time": appointment.start_time.isoformat(),
        },
    )
    return appointment
