"""Comprehensive QueueFlow backend test suite covering all 20 required guarantees."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal, set_tenant_context
from app.main import app
from app.models.base import NotificationChannel, QueueTicketStatus
from app.models.operations import Branch, Service, StaffProfile
from app.models.platform import AuditLog, Notification
from app.models.scheduling import Appointment, Queue, QueueTicket
from app.notifications.service import enqueue_notification, make_idempotency_key
from app.services.queue_engine import issue_queue_ticket
from tests.conftest import auth_headers, register_org


def _setup_business_graph(client: TestClient, suffix: str) -> dict:
    reg = register_org(
        client,
        email=f"owner-{suffix}@example.com",
        business_name=f"Clinic {suffix}",
    )
    token = reg["access_token"]
    org = reg["user"]["active_organization"]
    org_id = org["id"]
    org_slug = org["slug"]
    hdr = auth_headers(token, org_id)

    branches = client.get("/api/v1/branches", headers=hdr).json()
    branch_id = branches[0]["id"]

    queues = client.get("/api/v1/queues", headers=hdr).json()
    queue_id = queues[0]["id"]

    # Ensure Mon-Sun open 08:00-20:00
    wh_payload = [
        {"day_of_week": d, "start_time": "08:00:00", "end_time": "20:00:00", "is_closed": False}
        for d in range(7)
    ]
    assert client.put(f"/api/v1/branches/{branch_id}/working-hours", json=wh_payload, headers=hdr).status_code == 200

    svc = client.post(
        "/api/v1/services",
        json={
            "branch_id": branch_id,
            "name": "General Consultation",
            "name_am": "አጠቃላይ ምክክር",
            "duration_minutes": 30,
            "buffer_minutes": 5,
            "price": "500.00",
            "currency": "ETB",
            "ticket_prefix": "A",
        },
        headers=hdr,
    )
    assert svc.status_code == 201, svc.text
    service_id = svc.json()["id"]

    staff = client.post(
        "/api/v1/staff",
        json={
            "branch_id": branch_id,
            "display_name": f"Dr. {suffix}",
            "title": "Consultant",
            "service_ids": [service_id],
        },
        headers=hdr,
    )
    assert staff.status_code == 201, staff.text
    staff_id = staff.json()["id"]

    counter = client.post(
        "/api/v1/counters",
        json={"branch_id": branch_id, "label": "Counter 1", "current_staff_id": staff_id},
        headers=hdr,
    )
    assert counter.status_code == 201, counter.text

    return {
        "token": token,
        "headers": hdr,
        "org_id": org_id,
        "org_slug": org_slug,
        "branch_id": branch_id,
        "queue_id": queue_id,
        "service_id": service_id,
        "staff_id": staff_id,
        "counter_id": counter.json()["id"],
    }


def _next_day_slot_utc(hour: int = 10, minute: int = 0) -> datetime:
    tz = ZoneInfo("Africa/Addis_Ababa")
    tomorrow = datetime.now(tz).date() + timedelta(days=2)
    return datetime.combine(tomorrow, time(hour, minute), tzinfo=tz).astimezone(timezone.utc)


def test_health_and_readiness(client: TestClient):
    h = client.get("/api/v1/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    r = client.get("/api/v1/ready")
    assert r.status_code == 200
    assert r.json()["checks"]["database"] == "ok"


def test_double_booking_and_cancellation_releases_capacity(client: TestClient):
    g = _setup_business_graph(client, "doublebook")
    slot = _next_day_slot_utc(10, 0).isoformat()

    r1 = client.post(
        "/api/v1/public/appointments",
        json={
            "business_slug": g["org_slug"],
            "branch_id": g["branch_id"],
            "service_id": g["service_id"],
            "staff_id": g["staff_id"],
            "start_time": slot,
            "customer_name": "Abebe One",
            "customer_phone": "+251911111111",
        },
    )
    assert r1.status_code == 201, r1.text
    token1 = r1.json()["public_token"]

    # 1. Second customer cannot book the same slot
    r2 = client.post(
        "/api/v1/public/appointments",
        json={
            "business_slug": g["org_slug"],
            "branch_id": g["branch_id"],
            "service_id": g["service_id"],
            "staff_id": g["staff_id"],
            "start_time": slot,
            "customer_name": "Kebede Two",
            "customer_phone": "+251911222222",
        },
    )
    assert r2.status_code == 409, r2.text

    # Cancel first booking via staff API -> frees capacity
    appts = client.get("/api/v1/appointments", headers=g["headers"]).json()["items"]
    appt_id = next(a["id"] for a in appts if a["public_token"] == token1)
    cancel = client.post(
        f"/api/v1/appointments/{appt_id}/cancel",
        json={"reason": "Customer requested"},
        headers=g["headers"],
    )
    assert cancel.status_code == 200

    # 19. Cancellation releases capacity correctly
    r3 = client.post(
        "/api/v1/public/appointments",
        json={
            "business_slug": g["org_slug"],
            "branch_id": g["branch_id"],
            "service_id": g["service_id"],
            "staff_id": g["staff_id"],
            "start_time": slot,
            "customer_name": "Kebede Two",
            "customer_phone": "+251911222222",
        },
    )
    assert r3.status_code == 201, r3.text


def test_concurrent_booking_requests_prevent_double_booking(client: TestClient):
    g = _setup_business_graph(client, "concurrent-book")
    slot = _next_day_slot_utc(11, 0).isoformat()

    def attempt(idx: int) -> int:
        with TestClient(app) as local_client:
            resp = local_client.post(
                "/api/v1/public/appointments",
                json={
                    "business_slug": g["org_slug"],
                    "branch_id": g["branch_id"],
                    "service_id": g["service_id"],
                    "staff_id": g["staff_id"],
                    "start_time": slot,
                    "customer_name": f"Racer {idx}",
                    "customer_phone": f"+25192200000{idx}",
                },
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(attempt, range(5)))

    assert results.count(201) == 1, f"Expected exactly one booking, got: {results}"
    assert all(code in (201, 409) for code in results), results


def test_postgres_exclusion_constraint_blocks_direct_overlap(client: TestClient, db):
    g = _setup_business_graph(client, "excl-db")
    slot = _next_day_slot_utc(14, 0)
    r1 = client.post(
        "/api/v1/appointments",
        json={
            "branch_id": g["branch_id"],
            "service_id": g["service_id"],
            "staff_id": g["staff_id"],
            "customer_name": "Direct Overlap A",
            "customer_phone": "+251933000001",
            "start_time": slot.isoformat(),
        },
        headers=g["headers"],
    )
    assert r1.status_code == 201
    existing = db.get(Appointment, uuid.UUID(r1.json()["id"]))

    # Try inserting an overlapping appointment directly bypassing service logic
    bad = Appointment(
        organization_id=existing.organization_id,
        branch_id=existing.branch_id,
        service_id=existing.service_id,
        staff_id=existing.staff_id,
        customer_id=existing.customer_id,
        public_token=f"tok-{uuid.uuid4().hex}",
        reference_code=f"QF-{uuid.uuid4().hex[:6].upper()}",
        start_time=slot + timedelta(minutes=15),
        end_time=slot + timedelta(minutes=45),
        duration_minutes=30,
        status="CONFIRMED",
    )
    db.add(bad)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_concurrent_queue_ticket_numbers_unique(client: TestClient):
    g = _setup_business_graph(client, "concurrent-q")

    def create_ticket(idx: int) -> str:
        with TestClient(app) as local_client:
            resp = local_client.post(
                "/api/v1/queue-tickets",
                json={
                    "queue_id": g["queue_id"],
                    "service_id": g["service_id"],
                    "customer_name": f"Walkin {idx}",
                    "customer_phone": f"+2519440000{idx:02d}",
                },
                headers=g["headers"],
            )
            assert resp.status_code == 201, resp.text
            return resp.json()["ticket_number"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        tickets = list(pool.map(create_ticket, range(8)))

    assert len(set(tickets)) == 8, f"Duplicate queue ticket numbers detected: {tickets}"


def test_queue_lifecycle_and_invalid_transitions(client: TestClient):
    g = _setup_business_graph(client, "qlife")
    t = client.post(
        "/api/v1/queue-tickets",
        json={"queue_id": g["queue_id"], "service_id": g["service_id"], "customer_name": "Sara"},
        headers=g["headers"],
    ).json()
    tid = t["id"]

    # Invalid: cannot complete directly from WAITING
    bad = client.post(f"/api/v1/queue-tickets/{tid}/complete", headers=g["headers"])
    assert bad.status_code == 409

    called = client.post(
        f"/api/v1/queues/{g['queue_id']}/call-next",
        json={"staff_id": g["staff_id"], "counter_id": g["counter_id"]},
        headers=g["headers"],
    )
    assert called.status_code == 200
    assert called.json()["status"] == "CALLED"

    started = client.post(f"/api/v1/queue-tickets/{tid}/start", headers=g["headers"])
    assert started.status_code == 200
    assert started.json()["status"] == "SERVING"

    done = client.post(f"/api/v1/queue-tickets/{tid}/complete", headers=g["headers"])
    assert done.status_code == 200
    assert done.json()["status"] == "COMPLETED"

    # Invalid: cannot skip after COMPLETED
    bad2 = client.post(f"/api/v1/queue-tickets/{tid}/skip", headers=g["headers"])
    assert bad2.status_code == 409


def test_queue_survives_redis_failure_and_public_display_has_no_pii(client: TestClient, db, monkeypatch):
    import app.services.redis_client as rc

    g = _setup_business_graph(client, "nopii")
    secret_name = "SUPER_PRIVATE_CUSTOMER_NAME"
    secret_phone = "+251988776655"

    # Simulate Redis down
    monkeypatch.setattr(rc, "get_redis", lambda: None)

    ticket = client.post(
        "/api/v1/queue-tickets",
        json={
            "queue_id": g["queue_id"],
            "service_id": g["service_id"],
            "customer_name": secret_name,
            "customer_phone": secret_phone,
        },
        headers=g["headers"],
    )
    assert ticket.status_code == 201
    pub_token = ticket.json()["public_token"]

    # Create display token
    dt = client.post(
        "/api/v1/display-tokens",
        json={"branch_id": g["branch_id"], "queue_id": g["queue_id"], "name": "TV 1"},
        headers=g["headers"],
    )
    assert dt.status_code == 201
    display_token = dt.json()["token"]

    # Public display snapshot contains ticket number, ZERO PII
    snap = client.get(f"/api/v1/public/displays/{display_token}")
    assert snap.status_code == 200
    body_text = snap.text
    assert ticket.json()["ticket_number"] in body_text
    assert secret_name not in body_text
    assert secret_phone not in body_text

    # Public ticket endpoint contains no name or phone
    pt = client.get(f"/api/v1/public/queue-tickets/{pub_token}")
    assert pt.status_code == 200
    assert secret_name not in pt.text
    assert secret_phone not in pt.text

    # 11. Expired public ticket token rejected
    row = db.execute(select(QueueTicket).where(QueueTicket.public_token == pub_token)).scalar_one()
    row.public_token_expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.commit()
    expired = client.get(f"/api/v1/public/queue-tickets/{pub_token}")
    assert expired.status_code == 404


def test_cross_tenant_isolation_api_and_rls(client: TestClient):
    org_a = _setup_business_graph(client, "tenant-a")
    org_b = _setup_business_graph(client, "tenant-b")

    # Org A tries to read Org B branch / service / spoof X-Organization-Id
    r_spoof = client.get("/api/v1/branches", headers=auth_headers(org_a["token"], org_b["org_id"]))
    assert r_spoof.status_code == 403

    r_branch = client.get(f"/api/v1/branches/{org_b['branch_id']}", headers=org_a["headers"])
    assert r_branch.status_code == 404

    r_service = client.get(f"/api/v1/services/{org_b['service_id']}", headers=org_a["headers"])
    assert r_service.status_code == 404

    # PostgreSQL RLS enforcement using non-BYPASSRLS role `queueflow_app`
    admin_db = SessionLocal()
    try:
        admin_db.execute(text("GRANT USAGE ON SCHEMA public TO queueflow_app"))
        admin_db.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO queueflow_app"))
        admin_db.commit()
    finally:
        admin_db.close()

    rls_engine = create_engine(
        "postgresql+psycopg://queueflow_app:queueflow_app@127.0.0.1:54329/queueflow_test"
    )
    try:
        with rls_engine.connect() as conn:
            # Without tenant context, zero rows visible
            cnt_none = conn.execute(text("SELECT count(*) FROM branches")).scalar_one()
            assert cnt_none == 0

            # With Org A tenant context, only Org A rows visible
            conn.execute(text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": org_a["org_id"]})
            rows = conn.execute(text("SELECT organization_id FROM branches")).all()
            assert len(rows) >= 1
            assert all(str(r[0]) == org_a["org_id"] for r in rows)
            conn.rollback()
    finally:
        rls_engine.dispose()


def test_staff_rbac_and_audit_logs(client: TestClient, db):
    g = _setup_business_graph(client, "rbac")
    # Invite receptionist
    inv = client.post(
        "/api/v1/organizations/current/team",
        json={
            "email": "recep-rbac@example.com",
            "full_name": "Reception User",
            "role": "RECEPTIONIST",
            "temporary_password": "RecepPassword!2026",
        },
        headers=g["headers"],
    )
    assert inv.status_code == 201

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "recep-rbac@example.com", "password": "RecepPassword!2026"},
    )
    assert login.status_code == 200
    r_hdr = auth_headers(login.json()["access_token"], g["org_id"])

    # 9. Receptionist cannot access billing or override priority
    assert client.get("/api/v1/billing", headers=r_hdr).status_code == 403
    assert client.post(
        "/api/v1/queue-tickets",
        json={
            "queue_id": g["queue_id"],
            "service_id": g["service_id"],
            "customer_name": "VIP Attempt",
            "priority_level": 5,
            "priority_class": "VIP",
        },
        headers=r_hdr,
    ).status_code == 403

    # 20. Audit records generated for privileged actions
    logs = db.execute(
        select(AuditLog).where(AuditLog.organization_id == uuid.UUID(g["org_id"]))
    ).scalars().all()
    actions = {l.action for l in logs}
    assert "ORG_REGISTERED" in actions
    assert "TEAM_MEMBER_ADDED" in actions


def test_websocket_auth_and_display(client: TestClient):
    g = _setup_business_graph(client, "ws")
    other = _setup_business_graph(client, "ws-other")

    # 13. Unauthorized WebSocket subscription rejected
    with pytest.raises(Exception):
        with client.websocket_connect(f"/api/v1/ws/branch/{g['branch_id']}") as ws:
            ws.receive_text()

    # Wrong-tenant WebSocket rejected
    with pytest.raises(Exception):
        with client.websocket_connect(f"/api/v1/ws/branch/{g['branch_id']}?token={other['token']}") as ws:
            ws.receive_text()

    # Authorized WebSocket connects and receives CONNECTED
    with client.websocket_connect(f"/api/v1/ws/branch/{g['branch_id']}?token={g['token']}") as ws:
        data = ws.receive_json()
        assert data["type"] == "CONNECTED"


def test_notification_idempotency_and_schedule_exceptions_and_plan_limits(client: TestClient, db):
    g = _setup_business_graph(client, "limits")

    # 15. Notification idempotency
    key = make_idempotency_key("test-notif", g["org_id"], "1")
    n1 = enqueue_notification(
        db,
        organization_id=uuid.UUID(g["org_id"]),
        event_type="QUEUE_TICKET_ISSUED",
        channel=NotificationChannel.SMS,
        recipient="+251911223344",
        language="am",
        context={"ticket_number": "A-001", "business_name": "Test", "estimated_wait": "10"},
        idempotency_key=key,
        deliver_now=True,
    )
    n2 = enqueue_notification(
        db,
        organization_id=uuid.UUID(g["org_id"]),
        event_type="QUEUE_TICKET_ISSUED",
        channel=NotificationChannel.SMS,
        recipient="+251911223344",
        language="am",
        context={"ticket_number": "A-001", "business_name": "Test", "estimated_wait": "10"},
        idempotency_key=key,
        deliver_now=True,
    )
    db.commit()
    assert n1.id == n2.id
    assert "የወረፋ" in n1.body

    # 16. Subscription plan limits enforced (FREE plan allows max 1 branch, max 1 staff)
    b2 = client.post("/api/v1/branches", json={"name": "Second Branch"}, headers=g["headers"])
    assert b2.status_code == 403
    assert b2.json()["code"] == "PLAN_LIMIT_EXCEEDED"

    s2 = client.post("/api/v1/staff", json={"display_name": "Extra Staff"}, headers=g["headers"])
    assert s2.status_code == 403
    assert s2.json()["code"] == "PLAN_LIMIT_EXCEEDED"

    # 18. Schedule exception closes date and affects availability
    exc_date = (datetime.now(ZoneInfo("Africa/Addis_Ababa")).date() + timedelta(days=3))
    e_resp = client.post(
        "/api/v1/schedule-exceptions",
        json={"branch_id": g["branch_id"], "exception_date": exc_date.isoformat(), "is_closed": True, "reason": "Holiday"},
        headers=g["headers"],
    )
    assert e_resp.status_code == 201
    avail = client.get(
        "/api/v1/availability",
        params={"branch_id": g["branch_id"], "service_id": g["service_id"], "date": exc_date.isoformat()},
        headers=g["headers"],
    )
    assert avail.status_code == 200
    assert avail.json()["slots"] == []


def test_dashboard_overview_and_analytics_real_data(client: TestClient):
    g = _setup_business_graph(client, "dash")
    client.post(
        "/api/v1/queue-tickets",
        json={"queue_id": g["queue_id"], "service_id": g["service_id"], "customer_name": "Dash Walkin"},
        headers=g["headers"],
    )
    ov = client.get("/api/v1/dashboard/overview", headers=g["headers"])
    assert ov.status_code == 200
    assert ov.json()["waiting_customers"] == 1

    an = client.get("/api/v1/dashboard/analytics", headers=g["headers"])
    assert an.status_code == 200
    assert an.json()["metrics"]["total_tickets"] == 1
    assert "average_wait_minutes" in an.json()["metric_definitions"]


def test_timezone_conversion_addis_ababa(client: TestClient):
    g = _setup_business_graph(client, "tz")
    target = (datetime.now(ZoneInfo("Africa/Addis_Ababa")).date() + timedelta(days=4)).isoformat()
    avail = client.get(
        "/api/v1/public/availability",
        params={
            "business_slug": g["org_slug"],
            "branch_id": g["branch_id"],
            "service_id": g["service_id"],
            "date": target,
        },
    )
    assert avail.status_code == 200
    slots = avail.json()["slots"]
    assert len(slots) > 0
    first = slots[0]
    # Africa/Addis_Ababa is UTC+3: local 08:00 must equal 05:00 UTC
    dt_utc = datetime.fromisoformat(first["start_time"])
    assert first["timezone"] == "Africa/Addis_Ababa"
    assert first["local_start"] == "08:00"
    assert dt_utc.hour == 5


def test_cookie_csrf_and_refresh_token_rotation_reuse_detection(client: TestClient):
    register_org(client, email="csrf-user@example.com", business_name="CSRF Clinic")
    # Login sets HttpOnly cookies + non-HttpOnly qf_csrf_token
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "csrf-user@example.com", "password": "StrongPass!2026"},
    )
    assert login.status_code == 200
    old_refresh = login.cookies.get("qf_refresh_token")
    csrf = login.cookies.get("qf_csrf_token")
    assert old_refresh and csrf

    # State-changing request with cookies ONLY (no CSRF header) must be rejected
    bad = client.post("/api/v1/branches", json={"name": "No CSRF Branch"})
    assert bad.status_code == 403
    assert bad.json()["code"] == "CSRF_FAILED"

    # Refresh rotates the refresh token
    ref = client.post("/api/v1/auth/refresh")
    assert ref.status_code == 200
    new_refresh = ref.cookies.get("qf_refresh_token")
    assert new_refresh and new_refresh != old_refresh

    # Reusing the old rotated refresh token must fail (reuse attack detection)
    client.cookies.set("qf_refresh_token", old_refresh)
    reuse = client.post("/api/v1/auth/refresh")
    assert reuse.status_code == 401


def test_weighted_priority_anti_starvation_and_ticket_transfer(client: TestClient, db):
    from app.models.base import QueuePolicy, TicketSource
    from app.services.queue_engine import get_ordered_waiting_tickets

    g = _setup_business_graph(client, "weighted-q")
    q2 = client.post(
        "/api/v1/queues",
        json={
            "branch_id": g["branch_id"],
            "name": "Weighted Queue",
            "ticket_prefix": "W",
            "policy": "WEIGHTED_PRIORITY",
            "appointment_priority_weight": 2,
        },
        headers=g["headers"],
    )
    assert q2.status_code == 201, q2.text
    wq_id = q2.json()["id"]

    queue = db.get(Queue, uuid.UUID(wq_id))
    svc = db.get(Service, uuid.UUID(g["service_id"]))
    assert queue and svc

    # Add 3 high-priority and 2 normal walk-ins
    p1 = issue_queue_ticket(db, queue=queue, service=svc, source=TicketSource.APPOINTMENT, priority_level=2, priority_class="APPOINTMENT")
    p2 = issue_queue_ticket(db, queue=queue, service=svc, source=TicketSource.APPOINTMENT, priority_level=2, priority_class="APPOINTMENT")
    p3 = issue_queue_ticket(db, queue=queue, service=svc, source=TicketSource.APPOINTMENT, priority_level=2, priority_class="APPOINTMENT")
    n1 = issue_queue_ticket(db, queue=queue, service=svc, source=TicketSource.WALK_IN, priority_level=0)
    n2 = issue_queue_ticket(db, queue=queue, service=svc, source=TicketSource.WALK_IN, priority_level=0)
    db.commit()

    ordered = get_ordered_waiting_tickets(db, queue)
    ids = [t.id for t in ordered]
    # Weight=2 means after 2 priority tickets, 1 normal ticket MUST be served (no starvation)
    assert ids == [p1.id, p2.id, n1.id, p3.id, n2.id]

    # Transfer n2 from Weighted Queue to Main Reception queue
    tr = client.post(
        f"/api/v1/queue-tickets/{n2.id}/transfer",
        json={"target_queue_id": g["queue_id"]},
        headers=g["headers"],
    )
    assert tr.status_code == 200
    assert tr.json()["queue_id"] == g["queue_id"]


def test_public_cancel_reschedule_display_revoke_export_and_customer_gdpr(client: TestClient, db, monkeypatch):
    from app.core import config as cfg_mod

    g = _setup_business_graph(client, "fullflow")
    slot1 = _next_day_slot_utc(9, 0)
    slot2 = _next_day_slot_utc(12, 0)

    booked = client.post(
        "/api/v1/public/appointments",
        json={
            "business_slug": g["org_slug"],
            "branch_id": g["branch_id"],
            "service_id": g["service_id"],
            "staff_id": g["staff_id"],
            "start_time": slot1.isoformat(),
            "customer_name": "Helen Tesfaye",
            "customer_phone": "+251955112233",
            "customer_email": "helen@example.com",
        },
    )
    assert booked.status_code == 201
    pub_token = booked.json()["public_token"]

    # Reschedule via staff API
    appts = client.get("/api/v1/appointments", headers=g["headers"]).json()["items"]
    appt_id = appts[0]["id"]
    cust_id = appts[0]["customer_id"]
    rs = client.post(
        f"/api/v1/appointments/{appt_id}/reschedule",
        json={"new_start_time": slot2.isoformat(), "reason": "Later slot"},
        headers=g["headers"],
    )
    assert rs.status_code == 200

    # Public cancel via opaque token
    pc = client.post(f"/api/v1/public/appointments/{pub_token}/cancel", json={"reason": "Cannot make it"})
    assert pc.status_code == 200
    assert pc.json()["status"] == "CANCELLED"

    # Display token revocation blocks display access
    dt = client.post(
        "/api/v1/display-tokens",
        json={"branch_id": g["branch_id"], "name": "Lobby TV"},
        headers=g["headers"],
    ).json()
    assert client.get(f"/api/v1/public/displays/{dt['token']}").status_code == 200
    assert client.post(f"/api/v1/display-tokens/{dt['id']}/revoke", headers=g["headers"]).status_code == 200
    assert client.get(f"/api/v1/public/displays/{dt['token']}").status_code == 404

    # Analytics CSV export
    csv_resp = client.get("/api/v1/dashboard/analytics/export", headers=g["headers"])
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "date,appointments,walk_ins,completed" in csv_resp.text

    # Customer data export & anonymizing delete
    exp = client.get(f"/api/v1/customers/{cust_id}/export", headers=g["headers"])
    assert exp.status_code == 200
    assert exp.json()["customer"]["full_name"] == "Helen Tesfaye"
    dlt = client.delete(f"/api/v1/customers/{cust_id}", headers=g["headers"])
    assert dlt.status_code == 200

    # Telegram webhook secret check + /start linking
    monkeypatch.setattr(cfg_mod.settings, "telegram_webhook_secret", "test-tg-secret")
    assert client.post("/api/v1/telegram/webhook", json={}).status_code == 403
    ok_wh = client.post(
        "/api/v1/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "test-tg-secret"},
        json={"message": {"chat": {"id": 99887766, "username": "helen_tg"}, "text": f"/start {g['org_id']}:{cust_id}"}},
    )
    assert ok_wh.status_code == 200
    assert ok_wh.json()["linked"] is True

    # Forgot password returns generic message & queues notification for existing user
    fp = client.post("/api/v1/auth/forgot-password", json={"email": "owner-fullflow@example.com"})
    assert fp.status_code == 200
    pw_notifs = db.execute(
        select(Notification).where(
            Notification.organization_id == uuid.UUID(g["org_id"]),
            Notification.event_type == "PASSWORD_RESET",
        )
    ).scalars().all()
    assert len(pw_notifs) == 1


def test_production_secret_validation():
    from app.core.config import Settings

    s = Settings(app_env="production", secret_key="a" * 40, encryption_key="", cookie_secure=True)
    with pytest.raises(ValueError, match="ENCRYPTION_KEY"):
        s.validate_production_secrets()


def test_checkin_ticket_syncs_linked_appointment_and_cross_tenant_fk_blocked(client: TestClient):
    org_a = _setup_business_graph(client, "sync-a")
    org_b = _setup_business_graph(client, "sync-b")
    slot = _next_day_slot_utc(15, 0)

    # Cross-tenant FK injection attempts must fail with 404
    assert (
        client.post(
            "/api/v1/counters",
            json={"branch_id": org_b["branch_id"], "label": "Hijack Counter"},
            headers=org_a["headers"],
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/queues",
            json={"branch_id": org_a["branch_id"], "service_id": org_b["service_id"], "name": "Bad Queue"},
            headers=org_a["headers"],
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/display-tokens",
            json={"branch_id": org_a["branch_id"], "queue_id": org_b["queue_id"], "name": "Bad TV"},
            headers=org_a["headers"],
        ).status_code
        == 404
    )

    # Appointment check-in -> start ticket -> complete ticket keeps Appointment status in sync
    appt = client.post(
        "/api/v1/appointments",
        json={
            "branch_id": org_a["branch_id"],
            "service_id": org_a["service_id"],
            "staff_id": org_a["staff_id"],
            "customer_name": "Sync Customer",
            "customer_phone": "+251966001122",
            "start_time": slot.isoformat(),
        },
        headers=org_a["headers"],
    ).json()
    appt_id = appt["id"]
    ci = client.post(f"/api/v1/appointments/{appt_id}/check-in", headers=org_a["headers"]).json()
    tid = ci["queue_ticket"]["id"]
    assert client.get(f"/api/v1/appointments/{appt_id}", headers=org_a["headers"]).json()["status"] == "CHECKED_IN"

    client.post(f"/api/v1/queue-tickets/{tid}/call", headers=org_a["headers"])
    client.post(f"/api/v1/queue-tickets/{tid}/start", headers=org_a["headers"])
    assert client.get(f"/api/v1/appointments/{appt_id}", headers=org_a["headers"]).json()["status"] == "IN_SERVICE"

    client.post(f"/api/v1/queue-tickets/{tid}/complete", headers=org_a["headers"])
    assert client.get(f"/api/v1/appointments/{appt_id}", headers=org_a["headers"]).json()["status"] == "COMPLETED"
