"""Platform Super Admin REST API (`/api/v1/platform/*`).

Every endpoint strictly enforces granular platform RBAC permissions resolved
from database tables (`platform_user_roles` -> `platform_role_permissions`).
Never trusts client-supplied roles, hardcoded emails, or unverified claims.
"""
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.api.deps import (
    PlatformAuthContext,
    get_client_ip,
    get_platform_context,
    require_platform_permission,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.utils import slugify
from app.models.auth import Organization, OrganizationMember, RefreshToken, User
from app.models.base import NotificationStatus
from app.models.industry import BusinessModule, BusinessType, Reservation
from app.models.operations import Branch, StaffProfile
from app.models.platform import BillingInvoice, Notification, Subscription
from app.models.platform_admin import (
    BusinessModuleEntitlement,
    ModuleDefinition,
    PlatformAuditLog,
    PlatformConfiguration,
    PlatformRole,
    PlatformUserRole,
    SubscriptionPlanEntitlement,
    SubscriptionPlanModel,
    SupportAccessSession,
)
from app.models.scheduling import Appointment, QueueTicket
from app.security.platform_rbac import PlatformPermission, PlatformRoleName
from app.security.rbac import RoleName
from app.services.business_config import ensure_builtin_business_types
from app.services.platform_admin import (
    DEFAULT_SUSPENSION_POLICY,
    assign_platform_role,
    count_active_super_admins,
    ensure_platform_rbac_seeded,
    get_or_create_platform_config,
    get_user_platform_roles_and_permissions,
    record_platform_audit,
    revoke_all_user_sessions,
    sync_legacy_admin_flag,
)

router = APIRouter(prefix="/platform", tags=["platform-super-admin"])


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------
class OrgStatusUpdate(BaseModel):
    action: str = Field(pattern="^(activate|suspend|reactivate|approve|reject|archive)$")
    reason: str = Field(min_length=3, max_length=255)
    suspension_message: str | None = Field(default=None, max_length=500)
    suspension_policy: dict[str, bool] | None = None


class TransferOwnershipRequest(BaseModel):
    new_owner_email: str = Field(min_length=5, max_length=255)
    reason: str = Field(min_length=3, max_length=255)


class OrgModuleEntitlementUpdate(BaseModel):
    is_entitled: bool
    usage_limit: int | None = Field(default=None, ge=0)
    reason: str = Field(default="", max_length=255)


class UserStatusUpdate(BaseModel):
    is_active: bool
    reason: str = Field(min_length=3, max_length=255)


class AssignPlatformRoleRequest(BaseModel):
    role_name: PlatformRoleName
    reason: str = Field(min_length=3, max_length=255)


class GlobalBusinessTypeCreate(BaseModel):
    slug: str | None = Field(default=None, max_length=80)
    name: str = Field(min_length=2, max_length=160)
    name_am: str | None = Field(default=None, max_length=160)
    description: str = Field(default="", max_length=500)
    icon: str = Field(default="Building2", max_length=64)
    category: str = Field(default="General", max_length=80)
    default_config: dict[str, Any] = Field(default_factory=dict)


class GlobalBusinessTypeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    name_am: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=500)
    icon: str | None = Field(default=None, max_length=64)
    category: str | None = Field(default=None, max_length=80)
    default_config: dict[str, Any] | None = None
    is_active: bool | None = None


class ModuleDefinitionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    is_available: bool | None = None
    default_enabled: bool | None = None
    dependencies: list[str] | None = None
    compatible_business_types: list[str] | None = None
    min_plan_code: str | None = Field(default=None, max_length=32)


class PlanCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern="^[A-Z0-9_]+$")
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=500)
    monthly_price_etb: Decimal = Field(default=Decimal("0.00"), ge=0)
    annual_price_etb: Decimal = Field(default=Decimal("0.00"), ge=0)
    monthly_price_usd: Decimal = Field(default=Decimal("0.00"), ge=0)
    annual_price_usd: Decimal = Field(default=Decimal("0.00"), ge=0)
    trial_days: int = Field(default=14, ge=0, le=365)
    max_branches: int | None = Field(default=None, ge=1)
    max_staff: int | None = Field(default=None, ge=1)
    max_monthly_appointments: int | None = Field(default=None, ge=1)
    is_active: bool = True
    is_public: bool = True


class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    monthly_price_etb: Decimal | None = Field(default=None, ge=0)
    annual_price_etb: Decimal | None = Field(default=None, ge=0)
    monthly_price_usd: Decimal | None = Field(default=None, ge=0)
    annual_price_usd: Decimal | None = Field(default=None, ge=0)
    trial_days: int | None = Field(default=None, ge=0, le=365)
    max_branches: int | None = Field(default=None, ge=1)
    max_staff: int | None = Field(default=None, ge=1)
    max_monthly_appointments: int | None = Field(default=None, ge=1)
    is_active: bool | None = None
    is_public: bool | None = None


class OrgSubscriptionUpdate(BaseModel):
    plan: str = Field(min_length=2, max_length=32)
    status: str = Field(pattern="^(TRIALING|ACTIVE|PAST_DUE|SUSPENDED|CANCELLED)$")
    currency: str | None = Field(default=None, max_length=8)
    monthly_price: Decimal | None = Field(default=None, ge=0)
    reason: str = Field(min_length=3, max_length=255)


class PlatformConfigUpdate(BaseModel):
    platform_name: str | None = Field(default=None, min_length=2, max_length=120)
    support_email: str | None = Field(default=None, min_length=5, max_length=255)
    support_phone: str | None = Field(default=None, max_length=40)
    logo_url: str | None = Field(default=None, max_length=500)
    default_language: str | None = Field(default=None, pattern="^(en|am)$")
    supported_languages: list[str] | None = None
    default_timezone: str | None = Field(default=None, max_length=64)
    allow_business_registration: bool | None = None
    require_business_approval: bool | None = None
    default_trial_days: int | None = Field(default=None, ge=0, le=365)
    min_password_length: int | None = Field(default=None, ge=8, le=64)
    require_admin_mfa: bool | None = None
    session_expire_days: int | None = Field(default=None, ge=1, le=90)
    maintenance_mode: bool | None = None
    maintenance_message: str | None = Field(default=None, max_length=500)
    data_retention_days: int | None = Field(default=None, ge=30, le=3650)
    privacy_policy_url: str | None = Field(default=None, max_length=500)
    terms_of_service_url: str | None = Field(default=None, max_length=500)
    rate_limit_settings: dict[str, Any] | None = None


