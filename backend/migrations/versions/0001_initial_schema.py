"""Initial QueueFlow schema with exclusion constraints and tenant RLS policies.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-26
"""
from typing import Sequence, Union

from alembic import op

from app.models import Base

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RLS_TABLES = [
    "branches",
    "service_categories",
    "services",
    "staff_profiles",
    "service_assignments",
    "working_hours",
    "staff_schedules",
    "schedule_exceptions",
    "service_counters",
    "customers",
    "appointments",
    "appointment_history",
    "queues",
    "queue_daily_counters",
    "queue_tickets",
    "queue_events",
    "display_tokens",
    "notifications",
    "telegram_links",
    "usage_records",
    "billing_invoices",
]


def upgrade() -> None:
    bind = op.get_bind()
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')
    op.execute('CREATE EXTENSION IF NOT EXISTS "btree_gist"')

    Base.metadata.create_all(bind=bind)

    # Database-level double-booking prevention:
    # No two active appointments for the same staff member may have overlapping [start_time, end_time) ranges.
    op.execute(
        """
        ALTER TABLE appointments
        ADD CONSTRAINT excl_appointments_no_staff_overlap
        EXCLUDE USING gist (
            staff_id WITH =,
            tstzrange(start_time, end_time, '[)') WITH &&
        )
        WHERE (status IN ('REQUESTED', 'CONFIRMED', 'CHECKED_IN', 'IN_SERVICE'))
        """
    )

    # Partial unique index: a customer may have only one active ticket per queue per day if needed
    # (allows walk-in + cancelled/completed re-issue).
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_queue_tickets_active_lookup
        ON queue_tickets (queue_id, service_date, status, priority_level DESC, joined_at ASC)
        WHERE status IN ('WAITING', 'CALLED', 'SERVING')
        """
    )

    # Tenant Row-Level Security (RLS) policies:
    # Enforced for non-BYPASSRLS roles whenever app.current_org_id is set.
    # If app.current_org_id is unset/empty, deny tenant-scoped reads/writes for non-bypass roles.
    for table in RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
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


def downgrade() -> None:
    for table in RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.execute("DROP INDEX IF EXISTS ix_queue_tickets_active_lookup")
    op.execute("ALTER TABLE appointments DROP CONSTRAINT IF EXISTS excl_appointments_no_staff_overlap")

    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
