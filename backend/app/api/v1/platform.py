import csv
import io
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, require_permission, require_platform_admin
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.utils import get_zoneinfo
from app.models.auth import Organization, User
from app.models.base import NotificationChannel, SubscriptionPlan
from app.models.operations import Branch, Customer
from app.models.platform import (
    AuditLog,
    BillingInvoice,
    Notification,
    NotificationTemplate,
    Subscription,
    TelegramLink,
    UsageRecord,
)
from app.notifications.service import DEFAULT_TEMPLATES
from app.security.rbac import Permission
from app.services.analytics import get_analytics_report, get_dashboard_overview
from app.services.audit import record_audit_log
from app.services.billing import (
    PLAN_CATALOG,
    create_upgrade_invoice,
    current_period_key,
    ensure_default_subscription,
    get_plan_limits,
)
from app.services.redis_client import get_redis

router = APIRouter(tags=["platform"])


def _verify_branch_ownership(db: Session, org_id: uuid.UUID, branch_id: uuid.UUID | None) -> None:
    if not branch_id:
        return
    exists = db.execute(
        select(Branch.id).where(Branch.id == branch_id, Branch.organization_id == org_id)
    ).scalar_one_or_none()
    if not exists:
        raise NotFoundError("Branch not found in this organization.")


# --- Dashboard & Analytics ---
@router.get("/dashboard/overview")
def dashboard_overview(
    branch_id: uuid.UUID | None = None,
    target_date: date | None = Query(default=None, alias="date"),
    ctx: AuthContext = Depends(require_permission(Permission.APPOINTMENT_READ)),
    db: Session = Depends(get_db),
) -> dict:
    _verify_branch_ownership(db, ctx.org_id, branch_id)
    tz_name = ctx.organization.default_timezone if ctx.organization else "Africa/Addis_Ababa"
    return get_dashboard_overview(
        db,
        organization_id=ctx.org_id,
        branch_id=branch_id,
        target_date=target_date,
        tz_name=tz_name,
    )


@router.get("/dashboard/analytics")
def dashboard_analytics(
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: uuid.UUID | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.ANALYTICS_READ)),
    db: Session = Depends(get_db),
) -> dict:
    _verify_branch_ownership(db, ctx.org_id, branch_id)
    tz_name = ctx.organization.default_timezone if ctx.organization else "Africa/Addis_Ababa"
    today = datetime.now(timezone.utc).astimezone(get_zoneinfo(tz_name)).date()
    e_date = end_date or today
    s_date = start_date or (e_date - timedelta(days=13))
    return get_analytics_report(
        db,
        organization_id=ctx.org_id,
        start_date=s_date,
        end_date=e_date,
        branch_id=branch_id,
        tz_name=tz_name,
    )


@router.get("/dashboard/analytics/export")
def export_analytics_csv(
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: uuid.UUID | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.ANALYTICS_READ)),
    db: Session = Depends(get_db),
):
    _verify_branch_ownership(db, ctx.org_id, branch_id)
    tz_name = ctx.organization.default_timezone if ctx.organization else "Africa/Addis_Ababa"
    today = datetime.now(timezone.utc).astimezone(get_zoneinfo(tz_name)).date()
    e_date = end_date or today
    s_date = start_date or (e_date - timedelta(days=13))
    report = get_analytics_report(
        db,
        organization_id=ctx.org_id,
        start_date=s_date,
        end_date=e_date,
        branch_id=branch_id,
        tz_name=tz_name,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["date", "appointments", "walk_ins", "completed"])
    for row in report["daily_trends"]:
        writer.writerow([row["date"], row["appointments"], row["walk_ins"], row["completed"]])
    buf.seek(0)
    filename = f"queueflow-analytics-{s_date.isoformat()}-to-{e_date.isoformat()}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- Notifications ---
class TemplateUpsert(BaseModel):
    event_type: str = Field(min_length=2, max_length=64)
    channel: NotificationChannel
    language: str = Field(default="en", pattern="^(en|am)$")
    subject: str = Field(default="", max_length=255)
    body: str = Field(min_length=2, max_length=2000)


