import hashlib
import json
import logging
import smtplib
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.base import NotificationChannel, NotificationStatus
from app.models.platform import Notification, NotificationTemplate

logger = logging.getLogger(__name__)

# Default bilingual templates (English & Amharic)
DEFAULT_TEMPLATES: dict[tuple[str, str], tuple[str, str]] = {
    ("APPOINTMENT_CREATED", "en"): (
        "Appointment Confirmed — {business_name}",
        "Hello {customer_name}, your appointment for {service_name} is confirmed for {date_time} (Ref: {reference_code}).",
    ),
    ("APPOINTMENT_CREATED", "am"): (
        "ቀጠሮዎ ተረጋግጧል — {business_name}",
        "ሰላም {customer_name}፣ ለ{service_name} ያለዎት ቀጠሮ በ{date_time} ተረጋግጧል (መለያ: {reference_code})።",
    ),
    ("APPOINTMENT_REMINDER", "en"): (
        "Reminder: Upcoming Appointment — {business_name}",
        "Reminder: You have an appointment for {service_name} at {date_time} (Ref: {reference_code}).",
    ),
    ("APPOINTMENT_REMINDER", "am"): (
        "ማስታወሻ: የቀጠሮ ሰዓትዎ — {business_name}",
        "ማስታወሻ: ለ{service_name} ቀጠሮዎ በ{date_time} ነው (መለያ: {reference_code})።",
    ),
    ("APPOINTMENT_RESCHEDULED", "en"): (
        "Appointment Rescheduled — {business_name}",
        "Your appointment (Ref: {reference_code}) has been moved to {date_time}.",
    ),
    ("APPOINTMENT_RESCHEDULED", "am"): (
        "ቀጠሮዎ ተቀይሯል — {business_name}",
        "ቀጠሮዎ (መለያ: {reference_code}) ወደ {date_time} ተቀይሯል።",
    ),
    ("APPOINTMENT_CANCELLED", "en"): (
        "Appointment Cancelled — {business_name}",
        "Your appointment (Ref: {reference_code}) for {service_name} has been cancelled.",
    ),
    ("APPOINTMENT_CANCELLED", "am"): (
        "ቀጠሮዎ ተሰርዟል — {business_name}",
        "ለ{service_name} የነበረዎት ቀጠሮ (መለያ: {reference_code}) ተሰርዟል።",
    ),
    ("QUEUE_TICKET_ISSUED", "en"): (
        "Queue Ticket {ticket_number} — {business_name}",
        "Your queue ticket is {ticket_number}. Estimated wait: ~{estimated_wait} min (estimate only).",
    ),
    ("QUEUE_TICKET_ISSUED", "am"): (
        "የወረፋ ቁጥር {ticket_number} — {business_name}",
        "የእርስዎ የወረፋ ቁጥር {ticket_number} ነው። ግምታዊ የጥበቃ ጊዜ: ~{estimated_wait} ደቂቃ (ግምት ብቻ)።",
    ),
    ("QUEUE_TURN_APPROACHING", "en"): (
        "Your Turn Is Approaching — {ticket_number}",
        "Ticket {ticket_number}: your turn is approaching. Please head to the waiting area.",
    ),
    ("QUEUE_TURN_APPROACHING", "am"): (
        "ተራዎ እየደረሰ ነው — {ticket_number}",
        "ቁጥር {ticket_number}: ተራዎ እየደረሰ ነው። እባክዎ ወደ መጠበቂያው ቦታ ይምጡ።",
    ),
    ("QUEUE_TICKET_CALLED", "en"): (
        "Now Serving {ticket_number}",
        "Ticket {ticket_number} is now called. Please proceed to {counter_label}.",
    ),
    ("QUEUE_TICKET_CALLED", "am"): (
        "አሁን የሚስተናገደው ቁጥር {ticket_number}",
        "ቁጥር {ticket_number} ተጠርቷል። እባክዎ ወደ {counter_label} ይሂዱ።",
    ),
    ("PASSWORD_RESET", "en"): (
        "Reset your QueueFlow password",
        "Hello {full_name}, use this token to reset your password (valid for 1 hour): {reset_token}",
    ),
    ("PASSWORD_RESET", "am"): (
        "የQueueFlow የይለፍ ቃልዎን ዳግም ያስጀምሩ",
        "ሰላም {full_name}፣ የይለፍ ቃልዎን ለመቀየር ይህንን ኮድ ይጠቀሙ (ለ1 ሰዓት ያገለግላል): {reset_token}",
    ),
}


