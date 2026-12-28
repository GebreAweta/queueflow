"""Comprehensive Multi-Industry Platform, Resource, Reservation & Page Builder Tests."""
import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

os.environ["APP_ENV"] = "testing"
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://queueflow@127.0.0.1:54329/queueflow_test")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:63799/0")
os.environ["SECRET_KEY"] = "mi-test-secret-key-only-at-least-32-chars-long"
os.environ["COOKIE_SECURE"] = "false"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.database import SessionLocal, engine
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


def _onboard(client: TestClient, business_type_slug: str, name: str) -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{business_type_slug}-{uuid.uuid4().hex[:5]}@example.com",
            "password": "StrongIndustryPass!2026",
            "full_name": f"Owner {name}",
            "business_name": name,
            "business_type_slug": business_type_slug,
            "default_timezone": "Africa/Addis_Ababa",
            "default_currency": "ETB",
            "preferred_language": "en",
        },
    )
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    org = r.json()["user"]["active_organization"]
    hdr = {"Authorization": f"Bearer {token}", "X-Organization-Id": org["id"]}
    return {"token": token, "hdr": hdr, "org_id": org["id"], "slug": org["slug"]}


def test_all_26_builtin_business_types_and_search():
    with TestClient(app) as client:
        all_types = client.get("/api/v1/business-types").json()
        assert len(all_types) == 26, f"Expected 26 built-in types, got {len(all_types)}"
        slugs = {t["slug"] for t in all_types}
        for required in [
            "medical_clinic", "dental_clinic", "hospital", "pharmacy",
            "beauty_salon", "barbershop", "spa_wellness",
            "government_office", "municipality", "immigration_office", "bank_financial",
            "repair_shop", "electronics_repair", "automotive_garage",
            "parking_facility", "hotel_accommodation", "restaurant_cafe", "fitness_gym",
            "veterinary_clinic", "educational_institution", "legal_office", "consulting_agency",
            "laundry_service", "retail_store", "coworking_space", "other_custom",
        ]:
            assert required in slugs, f"Missing business type: {required}"

        filtered = client.get("/api/v1/business-types?search=parking").json()
        assert any(t["slug"] == "parking_facility" for t in filtered)


def test_onboarding_terminology_modules_and_non_destructive_switch():
    with TestClient(app) as client:
        clinic = _onboard(client, "medical_clinic", "Addis Family Clinic")
        cfg = client.get("/api/v1/config/current", headers=clinic["hdr"]).json()
        assert cfg["business_type"]["slug"] == "medical_clinic"
        assert cfg["terminology"]["en"]["customer"] == "Patient"
        assert cfg["terminology"]["en"]["staff"] == "Doctor"
        assert cfg["terminology"]["am"]["customer"] == "ታካሚ"
        assert cfg["modules"]["appointments"] is True
        assert cfg["modules"]["queue"] is True

        # Create a customer before changing business type
        c = client.post(
            "/api/v1/customers",
            json={"full_name": "Preserved Patient", "phone": "+251911000111"},
            headers=clinic["hdr"],
        )
        assert c.status_code == 201

        # Preview change to dental_clinic
        prev = client.post(
            "/api/v1/config/change-business-type/preview",
            json={"business_type_slug": "dental_clinic"},
            headers=clinic["hdr"],
        ).json()
        assert prev["data_deleted"] is False

        # Unconfirmed switch rejected
        bad = client.post(
            "/api/v1/config/change-business-type",
            json={"business_type_slug": "dental_clinic", "confirmed": False},
            headers=clinic["hdr"],
        )
        assert bad.status_code == 422

        # Confirmed switch updates config without deleting existing customer
        sw = client.post(
            "/api/v1/config/change-business-type",
            json={"business_type_slug": "dental_clinic", "confirmed": True},
            headers=clinic["hdr"],
        )
        assert sw.status_code == 200
        assert sw.json()["business_type"]["slug"] == "dental_clinic"
        custs = client.get("/api/v1/customers", headers=clinic["hdr"]).json()["items"]
        assert any(x["full_name"] == "Preserved Patient" for x in custs)