@router.get("/notifications")
def list_notifications(
    limit: int = Query(default=50, ge=1, le=200),
    ctx: AuthContext = Depends(require_permission(Permission.NOTIFICATION_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.execute(
        select(Notification)
        .where(Notification.organization_id == ctx.org_id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    ).scalars().all()
    return [
        {
            "id": str(n.id),
            "event_type": n.event_type,
            "channel": n.channel,
            "language": n.language,
            "recipient": n.recipient,
            "subject": n.subject,
            "status": n.status,
            "provider_name": n.provider_name,
            "attempts": n.attempts,
            "last_error": n.last_error,
            "sent_at": n.sent_at.isoformat() if n.sent_at else None,
            "created_at": n.created_at.isoformat(),
        }
        for n in rows
    ]


@router.get("/notification-templates")
def list_notification_templates(
    ctx: AuthContext = Depends(require_permission(Permission.NOTIFICATION_READ)),
    db: Session = Depends(get_db),
) -> dict:
    custom = db.execute(
        select(NotificationTemplate).where(NotificationTemplate.organization_id == ctx.org_id)
    ).scalars().all()
    return {
        "custom": [
            {
                "id": str(t.id),
                "event_type": t.event_type,
                "channel": t.channel,
                "language": t.language,
                "subject": t.subject,
                "body": t.body,
            }
            for t in custom
        ],
        "defaults": [
            {"event_type": k[0], "language": k[1], "subject": v[0], "body": v[1]}
            for k, v in DEFAULT_TEMPLATES.items()
        ],
    }


@router.put("/notification-templates")
def upsert_notification_template(
    payload: TemplateUpsert,
    ctx: AuthContext = Depends(require_permission(Permission.NOTIFICATION_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    existing = db.execute(
        select(NotificationTemplate).where(
            NotificationTemplate.organization_id == ctx.org_id,
            NotificationTemplate.event_type == payload.event_type,
            NotificationTemplate.channel == payload.channel.value,
            NotificationTemplate.language == payload.language,
        )
    ).scalar_one_or_none()
    if existing:
        existing.subject = payload.subject
        existing.body = payload.body
    else:
        existing = NotificationTemplate(
            organization_id=ctx.org_id,
            event_type=payload.event_type,
            channel=payload.channel.value,
            language=payload.language,
            subject=payload.subject,
            body=payload.body,
        )
        db.add(existing)
    db.commit()
    return {"message": "Notification template saved."}


class TelegramLinkRequest(BaseModel):
    customer_id: uuid.UUID
    chat_id: str = Field(min_length=1, max_length=64)
    username: str | None = Field(default=None, max_length=120)


@router.post("/telegram/link")
def link_telegram_account(
    payload: TelegramLinkRequest,
    ctx: AuthContext = Depends(require_permission(Permission.CUSTOMER_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    cust = db.execute(
        select(Customer).where(Customer.id == payload.customer_id, Customer.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not cust:
        raise NotFoundError("Customer not found.")
    existing = db.execute(
        select(TelegramLink).where(
            TelegramLink.organization_id == ctx.org_id,
            TelegramLink.customer_id == payload.customer_id,
        )
    ).scalar_one_or_none()
    if existing:
        existing.chat_id = payload.chat_id.strip()
        existing.username = payload.username
        existing.is_verified = True
    else:
        db.add(
            TelegramLink(
                organization_id=ctx.org_id,
                customer_id=payload.customer_id,
                chat_id=payload.chat_id.strip(),
                username=payload.username,
                is_verified=True,
            )
        )
    db.commit()
    return {"message": "Telegram account linked."}


@router.post("/telegram/webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    if not settings.telegram_webhook_secret:
        raise ForbiddenError("Telegram webhook secret is not configured.", code="TELEGRAM_UNCONFIGURED")
    if x_telegram_bot_api_secret_token != settings.telegram_webhook_secret:
        raise ForbiddenError("Invalid Telegram webhook secret.", code="INVALID_WEBHOOK_SECRET")
    update = await request.json()
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = str(chat.get("id", "")).strip()
    text_body = str(message.get("text", "")).strip()
    # Expect "/start <org_id>:<customer_id>" initiated by the customer
    if chat_id and text_body.startswith("/start "):
        arg = text_body.split(" ", 1)[1].strip()
        parts = arg.split(":")
        if len(parts) == 2:
            try:
                org_id = uuid.UUID(parts[0])
                customer_id = uuid.UUID(parts[1])
                cust = db.execute(
                    select(Customer).where(Customer.id == customer_id, Customer.organization_id == org_id)
                ).scalar_one_or_none()
                if cust:
                    existing = db.execute(
                        select(TelegramLink).where(
                            TelegramLink.organization_id == org_id,
                            TelegramLink.customer_id == customer_id,
                        )
                    ).scalar_one_or_none()
                    if existing:
                        existing.chat_id = chat_id
                        existing.username = chat.get("username")
                        existing.is_verified = True
                    else:
                        db.add(
                            TelegramLink(
                                organization_id=org_id,
                                customer_id=customer_id,
                                chat_id=chat_id,
                                username=chat.get("username"),
                                is_verified=True,
                            )
                        )
                    db.commit()
                    return {"ok": True, "linked": True}
            except ValueError:
                pass
    return {"ok": True, "linked": False}


# --- Billing ---
class UpgradeRequest(BaseModel):
    plan: SubscriptionPlan
    currency: str = Field(default="ETB", max_length=8)


@router.get("/billing")
def get_billing(
    ctx: AuthContext = Depends(require_permission(Permission.BILLING_READ)),
    db: Session = Depends(get_db),
) -> dict:
    sub = ensure_default_subscription(db, ctx.org_id, currency=ctx.organization.default_currency if ctx.organization else "ETB")
    limits = get_plan_limits(sub)
    usage = db.execute(
        select(UsageRecord).where(
            UsageRecord.organization_id == ctx.org_id,
            UsageRecord.metric == "appointments_monthly",
            UsageRecord.period_key == current_period_key(),
        )
    ).scalar_one_or_none()
    invoices = db.execute(
        select(BillingInvoice)
        .where(BillingInvoice.organization_id == ctx.org_id)
        .order_by(BillingInvoice.created_at.desc())
        .limit(20)
    ).scalars().all()
    db.commit()
    return {
        "subscription": {
            "plan": sub.plan,
            "status": sub.status,
            "currency": sub.currency,
            "monthly_price": str(sub.monthly_price),
            "current_period_start": sub.current_period_start.isoformat(),
            "current_period_end": sub.current_period_end.isoformat(),
            "external_provider": sub.external_provider,
        },
        "limits": {
            "max_branches": limits.max_branches,
            "max_staff": limits.max_staff,
            "max_monthly_appointments": limits.max_monthly_appointments,
            "analytics_advanced": limits.analytics_advanced,
            "public_displays": limits.public_displays,
            "telegram_notifications": limits.telegram_notifications,
            "api_access": limits.api_access,
        },
        "usage": {"appointments_this_month": usage.count if usage else 0, "period": current_period_key()},
        "plans": [
            {
                "code": p.code.value,
                "name": p.name,
                "max_branches": p.max_branches,
                "max_staff": p.max_staff,
                "max_monthly_appointments": p.max_monthly_appointments,
                "suggested_price_etb": str(p.suggested_price_etb),
                "suggested_price_usd": str(p.suggested_price_usd),
                "analytics_advanced": p.analytics_advanced,
                "public_displays": p.public_displays,
                "telegram_notifications": p.telegram_notifications,
                "api_access": p.api_access,
            }
            for p in PLAN_CATALOG.values()
        ],
        "invoices": [
            {
                "invoice_number": inv.invoice_number,
                "amount": str(inv.amount),
                "currency": inv.currency,
                "status": inv.status,
                "provider": inv.provider,
                "created_at": inv.created_at.isoformat(),
            }
            for inv in invoices
        ],
    }


@router.post("/billing/upgrade-request", status_code=201)
def request_upgrade(
    payload: UpgradeRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BILLING_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    invoice, checkout = create_upgrade_invoice(db, ctx.org_id, payload.plan, currency=payload.currency)
    db.commit()
    return {
        "invoice": {
            "invoice_number": invoice.invoice_number,
            "amount": str(invoice.amount),
            "currency": invoice.currency,
            "status": invoice.status,
        },
        "checkout": checkout,
    }


# --- Tenant Audit Logs ---
@router.get("/audit-logs")
def list_org_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    ctx: AuthContext = Depends(require_permission(Permission.AUDIT_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.execute(
        select(AuditLog)
        .where(AuditLog.organization_id == ctx.org_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "action": r.action,
            "resource_type": r.resource_type,
            "resource_id": r.resource_id,
            "actor_id": str(r.actor_id) if r.actor_id else None,
            "details": r.details,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


# --- Platform Admin ---
@router.get("/admin/businesses")
def admin_list_businesses(
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    orgs = db.execute(select(Organization).order_by(Organization.created_at.desc())).scalars().all()
    return [
        {
            "id": str(o.id),
            "name": o.name,
            "slug": o.slug,
            "industry": o.industry,
            "default_currency": o.default_currency,
            "default_timezone": o.default_timezone,
            "is_active": o.is_active,
            "created_at": o.created_at.isoformat(),
        }
        for o in orgs
    ]


@router.get("/admin/subscriptions")
def admin_list_subscriptions(
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.execute(
        select(Subscription, Organization.name)
        .join(Organization, Organization.id == Subscription.organization_id)
        .order_by(Subscription.created_at.desc())
    ).all()
    return [
        {
            "id": str(s.id),
            "organization_id": str(s.organization_id),
            "organization_name": org_name,
            "plan": s.plan,
            "status": s.status,
            "currency": s.currency,
            "monthly_price": str(s.monthly_price),
            "external_provider": s.external_provider,
        }
        for s, org_name in rows
    ]


@router.get("/admin/audit-logs")
def admin_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).scalars().all()
    return [
        {
            "id": str(r.id),
            "organization_id": str(r.organization_id) if r.organization_id else None,
            "actor_id": str(r.actor_id) if r.actor_id else None,
            "action": r.action,
            "resource_type": r.resource_type,
            "resource_id": r.resource_id,
            "details": r.details,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/admin/system-health")
def admin_system_health(
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    redis_ok = get_redis() is not None
    org_count = db.execute(select(func.count(Organization.id))).scalar_one()
    user_count = db.execute(select(func.count(User.id))).scalar_one()
    return {
        "database": "ok" if db_ok else "error",
        "redis": "ok" if redis_ok else "degraded",
        "organizations_total": org_count,
        "users_total": user_count,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


class OrgStatusUpdate(BaseModel):
    is_active: bool


@router.patch("/admin/businesses/{org_id}/status")
def admin_update_business_status(
    org_id: uuid.UUID,
    payload: OrgStatusUpdate,
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    org = db.get(Organization, org_id)
    if not org:
        raise NotFoundError("Organization not found.")
    org.is_active = payload.is_active
    record_audit_log(
        db,
        organization_id=org.id,
        actor_id=admin.id,
        action="ADMIN_ORG_STATUS_UPDATED",
        resource_type="organization",
        resource_id=org.id,
        details={"is_active": payload.is_active},
    )
    db.commit()
    return {"id": str(org.id), "is_active": org.is_active}


@router.get("/admin/invoices")
def admin_list_invoices(
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.execute(
        select(BillingInvoice, Organization.name)
        .join(Organization, Organization.id == BillingInvoice.organization_id)
        .order_by(BillingInvoice.created_at.desc())
        .limit(100)
    ).all()
    return [
        {
            "id": str(inv.id),
            "invoice_number": inv.invoice_number,
            "organization_name": org_name,
            "amount": str(inv.amount),
            "currency": inv.currency,
            "status": inv.status,
            "provider": inv.provider,
            "created_at": inv.created_at.isoformat(),
        }
        for inv, org_name in rows
    ]


@router.post("/admin/invoices/{invoice_id}/confirm")
def admin_confirm_invoice(
    invoice_id: uuid.UUID,
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    inv = db.get(BillingInvoice, invoice_id)
    if not inv:
        raise NotFoundError("Invoice not found.")
    inv.status = "PAID"
    inv.paid_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        organization_id=inv.organization_id,
        actor_id=admin.id,
        action="ADMIN_INVOICE_CONFIRMED",
        resource_type="billing_invoice",
        resource_id=inv.id,
        details={"invoice_number": inv.invoice_number, "amount": str(inv.amount), "currency": inv.currency},
    )
    db.commit()
    return {"id": str(inv.id), "status": inv.status, "paid_at": inv.paid_at.isoformat()}