class DeliveryResult:
    def __init__(self, success: bool, provider: str, message_id: str | None = None, error: str | None = None):
        self.success = success
        self.provider = provider
        self.message_id = message_id
        self.error = error


class NotificationAdapter(ABC):
    name: str = "dev"

    @abstractmethod
    def send(self, notification: Notification) -> DeliveryResult:
        raise NotImplementedError


class DevLocalAdapter(NotificationAdapter):
    """Records outgoing messages locally in JSONL format without contacting external providers."""

    name = "dev"

    def send(self, notification: Notification) -> DeliveryResult:
        if settings.app_env == "testing":
            return DeliveryResult(success=True, provider="dev-test", message_id=f"test-{notification.id}")
        outbox = Path(settings.dev_outbox_dir)
        outbox.mkdir(parents=True, exist_ok=True)
        entry = {
            "id": str(notification.id),
            "channel": notification.channel,
            "event_type": notification.event_type,
            "recipient": notification.recipient,
            "subject": notification.subject,
            "body": notification.body,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "note": "Recorded by development adapter; not delivered externally.",
        }
        out_file = outbox / f"{notification.channel.lower()}.jsonl"
        with out_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return DeliveryResult(success=True, provider="dev", message_id=f"dev-{notification.id}")


class SMTPEmailAdapter(NotificationAdapter):
    name = "smtp"

    def send(self, notification: Notification) -> DeliveryResult:
        if not settings.smtp_host:
            return DeliveryResult(success=False, provider="smtp", error="SMTP_HOST is not configured.")
        msg = EmailMessage()
        msg["Subject"] = notification.subject
        msg["From"] = settings.smtp_from
        msg["To"] = notification.recipient
        msg.set_content(notification.body)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
                if settings.smtp_use_tls:
                    server.starttls()
                if settings.smtp_user:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
            return DeliveryResult(success=True, provider="smtp", message_id=f"smtp-{notification.id}")
        except Exception as exc:
            return DeliveryResult(success=False, provider="smtp", error=str(exc))


class TelegramBotAdapter(NotificationAdapter):
    name = "telegram"

    def send(self, notification: Notification) -> DeliveryResult:
        if not settings.telegram_bot_token:
            return DeliveryResult(success=False, provider="telegram", error="TELEGRAM_BOT_TOKEN is not configured.")
        url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    url,
                    json={"chat_id": notification.recipient, "text": f"{notification.subject}\n\n{notification.body}"},
                )
            data = resp.json()
            if resp.status_code == 200 and data.get("ok"):
                msg_id = str(data.get("result", {}).get("message_id", ""))
                return DeliveryResult(success=True, provider="telegram", message_id=msg_id)
            return DeliveryResult(
                success=False, provider="telegram", error=data.get("description", f"HTTP {resp.status_code}")
            )
        except Exception as exc:
            return DeliveryResult(success=False, provider="telegram", error=str(exc))


class GenericHTTPsmsAdapter(NotificationAdapter):
    """Provider-agnostic SMS webhook adapter (does not assume a specific local provider)."""

    name = "http_sms"

    def send(self, notification: Notification) -> DeliveryResult:
        if not settings.sms_api_url or not settings.sms_api_key:
            return DeliveryResult(success=False, provider="http_sms", error="SMS gateway is not configured.")
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    settings.sms_api_url,
                    headers={"Authorization": f"Bearer {settings.sms_api_key}"},
                    json={
                        "to": notification.recipient,
                        "from": settings.sms_sender_id,
                        "message": notification.body,
                        "idempotency_key": notification.idempotency_key,
                    },
                )
            if 200 <= resp.status_code < 300:
                return DeliveryResult(success=True, provider="http_sms", message_id=f"sms-{notification.id}")
            return DeliveryResult(success=False, provider="http_sms", error=f"HTTP {resp.status_code}")
        except Exception as exc:
            return DeliveryResult(success=False, provider="http_sms", error=str(exc))


