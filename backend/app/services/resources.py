"""Transactional resource, reservation (parking/hotel/table/gym), and workflow job engine."""
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.utils import generate_reference_code, to_utc
from app.models.industry import (
    Reservation,
    Resource,
    ResourceType,
    ServiceWorkflow,
    WorkflowRecord,
    WorkflowStatus,
)
from app.models.operations import Customer
from app.security.crypto import generate_opaque_token

ACTIVE_RESERVATION_STATUSES = ("PENDING", "CONFIRMED", "CHECKED_IN")
_PLATE_RE = re.compile(r"^[A-Za-z0-9\- ]{3,20}$")


def validate_vehicle_plate(plate: str | None) -> str | None:
    if not plate:
        return None
    cleaned = plate.strip().upper()
    if not _PLATE_RE.match(cleaned):
        raise ValidationError("Invalid license plate format (3–20 alphanumeric characters).", code="INVALID_PLATE")
    return cleaned


def create_reservation(
    db: Session,
    *,
    organization_id: uuid.UUID,
    resource_id: uuid.UUID,
    start_time: datetime,
    end_time: datetime,
    party_size: int = 1,
    customer_id: uuid.UUID | None = None,
    vehicle_plate: str | None = None,
    branch_id: uuid.UUID | None = None,
    notes: str = "",
    custom_data: dict | None = None,
    created_by_id: uuid.UUID | None = None,
) -> Reservation:
    start_utc = to_utc(start_time)
    end_utc = to_utc(end_time)
    if end_utc <= start_utc:
        raise ValidationError("End time must be after start time.")
    if party_size < 1:
        raise ValidationError("Party size must be at least 1.")

    # Row lock on resource prevents concurrent overbooking/over-allocation
    resource = db.execute(
        select(Resource)
        .where(Resource.id == resource_id, Resource.organization_id == organization_id, Resource.is_active.is_(True))
        .with_for_update()
    ).scalar_one_or_none()
    if not resource:
        raise NotFoundError("Resource not found or inactive.")
    if resource.status == "MAINTENANCE":
        raise ConflictError("This resource is currently under maintenance.", code="RESOURCE_MAINTENANCE")

    rtype = db.get(ResourceType, resource.resource_type_id)
    is_exclusive = (rtype.capacity_mode if rtype else "EXCLUSIVE") == "EXCLUSIVE"

    if customer_id:
        cust = db.execute(
            select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == organization_id)
        ).scalar_one_or_none()
        if not cust:
            raise NotFoundError("Customer not found in this organization.")

    plate = validate_vehicle_plate(vehicle_plate)

    overlapping = list(
        db.execute(
            select(Reservation).where(
                Reservation.organization_id == organization_id,
                Reservation.resource_id == resource.id,
                Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
                Reservation.start_time < end_utc,
                Reservation.end_time > start_utc,
            )
        ).scalars().all()
    )

    if is_exclusive:
        if overlapping:
            raise ConflictError(
                f"{resource.name} is already reserved for the selected time range.",
                code="RESOURCE_CONFLICT",
            )
        if party_size > resource.capacity:
            raise ValidationError(
                f"Party size ({party_size}) exceeds {resource.name} capacity ({resource.capacity}).",
                code="CAPACITY_EXCEEDED",
            )
    else:
        used_capacity = sum(r.party_size for r in overlapping)
        if used_capacity + party_size > resource.capacity:
            remaining = max(0, resource.capacity - used_capacity)
            raise ConflictError(
                f"Insufficient capacity in {resource.name}. Only {remaining} spot(s) remaining for that time range.",
                code="CAPACITY_EXCEEDED",
            )

    hours = max(1, (end_utc - start_utc).total_seconds() / 3600.0)
    total_price = (Decimal(str(resource.rate_amount)) * Decimal(str(round(hours, 2)))).quantize(Decimal("0.01"))

    reservation = Reservation(
        organization_id=organization_id,
        branch_id=branch_id or resource.branch_id,
        resource_id=resource.id,
        customer_id=customer_id,
        reference_code=generate_reference_code("RS"),
        public_token=generate_opaque_token(24),
        start_time=start_utc,
        end_time=end_utc,
        party_size=party_size,
        is_exclusive=is_exclusive,
        vehicle_plate=plate,
        status="CONFIRMED",
        total_price=total_price,
        currency=resource.currency,
        notes=notes[:1000],
        custom_data=custom_data or {},
        created_by_id=created_by_id,
    )
    db.add(reservation)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "This resource was just reserved by another guest. Please pick another time.",
            code="RESOURCE_CONFLICT",
        ) from exc
    return reservation


