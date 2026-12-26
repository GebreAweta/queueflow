import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import redact_dict
from app.models.platform import AuditLog


def record_audit_log(
    db: Session,
    *,
    organization_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | uuid.UUID | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    safe_details = redact_dict(details or {})
    entry = AuditLog(
        organization_id=organization_id,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        ip_address=ip_address,
        user_agent=user_agent[:300] if user_agent else None,
        details=safe_details,
    )
    db.add(entry)
    return entry
