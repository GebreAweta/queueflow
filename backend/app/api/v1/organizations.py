import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_auth_context, get_client_ip, require_permission
from app.core.database import get_db
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.core.utils import slugify
from app.models.auth import BusinessSettings, Organization, OrganizationMember, User
from app.models.base import QueuePolicy
from app.models.operations import Branch
from app.models.scheduling import Queue
from app.security.crypto import encrypt_secret, generate_opaque_token, hash_password
from app.security.rbac import Permission, RoleName
from app.services.audit import record_audit_log
from app.services.billing import ensure_default_subscription
from app.services.business_config import provision_organization_config

router = APIRouter(prefix="/organizations", tags=["organizations"])


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    industry: str = Field(default="general", max_length=80)
    business_type_slug: str = Field(default="other_custom", max_length=80)
    description: str = Field(default="", max_length=2000)
    default_timezone: str = Field(default="Africa/Addis_Ababa", max_length=64)
    default_currency: str = Field(default="ETB", max_length=8)
    default_language: str = Field(default="en", pattern="^(en|am)$")
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=40)


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    industry: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    default_timezone: str | None = Field(default=None, max_length=64)
    default_currency: str | None = Field(default=None, max_length=8)
    default_language: str | None = Field(default=None, pattern="^(en|am)$")
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=40)


class SettingsUpdate(BaseModel):
    booking_notice_minutes: int | None = Field(default=None, ge=0, le=10080)
    max_booking_horizon_days: int | None = Field(default=None, ge=1, le=365)
    cancellation_notice_minutes: int | None = Field(default=None, ge=0, le=10080)
    allow_walk_ins: bool | None = None
    auto_confirm_appointments: bool | None = None
    slot_interval_minutes: int | None = Field(default=None, ge=5, le=120)
    reminder_hours_before: int | None = Field(default=None, ge=1, le=168)
    retention_days: int | None = Field(default=None, ge=30, le=3650)
    require_email_for_booking: bool | None = None
    require_phone_for_booking: bool | None = None
    provider_credentials_json: str | None = None


class TeamInviteRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: RoleName
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)


def _org_to_dict(org: Organization, role: str | None = None) -> dict:
    return {
        "id": str(org.id),
        "name": org.name,
        "slug": org.slug,
        "industry": org.industry,
        "description": org.description,
        "default_timezone": org.default_timezone,
        "default_currency": org.default_currency,
        "default_language": org.default_language,
        "contact_email": org.contact_email,
        "contact_phone": org.contact_phone,
        "logo_url": org.logo_url,
        "is_active": org.is_active,
        "role": role,
        "created_at": org.created_at.isoformat(),
    }