class SupportAccessCreate(BaseModel):
    organization_id: uuid.UUID
    reason: str = Field(min_length=5, max_length=500)
    duration_minutes: int = Field(default=30, ge=5, le=240)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _audit(
    db: Session,
    request: Request,
    pctx: PlatformAuthContext,
    action: str,
    target_type: str,
    target_id: str | uuid.UUID | None,
    metadata: dict[str, Any] | None = None,
    outcome: str = "SUCCESS",
) -> None:
    record_platform_audit(
        db,
        actor_id=pctx.user.id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        outcome=outcome,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        metadata=metadata or {},
    )


def _check_redis_health() -> dict[str, Any]:
    try:
        import redis

        r = redis.from_url(settings.redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
        ok = bool(r.ping())
        return {"status": "healthy" if ok else "unhealthy"}
    except Exception:
        return {"status": "unhealthy"}


def _check_db_health(db: Session) -> dict[str, Any]:
    try:
        db.execute(text("SELECT 1"))
        return {"status": "healthy"}
    except Exception:
        return {"status": "unhealthy"}


def _serialize_org_summary(db: Session, org: Organization) -> dict[str, Any]:
    sub = db.execute(select(Subscription).where(Subscription.organization_id == org.id)).scalar_one_or_none()
    branch_count = db.execute(select(func.count(Branch.id)).where(Branch.organization_id == org.id)).scalar_one()
    staff_count = db.execute(select(func.count(StaffProfile.id)).where(StaffProfile.organization_id == org.id)).scalar_one()
    appt_count = db.execute(select(func.count(Appointment.id)).where(Appointment.organization_id == org.id)).scalar_one()
    owner_row = db.execute(
        select(User.id, User.full_name, User.email)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.role == RoleName.OWNER.value,
            OrganizationMember.is_active.is_(True),
        )
    ).first()
    return {
        "id": str(org.id),
        "name": org.name,
        "slug": org.slug,
        "industry": org.industry,
        "business_type_slug": org.business_type_slug or "other_custom",
        "status": org.status,
        "is_active": org.is_active,
        "suspension_reason": org.suspension_reason,
        "suspension_message": org.suspension_message,
        "suspension_policy": org.suspension_policy or DEFAULT_SUSPENSION_POLICY,
        "suspended_at": org.suspended_at.isoformat() if org.suspended_at else None,
        "archived_at": org.archived_at.isoformat() if org.archived_at else None,
        "default_timezone": org.default_timezone,
        "default_currency": org.default_currency,
        "contact_email": org.contact_email,
        "owner": (
            {"id": str(owner_row[0]), "full_name": owner_row[1], "email": owner_row[2]}
            if owner_row
            else None
        ),
        "subscription": (
            {
                "plan": sub.plan,
                "status": sub.status,
                "currency": sub.currency,
                "monthly_price": str(sub.monthly_price),
            }
            if sub
            else None
        ),
        "counts": {
            "branches": int(branch_count or 0),
            "staff": int(staff_count or 0),
            "appointments": int(appt_count or 0),
        },
        "created_at": org.created_at.isoformat(),
    }


# ---------------------------------------------------------------------------
# 1. Identity & Dashboard
# ---------------------------------------------------------------------------
@router.get("/me")
def platform_me(pctx: PlatformAuthContext = Depends(get_platform_context)) -> dict:
    return {
        "user": {
            "id": str(pctx.user.id),
            "email": pctx.user.email,
            "full_name": pctx.user.full_name,
        },
        "roles": pctx.roles,
        "permissions": sorted(pctx.permissions),
    }


@router.get("/dashboard")
def platform_dashboard(
    days: int = Query(default=30, ge=1, le=365),
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.DASHBOARD_READ)),
    db: Session = Depends(get_db),
) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)

    total_businesses = int(db.execute(select(func.count(Organization.id))).scalar_one() or 0)
    active_businesses = int(
        db.execute(select(func.count(Organization.id)).where(Organization.status == "ACTIVE")).scalar_one() or 0
    )
    suspended_businesses = int(
        db.execute(select(func.count(Organization.id)).where(Organization.status == "SUSPENDED")).scalar_one() or 0
    )
    pending_businesses = int(
        db.execute(select(func.count(Organization.id)).where(Organization.status == "PENDING")).scalar_one() or 0
    )
    total_users = int(db.execute(select(func.count(User.id))).scalar_one() or 0)
    active_subs = int(
        db.execute(select(func.count(Subscription.id)).where(Subscription.status == "ACTIVE")).scalar_one() or 0
    )
    trial_subs = int(
        db.execute(select(func.count(Subscription.id)).where(Subscription.status == "TRIALING")).scalar_one() or 0
    )
    total_branches = int(db.execute(select(func.count(Branch.id))).scalar_one() or 0)
    total_appointments = int(db.execute(select(func.count(Appointment.id))).scalar_one() or 0)
    total_queue_tickets = int(db.execute(select(func.count(QueueTicket.id))).scalar_one() or 0)
    total_reservations = int(db.execute(select(func.count(Reservation.id))).scalar_one() or 0)
    failed_notifications = int(
        db.execute(
            select(func.count(Notification.id)).where(
                Notification.status == NotificationStatus.FAILED.value,
                Notification.created_at >= since,
            )
        ).scalar_one()
        or 0
    )

    by_industry_raw = db.execute(
        select(Organization.business_type_slug, func.count(Organization.id))
        .group_by(Organization.business_type_slug)
        .order_by(func.count(Organization.id).desc())
    ).all()
    by_industry_map: dict[str, int] = {}
    for slug, cnt in by_industry_raw:
        key = slug or "other_custom"
        by_industry_map[key] = by_industry_map.get(key, 0) + int(cnt)
    by_industry_rows = sorted(by_industry_map.items(), key=lambda x: x[1], reverse=True)
    plan_rows = db.execute(
        select(Subscription.plan, func.count(Subscription.id)).group_by(Subscription.plan)
    ).all()

    recent_orgs = db.execute(
        select(Organization).order_by(Organization.created_at.desc()).limit(6)
    ).scalars().all()
    recent_audits = db.execute(
        select(PlatformAuditLog).order_by(PlatformAuditLog.created_at.desc()).limit(10)
    ).scalars().all()

    return {
        "range_days": days,
        "kpis": {
            "total_businesses": total_businesses,
            "active_businesses": active_businesses,
            "suspended_businesses": suspended_businesses,
            "pending_businesses": pending_businesses,
            "total_users": total_users,
            "active_subscriptions": active_subs,
            "trial_subscriptions": trial_subs,
            "total_branches": total_branches,
            "total_appointments": total_appointments,
            "total_queue_tickets": total_queue_tickets,
            "total_reservations": total_reservations,
            "failed_notifications": failed_notifications,
        },
        "businesses_by_industry": [{"business_type": r[0], "count": int(r[1])} for r in by_industry_rows],
        "subscription_distribution": [{"plan": r[0], "count": int(r[1])} for r in plan_rows],
        "recent_businesses": [
            {
                "id": str(o.id),
                "name": o.name,
                "slug": o.slug,
                "business_type_slug": o.business_type_slug or "other_custom",
                "status": o.status,
                "created_at": o.created_at.isoformat(),
            }
            for o in recent_orgs
        ],
        "recent_audit_actions": [
            {
                "id": str(a.id),
                "action": a.action,
                "target_type": a.target_type,
                "target_id": a.target_id,
                "outcome": a.outcome,
                "created_at": a.created_at.isoformat(),
            }
            for a in recent_audits
        ],
        "health": {
            "database": _check_db_health(db),
            "redis": _check_redis_health(),
            "api": {"status": "healthy"},
        },
    }


