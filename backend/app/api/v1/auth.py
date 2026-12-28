import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Cookie, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    AuthContext,
    get_auth_context,
    get_client_ip,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import ConflictError, ForbiddenError, UnauthorizedError, ValidationError
from app.core.rate_limit import limiter
from app.core.utils import slugify
from app.models.auth import (
    BusinessSettings,
    Organization,
    OrganizationMember,
    PasswordResetToken,
    RefreshToken,
    User,
)
from app.models.base import NotificationChannel, QueuePolicy
from app.models.operations import Branch
from app.models.scheduling import Queue
from app.notifications.service import enqueue_notification, make_idempotency_key
from app.security.crypto import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_csrf_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.security.rbac import RoleName
from app.services.audit import record_audit_log
from app.services.billing import ensure_default_subscription
from app.services.business_config import provision_organization_config
from app.services.platform_admin import (
    get_or_create_platform_config,
    get_user_platform_roles_and_permissions,
    record_platform_audit,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    business_name: str | None = Field(default=None, max_length=200)
    business_type_slug: str = Field(default="other_custom", max_length=80)
    default_timezone: str = Field(default="Africa/Addis_Ababa", max_length=64)
    default_currency: str = Field(default="ETB", max_length=8)
    preferred_language: str = Field(default="en", pattern="^(en|am)$")


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=200)
    new_password: str = Field(min_length=8, max_length=128)


def _set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
) -> None:
    cookie_kwargs = {
        "secure": settings.cookie_secure,
        "samesite": settings.cookie_samesite,
        "domain": settings.cookie_domain,
        "path": "/",
    }
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        max_age=settings.access_token_expire_minutes * 60,
        **cookie_kwargs,
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        max_age=settings.refresh_token_expire_days * 86400,
        **cookie_kwargs,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        max_age=settings.refresh_token_expire_days * 86400,
        **cookie_kwargs,
    )


def _clear_auth_cookies(response: Response) -> None:
    for name in (ACCESS_COOKIE_NAME, REFRESH_COOKIE_NAME, CSRF_COOKIE_NAME):
        response.delete_cookie(key=name, path="/", domain=settings.cookie_domain)


def _serialize_user(
    user: User,
    org: Organization | None,
    role: str | None,
    db: Session | None = None,
) -> dict:
    platform_roles: list[str] = []
    platform_permissions: list[str] = []
    if db is not None:
        r, p = get_user_platform_roles_and_permissions(db, user)
        platform_roles = r
        platform_permissions = sorted(p)
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "phone": user.phone,
        "preferred_language": user.preferred_language,
        "is_platform_admin": bool(platform_roles) if db is not None else user.is_platform_admin,
        "platform_roles": platform_roles,
        "platform_permissions": platform_permissions,
        "active_organization": {
            "id": str(org.id),
            "name": org.name,
            "slug": org.slug,
            "status": org.status,
            "default_timezone": org.default_timezone,
            "default_currency": org.default_currency,
            "default_language": org.default_language,
        }
        if org
        else None,
        "role": role,
    }


@router.post("/register", status_code=201)
@limiter.limit(settings.rate_limit_auth)
def register(
    request: Request,
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    platform_cfg = get_or_create_platform_config(db)
    if len(payload.password) < max(8, int(platform_cfg.min_password_length or 8)):
        raise ValidationError(
            f"Password must be at least {max(8, int(platform_cfg.min_password_length or 8))} characters long."
        )
    if payload.business_name and payload.business_name.strip() and not platform_cfg.allow_business_registration:
        raise ForbiddenError(
            "New business registrations are currently paused by the platform administrator.",
            code="REGISTRATION_DISABLED",
        )

    email_norm = payload.email.strip().lower()
    existing = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if existing:
        raise ConflictError("An account with this email already exists.", code="EMAIL_EXISTS")

    user = User(
        email=email_norm,
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        preferred_language=payload.preferred_language,
        is_active=True,
    )
    db.add(user)
    db.flush()

    org: Organization | None = None
    role: str | None = None
    if payload.business_name and payload.business_name.strip():
        base_slug = slugify(payload.business_name)
        slug = base_slug
        counter = 1
        while db.execute(select(Organization.id).where(Organization.slug == slug)).scalar_one_or_none():
            counter += 1
            slug = f"{base_slug}-{counter}"

        org = Organization(
            name=payload.business_name.strip(),
            slug=slug,
            default_timezone=payload.default_timezone,
            default_currency=payload.default_currency.upper(),
            default_language=payload.preferred_language,
            contact_email=email_norm,
            contact_phone=payload.phone,
            status="PENDING" if platform_cfg.require_business_approval else "ACTIVE",
        )
        db.add(org)
        db.flush()

        db.add(BusinessSettings(organization_id=org.id))
        db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role=RoleName.OWNER.value))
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
        role = RoleName.OWNER.value
        record_audit_log(
            db,
            organization_id=org.id,
            actor_id=user.id,
            action="ORG_REGISTERED",
            resource_type="organization",
            resource_id=org.id,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            details={"slug": org.slug},
        )

    access_token, access_exp = create_access_token(
        subject=str(user.id),
        organization_id=str(org.id) if org else None,
        role=role,
        is_platform_admin=False,
        token_version=user.token_version,
    )
    raw_refresh, refresh_hash, family_id, refresh_exp = create_refresh_token(str(user.id))
    csrf_token = generate_csrf_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=refresh_hash,
            family_id=family_id,
            expires_at=refresh_exp,
            ip_address=get_client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:300],
        )
    )
    db.commit()

    _set_auth_cookies(response, access_token=access_token, refresh_token=raw_refresh, csrf_token=csrf_token)
    return {
        "user": _serialize_user(user, org, role, db=db),
        "access_token": access_token,
        "csrf_token": csrf_token,
        "expires_at": access_exp.isoformat(),
    }