def test_custom_business_type_roles_fields_and_page_builder_xss_guards():
    with TestClient(app) as client:
        a = _onboard(client, "beauty_salon", "Aura Salon")
        b = _onboard(client, "barbershop", "City Barber")

        # Custom business type is strictly tenant-scoped
        cbt = client.post(
            "/api/v1/business-types/custom",
            json={"name": "Nail Boutique", "description": "Custom studio"},
            headers=a["hdr"],
        )
        assert cbt.status_code == 201
        b_avail = client.get("/api/v1/business-types/available", headers=b["hdr"]).json()
        assert not any(t["name"] == "Nail Boutique" for t in b_avail)

        # Custom role rejects unapproved permissions
        bad_role = client.post(
            "/api/v1/config/custom-roles",
            json={"name": "Hacker", "permissions": ["root:all"]},
            headers=a["hdr"],
        )
        assert bad_role.status_code == 422
        good_role = client.post(
            "/api/v1/config/custom-roles",
            json={"name": "Desk Lead", "permissions": ["queue:read", "queue:operate"]},
            headers=a["hdr"],
        )
        assert good_role.status_code == 201

        # Custom field definition
        cf = client.post(
            "/api/v1/config/custom-fields",
            json={"entity_type": "customer", "field_key": "hair_type", "label": "Hair Preference", "field_type": "text"},
            headers=a["hdr"],
        )
        assert cf.status_code == 201

        # Page builder blocks invalid block types and javascript: URLs
        assert (
            client.put(
                "/api/v1/config/page",
                json={"draft_blocks": [{"id": "x", "type": "script_tag", "enabled": True, "order": 0, "content": {}}]},
                headers=a["hdr"],
            ).status_code
            == 422
        )
        assert (
            client.put(
                "/api/v1/config/theme",
                json={"primary_color": "#db2777", "accent_color": "#9333ea", "logo_url": "javascript:alert(1)"},
                headers=a["hdr"],
            ).status_code
            == 422
        )

        # Valid draft -> publish -> public page renders cleanly with zero PII
        page = client.put(
            "/api/v1/config/page",
            json={
                "draft_blocks": [
                    {"id": "h1", "type": "hero", "enabled": True, "order": 0, "content": {"title": "Aura Salon VIP", "subtitle": "Luxury hair & care"}},
                    {"id": "s1", "type": "services", "enabled": True, "order": 1, "content": {"heading": "Menu", "show_prices": True}},
                ],
                "seo_title": "Aura Salon Addis",
            },
            headers=a["hdr"],
        )
        assert page.status_code == 200
        assert client.post("/api/v1/config/page/publish", headers=a["hdr"]).status_code == 200

        pub = client.get(f"/api/v1/public/business-pages/{a['slug']}").json()
        assert pub["blocks"][0]["content"]["title"] == "Aura Salon VIP"
        # Tenant B's config unaffected
        b_cfg = client.get("/api/v1/config/current", headers=b["hdr"]).json()
        assert b_cfg["business_type"]["slug"] == "barbershop"
        assert b_cfg["terminology"]["en"]["staff"] == "Barber"