# ---------------------------------------------------------------------------
# 2. Business & Tenant Management
# ---------------------------------------------------------------------------
@router.get("/businesses")
def list_businesses(
    search: str | None = None,
    business_type: str | None = None,
    status: str | None = None,
    plan: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.BUSINESSES_READ)),
    db: Session = Depends(get_db),
) -> dict:
    q = select(Organization)
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.where(or_(Organization.name.ilike(like), Organization.slug.ilike(like)))
    if business_type:
        q = q.where(Organization.business_type_slug == business_type)
    if status:
        q = q.where(Organization.status == status.upper())
    if plan:
        q = q.join(Subscription, Subscription.organization_id == Organization.id).where(
            Subscription.plan == plan.upper()
        )
    total = int(db.execute(select(func.count()).select_from(q.subquery())).scalar_one() or 0)
    rows = db.execute(
        q.order_by(Organization.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return {
        "items": [_serialize_org_summary(db, o) for o in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/businesses/{org_id}")
def get_business_detail(
    org_id: uuid.UUID,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.BUSINESSES_READ)),
    db: Session = Depends(get_db),
) -> dict:
    org = db.get(Organization, org_id)
    if not org:
        raise NotFoundError("Business not found.")
    data = _serialize_org_summary(db, org)
    branches = db.execute(select(Branch).where(Branch.organization_id == org.id)).scalars().all()
    modules = db.execute(select(BusinessModule).where(BusinessModule.organization_id == org.id)).scalars().all()
    entitlements = db.execute(
        select(BusinessModuleEntitlement).where(BusinessModuleEntitlement.organization_id == org.id)
    ).scalars().all()
    audits = db.execute(
        select(PlatformAuditLog)
        .where(PlatformAuditLog.target_id == str(org.id))
        .order_by(PlatformAuditLog.created_at.desc())
        .limit(20)
    ).scalars().all()
    data["branches"] = [
        {"id": str(b.id), "name": b.name, "slug": b.slug, "city": b.city, "is_active": b.is_active}
        for b in branches
    ]
    data["enabled_modules"] = [m.module_key for m in modules if m.is_enabled]
    data["entitlement_overrides"] = [
        {
            "module_key": e.module_key,
            "is_entitled": e.is_entitled,
            "usage_limit": e.usage_limit,
            "reason": e.reason,
        }
        for e in entitlements
    ]
    data["audit_history"] = [
        {
            "id": str(a.id),
            "action": a.action,
            "outcome": a.outcome,
            "metadata": a.metadata_json,
            "created_at": a.created_at.isoformat(),
        }
        for a in audits
    ]
    return data


@router.patch("/businesses/{org_id}/status")
def update_business_status(
    request: Request,
    org_id: uuid.UUID,
    payload: OrgStatusUpdate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.BUSINESSES_SUSPEND)),
    db: Session = Depends(get_db),
) -> dict:
    org = db.get(Organization, org_id)
    if not org:
        raise NotFoundError("Business not found.")

    now = datetime.now(timezone.utc)
    prev_status = org.status
    action = payload.action

    if action in ("activate", "reactivate", "approve"):
        org.status = "ACTIVE"
        org.is_active = True
        org.suspended_at = None
        org.suspension_reason = None
        org.suspension_message = None
    elif action == "suspend":
        org.status = "SUSPENDED"
        org.suspended_at = now
        org.suspension_reason = payload.reason
        org.suspension_message = payload.suspension_message or "This business is temporarily suspended."
        policy = dict(DEFAULT_SUSPENSION_POLICY)
        if payload.suspension_policy:
            for k in DEFAULT_SUSPENSION_POLICY:
                if k in payload.suspension_policy:
                    policy[k] = bool(payload.suspension_policy[k])
        org.suspension_policy = policy
    elif action == "reject":
        org.status = "REJECTED"
        org.is_active = False
        org.suspension_reason = payload.reason
        org.suspension_message = payload.suspension_message or "Registration was declined."
    elif action == "archive":
        org.status = "ARCHIVED"
        org.is_active = False
        org.archived_at = now
        org.suspension_reason = payload.reason
        org.suspension_message = payload.suspension_message or "This business account has been archived."

    _audit(
        db,
        request,
        pctx,
        action=f"BUSINESS_{action.upper()}",
        target_type="organization",
        target_id=org.id,
        metadata={"previous_status": prev_status, "new_status": org.status, "reason": payload.reason},
    )
    db.commit()
    db.refresh(org)
    return _serialize_org_summary(db, org)