@router.post("/login")
@limiter.limit(settings.rate_limit_auth)
def login(
    request: Request,
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    email_norm = payload.email.strip().lower()
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        raise UnauthorizedError("Invalid email or password.", code="INVALID_CREDENTIALS")
    if not user.is_active:
        raise UnauthorizedError("Account is disabled.", code="ACCOUNT_DISABLED")

    user.last_login_at = datetime.now(timezone.utc)
    membership = db.execute(
        select(OrganizationMember)
        .where(OrganizationMember.user_id == user.id, OrganizationMember.is_active.is_(True))
        .order_by(OrganizationMember.created_at.asc())
    ).scalars().first()
    org = db.get(Organization, membership.organization_id) if membership else None
    role = membership.role if membership else None
    platform_roles, _ = get_user_platform_roles_and_permissions(db, user)

    access_token, access_exp = create_access_token(
        subject=str(user.id),
        organization_id=str(org.id) if org else None,
        role=role,
        is_platform_admin=bool(platform_roles),
        token_version=user.token_version,
    )
    raw_refresh, refresh_hash, family_id, refresh_exp = create_refresh_token(str(user.id))
    csrf_token = generate_csrf_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=refresh_hash,
            family_id=family_id,
            expires_at=refresh_exp,
            ip_address=get_client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:300],
        )
    )
    record_audit_log(
        db,
        organization_id=org.id if org else None,
        actor_id=user.id,
        action="USER_LOGIN",
        resource_type="user",
        resource_id=user.id,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    if platform_roles:
        record_platform_audit(
            db,
            actor_id=user.id,
            action="PLATFORM_ADMIN_LOGIN",
            target_type="user",
            target_id=user.id,
            request_id=getattr(request.state, "request_id", None),
            ip_address=get_client_ip(request),
            metadata={"roles": platform_roles},
        )
    db.commit()

    _set_auth_cookies(response, access_token=access_token, refresh_token=raw_refresh, csrf_token=csrf_token)
    return {
        "user": _serialize_user(user, org, role, db=db),
        "access_token": access_token,
        "csrf_token": csrf_token,
        "expires_at": access_exp.isoformat(),
    }


@router.post("/refresh")
@limiter.limit(settings.rate_limit_auth)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    qf_refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
) -> dict:
    raw = qf_refresh_token
    if not raw:
        raise UnauthorizedError("Refresh token missing.")
    try:
        decoded = decode_token(raw, expected_type="refresh")
        user_id = uuid.UUID(decoded["sub"])
        family_id = decoded["fid"]
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise UnauthorizedError("Invalid refresh token.") from exc

    token_h = hash_token(raw)
    stored = db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_h)
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if not stored or stored.revoked_at is not None or stored.expires_at < now:
        # Possible token reuse attack: revoke entire family
        if stored:
            family_tokens = db.execute(
                select(RefreshToken).where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            ).scalars().all()
            for ft in family_tokens:
                ft.revoked_at = now
            db.commit()
        raise UnauthorizedError("Refresh token expired or revoked.")

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise UnauthorizedError("User inactive.")

    membership = db.execute(
        select(OrganizationMember)
        .where(OrganizationMember.user_id == user.id, OrganizationMember.is_active.is_(True))
        .order_by(OrganizationMember.created_at.asc())
    ).scalars().first()
    org = db.get(Organization, membership.organization_id) if membership else None
    role = membership.role if membership else None

    platform_roles, _ = get_user_platform_roles_and_permissions(db, user)
    new_access, access_exp = create_access_token(
        subject=str(user.id),
        organization_id=str(org.id) if org else None,
        role=role,
        is_platform_admin=bool(platform_roles),
        token_version=user.token_version,
    )
    new_raw_refresh, new_refresh_hash, _, new_refresh_exp = create_refresh_token(str(user.id), family_id=family_id)
    csrf_token = generate_csrf_token()

    stored.revoked_at = now
    stored.replaced_by_hash = new_refresh_hash
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=new_refresh_hash,
            family_id=family_id,
            expires_at=new_refresh_exp,
            ip_address=get_client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:300],
        )
    )
    db.commit()

    _set_auth_cookies(response, access_token=new_access, refresh_token=new_raw_refresh, csrf_token=csrf_token)
    return {
        "user": _serialize_user(user, org, role, db=db),
        "access_token": new_access,
        "csrf_token": csrf_token,
        "expires_at": access_exp.isoformat(),
    }


