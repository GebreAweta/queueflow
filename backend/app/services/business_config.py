"""Service layer for multi-industry business-type registry, provisioning, theming, and page builder."""
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.business_types import (
    ALL_MODULES,
    ALLOWED_BLOCK_TYPES,
    BUILTIN_BUSINESS_TYPES,
    BUILTIN_BY_SLUG,
)
from app.core.exceptions import NotFoundError, ValidationError
from app.models.auth import Organization
from app.models.industry import (
    BusinessConfiguration,
    BusinessModule,
    BusinessPageConfiguration,
    BusinessTheme,
    BusinessType,
    CustomFieldDefinition,
    CustomTerminology,
    ResourceType,
    ServiceWorkflow,
    WorkflowStatus,
)
from app.models.operations import ServiceCategory

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def sanitize_url(url: str | None) -> str | None:
    if not url:
        return None
    cleaned = url.strip()
    if cleaned.startswith("/") or cleaned.startswith("http://") or cleaned.startswith("https://"):
        # Reject javascript:, data:, vbscript:
        return cleaned[:500]
    raise ValidationError("URLs must start with https://, http://, or /.", code="INVALID_URL")


def validate_hex_color(color: str) -> str:
    if not _HEX_COLOR_RE.match(color or ""):
        raise ValidationError("Colors must be valid 6-digit hex codes (e.g., #2563eb).", code="INVALID_COLOR")
    return color.lower()