@router.post("/businesses/{org_id}/transfer-ownership")
def transfer_business_ownership(
    request: Request,
    org_id: uuid.UUID,
    payload: TransferOwnershipRequest,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.BUSINESSES_UPDATE)),
    db: Session = Depends(get_db),
) -> dict:
    org = db.get(Organization, org_id)
    if not org:
        raise NotFoundError("Business not found.")
    email_norm = payload.new_owner_email.strip().lower()
    new_owner = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if not new_owner or not new_owner.is_active:
        raise NotFoundError("Target owner account not found or inactive.")

    current_owners = db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.role == RoleName.OWNER.value,
            OrganizationMember.is_active.is_(True),
        )
    ).scalars().all()
    for owner_m in current_owners:
        if owner_m.user_id != new_owner.id:
            owner_m.role = RoleName.ADMIN.value

    target_membership = db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.user_id == new_owner.id,
        )
    ).scalar_one_or_none()
    if target_membership:
        target_membership.role = RoleName.OWNER.value
        target_membership.is_active = True
    else:
        db.add(
            OrganizationMember(
                organization_id=org.id,
                user_id=new_owner.id,
                role=RoleName.OWNER.value,
                is_active=True,
                invited_by_id=pctx.user.id,
            )
        )

    _audit(
        db,
        request,
        pctx,
        action="BUSINESS_OWNERSHIP_TRANSFERRED",
        target_type="organization",
        target_id=org.id,
        metadata={"new_owner_id": str(new_owner.id), "reason": payload.reason},
    )
    db.commit()
    return {"message": "Ownership transferred successfully.", "new_owner_email": new_owner.email}


@router.put("/businesses/{org_id}/modules/{module_key}")
def set_business_module_entitlement(
    request: Request,
    org_id: uuid.UUID,
    module_key: str,
    payload: OrgModuleEntitlementUpdate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.MODULES_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    org = db.get(Organization, org_id)
    if not org:
        raise NotFoundError("Business not found.")
    mod = db.execute(
        select(ModuleDefinition).where(ModuleDefinition.module_key == module_key)
    ).scalar_one_or_none()
    if not mod:
        raise NotFoundError("Unknown module key.")

    ent = db.execute(
        select(BusinessModuleEntitlement).where(
            BusinessModuleEntitlement.organization_id == org.id,
            BusinessModuleEntitlement.module_key == module_key,
        )
    ).scalar_one_or_none()
    if ent:
        ent.is_entitled = payload.is_entitled
        ent.usage_limit = payload.usage_limit
        ent.reason = payload.reason
    else:
        ent = BusinessModuleEntitlement(
            organization_id=org.id,
            module_key=module_key,
            is_entitled=payload.is_entitled,
            usage_limit=payload.usage_limit,
            reason=payload.reason,
        )
        db.add(ent)

    if not payload.is_entitled:
        bm = db.execute(
            select(BusinessModule).where(
                BusinessModule.organization_id == org.id,
                BusinessModule.module_key == module_key,
            )
        ).scalar_one_or_none()
        if bm:
            bm.is_enabled = False

    _audit(
        db,
        request,
        pctx,
        action="BUSINESS_MODULE_ENTITLEMENT_UPDATED",
        target_type="organization",
        target_id=org.id,
        metadata={
            "module_key": module_key,
            "is_entitled": payload.is_entitled,
            "usage_limit": payload.usage_limit,
            "reason": payload.reason,
        },
    )
    db.commit()
    return {
        "organization_id": str(org.id),
        "module_key": module_key,
        "is_entitled": payload.is_entitled,
        "usage_limit": payload.usage_limit,
    }


# ---------------------------------------------------------------------------
# 3. Global User Management
# ---------------------------------------------------------------------------
@router.get("/users")
def list_users(
    search: str | None = None,
    is_active: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.USERS_READ)),
    db: Session = Depends(get_db),
) -> dict:
    q = select(User)
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.where(or_(User.email.ilike(like), User.full_name.ilike(like)))
    if is_active is not None:
        q = q.where(User.is_active.is_(is_active))
    total = int(db.execute(select(func.count()).select_from(q.subquery())).scalar_one() or 0)
    rows = db.execute(
        q.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    items = []
    for u in rows:
        roles, _ = get_user_platform_roles_and_permissions(db, u)
        memberships = db.execute(
            select(Organization.id, Organization.name, OrganizationMember.role)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == u.id, OrganizationMember.is_active.is_(True))
        ).all()
        items.append({
            "id": str(u.id),
            "email": u.email,
            "full_name": u.full_name,
            "is_active": u.is_active,
            "is_email_verified": u.is_email_verified,
            "platform_roles": roles,
            "memberships": [
                {"organization_id": str(m[0]), "organization_name": m[1], "role": m[2]}
                for m in memberships
            ],
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "created_at": u.created_at.isoformat(),
        })
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/users/{user_id}")
def get_user_detail(
    user_id: uuid.UUID,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.USERS_READ)),
    db: Session = Depends(get_db),
) -> dict:
    u = db.get(User, user_id)
    if not u:
        raise NotFoundError("User not found.")
    roles, perms = get_user_platform_roles_and_permissions(db, u)
    memberships = db.execute(
        select(Organization.id, Organization.name, Organization.slug, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(OrganizationMember.user_id == u.id)
    ).all()
    active_refresh = int(
        db.execute(
            select(func.count(RefreshToken.id)).where(
                RefreshToken.user_id == u.id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > datetime.now(timezone.utc),
            )
        ).scalar_one()
        or 0
    )
    return {
        "id": str(u.id),
        "email": u.email,
        "full_name": u.full_name,
        "is_active": u.is_active,
        "is_email_verified": u.is_email_verified,
        "platform_roles": roles,
        "platform_permissions": sorted(perms),
        "memberships": [
            {"organization_id": str(m[0]), "organization_name": m[1], "slug": m[2], "role": m[3]}
            for m in memberships
        ],
        "active_sessions": active_refresh,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "created_at": u.created_at.isoformat(),
    }


@router.patch("/users/{user_id}/status")
def update_user_status(
    request: Request,
    user_id: uuid.UUID,
    payload: UserStatusUpdate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.USERS_SUSPEND)),
    db: Session = Depends(get_db),
) -> dict:
    u = db.get(User, user_id)
    if not u:
        raise NotFoundError("User not found.")
    if not payload.is_active:
        target_roles, _ = get_user_platform_roles_and_permissions(db, u)
        if PlatformRoleName.PLATFORM_SUPER_ADMIN.value in target_roles and count_active_super_admins(db) <= 1:
            raise ConflictError(
                "Cannot disable the last active Platform Super Admin.",
                code="LAST_SUPER_ADMIN_PROTECTED",
            )
        revoke_all_user_sessions(db, u)
    u.is_active = payload.is_active
    _audit(
        db,
        request,
        pctx,
        action="USER_ACTIVATED" if payload.is_active else "USER_SUSPENDED",
        target_type="user",
        target_id=u.id,
        metadata={"reason": payload.reason},
    )
    db.commit()
    return {"id": str(u.id), "is_active": u.is_active}