def test_hotel_room_conflict_parking_capacity_and_repair_workflow():
    with TestClient(app) as client:
        # 1. Hotel room concurrent conflict prevention
        hotel = _onboard(client, "hotel_accommodation", "Grand Hotel")
        rt_id = client.get("/api/v1/resource-types", headers=hotel["hdr"]).json()[0]["id"]
        room_id = client.post(
            "/api/v1/resources",
            json={"resource_type_id": rt_id, "code": "RM-101", "name": "Suite 101", "capacity": 2, "rate_amount": "1500", "currency": "ETB"},
            headers=hotel["hdr"],
        ).json()["id"]

        start = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        end = (datetime.now(timezone.utc) + timedelta(days=2, hours=24)).isoformat()

        def try_book(idx: int) -> int:
            with TestClient(app) as lc:
                return lc.post(
                    "/api/v1/reservations",
                    json={"resource_id": room_id, "start_time": start, "end_time": end, "party_size": 2, "customer_name": f"Guest {idx}", "customer_phone": f"+2519100000{idx}"},
                    headers=hotel["hdr"],
                ).status_code

        with ThreadPoolExecutor(max_workers=5) as pool:
            codes = list(pool.map(try_book, range(5)))
        assert codes.count(201) == 1, f"Hotel double booking! Got {codes}"
        assert all(c in (201, 409) for c in codes)

        # 2. Parking capacity enforcement + plate validation
        parking = _onboard(client, "parking_facility", "Central Parking")
        rtypes = client.get("/api/v1/resource-types", headers=parking["hdr"]).json()
        zone_rt = next(r for r in rtypes if r["capacity_mode"] == "CAPACITY")
        zone_id = client.post(
            "/api/v1/resources",
            json={"resource_type_id": zone_rt["id"], "code": "ZN-A", "name": "Zone A", "capacity": 2, "rate_amount": "50", "currency": "ETB"},
            headers=parking["hdr"],
        ).json()["id"]
        assert client.post("/api/v1/reservations", json={"resource_id": zone_id, "start_time": start, "end_time": end, "party_size": 1, "vehicle_plate": "AA-111"}, headers=parking["hdr"]).status_code == 201
        assert client.post("/api/v1/reservations", json={"resource_id": zone_id, "start_time": start, "end_time": end, "party_size": 1, "vehicle_plate": "AA-222"}, headers=parking["hdr"]).status_code == 201
        # 3rd spot exceeds capacity of 2
        assert client.post("/api/v1/reservations", json={"resource_id": zone_id, "start_time": start, "end_time": end, "party_size": 1, "vehicle_plate": "AA-333"}, headers=parking["hdr"]).status_code == 409
        # Invalid plate rejected
        assert client.post("/api/v1/reservations", json={"resource_id": zone_id, "start_time": start, "end_time": end, "party_size": 1, "vehicle_plate": "!@#"}, headers=parking["hdr"]).status_code == 422

        # 3. Repair shop workflow ticket lifecycle
        repair = _onboard(client, "repair_shop", "TechFix Shop")
        wfs = client.get("/api/v1/workflows", headers=repair["hdr"]).json()
        wf = wfs[0]
        job = client.post(
            "/api/v1/workflow-records",
            json={"workflow_id": wf["id"], "title": "MacBook Battery", "customer_name": "Dawit", "estimated_cost": "3500"},
            headers=repair["hdr"],
        ).json()
        assert job["current_status_key"] == "received"
        for st in ["diagnosing", "awaiting_approval", "in_repair", "quality_checking", "ready_for_pickup", "completed"]:
            tr = client.post(f"/api/v1/workflow-records/{job['id']}/transition", json={"status_key": st}, headers=repair["hdr"])
            assert tr.status_code == 200, tr.text
            assert tr.json()["current_status_key"] == st

        # 4. Cross-tenant isolation on new tables + PostgreSQL RLS
        assert client.get(f"/api/v1/resources", headers=parking["hdr"]).json()[0]["id"] == zone_id
        assert client.delete(f"/api/v1/resources/{room_id}", headers=parking["hdr"]).status_code == 404

        admin_db = SessionLocal()
        try:
            admin_db.execute(text("GRANT USAGE ON SCHEMA public TO queueflow_app"))
            admin_db.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO queueflow_app"))
            admin_db.commit()
        finally:
            admin_db.close()

        rls_eng = create_engine("postgresql+psycopg://queueflow_app:queueflow_app@127.0.0.1:54329/queueflow_test")
        try:
            with rls_eng.connect() as conn:
                assert conn.execute(text("SELECT count(*) FROM resources")).scalar_one() == 0
                conn.execute(text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": hotel["org_id"]})
                rows = conn.execute(text("SELECT code FROM resources")).all()
                assert [r[0] for r in rows] == ["RM-101"]
                conn.rollback()
        finally:
            rls_eng.dispose()
