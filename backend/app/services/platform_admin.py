"""Platform Super Admin service layer (platform RBAC, auditing, suspension, session revocation)."""
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.business_types import ALL_MODULES
from app.core.exceptions import ForbiddenError
from app.core.logging import redact_dict
from app.models.auth import Organization, RefreshToken, User
from app.models.platform_admin import (
    ModuleDefinition,
    PlatformAuditLog,
    PlatformConfiguration,
    PlatformPermissionModel,
    PlatformRole,
    PlatformRolePermission,
    PlatformUserRole,
    SubscriptionPlanEntitlement,
    SubscriptionPlanModel,
)
from app.models.platform_admin import SupportAccessSession
from app.security.platform_rbac import (
    PLATFORM_ROLE_DESCRIPTIONS,
    PLATFORM_ROLE_PERMISSIONS,
    PlatformPermission,
    PlatformRoleName,
)
from app.services.billing import PLAN_CATALOG

DEFAULT_SUSPENSION_POLICY: dict[str, bool] = {
    "disable_admin": True,
    "disable_appointments": True,
    "disable_reservations": True,
    "disable_queue": True,
}

_PLAN_MIN_MAP: dict[str, str] = {
    "display": "PRO",
    "parts_tracking": "STARTER",
    "loyalty": "STARTER",
}

_MODULE_DEPS: dict[str, list[str]] = {
    "walk_ins": ["queue"],
    "display": ["queue"],
    "reservations": ["resources"],
}


def ensure_platform_rbac_seeded(db: Session) -> None:
    """Idempotently seed platform roles, permissions, module registry, plans, and global config."""
    # Roles
    role_map: dict[str, PlatformRole] = {}
    for role_enum in PlatformRoleName:
        role = db.execute(
            select(PlatformRole).where(PlatformRole.name == role_enum.value)
        ).scalar_one_or_none()
        if not role:
            role = PlatformRole(
                name=role_enum.value,
                description=PLATFORM_ROLE_DESCRIPTIONS.get(role_enum, ""),
                is_system=True,
            )
            db.add(role)
            db.flush()
        role_map[role_enum.value] = role

    # Permissions
    perm_map: dict[str, PlatformPermissionModel] = {}
    for perm_enum in PlatformPermission:
        perm = db.execute(
            select(PlatformPermissionModel).where(PlatformPermissionModel.code == perm_enum.value)
        ).scalar_one_or_none()
        if not perm:
            perm = PlatformPermissionModel(
                code=perm_enum.value,
                description=perm_enum.value.replace(".", " ").title(),
            )
            db.add(perm)
            db.flush()
        perm_map[perm_enum.value] = perm

    # Role -> Permission mappings
    for role_enum, perms in PLATFORM_ROLE_PERMISSIONS.items():
        role = role_map[role_enum.value]
        existing_perm_ids = set(
            db.execute(
                select(PlatformRolePermission.permission_id).where(
                    PlatformRolePermission.role_id == role.id
                )
            ).scalars().all()
        )
        for perm_enum in perms:
            perm = perm_map[perm_enum.value]
            if perm.id not in existing_perm_ids:
                db.add(PlatformRolePermission(role_id=role.id, permission_id=perm.id))

    # Global module definitions
    for key, meta in ALL_MODULES.items():
        existing_mod = db.execute(
            select(ModuleDefinition).where(ModuleDefinition.module_key == key)
        ).scalar_one_or_none()
        if not existing_mod:
            db.add(
                ModuleDefinition(
                    module_key=key,
                    name=meta["name"],
                    description=meta["description"],
                    is_available=True,
                    default_enabled=key in {"appointments", "queue", "customers", "services", "staff", "public_page", "notifications", "analytics", "billing"},
                    dependencies=_MODULE_DEPS.get(key, []),
                    compatible_business_types=[],
                    min_plan_code=_PLAN_MIN_MAP.get(key, "FREE"),
                    required_permission="",
                    config_schema={},
                )
            )

    # Subscription plans & module entitlements
    for plan_enum, limits in PLAN_CATALOG.items():
        plan = db.execute(
            select(SubscriptionPlanModel).where(SubscriptionPlanModel.code == plan_enum.value)
        ).scalar_one_or_none()
        if not plan:
            plan = SubscriptionPlanModel(
                code=plan_enum.value,
                name=limits.name,
                description=f"{limits.name} subscription tier (configurable platform catalog).",
                monthly_price_etb=limits.suggested_price_etb,
                annual_price_etb=limits.suggested_price_etb * 10,
                monthly_price_usd=limits.suggested_price_usd,
                annual_price_usd=limits.suggested_price_usd * 10,
                trial_days=14,
                max_branches=limits.max_branches,
                max_staff=limits.max_staff,
                max_monthly_appointments=limits.max_monthly_appointments,
                is_active=True,
                is_public=True,
            )
            db.add(plan)
            db.flush()

        existing_mods = set(
            db.execute(
                select(SubscriptionPlanEntitlement.module_key).where(
                    SubscriptionPlanEntitlement.plan_id == plan.id
                )
            ).scalars().all()
        )
        for mod_key in ALL_MODULES:
            if mod_key not in existing_mods:
                included = True
                if mod_key == "display" and not limits.public_displays:
                    included = False
                db.add(
                    SubscriptionPlanEntitlement(
                        plan_id=plan.id,
                        module_key=mod_key,
                        is_included=included,
                    )
                )

    # Singleton global platform config
    cfg = db.execute(
        select(PlatformConfiguration).where(PlatformConfiguration.key == "global")
    ).scalar_one_or_none()
    if not cfg:
        db.add(PlatformConfiguration(key="global"))

    db.flush()


