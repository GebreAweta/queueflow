CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "btree_gist";

-- Dedicated non-superuser application role so PostgreSQL Row-Level Security (RLS)
-- is strictly enforced at the database layer.
-- Grant table privileges after running Alembic migrations (see docs/DEPLOYMENT.md).
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'queueflow_app') THEN
        CREATE ROLE queueflow_app NOLOGIN NOBYPASSRLS;
    END IF;
END
$$;