def get_adapter(channel: NotificationChannel) -> NotificationAdapter:
    if channel == NotificationChannel.EMAIL and settings.email_provider == "smtp":
        return SMTPEmailAdapter()
    if channel == NotificationChannel.TELEGRAM and settings.telegram_provider == "bot_api":
        return TelegramBotAdapter()
    if channel == NotificationChannel.SMS and settings.sms_provider == "http":
        return GenericHTTPsmsAdapter()
    return DevLocalAdapter()


def render_template(
    db: Session,
    *,
    organization_id: uuid.UUID,
    event_type: str,
    channel: NotificationChannel,
    language: str,
    context: dict,
) -> tuple[str, str]:
    lang = language if language in ("en", "am") else "en"
    tpl = db.execute(
        select(NotificationTemplate).where(
            NotificationTemplate.organization_id == organization_id,
            NotificationTemplate.event_type == event_type,
            NotificationTemplate.channel == channel.value,
            NotificationTemplate.language == lang,
            NotificationTemplate.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if tpl:
        subject, body = tpl.subject, tpl.body
    else:
        subject, body = DEFAULT_TEMPLATES.get(
            (event_type, lang),
            DEFAULT_TEMPLATES.get((event_type, "en"), ("QueueFlow Notification", "{message}")),
        )
    safe_ctx = {k: str(v) for k, v in context.items()}

    class _SafeDict(dict):
        def __missing__(self, key: str) -> str:
            return ""

    return subject.format_map(_SafeDict(safe_ctx)), body.format_map(_SafeDict(safe_ctx))


def make_idempotency_key(*parts: str) -> str:
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:64]


def enqueue_notification(
    db: Session,
    *,
    organization_id: uuid.UUID,
    event_type: str,
    channel: NotificationChannel,
    recipient: str,
    language: str = "en",
    context: dict | None = None,
    idempotency_key: str | None = None,
    customer_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    deliver_now: bool = False,
) -> Notification:
    key = idempotency_key or make_idempotency_key(
        str(organization_id), event_type, channel.value, recipient, json.dumps(context or {}, sort_keys=True)
    )
    existing = db.execute(
        select(Notification).where(Notification.idempotency_key == key)
    ).scalar_one_or_none()
    if existing:
        return existing

    subject, body = render_template(
        db,
        organization_id=organization_id,
        event_type=event_type,
        channel=channel,
        language=language,
        context=context or {},
    )
    notification = Notification(
        organization_id=organization_id,
        customer_id=customer_id,
        user_id=user_id,
        event_type=event_type,
        channel=channel.value,
        language=language if language in ("en", "am") else "en",
        recipient=recipient,
        subject=subject,
        body=body,
        idempotency_key=key,
        status=NotificationStatus.SENT.value if channel == NotificationChannel.IN_APP else NotificationStatus.PENDING.value,
        provider_name="in_app" if channel == NotificationChannel.IN_APP else get_adapter(channel).name,
        sent_at=datetime.now(timezone.utc) if channel == NotificationChannel.IN_APP else None,
    )
    db.add(notification)
    db.flush()

    if deliver_now and channel != NotificationChannel.IN_APP:
        deliver_notification(db, notification)
    return notification


def deliver_notification(db: Session, notification: Notification) -> Notification:
    if notification.status in (NotificationStatus.SENT.value, NotificationStatus.DELIVERED.value):
        return notification
    if notification.attempts >= notification.max_attempts:
        return notification

    notification.attempts += 1
    notification.status = NotificationStatus.PROCESSING.value
    db.flush()

    adapter = get_adapter(NotificationChannel(notification.channel))
    result = adapter.send(notification)
    notification.provider_name = adapter.name
    if result.success:
        notification.status = NotificationStatus.SENT.value
        notification.provider_message_id = result.message_id
        notification.sent_at = datetime.now(timezone.utc)
        notification.last_error = None
    else:
        notification.status = NotificationStatus.FAILED.value
        notification.last_error = (result.error or "Delivery failed")[:1000]
    db.flush()
    return notification
