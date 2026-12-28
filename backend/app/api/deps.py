import uuid
from dataclasses import dataclass

import jwt
from fastapi import Cookie, Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db, set_tenant_context
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.models.auth import Organization, OrganizationMember, User
from app.security.crypto import decode_token
from app.security.platform_rbac import PlatformPermission
from app.security.rbac import Permission, has_permission
from app.services.platform_admin import (
    enforce_org_not_suspended,
    get_active_support_session,
    get_user_platform_roles_and_permissions,
    is_platform_super_admin,
)

ACCESS_COOKIE_NAME = "qf_access_token"
REFRESH_COOKIE_NAME = "qf_refresh_token"
CSRF_COOKIE_NAME = "qf_csrf_token"
CSRF_HEADER_NAME = "x-csrf-token"


@dataclass
class AuthContext:
    user: User
    organization: Organization | None
    membership: OrganizationMember | None
    role: str | None
    is_support_access: bool = False
    support_session_id: uuid.UUID | None = None

    @property
    def org_id(self) -> uuid.UUID:
        if not self.organization:
            raise ForbiddenError("No active organization selected.", code="NO_ORGANIZATION")
        return self.organization.id

    def require_permission(self, permission: Permission) -> None:
        if self.is_support_access:
            # Explicit read/support inspection allowed; tenant ownership/billing destructive actions remain restricted via RBAC
            if permission in {Permission.BILLING_MANAGE}:
                raise ForbiddenError(
                    "Support access sessions cannot modify tenant billing directly.",
                    code="SUPPORT_ACCESS_RESTRICTED",
                )
            return
        if not self.role or not has_permission(self.role, permission):
            raise ForbiddenError(
                f"Missing required permission: {permission.value}",
                code="INSUFFICIENT_PERMISSION",
            )


@dataclass
class PlatformAuthContext:
    user: User
    roles: list[str]
    permissions: set[str]

    def has_permission(self, perm: PlatformPermission) -> bool:
        return perm.value in self.permissions


def _extract_access_token(
    authorization: str | None,
    cookie_token: str | None,
) -> tuple[str | None, bool]:
    """Return (token, from_cookie)."""
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip(), False
    if cookie_token:
        return cookie_token, True
    return None, False


def _verify_csrf_if_cookie(request: Request, from_cookie: bool) -> None:
    if not from_cookie:
        return
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME)
    csrf_header = request.headers.get(CSRF_HEADER_NAME)
    if not csrf_cookie or not csrf_header or csrf_cookie != csrf_header:
        raise ForbiddenError("Invalid or missing CSRF token.", code="CSRF_FAILED")


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    qf_access_token: str | None = Cookie(default=None, alias=ACCESS_COOKIE_NAME),
) -> User:
    token, from_cookie = _extract_access_token(authorization, qf_access_token)
    if not token:
        raise UnauthorizedError("Authentication credentials missing.")
    _verify_csrf_if_cookie(request, from_cookie)
    try:
        payload = decode_token(token, expected_type="access")
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise UnauthorizedError("Invalid or expired access token.") from exc

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise UnauthorizedError("User account is inactive or does not exist.")
    # Immediate access-token revocation check via per-user token_version
    token_tv = int(payload.get("tv", 1))
    if token_tv != int(user.token_version or 1):
        raise UnauthorizedError("Session has been revoked. Please sign in again.", code="SESSION_REVOKED")
    return user


def get_auth_context(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
) -> AuthContext:
    # Determine requested org from explicit header or default first active membership.
    requested_org_id: uuid.UUID | None = None
    if x_organization_id:
        try:
            requested_org_id = uuid.UUID(x_organization_id)
        except ValueError as exc:
            raise ForbiddenError("Invalid organization identifier.", code="INVALID_ORG_ID") from exc

    if requested_org_id:
        membership = db.execute(
            select(OrganizationMember).where(
                OrganizationMember.user_id == user.id,
                OrganizationMember.organization_id == requested_org_id,
                OrganizationMember.is_active.is_(True),
            )
        ).scalar_one_or_none()
        support_session = None
        if not membership:
            # Never allow silent access across tenants: require active SupportAccessSession
            support_session = get_active_support_session(
                db, admin_user_id=user.id, organization_id=requested_org_id
            )
            if not support_session:
                raise ForbiddenError(
                    "You do not belong to the requested organization.",
                    code="TENANT_ACCESS_DENIED",
                )
        org = db.get(Organization, requested_org_id)
        if not org:
            raise ForbiddenError("Organization is inactive or not found.", code="TENANT_NOT_FOUND")
        if not support_session:
            enforce_org_not_suspended(org, "disable_admin")
        set_tenant_context(db, org.id)
        return AuthContext(
            user=user,
            organization=org,
            membership=membership,
            role=membership.role if membership else "VIEWER",
            is_support_access=bool(support_session),
            support_session_id=support_session.id if support_session else None,
        )

    # Default: pick the user's first active membership
    membership = db.execute(
        select(OrganizationMember)
        .where(
            OrganizationMember.user_id == user.id,
            OrganizationMember.is_active.is_(True),
        )
        .order_by(OrganizationMember.created_at.asc())
    ).scalars().first()
    if not membership:
        return AuthContext(user=user, organization=None, membership=None, role=None)

    org = db.get(Organization, membership.organization_id)
    if org:
        enforce_org_not_suspended(org, "disable_admin")
        set_tenant_context(db, org.id)
    return AuthContext(user=user, organization=org, membership=membership, role=membership.role)


def require_permission(permission: Permission):
    def _dependency(ctx: AuthContext = Depends(get_auth_context)) -> AuthContext:
        ctx.org_id  # ensure org context exists
        ctx.require_permission(permission)
        return ctx

    return _dependency


def get_platform_context(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PlatformAuthContext:
    """Strictly resolve platform roles & permissions from DB (deny-by-default)."""
    roles, perms = get_user_platform_roles_and_permissions(db, user)
    if not roles:
        raise ForbiddenError(
            "Platform administrator privileges required.",
            code="PLATFORM_ADMIN_REQUIRED",
        )
    return PlatformAuthContext(user=user, roles=roles, permissions=perms)


def require_platform_permission(permission: PlatformPermission):
    def _dependency(pctx: PlatformAuthContext = Depends(get_platform_context)) -> PlatformAuthContext:
        if not pctx.has_permission(permission):
            raise ForbiddenError(
                f"Missing required platform permission: {permission.value}",
                code="PLATFORM_PERMISSION_DENIED",
            )
        return pctx

    return _dependency


def require_platform_admin(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> User:
    roles, _ = get_user_platform_roles_and_permissions(db, user)
    if not roles:
        raise ForbiddenError("Platform administrator privileges required.", code="PLATFORM_ADMIN_REQUIRED")
    return user


def get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None