@router.post("/logout")
def logout(
    response: Response,
    db: Session = Depends(get_db),
    qf_refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
) -> dict:
    if qf_refresh_token:
        token_h = hash_token(qf_refresh_token)
        stored = db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_h)).scalar_one_or_none()
        if stored and not stored.revoked_at:
            stored.revoked_at = datetime.now(timezone.utc)
            db.commit()
    _clear_auth_cookies(response)
    return {"message": "Logged out successfully."}


@router.get("/me")
def get_me(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)) -> dict:
    memberships = db.execute(
        select(OrganizationMember, Organization)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(OrganizationMember.user_id == ctx.user.id, OrganizationMember.is_active.is_(True))
    ).all()
    orgs = [
        {
            "id": str(org.id),
            "name": org.name,
            "slug": org.slug,
            "role": m.role,
            "default_timezone": org.default_timezone,
            "default_currency": org.default_currency,
        }
        for m, org in memberships
    ]
    data = _serialize_user(ctx.user, ctx.organization, ctx.role, db=db)
    data["organizations"] = orgs
    return data


@router.post("/forgot-password")
@limiter.limit(settings.rate_limit_auth)
def forgot_password(
    request: Request, payload: ForgotPasswordRequest, db: Session = Depends(get_db)
) -> dict:
    email_norm = payload.email.strip().lower()
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if user:
        raw_token = generate_opaque_token(32)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
        )
        membership = db.execute(
            select(OrganizationMember)
            .where(OrganizationMember.user_id == user.id, OrganizationMember.is_active.is_(True))
            .order_by(OrganizationMember.created_at.asc())
        ).scalars().first()
        if membership:
            enqueue_notification(
                db,
                organization_id=membership.organization_id,
                event_type="PASSWORD_RESET",
                channel=NotificationChannel.EMAIL,
                recipient=user.email,
                language=user.preferred_language,
                context={"full_name": user.full_name, "reset_token": raw_token},
                idempotency_key=make_idempotency_key("pwreset", str(user.id), hash_token(raw_token)[:16]),
                user_id=user.id,
                deliver_now=False,
            )
        db.commit()
    # Always return generic message to prevent account enumeration
    return {"message": "If an account exists for that email, password reset instructions have been queued."}


@router.post("/reset-password")
@limiter.limit(settings.rate_limit_auth)
def reset_password(
    request: Request, payload: ResetPasswordRequest, db: Session = Depends(get_db)
) -> dict:
    token_h = hash_token(payload.token)
    now = datetime.now(timezone.utc)
    record = db.execute(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_h,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
    ).scalar_one_or_none()
    if not record:
        raise UnauthorizedError("Invalid or expired password reset token.")
    user = db.get(User, record.user_id)
    if not user:
        raise UnauthorizedError("User not found.")
    user.password_hash = hash_password(payload.new_password)
    record.used_at = now
    # Revoke all active refresh tokens on password reset
    active_tokens = db.execute(
        select(RefreshToken).where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
        )
    ).scalars().all()
    for rt in active_tokens:
        rt.revoked_at = now
    user.token_version = int(user.token_version or 1) + 1
    db.commit()
    return {"message": "Password has been reset successfully."}
