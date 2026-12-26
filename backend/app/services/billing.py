import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import PlanLimitError
from app.models.base import SubscriptionPlan, SubscriptionStatus
from app.models.operations import Branch, StaffProfile
from app.models.platform import BillingInvoice, Subscription, UsageRecord


@dataclass(frozen=True)
class PlanLimits:
    code: SubscriptionPlan
    name: str
    max_branches: int | None  # None = unlimited / extended
    max_staff: int | None
    max_monthly_appointments: int | None
    analytics_advanced: bool
    public_displays: bool
    telegram_notifications: bool
    api_access: bool
    suggested_price_etb: Decimal
    suggested_price_usd: Decimal


PLAN_CATALOG: dict[SubscriptionPlan, PlanLimits] = {
    SubscriptionPlan.FREE: PlanLimits(
        code=SubscriptionPlan.FREE,
        name="Free",
        max_branches=1,
        max_staff=1,
        max_monthly_appointments=50,
        analytics_advanced=False,
        public_displays=False,
        telegram_notifications=False,
        api_access=False,
        suggested_price_etb=Decimal("0.00"),
        suggested_price_usd=Decimal("0.00"),
    ),
    SubscriptionPlan.STARTER: PlanLimits(
        code=SubscriptionPlan.STARTER,
        name="Starter",
        max_branches=1,
        max_staff=5,
        max_monthly_appointments=500,
        analytics_advanced=False,
        public_displays=False,
        telegram_notifications=False,
        api_access=False,
        suggested_price_etb=Decimal("1500.00"),
        suggested_price_usd=Decimal("19.00"),
    ),
    SubscriptionPlan.PRO: PlanLimits(
        code=SubscriptionPlan.PRO,
        name="Pro",
        max_branches=5,
        max_staff=25,
        max_monthly_appointments=5000,
        analytics_advanced=True,
        public_displays=True,
        telegram_notifications=True,
        api_access=False,
        suggested_price_etb=Decimal("4500.00"),
        suggested_price_usd=Decimal("49.00"),
    ),
    SubscriptionPlan.BUSINESS: PlanLimits(
        code=SubscriptionPlan.BUSINESS,
        name="Business",
        max_branches=None,
        max_staff=None,
        max_monthly_appointments=None,
        analytics_advanced=True,
        public_displays=True,
        telegram_notifications=True,
        api_access=True,
        suggested_price_etb=Decimal("12000.00"),
        suggested_price_usd=Decimal("129.00"),
    ),
}


class PaymentProvider(ABC):
    name: str = "none"

    @abstractmethod
    def create_checkout_session(
        self, *, organization_id: uuid.UUID, plan: SubscriptionPlan, amount: Decimal, currency: str
    ) -> dict:
        raise NotImplementedError


class UnconfiguredPaymentProvider(PaymentProvider):
    name = "none"

    def create_checkout_session(
        self, *, organization_id: uuid.UUID, plan: SubscriptionPlan, amount: Decimal, currency: str
    ) -> dict:
        return {
            "configured": False,
            "provider": self.name,
            "status": "REQUIRES_PROVIDER_CONFIGURATION",
            "message": (
                "No external payment provider is configured. "
                "Invoices remain PENDING until confirmed by a configured payment gateway or platform administrator."
            ),
        }


def get_payment_provider() -> PaymentProvider:
    return UnconfiguredPaymentProvider()


def current_period_key(now: datetime | None = None) -> str:
    dt = now or datetime.now(timezone.utc)
    return dt.strftime("%Y-%m")


def ensure_default_subscription(db: Session, organization_id: uuid.UUID, currency: str = "ETB") -> Subscription:
    sub = db.execute(
        select(Subscription).where(Subscription.organization_id == organization_id)
    ).scalar_one_or_none()
    if sub:
        return sub
    now = datetime.now(timezone.utc)
    sub = Subscription(
        organization_id=organization_id,
        plan=SubscriptionPlan.FREE.value,
        status=SubscriptionStatus.ACTIVE.value,
        currency=currency,
        monthly_price=Decimal("0.00"),
        current_period_start=now,
        current_period_end=now + timedelta(days=30),
        external_provider="none",
    )
    db.add(sub)
    db.flush()
    return sub


