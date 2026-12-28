"""Multi-industry platform schema extension with RLS policies and reservation conflict guard.

Revision ID: 0002_multi_industry_platform
Revises: 0001_initial_schema
Create Date: 2026-12-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.models import Base

revision: str = "0002_multi_industry_platform"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_TENANT_RLS_TABLES = [
    "business_configurations",
    "business_modules",
    "business_themes",
    "business_page_configurations",
    "custom_terminology",
    "custom_field_definitions",
    "resource_types",
    "resources",
    "reservations",
    "service_workflows",
    "workflow_statuses",
    "workflow_records",
    "custom_roles",
]


def upgrade() -> None:
    bind = op.get_bind()

    # Non-destructive column on existing organizations table
    inspector = sa.inspect(bind)
    org_cols = {c["name"] for c in inspector.get_columns("organizations")}
    if "business_type_slug" not in org_cols:
        op.add_column("organizations", sa.Column("business_type_slug", sa.String(length=80), nullable=True))
        op.create_index("ix_organizations_business_type_slug", "organizations", ["business_type_slug"])

    # Create only new tables (existing tables untouched)
    Base.metadata.create_all(bind=bind, checkfirst=True)

    # PostgreSQL GiST exclusion constraint preventing double booking of exclusive resources
    # (hotel rooms, dining tables, repair bays, individual parking spaces).
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'excl_reservations_no_overlap'
            ) THEN
                ALTER TABLE reservations
                ADD CONSTRAINT excl_reservations_no_overlap
                EXCLUDE USING gist (
                    resource_id WITH =,
                    tstzrange(start_time, end_time, '[)') WITH &&
                )
                WHERE (is_exclusive = true AND status IN ('PENDING', 'CONFIRMED', 'CHECKED_IN'));
            END IF;
        END $$;
        """
    )

    # Fail-closed RLS for all new tenant-owned tables
    for table in NEW_TENANT_RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_{table} ON {table}
            USING (
                NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                AND organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
            WITH CHECK (
                NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                AND organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
            """
        )

    # Safe RLS policy for business_types (global templates readable by all; custom types tenant-isolated)
    op.execute("ALTER TABLE business_types ENABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_business_types ON business_types")
    op.execute(
        """
        CREATE POLICY tenant_isolation_business_types ON business_types
        USING (
            organization_id IS NULL
            OR (
                NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                AND organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
        )
        WITH CHECK (
            NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
            AND organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
        )
        """
    )

    # Backfill existing organizations without losing data
    op.execute(
        """
        UPDATE organizations
        SET business_type_slug = CASE
            WHEN industry = 'healthcare' THEN 'medical_clinic'
            WHEN industry = 'banking' THEN 'bank_financial'
            WHEN industry = 'government' THEN 'government_office'
            WHEN industry = 'salon' THEN 'beauty_salon'
            ELSE 'other_custom'
        END
        WHERE business_type_slug IS NULL
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation_business_types ON business_types")
    op.execute("ALTER TABLE business_types DISABLE ROW LEVEL SECURITY")
    for table in NEW_TENANT_RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.execute("ALTER TABLE reservations DROP CONSTRAINT IF EXISTS excl_reservations_no_overlap")

    for table in reversed(NEW_TENANT_RLS_TABLES + ["business_types"]):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")

    op.drop_index("ix_organizations_business_type_slug", table_name="organizations")
    op.drop_column("organizations", "business_type_slug")
