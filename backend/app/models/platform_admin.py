"""Platform Super Admin database models (platform scope, separate from tenant scope)."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDMixin


class PlatformRole(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "platform_roles"

    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PlatformPermissionModel(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "platform_permissions"

    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)


class PlatformRolePermission(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "platform_role_permissions"
    __table_args__ = (
        UniqueConstraint("role_id", "permission_id", name="uq_platform_role_perm"),
    )

    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("platform_roles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    permission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("platform_permissions.id", ondelete="CASCADE"), index=True, nullable=False
    )


class PlatformUserRole(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "platform_user_roles"
    __table_args__ = (
        UniqueConstraint("user_id", "role_id", name="uq_platform_user_role"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("platform_roles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    granted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class PlatformAuditLog(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "platform_audit_logs"

    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    action: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    outcome: Mapped[str] = mapped_column(String(24), default="SUCCESS", nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class ModuleDefinition(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "module_definitions"

    module_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    default_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dependencies: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    compatible_business_types: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    min_plan_code: Mapped[str] = mapped_column(String(32), default="FREE", nullable=False)
    required_permission: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    config_schema: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class BusinessModuleEntitlement(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "business_module_entitlements"
    __table_args__ = (
        UniqueConstraint("organization_id", "module_key", name="uq_biz_mod_entitlement"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    module_key: Mapped[str] = mapped_column(String(64), nullable=False)
    is_entitled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    usage_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(String(255), default="", nullable=False)


class SubscriptionPlanModel(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "subscription_plans"

    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    monthly_price_etb: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    annual_price_etb: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    monthly_price_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    annual_price_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    trial_days: Mapped[int] = mapped_column(Integer, default=14, nullable=False)
    max_branches: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_staff: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_monthly_appointments: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class SubscriptionPlanEntitlement(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "subscription_plan_entitlements"
    __table_args__ = (
        UniqueConstraint("plan_id", "module_key", name="uq_plan_mod_entitlement"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subscription_plans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    module_key: Mapped[str] = mapped_column(String(64), nullable=False)
    is_included: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    usage_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)


class PlatformConfiguration(Base, UUIDMixin, TimestampMixin):
    """Singleton global platform configuration (no secret keys stored here)."""

    __tablename__ = "platform_configurations"

    key: Mapped[str] = mapped_column(String(64), unique=True, default="global", nullable=False)
    platform_name: Mapped[str] = mapped_column(String(120), default="QueueFlow", nullable=False)
    support_email: Mapped[str] = mapped_column(String(255), default="support@queueflow.local", nullable=False)
    support_phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    default_language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    supported_languages: Mapped[list] = mapped_column(JSONB, default=lambda: ["en", "am"], nullable=False)
    default_timezone: Mapped[str] = mapped_column(String(64), default="Africa/Addis_Ababa", nullable=False)
    allow_business_registration: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    require_business_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    default_trial_days: Mapped[int] = mapped_column(Integer, default=14, nullable=False)
    min_password_length: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    require_admin_mfa: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    session_expire_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    maintenance_mode: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    maintenance_message: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    data_retention_days: Mapped[int] = mapped_column(Integer, default=365, nullable=False)
    privacy_policy_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    terms_of_service_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rate_limit_settings: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    provider_status: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class SupportAccessSession(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "support_access_sessions"

    admin_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    terminated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