@router.get("")
def list_organizations(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(
        select(Organization, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(
            OrganizationMember.user_id == ctx.user.id,
            OrganizationMember.is_active.is_(True),
        )
    ).all()
    return [_org_to_dict(org, role) for org, role in rows]


@router.post("", status_code=201)
def create_organization(
    request: Request,
    payload: OrganizationCreate,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    base_slug = slugify(payload.name)
    slug = base_slug
    idx = 1
    while db.execute(select(Organization.id).where(Organization.slug == slug)).scalar_one_or_none():
        idx += 1
        slug = f"{base_slug}-{idx}"

    org = Organization(
        name=payload.name.strip(),
        slug=slug,
        industry=payload.industry,
        description=payload.description,
        default_timezone=payload.default_timezone,
        default_currency=payload.default_currency.upper(),
        default_language=payload.default_language,
        contact_email=payload.contact_email,
        contact_phone=payload.contact_phone,
    )
    db.add(org)
    db.flush()

    db.add(BusinessSettings(organization_id=org.id))
    db.add(OrganizationMember(organization_id=org.id, user_id=ctx.user.id, role=RoleName.OWNER.value))
    ensure_default_subscription(db, org.id, currency=org.default_currency)
    provision_organization_config(db, org, payload.business_type_slug or "other_custom")

    default_branch = Branch(
        organization_id=org.id,
        name="Main Branch",
        slug="main",
        timezone=org.default_timezone,
        is_default=True,
    )
    db.add(default_branch)
    db.flush()
    db.add(
        Queue(
            organization_id=org.id,
            branch_id=default_branch.id,
            name="Main Reception",
            slug="main-reception",
            ticket_prefix="A",
            policy=QueuePolicy.APPOINTMENT_PRIORITY.value,
        )
    )
    record_audit_log(
        db,
        organization_id=org.id,
        actor_id=ctx.user.id,
        action="ORG_CREATED",
        resource_type="organization",
        resource_id=org.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(org)
    return _org_to_dict(org, RoleName.OWNER.value)


@router.get("/{org_id}")
def get_organization(
    org_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    if not ctx.user.is_platform_admin:
        membership = db.execute(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.user_id == ctx.user.id,
                OrganizationMember.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if not membership:
            raise ForbiddenError("You do not have access to this organization.")
        role = membership.role
    else:
        role = RoleName.OWNER.value

    org = db.get(Organization, org_id)
    if not org:
        raise NotFoundError("Organization not found.")
    return _org_to_dict(org, role)


@router.patch("/{org_id}")
def update_organization(
    request: Request,
    org_id: uuid.UUID,
    payload: OrganizationUpdate,
    ctx: AuthContext = Depends(require_permission(Permission.ORG_UPDATE)),
    db: Session = Depends(get_db),
) -> dict:
    if ctx.org_id != org_id and not ctx.user.is_platform_admin:
        raise ForbiddenError("Cannot modify another organization.")
    org = db.get(Organization, org_id)
    if not org:
        raise NotFoundError("Organization not found.")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(org, k, v.upper() if k == "default_currency" and v else v)
    record_audit_log(
        db,
        organization_id=org.id,
        actor_id=ctx.user.id,
        action="ORG_UPDATED",
        resource_type="organization",
        resource_id=org.id,
        ip_address=get_client_ip(request),
        details={"fields": list(updates.keys())},
    )
    db.commit()
    db.refresh(org)
    return _org_to_dict(org, ctx.role)


@router.get("/current/settings")
def get_settings(
    ctx: AuthContext = Depends(require_permission(Permission.ORG_READ)),
    db: Session = Depends(get_db),
) -> dict:
    bs = db.execute(
        select(BusinessSettings).where(BusinessSettings.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not bs:
        bs = BusinessSettings(organization_id=ctx.org_id)
        db.add(bs)
        db.commit()
        db.refresh(bs)
    return {
        "booking_notice_minutes": bs.booking_notice_minutes,
        "max_booking_horizon_days": bs.max_booking_horizon_days,
        "cancellation_notice_minutes": bs.cancellation_notice_minutes,
        "allow_walk_ins": bs.allow_walk_ins,
        "auto_confirm_appointments": bs.auto_confirm_appointments,
        "slot_interval_minutes": bs.slot_interval_minutes,
        "reminder_hours_before": bs.reminder_hours_before,
        "retention_days": bs.retention_days,
        "require_email_for_booking": bs.require_email_for_booking,
        "require_phone_for_booking": bs.require_phone_for_booking,
        "has_provider_credentials": bool(bs.encrypted_provider_credentials),
    }


@router.patch("/current/settings")
def update_settings(
    request: Request,
    payload: SettingsUpdate,
    ctx: AuthContext = Depends(require_permission(Permission.ORG_UPDATE)),
    db: Session = Depends(get_db),
) -> dict:
    bs = db.execute(
        select(BusinessSettings).where(BusinessSettings.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not bs:
        bs = BusinessSettings(organization_id=ctx.org_id)
        db.add(bs)
        db.flush()
    updates = payload.model_dump(exclude_unset=True)
    creds = updates.pop("provider_credentials_json", None)
    for k, v in updates.items():
        setattr(bs, k, v)
    if creds is not None:
        bs.encrypted_provider_credentials = encrypt_secret(creds) if creds else None
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="SETTINGS_UPDATED",
        resource_type="business_settings",
        resource_id=bs.id,
        ip_address=get_client_ip(request),
        details={"fields": list(updates.keys()), "credentials_updated": creds is not None},
    )
    db.commit()
    return {"message": "Settings updated."}


@router.get("/current/team")
def list_team(
    ctx: AuthContext = Depends(require_permission(Permission.TEAM_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.execute(
        select(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .where(OrganizationMember.organization_id == ctx.org_id)
        .order_by(OrganizationMember.created_at.asc())
    ).all()
    return [
        {
            "membership_id": str(m.id),
            "user_id": str(u.id),
            "email": u.email,
            "full_name": u.full_name,
            "role": m.role,
            "is_active": m.is_active,
            "joined_at": m.created_at.isoformat(),
        }
        for m, u in rows
    ]


@router.post("/current/team", status_code=201)
def invite_team_member(
    request: Request,
    payload: TeamInviteRequest,
    ctx: AuthContext = Depends(require_permission(Permission.TEAM_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    # Prevent privilege escalation: only OWNER (or platform admin) may grant OWNER role
    if payload.role == RoleName.OWNER and ctx.role != RoleName.OWNER.value and not ctx.user.is_platform_admin:
        raise ForbiddenError("Only an organization OWNER may grant the OWNER role.", code="ROLE_ESCALATION_DENIED")
    email_norm = payload.email.strip().lower()
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if not user:
        temp_pw = payload.temporary_password or generate_opaque_token(16)
        user = User(
            email=email_norm,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(temp_pw),
            is_active=True,
        )
        db.add(user)
        db.flush()

    existing = db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == ctx.org_id,
            OrganizationMember.user_id == user.id,
        )
    ).scalar_one_or_none()
    if existing:
        raise ConflictError("User is already a member of this organization.")

    member = OrganizationMember(
        organization_id=ctx.org_id,
        user_id=user.id,
        role=payload.role.value,
        invited_by_id=ctx.user.id,
    )
    db.add(member)
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="TEAM_MEMBER_ADDED",
        resource_type="organization_member",
        resource_id=user.id,
        ip_address=get_client_ip(request),
        details={"role": payload.role.value},
    )
    db.commit()
    return {
        "membership_id": str(member.id),
        "user_id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "role": member.role,
    }


class TeamMemberUpdate(BaseModel):
    role: RoleName | None = None
    is_active: bool | None = None


@router.patch("/current/team/{membership_id}")
def update_team_member(
    request: Request,
    membership_id: uuid.UUID,
    payload: TeamMemberUpdate,
    ctx: AuthContext = Depends(require_permission(Permission.TEAM_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    member = db.execute(
        select(OrganizationMember).where(
            OrganizationMember.id == membership_id,
            OrganizationMember.organization_id == ctx.org_id,
        )
    ).scalar_one_or_none()
    if not member:
        raise NotFoundError("Team member not found.")
    if payload.role == RoleName.OWNER and ctx.role != RoleName.OWNER.value and not ctx.user.is_platform_admin:
        raise ForbiddenError("Only an organization OWNER may grant the OWNER role.", code="ROLE_ESCALATION_DENIED")
    if member.user_id == ctx.user.id and payload.is_active is False:
        raise ConflictError("You cannot deactivate your own membership.")
    if payload.role is not None:
        member.role = payload.role.value
    if payload.is_active is not None:
        member.is_active = payload.is_active
    record_audit_log(
        db,
        organization_id=ctx.org_id,
        actor_id=ctx.user.id,
        action="TEAM_MEMBER_UPDATED",
        resource_type="organization_member",
        resource_id=member.id,
        ip_address=get_client_ip(request),
        details={"role": member.role, "is_active": member.is_active},
    )
    db.commit()
    return {"membership_id": str(member.id), "role": member.role, "is_active": member.is_active}