def backfill_legacy_platform_admins(db: Session) -> int:
    """Assign PLATFORM_SUPER_ADMIN to existing users flagged with is_platform_admin=True."""
    super_role = db.execute(
        select(PlatformRole).where(PlatformRole.name == PlatformRoleName.PLATFORM_SUPER_ADMIN.value)
    ).scalar_one_or_none()
    if not super_role:
        return 0
    legacy_admins = db.execute(
        select(User).where(User.is_platform_admin.is_(True))
    ).scalars().all()
    count = 0
    for u in legacy_admins:
        exists = db.execute(
            select(PlatformUserRole.id).where(
                PlatformUserRole.user_id == u.id,
                PlatformUserRole.role_id == super_role.id,
            )
        ).scalar_one_or_none()
        if not exists:
            db.add(PlatformUserRole(user_id=u.id, role_id=super_role.id, granted_by_id=None))
            count += 1
    db.flush()
    return count


def get_user_platform_roles_and_permissions(
    db: Session, user: User
) -> tuple[list[str], set[str]]:
    """Resolve platform roles and permissions strictly from database tables."""
    if not user.is_active:
        return [], set()
    rows = db.execute(
        select(PlatformRole.name, PlatformPermissionModel.code)
        .join(PlatformUserRole, PlatformUserRole.role_id == PlatformRole.id)
        .outerjoin(PlatformRolePermission, PlatformRolePermission.role_id == PlatformRole.id)
        .outerjoin(
            PlatformPermissionModel,
            PlatformPermissionModel.id == PlatformRolePermission.permission_id,
        )
        .where(PlatformUserRole.user_id == user.id)
    ).all()
    roles = sorted({r[0] for r in rows if r[0]})
    perms = {r[1] for r in rows if r[1]}
    return roles, perms


def user_has_platform_permission(db: Session, user: User, permission: PlatformPermission) -> bool:
    _, perms = get_user_platform_roles_and_permissions(db, user)
    return permission.value in perms


def is_platform_super_admin(db: Session, user: User) -> bool:
    roles, _ = get_user_platform_roles_and_permissions(db, user)
    return PlatformRoleName.PLATFORM_SUPER_ADMIN.value in roles


def count_active_super_admins(db: Session) -> int:
    return int(
        db.execute(
            select(func.count(func.distinct(User.id)))
            .join(PlatformUserRole, PlatformUserRole.user_id == User.id)
            .join(PlatformRole, PlatformRole.id == PlatformUserRole.role_id)
            .where(
                PlatformRole.name == PlatformRoleName.PLATFORM_SUPER_ADMIN.value,
                User.is_active.is_(True),
            )
        ).scalar_one()
    )


