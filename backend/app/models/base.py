import uuid
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UUIDMixin:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now(), nullable=False
    )


class AppointmentStatus(StrEnum):
    REQUESTED = "REQUESTED"
    CONFIRMED = "CONFIRMED"
    CHECKED_IN = "CHECKED_IN"
    IN_SERVICE = "IN_SERVICE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"


class QueueTicketStatus(StrEnum):
    WAITING = "WAITING"
    CALLED = "CALLED"
    SERVING = "SERVING"
    COMPLETED = "COMPLETED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


class QueuePolicy(StrEnum):
    FIFO = "FIFO"
    APPOINTMENT_PRIORITY = "APPOINTMENT_PRIORITY"
    WEIGHTED_PRIORITY = "WEIGHTED_PRIORITY"


class TicketSource(StrEnum):
    WALK_IN = "WALK_IN"
    APPOINTMENT = "APPOINTMENT"


class NotificationChannel(StrEnum):
    EMAIL = "EMAIL"
    SMS = "SMS"
    TELEGRAM = "TELEGRAM"
    IN_APP = "IN_APP"


class NotificationStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"


class SubscriptionPlan(StrEnum):
    FREE = "FREE"
    STARTER = "STARTER"
    PRO = "PRO"
    BUSINESS = "BUSINESS"


class SubscriptionStatus(StrEnum):
    TRIALING = "TRIALING"
    ACTIVE = "ACTIVE"
    PAST_DUE = "PAST_DUE"
    SUSPENDED = "SUSPENDED"
    CANCELLED = "CANCELLED"


APPOINTMENT_TRANSITIONS: dict[AppointmentStatus, frozenset[AppointmentStatus]] = {
    AppointmentStatus.REQUESTED: frozenset({AppointmentStatus.CONFIRMED, AppointmentStatus.CANCELLED}),
    AppointmentStatus.CONFIRMED: frozenset({
        AppointmentStatus.CHECKED_IN,
        AppointmentStatus.IN_SERVICE,
        AppointmentStatus.CANCELLED,
        AppointmentStatus.NO_SHOW,
    }),
    AppointmentStatus.CHECKED_IN: frozenset({
        AppointmentStatus.IN_SERVICE,
        AppointmentStatus.CANCELLED,
        AppointmentStatus.NO_SHOW,
    }),
    AppointmentStatus.IN_SERVICE: frozenset({AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED}),
    AppointmentStatus.COMPLETED: frozenset(),
    AppointmentStatus.CANCELLED: frozenset(),
    AppointmentStatus.NO_SHOW: frozenset({AppointmentStatus.CHECKED_IN}),
}

QUEUE_TICKET_TRANSITIONS: dict[QueueTicketStatus, frozenset[QueueTicketStatus]] = {
    QueueTicketStatus.WAITING: frozenset({
        QueueTicketStatus.CALLED,
        QueueTicketStatus.SERVING,
        QueueTicketStatus.SKIPPED,
        QueueTicketStatus.CANCELLED,
    }),
    QueueTicketStatus.CALLED: frozenset({
        QueueTicketStatus.CALLED,  # recall
        QueueTicketStatus.SERVING,
        QueueTicketStatus.SKIPPED,
        QueueTicketStatus.CANCELLED,
        QueueTicketStatus.WAITING,
    }),
    QueueTicketStatus.SERVING: frozenset({
        QueueTicketStatus.COMPLETED,
        QueueTicketStatus.CANCELLED,
    }),
    QueueTicketStatus.SKIPPED: frozenset({
        QueueTicketStatus.WAITING,
        QueueTicketStatus.CALLED,
        QueueTicketStatus.CANCELLED,
    }),
    QueueTicketStatus.COMPLETED: frozenset(),
    QueueTicketStatus.CANCELLED: frozenset(),
}

ACTIVE_APPOINTMENT_STATUSES = (
    AppointmentStatus.REQUESTED.value,
    AppointmentStatus.CONFIRMED.value,
    AppointmentStatus.CHECKED_IN.value,
    AppointmentStatus.IN_SERVICE.value,
)