def transition_reservation_status(db: Session, reservation: Reservation, new_status: str) -> Reservation:
    allowed = {"PENDING", "CONFIRMED", "CHECKED_IN", "COMPLETED", "CANCELLED", "NO_SHOW", "EXPIRED"}
    target = new_status.upper()
    if target not in allowed:
        raise ValidationError(f"Unsupported reservation status: {target}")
    reservation.status = target
    resource = db.get(Resource, reservation.resource_id)
    if resource and reservation.is_exclusive:
        if target == "CHECKED_IN":
            resource.status = "OCCUPIED"
        elif target in ("COMPLETED", "CANCELLED", "NO_SHOW", "EXPIRED") and resource.status == "OCCUPIED":
            resource.status = "AVAILABLE"
    db.flush()
    return reservation


def get_reservation_utilization(db: Session, organization_id: uuid.UUID) -> dict:
    total_resources = db.execute(
        select(func.count(Resource.id)).where(Resource.organization_id == organization_id, Resource.is_active.is_(True))
    ).scalar_one()
    occupied = db.execute(
        select(func.count(Resource.id)).where(
            Resource.organization_id == organization_id,
            Resource.is_active.is_(True),
            Resource.status == "OCCUPIED",
        )
    ).scalar_one()
    active_res = db.execute(
        select(func.count(Reservation.id)).where(
            Reservation.organization_id == organization_id,
            Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
        )
    ).scalar_one()
    return {
        "total_resources": total_resources,
        "occupied_resources": occupied,
        "available_resources": max(0, total_resources - occupied),
        "active_reservations": active_res,
        "utilization_percent": round((occupied / total_resources) * 100, 1) if total_resources else 0.0,
    }


def create_workflow_record(
    db: Session,
    *,
    organization_id: uuid.UUID,
    workflow_id: uuid.UUID,
    title: str,
    description: str = "",
    customer_id: uuid.UUID | None = None,
    assigned_staff_id: uuid.UUID | None = None,
    resource_id: uuid.UUID | None = None,
    branch_id: uuid.UUID | None = None,
    estimated_cost: Decimal = Decimal("0.00"),
    currency: str = "ETB",
    estimated_completion_at: datetime | None = None,
    custom_data: dict | None = None,
) -> WorkflowRecord:
    wf = db.execute(
        select(ServiceWorkflow).where(
            ServiceWorkflow.id == workflow_id, ServiceWorkflow.organization_id == organization_id
        )
    ).scalar_one_or_none()
    if not wf:
        raise NotFoundError("Workflow not found.")

    initial_status = db.execute(
        select(WorkflowStatus)
        .where(WorkflowStatus.workflow_id == wf.id)
        .order_by(WorkflowStatus.is_initial.desc(), WorkflowStatus.sort_order.asc())
    ).scalars().first()
    if not initial_status:
        raise ValidationError("Workflow has no configured statuses.")

    rec = WorkflowRecord(
        organization_id=organization_id,
        workflow_id=wf.id,
        branch_id=branch_id,
        customer_id=customer_id,
        assigned_staff_id=assigned_staff_id,
        resource_id=resource_id,
        reference_code=generate_reference_code("JB"),
        title=title.strip(),
        description=description[:2000],
        current_status_key=initial_status.key,
        estimated_cost=estimated_cost,
        currency=currency.upper(),
        estimated_completion_at=to_utc(estimated_completion_at) if estimated_completion_at else None,
        custom_data=custom_data or {},
    )
    db.add(rec)
    db.flush()
    return rec


def transition_workflow_record(db: Session, record: WorkflowRecord, status_key: str) -> WorkflowRecord:
    valid = db.execute(
        select(WorkflowStatus).where(
            WorkflowStatus.workflow_id == record.workflow_id,
            WorkflowStatus.key == status_key,
        )
    ).scalar_one_or_none()
    if not valid:
        raise ValidationError(f"Status '{status_key}' is not valid for this workflow.")
    record.current_status_key = valid.key
    db.flush()
    return record
