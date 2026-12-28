"""Development-only demo seed script.

Run with:
    python -m app.core.seed
Never run in production without modifying credentials.
"""
import logging
import os
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.core.config import settings
from app.core.database import session_scope
from app.models.auth import BusinessSettings, Organization, OrganizationMember, User
from app.models.base import QueuePolicy, SubscriptionPlan, SubscriptionStatus, TicketSource
from app.models.operations import (
    Branch,
    Customer,
    Service,
    ServiceAssignment,
    ServiceCategory,
    ServiceCounter,
    StaffProfile,
    WorkingHours,
)
from app.models.platform import Subscription
from app.models.scheduling import DisplayToken, Queue
from app.security.crypto import hash_password
from app.security.platform_rbac import PlatformRoleName
from app.security.rbac import RoleName
from app.services.business_config import provision_organization_config
from app.services.platform_admin import assign_platform_role, ensure_platform_rbac_seeded
from app.services.queue_engine import issue_queue_ticket

logger = logging.getLogger(__name__)


def seed_demo() -> None:
    if settings.is_production:
        raise RuntimeError("Refusing to run demo seed in production environment.")

    demo_password = os.environ.get("SEED_DEMO_PASSWORD", "QueueFlow!Demo2026")
    with session_scope() as db:
        existing_org = db.execute(
            select(Organization).where(Organization.slug == "addis-care-clinic")
        ).scalar_one_or_none()
        if existing_org:
            print("Demo organization 'addis-care-clinic' already exists. Skipping.")
            return

        owner = User(
            email="owner@addiscare.example",
            full_name="Dr. Selamawit Bekele",
            phone="+251911223344",
            password_hash=hash_password(demo_password),
            preferred_language="en",
            is_active=True,
            is_email_verified=True,
            is_platform_admin=True,
        )
        reception = User(
            email="reception@addiscare.example",
            full_name="Yonas Tadesse",
            phone="+251911223355",
            password_hash=hash_password(demo_password),
            preferred_language="am",
            is_active=True,
            is_email_verified=True,
        )
        db.add_all([owner, reception])
        db.flush()
        ensure_platform_rbac_seeded(db)
        assign_platform_role(db, user=owner, role_name=PlatformRoleName.PLATFORM_SUPER_ADMIN)

        org = Organization(
            name="Addis Care Clinic & Service Center",
            slug="addis-care-clinic",
            industry="healthcare",
            business_type_slug="medical_clinic",
            description="Modern outpatient appointments and smart waiting-room queue management in Addis Ababa.",
            default_timezone="Africa/Addis_Ababa",
            default_currency="ETB",
            default_language="en",
            contact_email="hello@addiscare.example",
            contact_phone="+251115550100",
        )
        db.add(org)
        db.flush()
        provision_organization_config(db, org, "medical_clinic")

        db.add(BusinessSettings(organization_id=org.id, booking_notice_minutes=30, slot_interval_minutes=30))
        db.add(OrganizationMember(organization_id=org.id, user_id=owner.id, role=RoleName.OWNER.value))
        db.add(OrganizationMember(organization_id=org.id, user_id=reception.id, role=RoleName.RECEPTIONIST.value))

        now = datetime.now(timezone.utc)
        db.add(
            Subscription(
                organization_id=org.id,
                plan=SubscriptionPlan.PRO.value,
                status=SubscriptionStatus.ACTIVE.value,
                currency="ETB",
                monthly_price=Decimal("4500.00"),
                current_period_start=now,
                current_period_end=now + timedelta(days=30),
                external_provider="none",
            )
        )

        bole = Branch(
            organization_id=org.id,
            name="Bole Main Branch",
            slug="bole-main",
            address="Bole Road, Near Edna Mall",
            city="Addis Ababa",
            country="Ethiopia",
            phone="+251115550101",
            timezone="Africa/Addis_Ababa",
            is_default=True,
        )
        piassa = Branch(
            organization_id=org.id,
            name="Piassa Branch",
            slug="piassa",
            address="Churchill Avenue",
            city="Addis Ababa",
            country="Ethiopia",
            phone="+251115550102",
            timezone="Africa/Addis_Ababa",
        )
        db.add_all([bole, piassa])
        db.flush()

        for br in (bole, piassa):
            for dow in range(6):
                db.add(
                    WorkingHours(
                        organization_id=org.id,
                        branch_id=br.id,
                        day_of_week=dow,
                        start_time=time(8, 30),
                        end_time=time(17, 30),
                        is_closed=False,
                    )
                )

        cat = ServiceCategory(organization_id=org.id, name="General Services", sort_order=1)
        db.add(cat)
        db.flush()

        s_consult = Service(
            organization_id=org.id,
            branch_id=bole.id,
            category_id=cat.id,
            name="General Consultation",
            name_am="አጠቃላይ ምክክር",
            description="Standard 30-minute consultation session.",
            duration_minutes=30,
            buffer_minutes=5,
            price=Decimal("450.00"),
            currency="ETB",
            ticket_prefix="A",
            color="#2563eb",
        )
        s_followup = Service(
            organization_id=org.id,
            branch_id=bole.id,
            category_id=cat.id,
            name="Quick Follow-Up",
            name_am="ፈጣን ክትትል",
            description="Brief 15-minute follow-up check.",
            duration_minutes=15,
            buffer_minutes=5,
            price=Decimal("250.00"),
            currency="ETB",
            ticket_prefix="B",
            color="#059669",
        )
        db.add_all([s_consult, s_followup])
        db.flush()

        st1 = StaffProfile(
            organization_id=org.id,
            user_id=owner.id,
            branch_id=bole.id,
            display_name="Dr. Selamawit Bekele",
            title="Senior Consultant",
            is_available_now=True,
        )
        st2 = StaffProfile(
            organization_id=org.id,
            branch_id=bole.id,
            display_name="Dawit Alemayehu",
            title="Service Specialist",
            is_available_now=True,
        )
        db.add_all([st1, st2])
        db.flush()

        for svc in (s_consult, s_followup):
            for st in (st1, st2):
                db.add(ServiceAssignment(organization_id=org.id, service_id=svc.id, staff_id=st.id))

        c1 = ServiceCounter(organization_id=org.id, branch_id=bole.id, label="Counter 1", current_staff_id=st1.id)
        c2 = ServiceCounter(organization_id=org.id, branch_id=bole.id, label="Counter 2", current_staff_id=st2.id)
        db.add_all([c1, c2])
        db.flush()

        queue = Queue(
            organization_id=org.id,
            branch_id=bole.id,
            name="Main Reception",
            slug="main-reception",
            ticket_prefix="A",
            policy=QueuePolicy.APPOINTMENT_PRIORITY.value,
            max_capacity=200,
        )
        db.add(queue)
        db.flush()

        display = DisplayToken(
            organization_id=org.id,
            branch_id=bole.id,
            queue_id=queue.id,
            name="Waiting Room TV 1",
            token="demo-bole-display-token-2026",
            is_active=True,
        )
        db.add(display)

        cust1 = Customer(
            organization_id=org.id,
            full_name="Abebe Kebede",
            phone="+251911000001",
            email="abebe@example.com",
            preferred_language="am",
        )
        cust2 = Customer(
            organization_id=org.id,
            full_name="Marta Tesfaye",
            phone="+251911000002",
            email="marta@example.com",
            preferred_language="en",
        )
        db.add_all([cust1, cust2])
        db.flush()

        issue_queue_ticket(db, queue=queue, service=s_consult, customer_id=cust1.id, source=TicketSource.WALK_IN)
        issue_queue_ticket(db, queue=queue, service=s_followup, customer_id=cust2.id, source=TicketSource.WALK_IN)

        print("Seeded QueueFlow demo organization: addis-care-clinic")
        print("  Owner login:        owner@addiscare.example")
        print("  Receptionist login: reception@addiscare.example")
        print("  Display token:      demo-bole-display-token-2026")


if __name__ == "__main__":
    seed_demo()
