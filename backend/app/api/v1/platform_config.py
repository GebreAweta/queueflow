"""Multi-industry configuration, resource, reservation, workflow, and public page builder APIs."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_auth_context, get_client_ip, require_permission, require_platform_admin
from app.core.business_types import ALL_MODULES, ALLOWED_BLOCK_TYPES, THEME_PRESETS
from app.core.database import get_db
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.rate_limit import limiter
from app.core.config import settings
from app.core.utils import slugify
from app.models.auth import Organization, User
from app.models.base import TicketSource
from app.models.industry import (
    BusinessConfiguration,
    BusinessModule,
    BusinessPageConfiguration,
    BusinessTheme,
    BusinessType,
    CustomFieldDefinition,
    CustomRole,
    CustomTerminology,
    Reservation,
    Resource,
    ResourceType,
    ServiceWorkflow,
    WorkflowRecord,
    WorkflowStatus,
)
from app.models.operations import Branch, Service, StaffProfile, WorkingHours
from app.models.scheduling import Queue
from app.security.rbac import Permission
from app.services.audit import record_audit_log
from app.services.business_config import (
    build_config_bundle,
    ensure_builtin_business_types,
    get_business_type_by_slug,
    preview_business_type_change,
    provision_organization_config,
    sanitize_url,
    validate_hex_color,
    validate_page_blocks,
)
from app.services.platform_admin import enforce_org_not_suspended
from app.services.queue_engine import estimate_wait_minutes, get_ordered_waiting_tickets, issue_queue_ticket
from app.services.resources import (
    create_reservation,
    create_workflow_record,
    get_reservation_utilization,
    transition_reservation_status,
    transition_workflow_record,
)
from app.services.scheduling import find_or_create_customer

router = APIRouter(tags=["multi-industry"])


# --- Schemas ---
class CustomBusinessTypeCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    name_am: str | None = Field(default=None, max_length=160)
    description: str = Field(default="", max_length=500)
    icon: str = Field(default="SlidersHorizontal", max_length=64)
    category: str = Field(default="Custom", max_length=80)
    default_modules: list[str] = Field(default_factory=lambda: ["appointments", "queue", "customers", "services", "staff", "public_page", "notifications", "analytics", "billing"])
    terminology_en: dict[str, str] = Field(default_factory=dict)
    service_categories: list[str] = Field(default_factory=list)


class ChangeBusinessTypeRequest(BaseModel):
    business_type_slug: str = Field(min_length=2, max_length=80)
    confirmed: bool = False


class ModuleToggleRequest(BaseModel):
    is_enabled: bool
    settings: dict = Field(default_factory=dict)


class TerminologyUpdateRequest(BaseModel):
    language: str = Field(default="en", pattern="^(en|am)$")
    terms: dict[str, str]


class CustomFieldCreate(BaseModel):
    entity_type: str = Field(pattern="^(customer|appointment|reservation|job|resource)$")
    field_key: str = Field(min_length=2, max_length=64, pattern="^[a-z0-9_]+$")
    label: str = Field(min_length=2, max_length=160)
    field_type: str = Field(default="text", pattern="^(text|number|select|checkbox|date)$")
    options: list[str] = Field(default_factory=list)
    is_required: bool = False


class ThemeUpdateRequest(BaseModel):
    preset: str = Field(default="ocean", max_length=40)
    primary_color: str = "#2563eb"
    accent_color: str = "#059669"
    background_style: str = Field(default="clean", pattern="^(clean|warm|slate)$")
    logo_url: str | None = None
    cover_image_url: str | None = None
    map_url: str | None = None


class PageDraftUpdate(BaseModel):
    draft_blocks: list[dict]
    seo_title: str = Field(default="", max_length=160)
    seo_description: str = Field(default="", max_length=320)
    booking_instructions: str = Field(default="", max_length=1000)


class CustomRoleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=255)
    permissions: list[str]


class ResourceTypeCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    capacity_mode: str = Field(default="EXCLUSIVE", pattern="^(EXCLUSIVE|CAPACITY)$")
    default_capacity: int = Field(default=1, ge=1, le=5000)


class ResourceCreate(BaseModel):
    branch_id: uuid.UUID | None = None
    resource_type_id: uuid.UUID
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    capacity: int = Field(default=1, ge=1, le=5000)
    rate_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    currency: str = Field(default="ETB", max_length=8)
    attributes: dict = Field(default_factory=dict)


class ResourceUpdate(BaseModel):
    name: str | None = None
    capacity: int | None = Field(default=None, ge=1, le=5000)
    rate_amount: Decimal | None = Field(default=None, ge=0)
    status: str | None = Field(default=None, pattern="^(AVAILABLE|OCCUPIED|MAINTENANCE|HOUSEKEEPING|RESERVED)$")
    is_active: bool | None = None
    attributes: dict | None = None


class ReservationCreate(BaseModel):
    resource_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    customer_phone: str | None = None
    start_time: datetime
    end_time: datetime
    party_size: int = Field(default=1, ge=1, le=500)
    vehicle_plate: str | None = Field(default=None, max_length=32)
    notes: str = Field(default="", max_length=1000)
    custom_data: dict = Field(default_factory=dict)


class ReservationStatusUpdate(BaseModel):
    status: str


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    entity_type: str = Field(default="job", max_length=40)
    statuses: list[dict] = Field(default_factory=list)


class WorkflowRecordCreate(BaseModel):
    workflow_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    customer_phone: str | None = None
    assigned_staff_id: uuid.UUID | None = None
    resource_id: uuid.UUID | None = None
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=2000)
    estimated_cost: Decimal = Field(default=Decimal("0.00"), ge=0)
    currency: str = Field(default="ETB", max_length=8)
    estimated_completion_at: datetime | None = None
    custom_data: dict = Field(default_factory=dict)


class WorkflowTransitionRequest(BaseModel):
    status_key: str


class PublicReservationRequest(BaseModel):
    resource_id: uuid.UUID
    start_time: datetime
    end_time: datetime
    party_size: int = Field(default=1, ge=1, le=500)
    vehicle_plate: str | None = Field(default=None, max_length=32)
    customer_name: str = Field(min_length=2, max_length=200)
    customer_phone: str = Field(min_length=5, max_length=40)
    customer_email: EmailStr | None = None
    notes: str = Field(default="", max_length=500)


class PublicQueueTicketRequest(BaseModel):
    queue_id: uuid.UUID
    service_id: uuid.UUID
    customer_name: str = Field(default="Walk-in Guest", max_length=200)
    customer_phone: str | None = Field(default=None, max_length=40)


def _bt_dict(bt: BusinessType) -> dict:
    return {
        "id": str(bt.id),
        "slug": bt.slug,
        "name": bt.name,
        "name_am": bt.name_am,
        "description": bt.description,
        "icon": bt.icon,
        "category": bt.category,
        "is_builtin": bt.is_builtin,
        "default_modules": (bt.default_config or {}).get("default_modules", []),
        "terminology": (bt.default_config or {}).get("terminology", {}),
        "safety_notice": (bt.default_config or {}).get("safety_notice", ""),
    }


# --- Business Types ---
@router.get("/business-types")
def list_business_types(
    search: str | None = None,
    category: str | None = None,
    db: Session = Depends(get_db),
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
) -> list[dict]:
    ensure_builtin_business_types(db)
    db.commit()
    q = select(BusinessType).where(BusinessType.is_active.is_(True), BusinessType.organization_id.is_(None))
    if category:
        q = q.where(BusinessType.category == category)
    if search:
        pat = f"%{search.strip()}%"
        q = q.where(or_(BusinessType.name.ilike(pat), BusinessType.description.ilike(pat), BusinessType.category.ilike(pat)))
    items = db.execute(q.order_by(BusinessType.category.asc(), BusinessType.name.asc())).scalars().all()
    return [_bt_dict(bt) for bt in items]


@router.get("/business-types/available")
def list_org_available_business_types(
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    ensure_builtin_business_types(db)
    items = db.execute(
        select(BusinessType)
        .where(
            BusinessType.is_active.is_(True),
            or_(BusinessType.organization_id.is_(None), BusinessType.organization_id == ctx.org_id),
        )
        .order_by(BusinessType.is_builtin.desc(), BusinessType.name.asc())
    ).scalars().all()
    return [_bt_dict(bt) for bt in items]


@router.post("/business-types/custom", status_code=201)
def create_custom_business_type(
    request: Request,
    payload: CustomBusinessTypeCreate,
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    valid_modules = [m for m in payload.default_modules if m in ALL_MODULES]
    slug = f"custom-{slugify(payload.name)}"
    exists = db.execute(
        select(BusinessType.id).where(BusinessType.organization_id == ctx.org_id, BusinessType.slug == slug)
    ).scalar_one_or_none()
    if exists:
        raise ConflictError("A custom business type with this name already exists.")
    bt = BusinessType(
        organization_id=ctx.org_id,
        slug=slug,
        name=payload.name.strip(),
        name_am=payload.name_am,
        description=payload.description,
        icon=payload.icon,
        category=payload.category,
        is_builtin=False,
        default_config={
            "slug": slug,
            "name": payload.name.strip(),
            "description": payload.description,
            "default_modules": valid_modules,
            "terminology": {"en": payload.terminology_en, "am": {}},
            "default_service_categories": payload.service_categories,
            "default_resource_types": [{"name": "Resource", "key": "general_resource", "capacity_mode": "EXCLUSIVE"}],
        },
    )
    db.add(bt)
    record_audit_log(
        db, organization_id=ctx.org_id, actor_id=ctx.user.id, action="CUSTOM_BUSINESS_TYPE_CREATED",
        resource_type="business_type", ip_address=get_client_ip(request), details={"slug": slug},
    )
    db.commit()
    db.refresh(bt)
    return _bt_dict(bt)


@router.post("/admin/business-types", status_code=201)
def admin_create_global_business_type(
    payload: CustomBusinessTypeCreate,
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    slug = slugify(payload.name).replace("-", "_")
    if db.execute(select(BusinessType.id).where(BusinessType.organization_id.is_(None), BusinessType.slug == slug)).scalar_one_or_none():
        raise ConflictError("Global business type slug already exists.")
    bt = BusinessType(
        organization_id=None,
        slug=slug,
        name=payload.name.strip(),
        name_am=payload.name_am,
        description=payload.description,
        icon=payload.icon,
        category=payload.category,
        is_builtin=True,
        default_config={"slug": slug, "name": payload.name.strip(), "default_modules": [m for m in payload.default_modules if m in ALL_MODULES], "terminology": {"en": payload.terminology_en, "am": {}}},
    )
    db.add(bt)
    db.commit()
    db.refresh(bt)
    return _bt_dict(bt)


# --- Tenant Configuration Bundle ---
@router.get("/config/current")
def get_current_config(
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_READ)),
    db: Session = Depends(get_db),
) -> dict:
    return build_config_bundle(db, ctx.organization)


@router.post("/config/change-business-type/preview")
def preview_change_business_type(
    payload: ChangeBusinessTypeRequest,
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    return preview_business_type_change(db, ctx.organization, payload.business_type_slug)


@router.post("/config/change-business-type")
def apply_change_business_type(
    request: Request,
    payload: ChangeBusinessTypeRequest,
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    if not payload.confirmed:
        raise ValidationError("Changing business type requires explicit confirmation.", code="CONFIRMATION_REQUIRED")
    bt = get_business_type_by_slug(db, payload.business_type_slug, ctx.org_id)
    if not bt:
        raise NotFoundError("Business type not found.")
    old_slug = ctx.organization.business_type_slug
    provision_organization_config(db, ctx.organization, bt.slug, force_overwrite=True)
    record_audit_log(
        db, organization_id=ctx.org_id, actor_id=ctx.user.id, action="BUSINESS_TYPE_CHANGED",
        resource_type="business_configuration", ip_address=get_client_ip(request),
        details={"from": old_slug, "to": bt.slug},
    )
    db.commit()
    return build_config_bundle(db, ctx.organization)


@router.get("/config/modules")
def list_modules(
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_READ)),
    db: Session = Depends(get_db),
) -> dict:
    bundle = build_config_bundle(db, ctx.organization)
    return {"modules": bundle["modules"], "catalog": ALL_MODULES}


@router.put("/config/modules/{module_key}")
def toggle_module(
    request: Request,
    module_key: str,
    payload: ModuleToggleRequest,
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    if module_key not in ALL_MODULES:
        raise ValidationError(f"Unknown module: {module_key}")
    mod = db.execute(
        select(BusinessModule).where(
            BusinessModule.organization_id == ctx.org_id,
            BusinessModule.module_key == module_key,
        )
    ).scalar_one_or_none()
    if mod:
        mod.is_enabled = payload.is_enabled
        mod.settings = payload.settings or mod.settings
    else:
        db.add(BusinessModule(organization_id=ctx.org_id, module_key=module_key, is_enabled=payload.is_enabled, settings=payload.settings))
    record_audit_log(
        db, organization_id=ctx.org_id, actor_id=ctx.user.id, action="MODULE_TOGGLED",
        resource_type="business_module", resource_id=module_key, ip_address=get_client_ip(request),
        details={"is_enabled": payload.is_enabled},
    )
    db.commit()
    return {"module_key": module_key, "is_enabled": payload.is_enabled}


@router.put("/config/terminology")
def update_terminology(
    payload: TerminologyUpdateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    for key, label in payload.terms.items():
        clean_key = key.strip().lower()[:64]
        clean_label = str(label).strip()[:120]
        if not clean_key or not clean_label:
            continue
        existing = db.execute(
            select(CustomTerminology).where(
                CustomTerminology.organization_id == ctx.org_id,
                CustomTerminology.language == payload.language,
                CustomTerminology.term_key == clean_key,
            )
        ).scalar_one_or_none()
        if existing:
            existing.label = clean_label
        else:
            db.add(CustomTerminology(organization_id=ctx.org_id, language=payload.language, term_key=clean_key, label=clean_label))
    db.commit()
    return {"message": "Terminology updated."}


@router.get("/config/custom-fields")
def list_custom_fields(
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    items = db.execute(
        select(CustomFieldDefinition).where(CustomFieldDefinition.organization_id == ctx.org_id).order_by(CustomFieldDefinition.sort_order.asc())
    ).scalars().all()
    return [
        {"id": str(f.id), "entity_type": f.entity_type, "field_key": f.field_key, "label": f.label, "field_type": f.field_type, "options": f.options, "is_required": f.is_required}
        for f in items
    ]


@router.post("/config/custom-fields", status_code=201)
def create_custom_field(
    payload: CustomFieldCreate,
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    dup = db.execute(
        select(CustomFieldDefinition.id).where(
            CustomFieldDefinition.organization_id == ctx.org_id,
            CustomFieldDefinition.entity_type == payload.entity_type,
            CustomFieldDefinition.field_key == payload.field_key,
        )
    ).scalar_one_or_none()
    if dup:
        raise ConflictError("Field key already exists for this entity.")
    cf = CustomFieldDefinition(organization_id=ctx.org_id, **payload.model_dump())
    db.add(cf)
    db.commit()
    db.refresh(cf)
    return {"id": str(cf.id), "field_key": cf.field_key, "label": cf.label}


@router.delete("/config/custom-fields/{field_id}")
def delete_custom_field(
    field_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    cf = db.execute(
        select(CustomFieldDefinition).where(CustomFieldDefinition.id == field_id, CustomFieldDefinition.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not cf:
        raise NotFoundError("Custom field not found.")
    db.delete(cf)
    db.commit()
    return {"message": "Custom field removed."}


# --- Branding & Theme ---
@router.get("/config/theme")
def get_theme(
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_READ)),
    db: Session = Depends(get_db),
) -> dict:
    bundle = build_config_bundle(db, ctx.organization)
    return {"theme": bundle["theme"], "presets": THEME_PRESETS}


@router.put("/config/theme")
def update_theme(
    payload: ThemeUpdateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.PAGE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    primary = validate_hex_color(payload.primary_color)
    accent = validate_hex_color(payload.accent_color)
    logo = sanitize_url(payload.logo_url)
    cover = sanitize_url(payload.cover_image_url)
    map_url = sanitize_url(payload.map_url)
    theme = db.execute(select(BusinessTheme).where(BusinessTheme.organization_id == ctx.org_id)).scalar_one_or_none()
    if not theme:
        theme = BusinessTheme(organization_id=ctx.org_id)
        db.add(theme)
    theme.preset = payload.preset
    theme.primary_color = primary
    theme.accent_color = accent
    theme.background_style = payload.background_style
    theme.logo_url = logo
    theme.cover_image_url = cover
    theme.map_url = map_url
    db.commit()
    return {"preset": theme.preset, "primary_color": primary, "accent_color": accent, "logo_url": logo, "cover_image_url": cover, "map_url": map_url}


# --- Public Page Builder ---
@router.get("/config/page")
def get_page_config(
    ctx: AuthContext = Depends(require_permission(Permission.CONFIG_READ)),
    db: Session = Depends(get_db),
) -> dict:
    page_cfg = db.execute(
        select(BusinessPageConfiguration).where(BusinessPageConfiguration.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not page_cfg:
        provision_organization_config(db, ctx.organization, ctx.organization.business_type_slug or "other_custom")
        db.commit()
        page_cfg = db.execute(
            select(BusinessPageConfiguration).where(BusinessPageConfiguration.organization_id == ctx.org_id)
        ).scalar_one()
    return {
        "draft_blocks": page_cfg.draft_blocks,
        "published_blocks": page_cfg.published_blocks,
        "seo_title": page_cfg.seo_title,
        "seo_description": page_cfg.seo_description,
        "booking_instructions": page_cfg.booking_instructions,
        "is_published": page_cfg.is_published,
        "published_at": page_cfg.published_at.isoformat() if page_cfg.published_at else None,
        "allowed_block_types": sorted(ALLOWED_BLOCK_TYPES),
        "public_url": f"/business/{ctx.organization.slug}",
    }


@router.put("/config/page")
def save_page_draft(
    payload: PageDraftUpdate,
    ctx: AuthContext = Depends(require_permission(Permission.PAGE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    blocks = validate_page_blocks(payload.draft_blocks)
    page_cfg = db.execute(
        select(BusinessPageConfiguration).where(BusinessPageConfiguration.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not page_cfg:
        page_cfg = BusinessPageConfiguration(organization_id=ctx.org_id)
        db.add(page_cfg)
    page_cfg.draft_blocks = blocks
    page_cfg.seo_title = payload.seo_title
    page_cfg.seo_description = payload.seo_description
    page_cfg.booking_instructions = payload.booking_instructions
    db.commit()
    return {"message": "Draft saved.", "draft_blocks": blocks}


@router.post("/config/page/publish")
def publish_page(
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.PAGE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    page_cfg = db.execute(
        select(BusinessPageConfiguration).where(BusinessPageConfiguration.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if not page_cfg:
        raise NotFoundError("Page configuration not found.")
    page_cfg.published_blocks = validate_page_blocks(page_cfg.draft_blocks)
    page_cfg.is_published = True
    page_cfg.published_at = datetime.now(timezone.utc)
    record_audit_log(
        db, organization_id=ctx.org_id, actor_id=ctx.user.id, action="PUBLIC_PAGE_PUBLISHED",
        resource_type="business_page", ip_address=get_client_ip(request),
    )
    db.commit()
    return {"message": "Public page published.", "published_at": page_cfg.published_at.isoformat()}


@router.post("/config/page/reset")
def reset_page_default(
    ctx: AuthContext = Depends(require_permission(Permission.PAGE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    bt = get_business_type_by_slug(db, ctx.organization.business_type_slug or "other_custom", ctx.org_id)
    blocks = validate_page_blocks((bt.default_config if bt else {}).get("default_page_blocks", []))
    page_cfg = db.execute(
        select(BusinessPageConfiguration).where(BusinessPageConfiguration.organization_id == ctx.org_id)
    ).scalar_one_or_none()
    if page_cfg:
        page_cfg.draft_blocks = blocks
        db.commit()
    return {"message": "Draft restored to industry default.", "draft_blocks": blocks}


# --- Custom Roles (strictly approved Permission codes) ---
@router.get("/config/custom-roles")
def list_custom_roles(
    ctx: AuthContext = Depends(require_permission(Permission.TEAM_READ)),
    db: Session = Depends(get_db),
) -> dict:
    roles = db.execute(select(CustomRole).where(CustomRole.organization_id == ctx.org_id)).scalars().all()
    return {
        "roles": [{"id": str(r.id), "name": r.name, "description": r.description, "permissions": r.permissions} for r in roles],
        "approved_permissions": sorted(p.value for p in Permission),
    }


@router.post("/config/custom-roles", status_code=201)
def create_custom_role(
    request: Request,
    payload: CustomRoleCreate,
    ctx: AuthContext = Depends(require_permission(Permission.TEAM_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    approved = {p.value for p in Permission}
    invalid = [p for p in payload.permissions if p not in approved]
    if invalid:
        raise ValidationError(f"Unapproved permissions: {', '.join(invalid)}")
    role = CustomRole(organization_id=ctx.org_id, name=payload.name.strip(), description=payload.description, permissions=sorted(set(payload.permissions)))
    db.add(role)
    record_audit_log(
        db, organization_id=ctx.org_id, actor_id=ctx.user.id, action="CUSTOM_ROLE_CREATED",
        resource_type="custom_role", ip_address=get_client_ip(request), details={"name": payload.name},
    )
    db.commit()
    db.refresh(role)
    return {"id": str(role.id), "name": role.name, "permissions": role.permissions}


@router.delete("/config/custom-roles/{role_id}")
def delete_custom_role(
    role_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.TEAM_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    role = db.execute(select(CustomRole).where(CustomRole.id == role_id, CustomRole.organization_id == ctx.org_id)).scalar_one_or_none()
    if not role:
        raise NotFoundError("Custom role not found.")
    db.delete(role)
    db.commit()
    return {"message": "Custom role removed."}


# --- Resources & Reservations ---
@router.get("/resource-types")
def list_resource_types(
    ctx: AuthContext = Depends(require_permission(Permission.RESOURCE_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    items = db.execute(select(ResourceType).where(ResourceType.organization_id == ctx.org_id).order_by(ResourceType.name.asc())).scalars().all()
    return [{"id": str(r.id), "key": r.key, "name": r.name, "capacity_mode": r.capacity_mode, "default_capacity": r.default_capacity} for r in items]


@router.post("/resource-types", status_code=201)
def create_resource_type(
    payload: ResourceTypeCreate,
    ctx: AuthContext = Depends(require_permission(Permission.RESOURCE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    key = slugify(payload.name).replace("-", "_")
    rt = ResourceType(organization_id=ctx.org_id, key=key, name=payload.name.strip(), capacity_mode=payload.capacity_mode, default_capacity=payload.default_capacity)
    db.add(rt)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ConflictError("Resource type already exists.") from exc
    db.refresh(rt)
    return {"id": str(rt.id), "key": rt.key, "name": rt.name, "capacity_mode": rt.capacity_mode}


@router.get("/resources")
def list_resources(
    resource_type_id: uuid.UUID | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.RESOURCE_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = select(Resource).where(Resource.organization_id == ctx.org_id)
    if resource_type_id:
        q = q.where(Resource.resource_type_id == resource_type_id)
    items = db.execute(q.order_by(Resource.code.asc())).scalars().all()
    rtypes = {rt.id: rt for rt in db.execute(select(ResourceType).where(ResourceType.organization_id == ctx.org_id)).scalars().all()}
    return [
        {
            "id": str(r.id),
            "branch_id": str(r.branch_id) if r.branch_id else None,
            "resource_type_id": str(r.resource_type_id),
            "resource_type_name": rtypes[r.resource_type_id].name if r.resource_type_id in rtypes else "",
            "capacity_mode": rtypes[r.resource_type_id].capacity_mode if r.resource_type_id in rtypes else "EXCLUSIVE",
            "code": r.code,
            "name": r.name,
            "capacity": r.capacity,
            "rate_amount": str(r.rate_amount),
            "currency": r.currency,
            "status": r.status,
            "is_active": r.is_active,
            "attributes": r.attributes,
        }
        for r in items
    ]


@router.post("/resources", status_code=201)
def create_resource(
    payload: ResourceCreate,
    ctx: AuthContext = Depends(require_permission(Permission.RESOURCE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    rt = db.execute(select(ResourceType).where(ResourceType.id == payload.resource_type_id, ResourceType.organization_id == ctx.org_id)).scalar_one_or_none()
    if not rt:
        raise NotFoundError("Resource type not found.")
    if payload.branch_id:
        b = db.execute(select(Branch.id).where(Branch.id == payload.branch_id, Branch.organization_id == ctx.org_id)).scalar_one_or_none()
        if not b:
            raise NotFoundError("Branch not found in this organization.")
    r = Resource(organization_id=ctx.org_id, **payload.model_dump())
    db.add(r)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ConflictError("Resource code already exists.") from exc
    db.refresh(r)
    return {"id": str(r.id), "code": r.code, "name": r.name, "status": r.status}


@router.patch("/resources/{resource_id}")
def update_resource(
    resource_id: uuid.UUID,
    payload: ResourceUpdate,
    ctx: AuthContext = Depends(require_permission(Permission.RESOURCE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    r = db.execute(select(Resource).where(Resource.id == resource_id, Resource.organization_id == ctx.org_id)).scalar_one_or_none()
    if not r:
        raise NotFoundError("Resource not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(r, k, v)
    db.commit()
    return {"id": str(r.id), "status": r.status, "is_active": r.is_active}


@router.delete("/resources/{resource_id}")
def delete_resource(
    resource_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission(Permission.RESOURCE_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    r = db.execute(select(Resource).where(Resource.id == resource_id, Resource.organization_id == ctx.org_id)).scalar_one_or_none()
    if not r:
        raise NotFoundError("Resource not found.")
    db.delete(r)
    db.commit()
    return {"message": "Resource deleted."}


@router.get("/reservations")
def list_reservations(
    status: str | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.RESERVATION_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = select(Reservation).where(Reservation.organization_id == ctx.org_id)
    if status:
        q = q.where(Reservation.status == status.upper())
    rows = db.execute(q.order_by(Reservation.start_time.desc()).limit(100)).scalars().all()
    resources = {r.id: r.name for r in db.execute(select(Resource).where(Resource.organization_id == ctx.org_id)).scalars().all()}
    return [
        {
            "id": str(res.id),
            "reference_code": res.reference_code,
            "resource_id": str(res.resource_id),
            "resource_name": resources.get(res.resource_id, ""),
            "start_time": res.start_time.isoformat(),
            "end_time": res.end_time.isoformat(),
            "party_size": res.party_size,
            "vehicle_plate": res.vehicle_plate,
            "status": res.status,
            "total_price": str(res.total_price),
            "currency": res.currency,
            "notes": res.notes,
        }
        for res in rows
    ]


@router.post("/reservations", status_code=201)
def create_staff_reservation(
    payload: ReservationCreate,
    ctx: AuthContext = Depends(require_permission(Permission.RESERVATION_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    if ctx.organization:
        enforce_org_not_suspended(ctx.organization, "disable_reservations")
    customer_id = payload.customer_id
    if not customer_id and payload.customer_name:
        cust = find_or_create_customer(db, organization_id=ctx.org_id, full_name=payload.customer_name, phone=payload.customer_phone, email=None)
        customer_id = cust.id
    res = create_reservation(
        db,
        organization_id=ctx.org_id,
        resource_id=payload.resource_id,
        branch_id=payload.branch_id,
        customer_id=customer_id,
        start_time=payload.start_time,
        end_time=payload.end_time,
        party_size=payload.party_size,
        vehicle_plate=payload.vehicle_plate,
        notes=payload.notes,
        custom_data=payload.custom_data,
        created_by_id=ctx.user.id,
    )
    db.commit()
    return {"id": str(res.id), "reference_code": res.reference_code, "status": res.status, "total_price": str(res.total_price), "currency": res.currency}


@router.post("/reservations/{reservation_id}/status")
def update_reservation_status(
    reservation_id: uuid.UUID,
    payload: ReservationStatusUpdate,
    ctx: AuthContext = Depends(require_permission(Permission.RESERVATION_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    res = db.execute(select(Reservation).where(Reservation.id == reservation_id, Reservation.organization_id == ctx.org_id)).scalar_one_or_none()
    if not res:
        raise NotFoundError("Reservation not found.")
    transition_reservation_status(db, res, payload.status)
    db.commit()
    return {"id": str(res.id), "status": res.status}


@router.get("/reservations/analytics")
def reservation_analytics(
    ctx: AuthContext = Depends(require_permission(Permission.RESERVATION_READ)),
    db: Session = Depends(get_db),
) -> dict:
    return get_reservation_utilization(db, ctx.org_id)


# --- Operational Workflows & Job Tickets ---
@router.get("/workflows")
def list_workflows(
    ctx: AuthContext = Depends(require_permission(Permission.WORKFLOW_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    wfs = db.execute(select(ServiceWorkflow).where(ServiceWorkflow.organization_id == ctx.org_id)).scalars().all()
    out = []
    for wf in wfs:
        statuses = db.execute(select(WorkflowStatus).where(WorkflowStatus.workflow_id == wf.id).order_by(WorkflowStatus.sort_order.asc())).scalars().all()
        out.append({
            "id": str(wf.id),
            "name": wf.name,
            "entity_type": wf.entity_type,
            "is_default": wf.is_default,
            "statuses": [{"id": str(s.id), "key": s.key, "label": s.label, "color": s.color, "is_initial": s.is_initial, "is_terminal": s.is_terminal} for s in statuses],
        })
    return out


@router.post("/workflows", status_code=201)
def create_workflow(
    payload: WorkflowCreate,
    ctx: AuthContext = Depends(require_permission(Permission.WORKFLOW_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    wf = ServiceWorkflow(organization_id=ctx.org_id, name=payload.name.strip(), entity_type=payload.entity_type)
    db.add(wf)
    db.flush()
    for idx, st in enumerate(payload.statuses or [{"key": "received", "label": "Received", "is_initial": True}, {"key": "in_progress", "label": "In Progress"}, {"key": "completed", "label": "Completed", "is_terminal": True}]):
        db.add(WorkflowStatus(organization_id=ctx.org_id, workflow_id=wf.id, key=slugify(st.get("key") or st["label"]).replace("-", "_"), label=st["label"], color=st.get("color", "#2563eb"), sort_order=idx, is_initial=bool(st.get("is_initial", idx == 0)), is_terminal=bool(st.get("is_terminal", False))))
    db.commit()
    return {"id": str(wf.id), "name": wf.name}


@router.get("/workflow-records")
def list_workflow_records(
    workflow_id: uuid.UUID | None = None,
    ctx: AuthContext = Depends(require_permission(Permission.WORKFLOW_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = select(WorkflowRecord).where(WorkflowRecord.organization_id == ctx.org_id)
    if workflow_id:
        q = q.where(WorkflowRecord.workflow_id == workflow_id)
    items = db.execute(q.order_by(WorkflowRecord.created_at.desc()).limit(100)).scalars().all()
    return [
        {
            "id": str(r.id),
            "workflow_id": str(r.workflow_id),
            "reference_code": r.reference_code,
            "title": r.title,
            "description": r.description,
            "current_status_key": r.current_status_key,
            "estimated_cost": str(r.estimated_cost),
            "currency": r.currency,
            "estimated_completion_at": r.estimated_completion_at.isoformat() if r.estimated_completion_at else None,
            "custom_data": r.custom_data,
            "created_at": r.created_at.isoformat(),
        }
        for r in items
    ]


@router.post("/workflow-records", status_code=201)
def create_job_record(
    payload: WorkflowRecordCreate,
    ctx: AuthContext = Depends(require_permission(Permission.WORKFLOW_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    if ctx.organization:
        enforce_org_not_suspended(ctx.organization, "disable_reservations")
    customer_id = payload.customer_id
    if not customer_id and payload.customer_name:
        cust = find_or_create_customer(db, organization_id=ctx.org_id, full_name=payload.customer_name, phone=payload.customer_phone, email=None)
        customer_id = cust.id
    rec = create_workflow_record(
        db,
        organization_id=ctx.org_id,
        workflow_id=payload.workflow_id,
        branch_id=payload.branch_id,
        customer_id=customer_id,
        assigned_staff_id=payload.assigned_staff_id,
        resource_id=payload.resource_id,
        title=payload.title,
        description=payload.description,
        estimated_cost=payload.estimated_cost,
        currency=payload.currency,
        estimated_completion_at=payload.estimated_completion_at,
        custom_data=payload.custom_data,
    )
    db.commit()
    return {"id": str(rec.id), "reference_code": rec.reference_code, "current_status_key": rec.current_status_key}


@router.post("/workflow-records/{record_id}/transition")
def transition_job_record(
    record_id: uuid.UUID,
    payload: WorkflowTransitionRequest,
    ctx: AuthContext = Depends(require_permission(Permission.WORKFLOW_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    rec = db.execute(select(WorkflowRecord).where(WorkflowRecord.id == record_id, WorkflowRecord.organization_id == ctx.org_id)).scalar_one_or_none()
    if not rec:
        raise NotFoundError("Workflow record not found.")
    transition_workflow_record(db, rec, payload.status_key)
    db.commit()
    return {"id": str(rec.id), "current_status_key": rec.current_status_key}


# --- Customizable Public Business Pages (ZERO PII) ---
@router.get("/public/business-pages/{slug}")
@limiter.limit(settings.rate_limit_public_queue)
def get_public_business_page(
    request: Request,
    slug: str,
    preview: bool = False,
    db: Session = Depends(get_db),
) -> dict:
    org = db.execute(select(Organization).where(Organization.slug == slug, Organization.is_active.is_(True))).scalar_one_or_none()
    if not org:
        raise NotFoundError("Business page not found.")
    bundle = build_config_bundle(db, org)
    page_cfg = db.execute(select(BusinessPageConfiguration).where(BusinessPageConfiguration.organization_id == org.id)).scalar_one_or_none()
    blocks = (page_cfg.draft_blocks if (preview and page_cfg) else page_cfg.published_blocks) if page_cfg else []

    branches = db.execute(select(Branch).where(Branch.organization_id == org.id, Branch.is_active.is_(True))).scalars().all()
    services = db.execute(select(Service).where(Service.organization_id == org.id, Service.is_active.is_(True), Service.allow_online_booking.is_(True))).scalars().all()
    staff = db.execute(select(StaffProfile).where(StaffProfile.organization_id == org.id, StaffProfile.is_active.is_(True))).scalars().all()
    queues = db.execute(select(Queue).where(Queue.organization_id == org.id, Queue.is_active.is_(True))).scalars().all()
    resources = db.execute(select(Resource).where(Resource.organization_id == org.id, Resource.is_active.is_(True))).scalars().all()

    queue_views = []
    for q in queues:
        waiting = get_ordered_waiting_tickets(db, q)
        est = estimate_wait_minutes(db, queue=q, service_duration_minutes=20, ahead_count=len(waiting))
        queue_views.append({"id": str(q.id), "name": q.name, "waiting_count": len(waiting), "estimated_wait": est, "is_paused": q.is_paused})

    hours = db.execute(select(WorkingHours).where(WorkingHours.organization_id == org.id).order_by(WorkingHours.day_of_week.asc())).scalars().all()

    return {
        "organization": {
            "name": org.name,
            "slug": org.slug,
            "description": org.description,
            "default_timezone": org.default_timezone,
            "default_currency": org.default_currency,
            "contact_email": org.contact_email,
            "contact_phone": org.contact_phone,
        },
        "business_type": bundle["business_type"],
        "safety_notice": bundle["safety_notice"],
        "modules": bundle["modules"],
        "terminology": bundle["terminology"],
        "theme": bundle["theme"],
        "seo": {
            "title": page_cfg.seo_title if page_cfg else org.name,
            "description": page_cfg.seo_description if page_cfg else org.description,
            "booking_instructions": page_cfg.booking_instructions if page_cfg else "",
        },
        "blocks": [b for b in blocks if b.get("enabled", True)],
        "branches": [{"id": str(b.id), "name": b.name, "slug": b.slug, "address": b.address, "city": b.city, "timezone": b.timezone} for b in branches],
        "services": [{"id": str(s.id), "name": s.name, "name_am": s.name_am, "description": s.description, "duration_minutes": s.duration_minutes, "price": str(s.price), "currency": s.currency, "color": s.color} for s in services],
        "staff": [{"id": str(st.id), "display_name": st.display_name, "title": st.title} for st in staff],
        "queues": queue_views,
        "resources": [{"id": str(r.id), "code": r.code, "name": r.name, "capacity": r.capacity, "rate_amount": str(r.rate_amount), "currency": r.currency, "status": r.status} for r in resources if r.status != "MAINTENANCE"],
        "working_hours": [{"day_of_week": h.day_of_week, "start_time": h.start_time.strftime("%H:%M"), "end_time": h.end_time.strftime("%H:%M"), "is_closed": h.is_closed} for h in hours],
    }


@router.post("/public/business-pages/{slug}/reservations", status_code=201)
@limiter.limit(settings.rate_limit_public_booking)
def create_public_reservation(
    request: Request,
    slug: str,
    payload: PublicReservationRequest,
    db: Session = Depends(get_db),
) -> dict:
    org = db.execute(select(Organization).where(Organization.slug == slug, Organization.is_active.is_(True))).scalar_one_or_none()
    if not org:
        raise NotFoundError("Business not found.")
    enforce_org_not_suspended(org, "disable_reservations")
    cust = find_or_create_customer(db, organization_id=org.id, full_name=payload.customer_name, phone=payload.customer_phone, email=payload.customer_email)
    res = create_reservation(
        db,
        organization_id=org.id,
        resource_id=payload.resource_id,
        customer_id=cust.id,
        start_time=payload.start_time,
        end_time=payload.end_time,
        party_size=payload.party_size,
        vehicle_plate=payload.vehicle_plate,
        notes=payload.notes,
    )
    db.commit()
    return {
        "reference_code": res.reference_code,
        "public_token": res.public_token,
        "status": res.status,
        "start_time": res.start_time.isoformat(),
        "end_time": res.end_time.isoformat(),
        "total_price": str(res.total_price),
        "currency": res.currency,
    }


@router.post("/public/business-pages/{slug}/queue-ticket", status_code=201)
@limiter.limit(settings.rate_limit_public_booking)
def create_public_queue_ticket(
    request: Request,
    slug: str,
    payload: PublicQueueTicketRequest,
    db: Session = Depends(get_db),
) -> dict:
    org = db.execute(select(Organization).where(Organization.slug == slug, Organization.is_active.is_(True))).scalar_one_or_none()
    if not org:
        raise NotFoundError("Business not found.")
    enforce_org_not_suspended(org, "disable_queue")
    queue = db.execute(select(Queue).where(Queue.id == payload.queue_id, Queue.organization_id == org.id, Queue.is_active.is_(True))).scalar_one_or_none()
    if not queue:
        raise NotFoundError("Queue not found.")
    svc = db.execute(select(Service).where(Service.id == payload.service_id, Service.organization_id == org.id, Service.is_active.is_(True))).scalar_one_or_none()
    if not svc:
        raise NotFoundError("Service not found.")
    cust = find_or_create_customer(db, organization_id=org.id, full_name=payload.customer_name, phone=payload.customer_phone, email=None)
    ticket = issue_queue_ticket(db, queue=queue, service=svc, customer_id=cust.id, source=TicketSource.WALK_IN)
    db.commit()
    return {
        "ticket_number": ticket.ticket_number,
        "public_token": ticket.public_token,
        "status": ticket.status,
        "estimated_wait_minutes": ticket.estimated_wait_minutes,
    }
