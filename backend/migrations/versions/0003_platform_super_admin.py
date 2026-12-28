"""Platform Super Admin RBAC, global config, module registry, plans, and suspension schema.

Revision ID: 0003_platform_super_admin
Revises: 0002_multi_industry_platform
Create Date: 2026-12-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.models import Base

revision: str = "0003_platform_super_admin"
down_revision: Union[str, None] = "0002_multi_industry_platform"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_PLATFORM_TABLES = [
    "support_access_sessions",
    "platform_configurations",
    "subscription_plan_entitlements",
    "subscription_plans",
    "business_module_entitlements",
    "module_definitions",
    "platform_audit_logs",
    "platform_user_roles",
    "platform_role_permissions",
    "platform_permissions",
    "platform_roles",
]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. users.token_version for immediate access-token revocation
    user_cols = {c["name"] for c in inspector.get_columns("users")}
    if "token_version" not in user_cols:
        op.add_column(
            "users",
            sa.Column("token_version", sa.Integer(), server_default="1", nullable=False),
        )

    # 2. organizations lifecycle & suspension policy columns
    org_cols = {c["name"] for c in inspector.get_columns("organizations")}
    if "status" not in org_cols:
        op.add_column(
            "organizations",
            sa.Column("status", sa.String(length=24), server_default="ACTIVE", nullable=False),
        )
        op.create_index("ix_organizations_status", "organizations", ["status"])
    if "suspension_reason" not in org_cols:
        op.add_column(
            "organizations",
            sa.Column("suspension_reason", sa.String(length=255), nullable=True),
        )
    if "suspension_message" not in org_cols:
        op.add_column(
            "organizations",
            sa.Column("suspension_message", sa.String(length=500), nullable=True),
        )
    if "suspension_policy" not in org_cols:
        op.add_column(
            "organizations",
            sa.Column(
                "suspension_policy",
                postgresql.JSONB(astext_type=sa.Text()),
                server_default=sa.text(
                    '\'{"disable_admin": true, "disable_appointments": true, "disable_reservations": true, "disable_queue": true}\'::jsonb'
                ),
                nullable=False,
            ),
        )
    if "suspended_at" not in org_cols:
        op.add_column(
            "organizations",
            sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "archived_at" not in org_cols:
        op.add_column(
            "organizations",
            sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        )

    # 3. business_types.config_version for versioned global templates
    bt_cols = {c["name"] for c in inspector.get_columns("business_types")}
    if "config_version" not in bt_cols:
        op.add_column(
            "business_types",
            sa.Column("config_version", sa.Integer(), server_default="1", nullable=False),
        )

    # 4. Create new platform-scoped tables (existing tenant tables untouched)
    Base.metadata.create_all(bind=bind, checkfirst=True)

    # 5. Seed roles, permissions, role mappings, modules, plans, singleton config, and backfill
    from sqlalchemy.orm import Session

    from app.services.platform_admin import backfill_legacy_platform_admins, ensure_platform_rbac_seeded

    with Session(bind=bind) as session:
        ensure_platform_rbac_seeded(session)
        backfill_legacy_platform_admins(session)
        session.commit()


def downgrade() -> None:
    for table in NEW_PLATFORM_TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")

    op.drop_column("business_types", "config_version")

    op.drop_column("organizations", "archived_at")
    op.drop_column("organizations", "suspended_at")
    op.drop_column("organizations", "suspension_policy")
    op.drop_column("organizations", "suspension_message")
    op.drop_column("organizations", "suspension_reason")
    op.drop_index("ix_organizations_status", table_name="organizations")
    op.drop_column("organizations", "status")

    op.drop_column("users", "token_version")
