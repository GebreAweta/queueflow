import logging
from datetime import datetime, timedelta, timezone

from celery import Celery
from sqlalchemy import select

from app.core.config import settings
from app.core.database import session_scope
from app.models.auth import Organization
from app.models.base import AppointmentStatus, NotificationChannel, NotificationStatus
from app.models.operations import Customer, Service
from app.models.platform import Notification
from app.models.scheduling import Appointment
from app.notifications.service import deliver_notification, enqueue_notification, make_idempotency_key

logger = logging.getLogger(__name__)

celery_app = Celery(
    "queueflow",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "dispatch-pending-notifications": {
            "task": "app.workers.celery_app.process_pending_notifications",
            "schedule": 30.0,
        },
        "send-appointment-reminders": {
            "task": "app.workers.celery_app.send_upcoming_reminders",
            "schedule": 300.0,
        },
    },
)


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def deliver_notification_task(self, notification_id: str) -> dict:
    import uuid

    try:
        with session_scope() as db:
            notif = db.get(Notification, uuid.UUID(notification_id))
            if not notif:
                return {"status": "not_found"}
            deliver_notification(db, notif)
            if notif.status == NotificationStatus.FAILED.value and notif.attempts < notif.max_attempts:
                countdown = 30 * (2 ** (notif.attempts - 1))
                raise self.retry(countdown=countdown)
            return {"status": notif.status, "provider": notif.provider_name}
    except Exception as exc:
        logger.warning("Notification task error for %s: %s", notification_id, exc)
        raise


@celery_app.task
def process_pending_notifications() -> int:
    processed = 0
    with session_scope() as db:
        pending = db.execute(
            select(Notification)
            .where(
                Notification.status.in_([NotificationStatus.PENDING.value, NotificationStatus.FAILED.value]),
                Notification.attempts < Notification.max_attempts,
            )
            .order_by(Notification.created_at.asc())
            .limit(50)
        ).scalars().all()
        for notif in pending:
            deliver_notification(db, notif)
            processed += 1
    return processed


@celery_app.task
def send_upcoming_reminders() -> int:
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(hours=24)
    sent_count = 0
    with session_scope() as db:
        appts = db.execute(
            select(Appointment).where(
                Appointment.status == AppointmentStatus.CONFIRMED.value,
                Appointment.reminder_sent.is_(False),
                Appointment.start_time > now,
                Appointment.start_time <= horizon,
            )
        ).scalars().all()
        for appt in appts:
            org = db.get(Organization, appt.organization_id)
            svc = db.get(Service, appt.service_id)
            cust = db.get(Customer, appt.customer_id)
            if not cust:
                continue
            recipient = cust.email or cust.phone
            channel = NotificationChannel.EMAIL if cust.email else NotificationChannel.SMS
            if recipient:
                enqueue_notification(
                    db,
                    organization_id=appt.organization_id,
                    event_type="APPOINTMENT_REMINDER",
                    channel=channel,
                    recipient=recipient,
                    language=cust.preferred_language,
                    context={
                        "business_name": org.name if org else "QueueFlow",
                        "customer_name": cust.full_name,
                        "service_name": svc.name if svc else "Appointment",
                        "date_time": appt.start_time.strftime("%Y-%m-%d %H:%M UTC"),
                        "reference_code": appt.reference_code,
                    },
                    idempotency_key=make_idempotency_key("reminder", str(appt.id), channel.value),
                    customer_id=cust.id,
                    deliver_now=False,
                )
            appt.reminder_sent = True
            sent_count += 1
    return sent_count
