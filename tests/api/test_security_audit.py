"""Structured QA Security, Multi-Tenant Isolation, Concurrency & Performance Suite."""
import os
import sys
import time as pytime
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

os.environ["APP_ENV"] = "testing"
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://queueflow@127.0.0.1:54329/queueflow_test")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:63799/0")
os.environ["SECRET_KEY"] = "qa-test-secret-key-only-at-least-32-chars-long"
os.environ["COOKIE_SECURE"] = "false"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import engine
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def reset_test_db():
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


def _create_tenant(client: TestClient, tag: str) -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"qa-{tag}-{uuid.uuid4().hex[:5]}@example.com",
            "password": "QaStrongPassword!2026",
            "full_name": f"Owner {tag}",
            "business_name": f"QA Org {tag}",
            "default_timezone": "Africa/Addis_Ababa",
            "default_currency": "ETB",
            "preferred_language": "en",
        },
    )
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    org = r.json()["user"]["active_organization"]
    hdr = {"Authorization": f"Bearer {token}", "X-Organization-Id": org["id"]}
    branch_id = client.get("/api/v1/branches", headers=hdr).json()[0]["id"]
    queue_id = client.get("/api/v1/queues", headers=hdr).json()[0]["id"]
    client.put(
        f"/api/v1/branches/{branch_id}/working-hours",
        json=[{"day_of_week": d, "start_time": "08:00:00", "end_time": "20:00:00", "is_closed": False} for d in range(7)],
        headers=hdr,
    )
    svc_id = client.post(
        "/api/v1/services",
        json={"branch_id": branch_id, "name": "Consult", "duration_minutes": 30, "price": "400", "currency": "ETB"},
        headers=hdr,
    ).json()["id"]
    staff_id = client.post(
        "/api/v1/staff",
        json={"branch_id": branch_id, "display_name": f"Provider {tag}", "service_ids": [svc_id]},
        headers=hdr,
    ).json()["id"]
    counter_id = client.post(
        "/api/v1/counters",
        json={"branch_id": branch_id, "label": f"C-{tag[:4]}", "current_staff_id": staff_id},
        headers=hdr,
    ).json()["id"]
    cust_id = client.post(
        "/api/v1/customers",
        json={"full_name": f"Private Customer {tag}", "phone": f"+25191{uuid.uuid4().int % 10_000_000:07d}"},
        headers=hdr,
    ).json()["id"]
    return {
        "token": token,
        "hdr": hdr,
        "org_id": org["id"],
        "slug": org["slug"],
        "branch_id": branch_id,
        "queue_id": queue_id,
        "service_id": svc_id,
        "staff_id": staff_id,
        "counter_id": counter_id,
        "customer_id": cust_id,
    }


def test_cross_tenant_injection_regressions():
    """Regression tests for Findings #1, #2, #4, #5."""
    with TestClient(app) as client:
        a = _create_tenant(client, "alpha")
        b = _create_tenant(client, "beta")

        # Finding #1: Tenant A cannot attach Tenant B's customer_id to a queue ticket
        r_cust = client.post(
            "/api/v1/queue-tickets",
            json={"queue_id": a["queue_id"], "service_id": a["service_id"], "customer_id": b["customer_id"]},
            headers=a["hdr"],
        )
        assert r_cust.status_code == 404, f"Cross-tenant customer_id leak: {r_cust.status_code} {r_cust.text}"

        # Finding #2: Tenant A cannot move its service or staff to Tenant B's branch_id
        assert (
            client.patch(f"/api/v1/services/{a['service_id']}", json={"branch_id": b["branch_id"]}, headers=a["hdr"]).status_code
            == 404
        )
        assert (
            client.patch(f"/api/v1/staff/{a['staff_id']}", json={"branch_id": b["branch_id"]}, headers=a["hdr"]).status_code
            == 404
        )

        # Finding #4: Tenant A cannot query Tenant B's branch working hours or analytics/overview
        assert client.get(f"/api/v1/branches/{b['branch_id']}/working-hours", headers=a["hdr"]).status_code == 404
        assert client.get(f"/api/v1/dashboard/overview?branch_id={b['branch_id']}", headers=a["hdr"]).status_code == 404
        assert client.get(f"/api/v1/dashboard/analytics?branch_id={b['branch_id']}", headers=a["hdr"]).status_code == 404
        assert client.get(f"/api/v1/dashboard/analytics/export?branch_id={b['branch_id']}", headers=a["hdr"]).status_code == 404

        # Finding #5: Tenant A cannot pass Tenant B's counter_id or staff_id to /call or /start
        t = client.post(
            "/api/v1/queue-tickets",
            json={"queue_id": a["queue_id"], "service_id": a["service_id"], "customer_name": "Own Guest"},
            headers=a["hdr"],
        ).json()
        assert (
            client.post(f"/api/v1/queue-tickets/{t['id']}/call", json={"counter_id": b["counter_id"]}, headers=a["hdr"]).status_code
            == 404
        )
        assert (
            client.post(f"/api/v1/queue-tickets/{t['id']}/start", json={"staff_id": b["staff_id"]}, headers=a["hdr"]).status_code
            == 404
        )

        # Cross-tenant delete / export blocked
        assert client.delete(f"/api/v1/customers/{b['customer_id']}", headers=a["hdr"]).status_code == 404
        assert client.get(f"/api/v1/customers/{b['customer_id']}/export", headers=a["hdr"]).status_code == 404