def get_plan_limits(subscription: Subscription) -> PlanLimits:
    try:
        plan_enum = SubscriptionPlan(subscription.plan)
    except ValueError:
        plan_enum = SubscriptionPlan.FREE
    return PLAN_CATALOG[plan_enum]


def check_subscription_active(subscription: Subscription) -> None:
    if subscription.status == SubscriptionStatus.SUSPENDED.value:
        raise PlanLimitError("Your subscription is suspended. Please contact billing support.", code="SUBSCRIPTION_SUSPENDED")
    if subscription.status == SubscriptionStatus.CANCELLED.value:
        raise PlanLimitError("Your subscription is cancelled.", code="SUBSCRIPTION_CANCELLED")


def enforce_branch_limit(db: Session, organization_id: uuid.UUID) -> None:
    sub = ensure_default_subscription(db, organization_id)
    check_subscription_active(sub)
    limits = get_plan_limits(sub)
    if limits.max_branches is None:
        return
    count = db.execute(
        select(func.count(Branch.id)).where(
            Branch.organization_id == organization_id,
            Branch.is_active.is_(True),
        )
    ).scalar_one()
    if count >= limits.max_branches:
        raise PlanLimitError(
            f"Your {limits.name} plan allows up to {limits.max_branches} active branch(es). Upgrade to add more.",
            details={"limit": limits.max_branches, "current": count, "plan": limits.code.value},
        )


def enforce_staff_limit(db: Session, organization_id: uuid.UUID) -> None:
    sub = ensure_default_subscription(db, organization_id)
    check_subscription_active(sub)
    limits = get_plan_limits(sub)
    if limits.max_staff is None:
        return
    count = db.execute(
        select(func.count(StaffProfile.id)).where(
            StaffProfile.organization_id == organization_id,
            StaffProfile.is_active.is_(True),
        )
    ).scalar_one()
    if count >= limits.max_staff:
        raise PlanLimitError(
            f"Your {limits.name} plan allows up to {limits.max_staff} active staff member(s). Upgrade to add more.",
            details={"limit": limits.max_staff, "current": count, "plan": limits.code.value},
        )


def enforce_and_increment_appointment_usage(db: Session, organization_id: uuid.UUID) -> UsageRecord:
    sub = ensure_default_subscription(db, organization_id)
    check_subscription_active(sub)
    limits = get_plan_limits(sub)
    period = current_period_key()
    usage = db.execute(
        select(UsageRecord)
        .where(
            UsageRecord.organization_id == organization_id,
            UsageRecord.metric == "appointments_monthly",
            UsageRecord.period_key == period,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if not usage:
        usage = UsageRecord(
            organization_id=organization_id,
            metric="appointments_monthly",
            period_key=period,
            count=0,
        )
        db.add(usage)
        db.flush()

    if limits.max_monthly_appointments is not None and usage.count >= limits.max_monthly_appointments:
        raise PlanLimitError(
            f"Monthly appointment limit ({limits.max_monthly_appointments}) reached on {limits.name} plan.",
            details={"limit": limits.max_monthly_appointments, "current": usage.count, "plan": limits.code.value},
        )
    usage.count += 1
    db.flush()
    return usage


def create_upgrade_invoice(
    db: Session, organization_id: uuid.UUID, target_plan: SubscriptionPlan, currency: str = "ETB"
) -> tuple[BillingInvoice, dict]:
    sub = ensure_default_subscription(db, organization_id, currency=currency)
    limits = PLAN_CATALOG[target_plan]
    amount = limits.suggested_price_etb if currency.upper() == "ETB" else limits.suggested_price_usd
    provider = get_payment_provider()
    inv_num = f"INV-{current_period_key().replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
    invoice = BillingInvoice(
        organization_id=organization_id,
        subscription_id=sub.id,
        invoice_number=inv_num,
        amount=amount,
        currency=currency.upper(),
        status="PENDING",
        provider=provider.name,
    )
    db.add(invoice)
    db.flush()
    checkout = provider.create_checkout_session(
        organization_id=organization_id,
        plan=target_plan,
        amount=amount,
        currency=currency.upper(),
    )
    return invoice, checkout