def validate_page_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate structured page builder blocks against allowlist. Zero arbitrary HTML/JS."""
    if len(blocks) > 40:
        raise ValidationError("A public page may contain at most 40 blocks.")
    cleaned: list[dict[str, Any]] = []
    for idx, b in enumerate(blocks):
        btype = str(b.get("type", "")).strip()
        if btype not in ALLOWED_BLOCK_TYPES:
            raise ValidationError(f"Unsupported page block type: {btype}", code="INVALID_BLOCK_TYPE")
        raw_content = b.get("content") or {}
        if not isinstance(raw_content, dict):
            raise ValidationError("Block content must be an object.")
        safe_content: dict[str, Any] = {}
        for k, v in raw_content.items():
            key = str(k)[:64]
            if isinstance(v, (str, bool, int, float)) or v is None:
                if isinstance(v, str) and key in ("url", "image_url", "target"):
                    if v and not (v.startswith("#") or v.startswith("/") or v.startswith("http://") or v.startswith("https://")):
                        raise ValidationError(f"Invalid URL in block field '{key}'.", code="INVALID_URL")
                safe_content[key] = v[:2000] if isinstance(v, str) else v
            elif isinstance(v, list):
                # Allow simple string/object lists (FAQ, announcements, gallery, testimonials)
                safe_list: list[Any] = []
                for item in v[:30]:
                    if isinstance(item, str):
                        safe_list.append(item[:500])
                    elif isinstance(item, dict):
                        safe_obj: dict[str, Any] = {}
                        for ik, iv in item.items():
                            if isinstance(iv, str):
                                if ik in ("url", "image_url") and iv and not (iv.startswith("/") or iv.startswith("http://") or iv.startswith("https://")):
                                    raise ValidationError(f"Invalid URL in list item field '{ik}'.", code="INVALID_URL")
                                safe_obj[str(ik)[:40]] = iv[:1000]
                        safe_list.append(safe_obj)
                safe_content[key] = safe_list
        cleaned.append({
            "id": str(b.get("id") or f"{btype}-{idx + 1}")[:64],
            "type": btype,
            "enabled": bool(b.get("enabled", True)),
            "order": int(b.get("order", idx)),
            "content": safe_content,
        })
    cleaned.sort(key=lambda x: x["order"])
    return cleaned


def ensure_builtin_business_types(db: Session) -> None:
    """Idempotently seed all 26 built-in BusinessType templates."""
    existing = {
        bt.slug: bt
        for bt in db.execute(select(BusinessType).where(BusinessType.organization_id.is_(None))).scalars().all()
    }
    for entry in BUILTIN_BUSINESS_TYPES:
        slug = entry["slug"]
        if slug in existing:
            continue
        db.add(
            BusinessType(
                organization_id=None,
                slug=slug,
                name=entry["name"],
                name_am=entry.get("name_am"),
                description=entry["description"],
                icon=entry["icon"],
                category=entry["category"],
                is_builtin=True,
                default_config=entry,
                is_active=True,
            )
        )
    db.flush()


def get_business_type_by_slug(db: Session, slug: str, org_id: uuid.UUID | None = None) -> BusinessType | None:
    ensure_builtin_business_types(db)
    if org_id:
        custom = db.execute(
            select(BusinessType).where(BusinessType.organization_id == org_id, BusinessType.slug == slug)
        ).scalar_one_or_none()
        if custom:
            return custom
    return db.execute(
        select(BusinessType).where(BusinessType.organization_id.is_(None), BusinessType.slug == slug)
    ).scalar_one_or_none()


def provision_organization_config(
    db: Session,
    org: Organization,
    business_type_slug: str = "other_custom",
    *,
    force_overwrite: bool = False,
) -> BusinessConfiguration:
    """Provision industry defaults safely without deleting existing operational records."""
    ensure_builtin_business_types(db)
    bt = get_business_type_by_slug(db, business_type_slug, org.id)
    if not bt:
        bt = get_business_type_by_slug(db, "other_custom")
    preset = (bt.default_config if bt else None) or BUILTIN_BY_SLUG["other_custom"]
    slug = bt.slug if bt else "other_custom"

    org.business_type_slug = slug

    config = db.execute(
        select(BusinessConfiguration).where(BusinessConfiguration.organization_id == org.id)
    ).scalar_one_or_none()
    if not config:
        config = BusinessConfiguration(
            organization_id=org.id,
            business_type_id=bt.id if bt else None,
            business_type_slug=slug,
            onboarding_completed=True,
            safety_notice=preset.get("safety_notice", ""),
            config={
                "default_staff_roles": preset.get("default_staff_roles", []),
                "default_service_categories": preset.get("default_service_categories", []),
            },
        )
        db.add(config)
    elif force_overwrite:
        config.business_type_id = bt.id if bt else None
        config.business_type_slug = slug
        config.safety_notice = preset.get("safety_notice", "")
        config.config = {
            **config.config,
            "default_staff_roles": preset.get("default_staff_roles", []),
            "default_service_categories": preset.get("default_service_categories", []),
        }

    # Modules
    enabled_set = set(preset.get("default_modules", []))
    existing_modules = {
        m.module_key: m
        for m in db.execute(select(BusinessModule).where(BusinessModule.organization_id == org.id)).scalars().all()
    }
    for key in ALL_MODULES:
        if key not in existing_modules:
            db.add(BusinessModule(organization_id=org.id, module_key=key, is_enabled=key in enabled_set))
        elif force_overwrite and key in enabled_set:
            # Non-destructive switch: enable newly required modules without hiding existing data modules
            existing_modules[key].is_enabled = True

    # Terminology defaults
    terms_dict = preset.get("terminology", {})
    existing_terms = {
        (t.language, t.term_key)
        for t in db.execute(select(CustomTerminology).where(CustomTerminology.organization_id == org.id)).scalars().all()
    }
    for lang, mapping in terms_dict.items():
        if isinstance(mapping, dict):
            for tkey, label in mapping.items():
                if (lang, tkey) not in existing_terms:
                    db.add(CustomTerminology(organization_id=org.id, language=lang, term_key=tkey, label=str(label)))

    # Theme defaults
    theme = db.execute(select(BusinessTheme).where(BusinessTheme.organization_id == org.id)).scalar_one_or_none()
    tdef = preset.get("default_theme", {})
    if not theme:
        db.add(
            BusinessTheme(
                organization_id=org.id,
                preset=tdef.get("preset", "ocean"),
                primary_color=tdef.get("primary_color", "#2563eb"),
                accent_color=tdef.get("accent_color", "#059669"),
                background_style=tdef.get("background_style", "clean"),
            )
        )

    # Public page builder defaults
    page_cfg = db.execute(
        select(BusinessPageConfiguration).where(BusinessPageConfiguration.organization_id == org.id)
    ).scalar_one_or_none()
    if not page_cfg:
        blocks = validate_page_blocks(preset.get("default_page_blocks", []))
        for b in blocks:
            if b["type"] == "hero":
                b["content"]["title"] = org.name
                b["content"]["subtitle"] = org.description or preset.get("description", "")
        db.add(
            BusinessPageConfiguration(
                organization_id=org.id,
                draft_blocks=blocks,
                published_blocks=blocks,
                seo_title=org.name,
                seo_description=org.description or preset.get("description", ""),
                is_published=True,
                published_at=datetime.now(timezone.utc),
            )
        )

    # Service categories (only add missing ones)
    existing_cats = {
        c.name
        for c in db.execute(select(ServiceCategory).where(ServiceCategory.organization_id == org.id)).scalars().all()
    }
    for idx, cat_name in enumerate(preset.get("default_service_categories", [])):
        if cat_name not in existing_cats:
            db.add(ServiceCategory(organization_id=org.id, name=cat_name, sort_order=idx))

    # Resource types (only add missing)
    existing_rts = {
        r.key
        for r in db.execute(select(ResourceType).where(ResourceType.organization_id == org.id)).scalars().all()
    }
    for rt in preset.get("default_resource_types", []):
        if rt["key"] not in existing_rts:
            db.add(
                ResourceType(
                    organization_id=org.id,
                    key=rt["key"],
                    name=rt["name"],
                    capacity_mode=rt.get("capacity_mode", "EXCLUSIVE"),
                    default_capacity=1 if rt.get("capacity_mode") == "EXCLUSIVE" else 20,
                )
            )

    # Default workflow (only add if missing)
    wf_def = preset.get("default_workflow")
    if wf_def:
        existing_wf = db.execute(
            select(ServiceWorkflow).where(
                ServiceWorkflow.organization_id == org.id,
                ServiceWorkflow.name == wf_def["name"],
            )
        ).scalar_one_or_none()
        if not existing_wf:
            wf = ServiceWorkflow(
                organization_id=org.id,
                name=wf_def["name"],
                entity_type=wf_def.get("entity_type", "job"),
                is_default=True,
            )
            db.add(wf)
            db.flush()
            for idx, st in enumerate(wf_def.get("statuses", [])):
                db.add(
                    WorkflowStatus(
                        organization_id=org.id,
                        workflow_id=wf.id,
                        key=st["key"],
                        label=st["label"],
                        color=st.get("color", "#2563eb"),
                        sort_order=idx,
                        is_initial=bool(st.get("is_initial", idx == 0)),
                        is_terminal=bool(st.get("is_terminal", False)),
                    )
                )

    # Custom fields (only add missing)
    existing_fields = {
        (cf.entity_type, cf.field_key)
        for cf in db.execute(select(CustomFieldDefinition).where(CustomFieldDefinition.organization_id == org.id)).scalars().all()
    }
    for idx, cf in enumerate(preset.get("default_custom_fields", [])):
        pair = (cf["entity_type"], cf["field_key"])
        if pair not in existing_fields:
            db.add(
                CustomFieldDefinition(
                    organization_id=org.id,
                    entity_type=cf["entity_type"],
                    field_key=cf["field_key"],
                    label=cf["label"],
                    field_type=cf.get("field_type", "text"),
                    options=cf.get("options", []),
                    is_required=bool(cf.get("is_required", False)),
                    sort_order=idx,
                )
            )

    db.flush()
    return config


def build_config_bundle(db: Session, org: Organization) -> dict[str, Any]:
    """Return the resolved configuration bundle used by the dynamic frontend dashboard."""
    config = db.execute(
        select(BusinessConfiguration).where(BusinessConfiguration.organization_id == org.id)
    ).scalar_one_or_none()
    if not config:
        config = provision_organization_config(db, org, org.business_type_slug or "other_custom")
        db.commit()

    bt = db.get(BusinessType, config.business_type_id) if config.business_type_id else None
    modules = db.execute(
        select(BusinessModule).where(BusinessModule.organization_id == org.id)
    ).scalars().all()
    enabled_modules = {m.module_key: m.is_enabled for m in modules}

    terms = db.execute(
        select(CustomTerminology).where(CustomTerminology.organization_id == org.id)
    ).scalars().all()
    terminology: dict[str, dict[str, str]] = {"en": {}, "am": {}}
    for t in terms:
        terminology.setdefault(t.language, {})[t.term_key] = t.label

    theme = db.execute(select(BusinessTheme).where(BusinessTheme.organization_id == org.id)).scalar_one_or_none()
    fields = db.execute(
        select(CustomFieldDefinition)
        .where(CustomFieldDefinition.organization_id == org.id)
        .order_by(CustomFieldDefinition.sort_order.asc())
    ).scalars().all()

    return {
        "organization_id": str(org.id),
        "organization_slug": org.slug,
        "business_type": {
            "slug": config.business_type_slug,
            "name": bt.name if bt else config.business_type_slug,
            "name_am": bt.name_am if bt else None,
            "icon": bt.icon if bt else "Building2",
            "category": bt.category if bt else "Custom",
            "is_builtin": bt.is_builtin if bt else False,
        },
        "safety_notice": config.safety_notice,
        "modules": enabled_modules,
        "module_catalog": ALL_MODULES,
        "terminology": terminology,
        "theme": {
            "preset": theme.preset if theme else "ocean",
            "primary_color": theme.primary_color if theme else "#2563eb",
            "accent_color": theme.accent_color if theme else "#059669",
            "background_style": theme.background_style if theme else "clean",
            "logo_url": theme.logo_url if theme else None,
            "cover_image_url": theme.cover_image_url if theme else None,
            "map_url": theme.map_url if theme else None,
        },
        "custom_fields": [
            {
                "id": str(cf.id),
                "entity_type": cf.entity_type,
                "field_key": cf.field_key,
                "label": cf.label,
                "field_type": cf.field_type,
                "options": cf.options,
                "is_required": cf.is_required,
            }
            for cf in fields
        ],
        "default_staff_roles": (config.config or {}).get("default_staff_roles", []),
    }


def preview_business_type_change(db: Session, org: Organization, target_slug: str) -> dict[str, Any]:
    bt = get_business_type_by_slug(db, target_slug, org.id)
    if not bt:
        raise NotFoundError("Target business type not found.")
    preset = bt.default_config or {}
    current_mods = {
        m.module_key: m.is_enabled
        for m in db.execute(select(BusinessModule).where(BusinessModule.organization_id == org.id)).scalars().all()
    }
    target_mods = set(preset.get("default_modules", []))
    return {
        "target_business_type": {"slug": bt.slug, "name": bt.name, "icon": bt.icon, "description": bt.description},
        "modules_to_enable": sorted(m for m in target_mods if not current_mods.get(m, False)),
        "terminology_preview": preset.get("terminology", {}).get("en", {}),
        "new_resource_types": [r["name"] for r in preset.get("default_resource_types", [])],
        "new_workflow": preset.get("default_workflow", {}).get("name") if preset.get("default_workflow") else None,
        "data_deleted": False,
        "note": "Changing your business type never deletes existing appointments, tickets, customers, rooms, or reservations.",
    }