def test_role_escalation_viewer_and_admin_boundaries():
    """Regression test for Finding #3 plus VIEWER and platform admin boundaries."""
    with TestClient(app) as client:
        org = _create_tenant(client, "roles")

        # Non-platform-admin OWNER must not access /api/v1/admin/*
        for path in ["/api/v1/admin/businesses", "/api/v1/admin/subscriptions", "/api/v1/admin/audit-logs", "/api/v1/admin/system-health", "/api/v1/admin/invoices"]:
            assert client.get(path, headers=org["hdr"]).status_code == 403, path

        # Invite ADMIN and VIEWER
        client.post(
            "/api/v1/organizations/current/team",
            json={"email": "admin-qa@example.com", "full_name": "QA Admin", "role": "ADMIN", "temporary_password": "AdminPassword!2026"},
            headers=org["hdr"],
        )
        client.post(
            "/api/v1/organizations/current/team",
            json={"email": "viewer-qa@example.com", "full_name": "QA Viewer", "role": "VIEWER", "temporary_password": "ViewerPassword!2026"},
            headers=org["hdr"],
        )

        admin_tok = client.post("/api/v1/auth/login", json={"email": "admin-qa@example.com", "password": "AdminPassword!2026"}).json()["access_token"]
        viewer_tok = client.post("/api/v1/auth/login", json={"email": "viewer-qa@example.com", "password": "ViewerPassword!2026"}).json()["access_token"]
        admin_hdr = {"Authorization": f"Bearer {admin_tok}", "X-Organization-Id": org["org_id"]}
        viewer_hdr = {"Authorization": f"Bearer {viewer_tok}", "X-Organization-Id": org["org_id"]}

        # Finding #3: ADMIN cannot grant OWNER role
        esc = client.post(
            "/api/v1/organizations/current/team",
            json={"email": "sneaky@example.com", "full_name": "Sneaky", "role": "OWNER"},
            headers=admin_hdr,
        )
        assert esc.status_code == 403
        assert esc.json()["code"] == "ROLE_ESCALATION_DENIED"

        # VIEWER is strictly read-only
        assert client.get("/api/v1/dashboard/overview", headers=viewer_hdr).status_code == 200
        assert client.post("/api/v1/branches", json={"name": "Blocked"}, headers=viewer_hdr).status_code == 403
        assert client.post("/api/v1/services", json={"name": "Blocked"}, headers=viewer_hdr).status_code == 403
        assert client.post("/api/v1/queue-tickets", json={"queue_id": org["queue_id"], "service_id": org["service_id"]}, headers=viewer_hdr).status_code == 403


def test_owasp_sqli_xss_password_policy_and_headers():
    with TestClient(app) as client:
        org = _create_tenant(client, "owasp")

        # Weak password policy rejected
        weak = client.post(
            "/api/v1/auth/register",
            json={"email": "weak@example.com", "password": "123", "full_name": "Weak", "business_name": "Weak Org"},
        )
        assert weak.status_code == 422

        # SQL injection payloads safely parameterized (never 500)
        sqli = "' OR 1=1; DROP TABLE users; --"
        r1 = client.get(f"/api/v1/customers?search={sqli}", headers=org["hdr"])
        assert r1.status_code == 200
        r2 = client.get(f"/api/v1/public/businesses/{sqli}")
        assert r2.status_code == 404
        r3 = client.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": sqli})
        assert r3.status_code == 401

        # Stored XSS payload safely returned as JSON string
        xss = "<script>alert(1)</script>"
        c = client.post("/api/v1/customers", json={"full_name": xss, "phone": "+251910000999"}, headers=org["hdr"])
        assert c.status_code == 201
        assert c.headers["content-type"].startswith("application/json")

        # Invalid duration / negative price rejected
        bad_svc = client.post("/api/v1/services", json={"name": "Bad", "duration_minutes": -10, "price": "-5"}, headers=org["hdr"])
        assert bad_svc.status_code == 422

        # Security headers present on backend responses
        h = client.get("/api/v1/health")
        assert h.headers.get("x-content-type-options") == "nosniff"
        assert h.headers.get("x-frame-options") == "DENY"
        assert h.headers.get("permissions-policy") is not None
        assert h.headers.get("x-permitted-cross-domain-policies") == "none"

        # Malformed UUID returns clean 422, no stack trace
        bad_id = client.get("/api/v1/branches/not-a-uuid", headers=org["hdr"])
        assert bad_id.status_code == 422
        assert "Traceback" not in bad_id.text