def assign_platform_role(
    db: Session,
    *,
    user: User,
    role_name: PlatformRoleName | str,
    granted_by_id: uuid.UUID | None = None,
) -> PlatformUserRole:
    ensure_platform_rbac_seeded(db)
    name = role_name.value if isinstance(role_name, PlatformRoleName) else role_name
    role = db.execute(select(PlatformRole).where(PlatformRole.name == name)).scalar_one_or_none()
    if not role:
        raise ValueError(f"Unknown platform role: {name}")
    existing = db.execute(
        select(PlatformUserRole).where(
            PlatformUserRole.user_id == user.id,
            PlatformUserRole.role_id == role.id,
        )
    ).scalar_one_or_none()
    if existing:
        return existing
    link = PlatformUserRole(user_id=user.id, role_id=role.id, granted_by_id=granted_by_id)
    db.add(link)
    user.is_platform_admin = True
    db.flush()
    return link


def sync_legacy_admin_flag(db: Session, user: User) -> None:
    """Keep legacy User.is_platform_admin synchronized with explicit platform_user_roles."""
    has_any = db.execute(
        select(func.count(PlatformUserRole.id)).where(PlatformUserRole.user_id == user.id)
    ).scalar_one()
    user.is_platform_admin = bool(has_any and has_any > 0)


def record_platform_audit(
    db: Session,
    *,
    actor_id: uuid.UUID | None,
    action: str,
    target_type: str,
    target_id: str | uuid.UUID | None = None,
    outcome: str = "SUCCESS",
    request_id: str | None = None,
    ip_address: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> PlatformAuditLog:
    safe_meta = redact_dict(metadata or {})
    entry = PlatformAuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        outcome=outcome,
        request_id=request_id,
        ip_address=ip_address,
        metadata_json=safe_meta,
    )
    db.add(entry)
    return entry


def enforce_org_not_suspended(org: Organization, scope: str) -> None:
    """Block actions when an organization is suspended/archived under the configured policy.

    scope: 'disable_admin' | 'disable_appointments' | 'disable_reservations' | 'disable_queue'
    """
    status = (org.status or "ACTIVE").upper()
    if status == "ARCHIVED":
        raise ForbiddenError(
            org.suspension_message or "This business account has been archived.",
            code="ORGANIZATION_ARCHIVED",
        )
    if status == "SUSPENDED":
        policy = org.suspension_policy or DEFAULT_SUSPENSION_POLICY
        if policy.get(scope, True):
            raise ForbiddenError(
                org.suspension_message or "This business is temporarily suspended.",
                code="ORGANIZATION_SUSPENDED",
            )
    if status == "PENDING" and scope in {"disable_appointments", "disable_reservations", "disable_queue"}:
        raise ForbiddenError(
            "This business is pending platform approval and cannot accept bookings yet.",
            code="ORGANIZATION_PENDING_APPROVAL",
        )
    if not org.is_active and status == "ACTIVE":
        raise ForbiddenError("This business is currently inactive.", code="ORGANIZATION_INACTIVE")


def revoke_all_user_sessions(db: Session, user: User) -> int:
    """Immediately invalidate both refresh tokens and active JWT access tokens via token_version."""
    now = datetime.now(timezone.utc)
    tokens = db.execute(
        select(RefreshToken).where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
        )
    ).scalars().all()
    for t in tokens:
        t.revoked_at = now
    user.token_version = int(user.token_version or 1) + 1
    db.flush()
    return len(tokens)


def get_or_create_platform_config(db: Session) -> PlatformConfiguration:
    cfg = db.execute(
        select(PlatformConfiguration).where(PlatformConfiguration.key == "global")
    ).scalar_one_or_none()
    if not cfg:
        cfg = PlatformConfiguration(key="global")
        db.add(cfg)
        db.flush()
    return cfg


def get_active_support_session(
    db: Session, *, admin_user_id: uuid.UUID, organization_id: uuid.UUID
) -> SupportAccessSession | None:
    now = datetime.now(timezone.utc)
    return db.execute(
        select(SupportAccessSession).where(
            SupportAccessSession.admin_user_id == admin_user_id,
            SupportAccessSession.organization_id == organization_id,
            SupportAccessSession.is_active.is_(True),
            SupportAccessSession.terminated_at.is_(None),
            SupportAccessSession.expires_at > now,
        )
    ).scalars().first()