@router.post("/users/{user_id}/revoke-sessions")
def revoke_user_sessions_endpoint(
    request: Request,
    user_id: uuid.UUID,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.USERS_SUSPEND)),
    db: Session = Depends(get_db),
) -> dict:
    u = db.get(User, user_id)
    if not u:
        raise NotFoundError("User not found.")
    revoked = revoke_all_user_sessions(db, u)
    _audit(
        db,
        request,
        pctx,
        action="USER_SESSIONS_REVOKED",
        target_type="user",
        target_id=u.id,
        metadata={"revoked_refresh_tokens": revoked, "new_token_version": u.token_version},
    )
    db.commit()
    return {"id": str(u.id), "revoked_refresh_tokens": revoked}


@router.post("/users/{user_id}/platform-roles")
def assign_user_platform_role(
    request: Request,
    user_id: uuid.UUID,
    payload: AssignPlatformRoleRequest,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.ADMINS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    if user_id == pctx.user.id:
        raise ForbiddenError("You cannot modify your own platform roles.", code="SELF_ESCALATION_FORBIDDEN")
    u = db.get(User, user_id)
    if not u:
        raise NotFoundError("User not found.")
    assign_platform_role(db, user=u, role_name=payload.role_name, granted_by_id=pctx.user.id)
    roles, _ = get_user_platform_roles_and_permissions(db, u)
    _audit(
        db,
        request,
        pctx,
        action="PLATFORM_ROLE_ASSIGNED",
        target_type="user",
        target_id=u.id,
        metadata={"role_name": payload.role_name.value, "reason": payload.reason},
    )
    db.commit()
    return {"id": str(u.id), "platform_roles": roles}


@router.delete("/users/{user_id}/platform-roles/{role_name}")
def remove_user_platform_role(
    request: Request,
    user_id: uuid.UUID,
    role_name: str,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.ADMINS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    u = db.get(User, user_id)
    if not u:
        raise NotFoundError("User not found.")
    role = db.execute(select(PlatformRole).where(PlatformRole.name == role_name)).scalar_one_or_none()
    if not role:
        raise NotFoundError("Platform role not found.")
    if role.name == PlatformRoleName.PLATFORM_SUPER_ADMIN.value and u.is_active and count_active_super_admins(db) <= 1:
        raise ConflictError(
            "Cannot remove the last active Platform Super Admin.",
            code="LAST_SUPER_ADMIN_PROTECTED",
        )
    link = db.execute(
        select(PlatformUserRole).where(
            PlatformUserRole.user_id == u.id,
            PlatformUserRole.role_id == role.id,
        )
    ).scalar_one_or_none()
    if not link:
        raise NotFoundError("User does not hold that platform role.")
    db.delete(link)
    db.flush()
    sync_legacy_admin_flag(db, u)
    revoke_all_user_sessions(db, u)
    roles, _ = get_user_platform_roles_and_permissions(db, u)
    _audit(
        db,
        request,
        pctx,
        action="PLATFORM_ROLE_REMOVED",
        target_type="user",
        target_id=u.id,
        metadata={"role_name": role.name},
    )
    db.commit()
    return {"id": str(u.id), "platform_roles": roles}


# ---------------------------------------------------------------------------
# 4. Global Business Types Management
# ---------------------------------------------------------------------------
@router.get("/business-types")
def list_global_business_types(
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.DASHBOARD_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    ensure_builtin_business_types(db)
    rows = db.execute(
        select(BusinessType)
        .where(BusinessType.organization_id.is_(None))
        .order_by(BusinessType.category.asc(), BusinessType.name.asc())
    ).scalars().all()
    return [
        {
            "id": str(bt.id),
            "slug": bt.slug,
            "name": bt.name,
            "name_am": bt.name_am,
            "description": bt.description,
            "icon": bt.icon,
            "category": bt.category,
            "is_builtin": bt.is_builtin,
            "is_active": bt.is_active,
            "config_version": int(bt.config_version or 1),
            "default_config": bt.default_config,
        }
        for bt in rows
    ]


@router.post("/business-types", status_code=201)
def create_global_business_type(
    request: Request,
    payload: GlobalBusinessTypeCreate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.BUSINESS_TYPES_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    slug = slugify(payload.slug or payload.name)
    exists = db.execute(
        select(BusinessType.id).where(
            BusinessType.organization_id.is_(None),
            BusinessType.slug == slug,
        )
    ).scalar_one_or_none()
    if exists:
        raise ConflictError("A global business type with this slug already exists.")
    bt = BusinessType(
        organization_id=None,
        slug=slug,
        name=payload.name.strip(),
        name_am=payload.name_am,
        description=payload.description,
        icon=payload.icon,
        category=payload.category,
        is_builtin=False,
        is_active=True,
        config_version=1,
        default_config=payload.default_config,
    )
    db.add(bt)
    db.flush()
    _audit(
        db,
        request,
        pctx,
        action="GLOBAL_BUSINESS_TYPE_CREATED",
        target_type="business_type",
        target_id=bt.id,
        metadata={"slug": slug, "name": bt.name},
    )
    db.commit()
    return {
        "id": str(bt.id),
        "slug": bt.slug,
        "name": bt.name,
        "category": bt.category,
        "config_version": bt.config_version,
        "is_active": bt.is_active,
    }


@router.patch("/business-types/{bt_id}")
def update_global_business_type(
    request: Request,
    bt_id: uuid.UUID,
    payload: GlobalBusinessTypeUpdate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.BUSINESS_TYPES_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    bt = db.execute(
        select(BusinessType).where(
            BusinessType.id == bt_id,
            BusinessType.organization_id.is_(None),
        )
    ).scalar_one_or_none()
    if not bt:
        raise NotFoundError("Global business type not found.")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(bt, k, v)
    bt.config_version = int(bt.config_version or 1) + 1
    _audit(
        db,
        request,
        pctx,
        action="GLOBAL_BUSINESS_TYPE_UPDATED",
        target_type="business_type",
        target_id=bt.id,
        metadata={"slug": bt.slug, "config_version": bt.config_version, "fields": sorted(updates.keys())},
    )
    db.commit()
    return {
        "id": str(bt.id),
        "slug": bt.slug,
        "name": bt.name,
        "config_version": bt.config_version,
        "is_active": bt.is_active,
    }


@router.post("/business-types/{bt_id}/toggle")
def toggle_global_business_type(
    request: Request,
    bt_id: uuid.UUID,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.BUSINESS_TYPES_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    bt = db.execute(
        select(BusinessType).where(
            BusinessType.id == bt_id,
            BusinessType.organization_id.is_(None),
        )
    ).scalar_one_or_none()
    if not bt:
        raise NotFoundError("Global business type not found.")
    bt.is_active = not bt.is_active
    _audit(
        db,
        request,
        pctx,
        action="GLOBAL_BUSINESS_TYPE_TOGGLED",
        target_type="business_type",
        target_id=bt.id,
        metadata={"slug": bt.slug, "is_active": bt.is_active},
    )
    db.commit()
    return {"id": str(bt.id), "slug": bt.slug, "is_active": bt.is_active}


# ---------------------------------------------------------------------------
# 5. Global Module Registry
# ---------------------------------------------------------------------------
@router.get("/modules")
def list_global_modules(
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.DASHBOARD_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    ensure_platform_rbac_seeded(db)
    mods = db.execute(select(ModuleDefinition).order_by(ModuleDefinition.module_key.asc())).scalars().all()
    adoption = dict(
        db.execute(
            select(BusinessModule.module_key, func.count(BusinessModule.id))
            .where(BusinessModule.is_enabled.is_(True))
            .group_by(BusinessModule.module_key)
        ).all()
    )
    return [
        {
            "id": str(m.id),
            "module_key": m.module_key,
            "name": m.name,
            "description": m.description,
            "is_available": m.is_available,
            "default_enabled": m.default_enabled,
            "dependencies": m.dependencies,
            "compatible_business_types": m.compatible_business_types,
            "min_plan_code": m.min_plan_code,
            "active_tenants": int(adoption.get(m.module_key, 0)),
        }
        for m in mods
    ]


@router.patch("/modules/{module_key}")
def update_global_module(
    request: Request,
    module_key: str,
    payload: ModuleDefinitionUpdate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.MODULES_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    m = db.execute(
        select(ModuleDefinition).where(ModuleDefinition.module_key == module_key)
    ).scalar_one_or_none()
    if not m:
        raise NotFoundError("Module not found.")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(m, k, v)
    _audit(
        db,
        request,
        pctx,
        action="GLOBAL_MODULE_UPDATED",
        target_type="module",
        target_id=m.module_key,
        metadata={"fields": sorted(updates.keys()), "is_available": m.is_available},
    )
    db.commit()
    return {
        "module_key": m.module_key,
        "name": m.name,
        "is_available": m.is_available,
        "default_enabled": m.default_enabled,
        "min_plan_code": m.min_plan_code,
    }


# ---------------------------------------------------------------------------
# 6. Subscriptions & Plans
# ---------------------------------------------------------------------------
@router.get("/subscriptions/plans")
def list_subscription_plans(
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.DASHBOARD_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    ensure_platform_rbac_seeded(db)
    plans = db.execute(
        select(SubscriptionPlanModel).order_by(SubscriptionPlanModel.monthly_price_etb.asc())
    ).scalars().all()
    result = []
    for p in plans:
        ents = db.execute(
            select(SubscriptionPlanEntitlement.module_key, SubscriptionPlanEntitlement.is_included)
            .where(SubscriptionPlanEntitlement.plan_id == p.id)
        ).all()
        result.append({
            "id": str(p.id),
            "code": p.code,
            "name": p.name,
            "description": p.description,
            "monthly_price_etb": str(p.monthly_price_etb),
            "annual_price_etb": str(p.annual_price_etb),
            "monthly_price_usd": str(p.monthly_price_usd),
            "annual_price_usd": str(p.annual_price_usd),
            "trial_days": p.trial_days,
            "max_branches": p.max_branches,
            "max_staff": p.max_staff,
            "max_monthly_appointments": p.max_monthly_appointments,
            "is_active": p.is_active,
            "is_public": p.is_public,
            "included_modules": [e[0] for e in ents if e[1]],
        })
    return result


@router.post("/subscriptions/plans", status_code=201)
def create_subscription_plan(
    request: Request,
    payload: PlanCreate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.SUBSCRIPTIONS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    exists = db.execute(
        select(SubscriptionPlanModel.id).where(SubscriptionPlanModel.code == payload.code)
    ).scalar_one_or_none()
    if exists:
        raise ConflictError("Subscription plan code already exists.")
    plan = SubscriptionPlanModel(**payload.model_dump())
    db.add(plan)
    db.flush()
    _audit(
        db,
        request,
        pctx,
        action="SUBSCRIPTION_PLAN_CREATED",
        target_type="subscription_plan",
        target_id=plan.code,
        metadata={"name": plan.name},
    )
    db.commit()
    return {"id": str(plan.id), "code": plan.code, "name": plan.name}


@router.patch("/subscriptions/plans/{plan_id}")
def update_subscription_plan(
    request: Request,
    plan_id: uuid.UUID,
    payload: PlanUpdate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.SUBSCRIPTIONS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    plan = db.get(SubscriptionPlanModel, plan_id)
    if not plan:
        raise NotFoundError("Subscription plan not found.")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(plan, k, v)
    _audit(
        db,
        request,
        pctx,
        action="SUBSCRIPTION_PLAN_UPDATED",
        target_type="subscription_plan",
        target_id=plan.code,
        metadata={"fields": sorted(updates.keys())},
    )
    db.commit()
    return {"id": str(plan.id), "code": plan.code, "name": plan.name, "is_active": plan.is_active}


@router.get("/subscriptions")
def list_tenant_subscriptions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.SUBSCRIPTIONS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    q = select(Subscription, Organization).join(Organization, Organization.id == Subscription.organization_id)
    total = int(db.execute(select(func.count(Subscription.id))).scalar_one() or 0)
    rows = db.execute(
        q.order_by(Subscription.updated_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {
        "items": [
            {
                "organization_id": str(org.id),
                "organization_name": org.name,
                "organization_status": org.status,
                "plan": sub.plan,
                "status": sub.status,
                "currency": sub.currency,
                "monthly_price": str(sub.monthly_price),
                "current_period_end": sub.current_period_end.isoformat(),
                "external_provider": sub.external_provider,
            }
            for sub, org in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.patch("/subscriptions/{org_id}")
def update_tenant_subscription(
    request: Request,
    org_id: uuid.UUID,
    payload: OrgSubscriptionUpdate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.SUBSCRIPTIONS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    sub = db.execute(
        select(Subscription).where(Subscription.organization_id == org_id)
    ).scalar_one_or_none()
    if not sub:
        raise NotFoundError("Subscription not found for this business.")
    prev = {"plan": sub.plan, "status": sub.status}
    sub.plan = payload.plan.upper()
    sub.status = payload.status.upper()
    if payload.currency:
        sub.currency = payload.currency.upper()
    if payload.monthly_price is not None:
        sub.monthly_price = payload.monthly_price
    _audit(
        db,
        request,
        pctx,
        action="TENANT_SUBSCRIPTION_UPDATED",
        target_type="subscription",
        target_id=org_id,
        metadata={"previous": prev, "new_plan": sub.plan, "new_status": sub.status, "reason": payload.reason},
    )
    db.commit()
    return {
        "organization_id": str(org_id),
        "plan": sub.plan,
        "status": sub.status,
        "monthly_price": str(sub.monthly_price),
        "currency": sub.currency,
    }


# ---------------------------------------------------------------------------
# 7. Platform Analytics
# ---------------------------------------------------------------------------
@router.get("/analytics")
def platform_analytics(
    days: int = Query(default=30, ge=1, le=365),
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.ANALYTICS_READ)),
    db: Session = Depends(get_db),
) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)

    appts_total = int(
        db.execute(select(func.count(Appointment.id)).where(Appointment.created_at >= since)).scalar_one() or 0
    )
    appts_completed = int(
        db.execute(
            select(func.count(Appointment.id)).where(
                Appointment.created_at >= since,
                Appointment.status == "COMPLETED",
            )
        ).scalar_one()
        or 0
    )
    appts_cancelled = int(
        db.execute(
            select(func.count(Appointment.id)).where(
                Appointment.created_at >= since,
                Appointment.status == "CANCELLED",
            )
        ).scalar_one()
        or 0
    )
    appts_no_show = int(
        db.execute(
            select(func.count(Appointment.id)).where(
                Appointment.created_at >= since,
                Appointment.status == "NO_SHOW",
            )
        ).scalar_one()
        or 0
    )
    queue_total = int(
        db.execute(select(func.count(QueueTicket.id)).where(QueueTicket.created_at >= since)).scalar_one() or 0
    )
    avg_wait = db.execute(
        select(func.avg(QueueTicket.estimated_wait_minutes)).where(QueueTicket.created_at >= since)
    ).scalar_one()
    paid_revenue = db.execute(
        select(BillingInvoice.currency, func.coalesce(func.sum(BillingInvoice.amount), 0))
        .where(BillingInvoice.status == "PAID", BillingInvoice.paid_at >= since)
        .group_by(BillingInvoice.currency)
    ).all()
    module_adoption = db.execute(
        select(BusinessModule.module_key, func.count(BusinessModule.id))
        .where(BusinessModule.is_enabled.is_(True))
        .group_by(BusinessModule.module_key)
        .order_by(func.count(BusinessModule.id).desc())
    ).all()
    notif_total = int(
        db.execute(select(func.count(Notification.id)).where(Notification.created_at >= since)).scalar_one() or 0
    )
    notif_failed = int(
        db.execute(
            select(func.count(Notification.id)).where(
                Notification.created_at >= since,
                Notification.status == NotificationStatus.FAILED.value,
            )
        ).scalar_one()
        or 0
    )

    denom = appts_total or 1
    return {
        "range_days": days,
        "appointments": {
            "total": appts_total,
            "completed": appts_completed,
            "cancelled": appts_cancelled,
            "no_show": appts_no_show,
            "completion_rate_pct": round((appts_completed / denom) * 100, 1) if appts_total else 0.0,
            "cancellation_rate_pct": round((appts_cancelled / denom) * 100, 1) if appts_total else 0.0,
            "no_show_rate_pct": round((appts_no_show / denom) * 100, 1) if appts_total else 0.0,
        },
        "queues": {
            "total_tickets": queue_total,
            "avg_estimated_wait_minutes": round(float(avg_wait), 1) if avg_wait is not None else 0.0,
        },
        "verified_revenue": [
            {"currency": r[0], "amount": str(r[1])} for r in paid_revenue
        ],
        "module_adoption": [{"module_key": r[0], "tenants": int(r[1])} for r in module_adoption],
        "notifications": {
            "total": notif_total,
            "failed": notif_failed,
            "failure_rate_pct": round((notif_failed / (notif_total or 1)) * 100, 1) if notif_total else 0.0,
        },
    }


# ---------------------------------------------------------------------------
# 8. Audit Logs
# ---------------------------------------------------------------------------
@router.get("/audit-logs")
def list_platform_audit_logs(
    action: str | None = None,
    target_type: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.AUDIT_LOGS_READ)),
    db: Session = Depends(get_db),
) -> dict:
    q = select(PlatformAuditLog)
    if action:
        q = q.where(PlatformAuditLog.action.ilike(f"%{action.strip()}%"))
    if target_type:
        q = q.where(PlatformAuditLog.target_type == target_type)
    total = int(db.execute(select(func.count()).select_from(q.subquery())).scalar_one() or 0)
    rows = db.execute(
        q.order_by(PlatformAuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    actor_ids = {r.actor_id for r in rows if r.actor_id}
    actors = {}
    if actor_ids:
        for u in db.execute(select(User.id, User.email).where(User.id.in_(actor_ids))).all():
            actors[u[0]] = u[1]
    return {
        "items": [
            {
                "id": str(r.id),
                "actor_id": str(r.actor_id) if r.actor_id else None,
                "actor_email": actors.get(r.actor_id) if r.actor_id else None,
                "action": r.action,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "outcome": r.outcome,
                "request_id": r.request_id,
                "metadata": r.metadata_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


# ---------------------------------------------------------------------------
# 9. Global Settings (Zero secrets exposed!)
# ---------------------------------------------------------------------------
def _serialize_platform_config(cfg: PlatformConfiguration) -> dict:
    return {
        "platform_name": cfg.platform_name,
        "support_email": cfg.support_email,
        "support_phone": cfg.support_phone,
        "logo_url": cfg.logo_url,
        "default_language": cfg.default_language,
        "supported_languages": cfg.supported_languages,
        "default_timezone": cfg.default_timezone,
        "allow_business_registration": cfg.allow_business_registration,
        "require_business_approval": cfg.require_business_approval,
        "default_trial_days": cfg.default_trial_days,
        "min_password_length": cfg.min_password_length,
        "require_admin_mfa": cfg.require_admin_mfa,
        "session_expire_days": cfg.session_expire_days,
        "maintenance_mode": cfg.maintenance_mode,
        "maintenance_message": cfg.maintenance_message,
        "data_retention_days": cfg.data_retention_days,
        "privacy_policy_url": cfg.privacy_policy_url,
        "terms_of_service_url": cfg.terms_of_service_url,
        "rate_limit_settings": cfg.rate_limit_settings,
        # Read-only provider status flags (never raw secret values)
        "provider_configuration": {
            "email_provider": settings.email_provider,
            "sms_provider": settings.sms_provider,
            "telegram_provider": settings.telegram_provider,
            "payment_provider": settings.payment_provider,
            "smtp_configured": bool(settings.smtp_host),
            "sms_configured": bool(settings.sms_api_url and settings.sms_api_key),
            "telegram_configured": bool(settings.telegram_bot_token),
            "payment_webhook_configured": bool(settings.payment_webhook_secret),
        },
    }


@router.get("/settings")
def get_platform_settings(
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.SETTINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    cfg = get_or_create_platform_config(db)
    db.commit()
    return _serialize_platform_config(cfg)


@router.put("/settings")
def update_platform_settings(
    request: Request,
    payload: PlatformConfigUpdate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.SETTINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    cfg = get_or_create_platform_config(db)
    updates = payload.model_dump(exclude_unset=True)
    # Prevent storing secret-looking keys in free-form JSON settings
    if "rate_limit_settings" in updates and isinstance(updates["rate_limit_settings"], dict):
        for k in updates["rate_limit_settings"]:
            if any(bad in k.lower() for bad in ("secret", "password", "token", "key")):
                raise ValidationError("Secrets cannot be stored in platform configuration JSON.")
    for k, v in updates.items():
        setattr(cfg, k, v)
    _audit(
        db,
        request,
        pctx,
        action="PLATFORM_SETTINGS_UPDATED",
        target_type="platform_configuration",
        target_id="global",
        metadata={"fields": sorted(updates.keys())},
    )
    db.commit()
    db.refresh(cfg)
    return _serialize_platform_config(cfg)


# ---------------------------------------------------------------------------
# 10. System Health
# ---------------------------------------------------------------------------
@router.get("/health")
def platform_health(
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.HEALTH_READ)),
    db: Session = Depends(get_db),
) -> dict:
    db_h = _check_db_health(db)
    redis_h = _check_redis_health()
    pending_notif = int(
        db.execute(
            select(func.count(Notification.id)).where(Notification.status == NotificationStatus.PENDING.value)
        ).scalar_one()
        or 0
    )
    failed_notif = int(
        db.execute(
            select(func.count(Notification.id)).where(Notification.status == NotificationStatus.FAILED.value)
        ).scalar_one()
        or 0
    )
    return {
        "api": {"status": "healthy", "environment": settings.app_env},
        "database": db_h,
        "redis": redis_h,
        "notifications": {
            "status": "degraded" if failed_notif > 20 else "healthy",
            "pending": pending_notif,
            "failed": failed_notif,
            "email_provider": settings.email_provider,
            "sms_provider": settings.sms_provider,
            "telegram_provider": settings.telegram_provider,
        },
        "websocket": {"status": "healthy" if redis_h["status"] == "healthy" else "degraded"},
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


# ---------------------------------------------------------------------------
# 11. Controlled Support Access Sessions
# ---------------------------------------------------------------------------
@router.get("/support-access")
def list_support_access_sessions(
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.SUPPORT_ACCESS_MANAGE)),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.execute(
        select(SupportAccessSession, Organization.name, User.email)
        .join(Organization, Organization.id == SupportAccessSession.organization_id)
        .join(User, User.id == SupportAccessSession.admin_user_id)
        .order_by(SupportAccessSession.created_at.desc())
        .limit(50)
    ).all()
    now = datetime.now(timezone.utc)
    return [
        {
            "id": str(s.id),
            "admin_email": email,
            "organization_id": str(s.organization_id),
            "organization_name": org_name,
            "reason": s.reason,
            "expires_at": s.expires_at.isoformat(),
            "terminated_at": s.terminated_at.isoformat() if s.terminated_at else None,
            "is_currently_active": bool(s.is_active and s.terminated_at is None and s.expires_at > now),
            "created_at": s.created_at.isoformat(),
        }
        for s, org_name, email in rows
    ]


@router.post("/support-access", status_code=201)
def create_support_access_session(
    request: Request,
    payload: SupportAccessCreate,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.SUPPORT_ACCESS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    org = db.get(Organization, payload.organization_id)
    if not org:
        raise NotFoundError("Business not found.")
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=payload.duration_minutes)
    sess = SupportAccessSession(
        admin_user_id=pctx.user.id,
        organization_id=org.id,
        reason=payload.reason.strip(),
        expires_at=expires_at,
        is_active=True,
    )
    db.add(sess)
    db.flush()
    _audit(
        db,
        request,
        pctx,
        action="SUPPORT_ACCESS_STARTED",
        target_type="support_access",
        target_id=sess.id,
        metadata={
            "organization_id": str(org.id),
            "reason": payload.reason,
            "duration_minutes": payload.duration_minutes,
        },
    )
    db.commit()
    return {
        "id": str(sess.id),
        "organization_id": str(org.id),
        "organization_name": org.name,
        "reason": sess.reason,
        "expires_at": sess.expires_at.isoformat(),
        "is_currently_active": True,
    }


@router.post("/support-access/{session_id}/terminate")
def terminate_support_access_session(
    request: Request,
    session_id: uuid.UUID,
    pctx: PlatformAuthContext = Depends(require_platform_permission(PlatformPermission.SUPPORT_ACCESS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    sess = db.get(SupportAccessSession, session_id)
    if not sess:
        raise NotFoundError("Support access session not found.")
    sess.is_active = False
    sess.terminated_at = datetime.now(timezone.utc)
    _audit(
        db,
        request,
        pctx,
        action="SUPPORT_ACCESS_TERMINATED",
        target_type="support_access",
        target_id=sess.id,
        metadata={"organization_id": str(sess.organization_id)},
    )
    db.commit()
    return {"id": str(sess.id), "terminated_at": sess.terminated_at.isoformat()}
