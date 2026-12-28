"""Comprehensive Platform Super Admin RBAC, Security & Workflow Test Suite."""
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

os.environ["APP_ENV"] = "testing"
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://queueflow@127.0.0.1:54329/queueflow_test")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:63799/0")
os.environ["SECRET_KEY"] = "psa-test-secret-key-at-least-32-characters-long"
os.environ["COOKIE_SECURE"] = "false"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.cli import create_platform_admin
from app.core.database import engine
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def setup_db():
    cfg = Config(str(Path(__file__).resolve().parents[2] / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[2] / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
        conn.commit()
    command.upgrade(cfg, "head")
    yield
    engine.dispose()


def _register_tenant(client: TestClient, label: str, btype: str = "medical_clinic") -> dict:
    email = f"{label}-{uuid.uuid4().hex[:6]}@example.com"
    pw = "StrongTenantPass!2026"
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": pw,
            "full_name": f"Owner {label}",
            "business_name": f"{label} Clinic {uuid.uuid4().hex[:4]}",
            "business_type_slug": btype,
            "default_timezone": "Africa/Addis_Ababa",
            "default_currency": "ETB",
            "preferred_language": "en",
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    org = body["user"]["active_organization"]
    return {
        "email": email,
        "password": pw,
        "user_id": body["user"]["id"],
        "token": body["access_token"],
        "org_id": org["id"],
        "slug": org["slug"],
        "hdr": {"Authorization": f"Bearer {body['access_token']}", "X-Organization-Id": org["id"]},
    }


def _login(client: TestClient, email: str, password: str) -> dict:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    return {
        "token": body["access_token"],
        "hdr": {"Authorization": f"Bearer {body['access_token']}"},
        "user": body["user"],
    }


def test_cli_bootstrap_and_last_super_admin_protection():
    # Reject weak / default passwords
    with pytest.raises(ValueError):
        create_platform_admin(email="sa1@platform.test", full_name="SA One", password="short")
    with pytest.raises(ValueError):
        create_platform_admin(email="sa1@platform.test", full_name="SA One", password="CHANGE_ME_123456")

    # First Super Admin succeeds
    res = create_platform_admin(
        email="superadmin@queueflow.example",
        full_name="Primary Super Admin",
        password="UltraStrong!PlatformPass#2026",
    )
    assert res["created"] is True
    sa_id = res["user_id"]

    # Second Super Admin blocked without --additional
    with pytest.raises(RuntimeError):
        create_platform_admin(
            email="superadmin2@platform.test",
            full_name="Rogue SA",
            password="UltraStrong!PlatformPass#2026",
        )

    client = TestClient(app)
    sa = _login(client, "superadmin@queueflow.example", "UltraStrong!PlatformPass#2026")
    assert "PLATFORM_SUPER_ADMIN" in sa["user"]["platform_roles"]

    # Cannot disable the last active Super Admin
    r_disable = client.patch(
        f"/api/v1/platform/users/{sa_id}/status",
        headers=sa["hdr"],
        json={"is_active": False, "reason": "Testing last super admin guard"},
    )
    assert r_disable.status_code == 409

    # Cannot remove role from the last active Super Admin
    r_rm = client.delete(
        f"/api/v1/platform/users/{sa_id}/platform-roles/PLATFORM_SUPER_ADMIN",
        headers=sa["hdr"],
    )
    assert r_rm.status_code == 409

    # Cannot modify own platform roles (self-escalation prevention)
    r_self = client.post(
        f"/api/v1/platform/users/{sa_id}/platform-roles",
        headers=sa["hdr"],
        json={"role_name": "PLATFORM_AUDITOR", "reason": "Self role edit attempt"},
    )
    assert r_self.status_code == 403


def test_unauthorized_and_tenant_owner_denied_platform_access():
    anon_client = TestClient(app)
    # Unauthenticated -> 401
    for path in ["/api/v1/platform/me", "/api/v1/platform/dashboard", "/api/v1/platform/businesses"]:
        assert anon_client.get(path).status_code == 401

    client = TestClient(app)
    tenant = _register_tenant(client, "alpha")

    # Business owner -> 403 on all platform endpoints
    for path in [
        "/api/v1/platform/me",
        "/api/v1/platform/dashboard",
        "/api/v1/platform/businesses",
        "/api/v1/platform/users",
        "/api/v1/platform/settings",
        "/api/v1/platform/audit-logs",
        "/api/v1/platform/health",
    ]:
        r = client.get(path, headers=tenant["hdr"])
        assert r.status_code == 403, f"Owner unexpectedly accessed {path}: {r.status_code}"


def test_platform_rbac_suspension_revocation_and_support_access():
    client = TestClient(app)
    sa = _login(client, "superadmin@queueflow.example", "UltraStrong!PlatformPass#2026")
    tenant_a = _register_tenant(client, "beta")
    tenant_b = _register_tenant(client, "gamma", btype="dental_clinic")

    # Dashboard & Health contain real data and zero secrets
    dash = client.get("/api/v1/platform/dashboard?days=30", headers=sa["hdr"])
    assert dash.status_code == 200
    assert dash.json()["kpis"]["total_businesses"] >= 2
    assert "database" in dash.json()["health"]

    # Users list never leaks password_hash or secrets
    users_r = client.get("/api/v1/platform/users?page=1&page_size=20", headers=sa["hdr"])
    assert users_r.status_code == 200
    raw_users = users_r.text
    assert "password_hash" not in raw_users
    assert "token_version" not in raw_users

    # Assign limited PLATFORM_SUPPORT_ADMIN role to Tenant A's owner
    r_assign = client.post(
        f"/api/v1/platform/users/{tenant_a['user_id']}/platform-roles",
        headers=sa["hdr"],
        json={"role_name": "PLATFORM_SUPPORT_ADMIN", "reason": "Onboarding support engineer"},
    )
    assert r_assign.status_code == 200
    support_login = _login(client, tenant_a["email"], tenant_a["password"])

    # Support admin can read dashboard, cannot change settings or assign roles
    assert client.get("/api/v1/platform/dashboard", headers=support_login["hdr"]).status_code == 200
    assert client.get("/api/v1/platform/settings", headers=support_login["hdr"]).status_code == 403
    assert client.post(
        f"/api/v1/platform/users/{tenant_b['user_id']}/platform-roles",
        headers=support_login["hdr"],
        json={"role_name": "PLATFORM_SUPER_ADMIN", "reason": "Escalation attempt"},
    ).status_code == 403

    # Controlled Support Access: denied without active session
    assert client.get(
        "/api/v1/branches",
        headers={"Authorization": f"Bearer {support_login['token']}", "X-Organization-Id": tenant_b["org_id"]},
    ).status_code == 403

    # Start time-limited Support Access session for Tenant B
    r_sup = client.post(
        "/api/v1/platform/support-access",
        headers=support_login["hdr"],
        json={"organization_id": tenant_b["org_id"], "reason": "Investigating booking configuration", "duration_minutes": 30},
    )
    assert r_sup.status_code == 201
    sess_id = r_sup.json()["id"]

    # Now read succeeds inside Tenant B
    assert client.get(
        "/api/v1/branches",
        headers={"Authorization": f"Bearer {support_login['token']}", "X-Organization-Id": tenant_b["org_id"]},
    ).status_code == 200

    # Terminate support access -> immediately blocked again
    assert client.post(f"/api/v1/platform/support-access/{sess_id}/terminate", headers=support_login["hdr"]).status_code == 200
    assert client.get(
        "/api/v1/branches",
        headers={"Authorization": f"Bearer {support_login['token']}", "X-Organization-Id": tenant_b["org_id"]},
    ).status_code == 403

    # Immediate session revocation via token_version
    assert client.post(f"/api/v1/platform/users/{tenant_b['user_id']}/revoke-sessions", headers=sa["hdr"]).status_code == 200
    assert client.get("/api/v1/branches", headers=tenant_b["hdr"]).status_code == 401

    # Re-login Tenant B then suspend with policy -> blocks admin & preserves records
    tb_fresh = _login(client, tenant_b["email"], tenant_b["password"])
    r_susp = client.patch(
        f"/api/v1/platform/businesses/{tenant_b['org_id']}/status",
        headers=sa["hdr"],
        json={
            "action": "suspend",
            "reason": "Temporary compliance hold",
            "suspension_message": "Maintenance hold active.",
            "suspension_policy": {
                "disable_admin": True,
                "disable_appointments": True,
                "disable_reservations": True,
                "disable_queue": True,
            },
        },
    )
    assert r_susp.status_code == 200
    assert r_susp.json()["status"] == "SUSPENDED"

    r_blocked = client.get(
        "/api/v1/branches",
        headers={"Authorization": f"Bearer {tb_fresh['token']}", "X-Organization-Id": tenant_b["org_id"]},
    )
    assert r_blocked.status_code == 403
    assert r_blocked.json()["code"] == "ORGANIZATION_SUSPENDED"

    # Reactivate restores access cleanly
    r_react = client.patch(
        f"/api/v1/platform/businesses/{tenant_b['org_id']}/status",
        headers=sa["hdr"],
        json={"action": "reactivate", "reason": "Compliance cleared"},
    )
    assert r_react.status_code == 200
    assert client.get(
        "/api/v1/branches",
        headers={"Authorization": f"Bearer {tb_fresh['token']}", "X-Organization-Id": tenant_b["org_id"]},
    ).status_code == 200


def test_business_types_modules_plans_settings_and_audit():
    client = TestClient(app)
    sa = _login(client, "superadmin@queueflow.example", "UltraStrong!PlatformPass#2026")
    tenant = _register_tenant(client, "delta")

    # Create & version-bump global business type
    r_bt = client.post(
        "/api/v1/platform/business-types",
        headers=sa["hdr"],
        json={"name": "Optical Clinic", "category": "Healthcare", "description": "Eye exams and eyewear."},
    )
    assert r_bt.status_code == 201
    bt_id = r_bt.json()["id"]
    assert r_bt.json()["config_version"] == 1

    r_bt_upd = client.patch(
        f"/api/v1/platform/business-types/{bt_id}",
        headers=sa["hdr"],
        json={"description": "Eye exams, optometry, and contact lens fitting."},
    )
    assert r_bt_upd.status_code == 200
    assert r_bt_upd.json()["config_version"] == 2

    # Module override entitlement
    r_ent = client.put(
        f"/api/v1/platform/businesses/{tenant['org_id']}/modules/loyalty",
        headers=sa["hdr"],
        json={"is_entitled": False, "reason": "Disabled by enterprise policy"},
    )
    assert r_ent.status_code == 200
    assert r_ent.json()["is_entitled"] is False

    # Global subscription plan creation & assignment
    r_plan = client.post(
        "/api/v1/platform/subscriptions/plans",
        headers=sa["hdr"],
        json={
            "code": "ENTERPRISE_ET",
            "name": "Enterprise Ethiopia",
            "monthly_price_etb": "25000.00",
            "monthly_price_usd": "249.00",
            "trial_days": 30,
        },
    )
    assert r_plan.status_code == 201

    r_sub = client.patch(
        f"/api/v1/platform/subscriptions/{tenant['org_id']}",
        headers=sa["hdr"],
        json={"plan": "ENTERPRISE_ET", "status": "ACTIVE", "reason": "Enterprise contract signed"},
    )
    assert r_sub.status_code == 200
    assert r_sub.json()["plan"] == "ENTERPRISE_ET"

    # Settings reject secret-like keys in rate_limit_settings JSON
    r_bad_cfg = client.put(
        "/api/v1/platform/settings",
        headers=sa["hdr"],
        json={"rate_limit_settings": {"api_secret_key": "should-fail"}},
    )
    assert r_bad_cfg.status_code == 422

    r_cfg = client.put(
        "/api/v1/platform/settings",
        headers=sa["hdr"],
        json={"platform_name": "QueueFlow SaaS", "min_password_length": 10},
    )
    assert r_cfg.status_code == 200
    assert r_cfg.json()["platform_name"] == "QueueFlow SaaS"
    assert "secret_key" not in r_cfg.text.lower()

    # Analytics & Audit logs populated
    r_ana = client.get("/api/v1/platform/analytics?days=30", headers=sa["hdr"])
    assert r_ana.status_code == 200
    assert "appointments" in r_ana.json()

    r_logs = client.get("/api/v1/platform/audit-logs?action=PLATFORM_SETTINGS_UPDATED", headers=sa["hdr"])
    assert r_logs.status_code == 200
    assert r_logs.json()["total"] >= 1