def test_concurrent_call_next_never_calls_same_ticket_twice():
    with TestClient(app) as client:
        org = _create_tenant(client, "racecall")
        t = client.post(
            "/api/v1/queue-tickets",
            json={"queue_id": org["queue_id"], "service_id": org["service_id"], "customer_name": "Single Waiting"},
            headers=org["hdr"],
        )
        assert t.status_code == 201

        def try_call(_: int) -> int:
            with TestClient(app) as lc:
                resp = lc.post(f"/api/v1/queues/{org['queue_id']}/call-next", json={}, headers=org["hdr"])
                return resp.status_code

        with ThreadPoolExecutor(max_workers=5) as pool:
            codes = list(pool.map(try_call, range(5)))

        assert codes.count(200) == 1, f"Race condition! Expected 1 winner, got {codes}"
        assert all(c in (200, 404, 409) for c in codes), codes


def test_performance_latency_baselines():
    with TestClient(app) as client:
        org = _create_tenant(client, "perf")
        tz = ZoneInfo("Africa/Addis_Ababa")
        slot = datetime.combine(datetime.now(tz).date() + timedelta(days=3), time(10, 0), tzinfo=tz).astimezone(timezone.utc)

        t0 = pytime.perf_counter()
        assert client.get("/api/v1/health").status_code == 200
        health_ms = (pytime.perf_counter() - t0) * 1000

        t0 = pytime.perf_counter()
        assert client.get("/api/v1/dashboard/overview", headers=org["hdr"]).status_code == 200
        dash_ms = (pytime.perf_counter() - t0) * 1000

        t0 = pytime.perf_counter()
        assert client.post(
            "/api/v1/appointments",
            json={
                "branch_id": org["branch_id"],
                "service_id": org["service_id"],
                "staff_id": org["staff_id"],
                "customer_id": org["customer_id"],
                "start_time": slot.isoformat(),
            },
            headers=org["hdr"],
        ).status_code == 201
        appt_ms = (pytime.perf_counter() - t0) * 1000

        t0 = pytime.perf_counter()
        assert client.post(
            "/api/v1/queue-tickets",
            json={"queue_id": org["queue_id"], "service_id": org["service_id"], "customer_name": "Perf Guest"},
            headers=org["hdr"],
        ).status_code == 201
        ticket_ms = (pytime.perf_counter() - t0) * 1000

        print(f"\n[PERF] health={health_ms:.1f}ms dashboard={dash_ms:.1f}ms appt_create={appt_ms:.1f}ms ticket_issue={ticket_ms:.1f}ms")
        assert health_ms < 500
        assert dash_ms < 1000
        assert appt_ms < 1000
        assert ticket_ms < 1000


def test_contact_form_customer_edit_and_team_role_update():
    with TestClient(app) as client:
        org = _create_tenant(client, "forms")

        # Real contact inquiry endpoint persists with reference code
        inq = client.post(
            "/api/v1/public/contact",
            json={
                "name": "Abebe Contact",
                "email": "abebe@example.com",
                "organization": "Abebe Clinic",
                "phone": "+251911223344",
                "message": "Interested in deploying QueueFlow across 3 branches.",
            },
        )
        assert inq.status_code == 201
        assert inq.json()["reference"].startswith("INQ-")

        # Edit customer
        upd = client.patch(
            f"/api/v1/customers/{org['customer_id']}",
            json={"full_name": "Updated Customer Name", "notes": "Prefers morning calls"},
            headers=org["hdr"],
        )
        assert upd.status_code == 200
        assert upd.json()["full_name"] == "Updated Customer Name"
        assert upd.json()["notes"] == "Prefers morning calls"

        # Add team member and update role (non-owner cannot escalate to OWNER)
        m = client.post(
            "/api/v1/organizations/current/team",
            json={"email": "mgr-forms@example.com", "full_name": "Manager Forms", "role": "RECEPTIONIST"},
            headers=org["hdr"],
        )
        assert m.status_code == 201
        mid = m.json()["membership_id"]
        rm = client.patch(
            f"/api/v1/organizations/current/team/{mid}",
            json={"role": "MANAGER", "is_active": True},
            headers=org["hdr"],
        )
        assert rm.status_code == 200
        assert rm.json()["role"] == "MANAGER"
