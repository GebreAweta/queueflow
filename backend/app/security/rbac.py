from enum import StrEnum


class RoleName(StrEnum):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    MANAGER = "MANAGER"
    RECEPTIONIST = "RECEPTIONIST"
    SERVICE_PROVIDER = "SERVICE_PROVIDER"
    VIEWER = "VIEWER"


class Permission(StrEnum):
    ORG_READ = "org:read"
    ORG_UPDATE = "org:update"
    ORG_DELETE = "org:delete"
    BILLING_READ = "billing:read"
    BILLING_MANAGE = "billing:manage"
    TEAM_READ = "team:read"
    TEAM_MANAGE = "team:manage"
    BRANCH_READ = "branch:read"
    BRANCH_MANAGE = "branch:manage"
    SERVICE_READ = "service:read"
    SERVICE_MANAGE = "service:manage"
    STAFF_READ = "staff:read"
    STAFF_MANAGE = "staff:manage"
    CUSTOMER_READ = "customer:read"
    CUSTOMER_MANAGE = "customer:manage"
    APPOINTMENT_READ = "appointment:read"
    APPOINTMENT_MANAGE = "appointment:manage"
    APPOINTMENT_CHECKIN = "appointment:checkin"
    QUEUE_READ = "queue:read"
    QUEUE_MANAGE = "queue:manage"
    QUEUE_OPERATE = "queue:operate"
    QUEUE_PRIORITY_OVERRIDE = "queue:priority_override"
    ANALYTICS_READ = "analytics:read"
    NOTIFICATION_READ = "notification:read"
    NOTIFICATION_MANAGE = "notification:manage"
    AUDIT_READ = "audit:read"
    DISPLAY_MANAGE = "display:manage"
    CONFIG_READ = "config:read"
    CONFIG_MANAGE = "config:manage"
    PAGE_MANAGE = "page:manage"
    RESOURCE_READ = "resource:read"
    RESOURCE_MANAGE = "resource:manage"
    RESERVATION_READ = "reservation:read"
    RESERVATION_MANAGE = "reservation:manage"
    WORKFLOW_READ = "workflow:read"
    WORKFLOW_MANAGE = "workflow:manage"


_ALL = frozenset(Permission)

ROLE_PERMISSIONS: dict[RoleName, frozenset[Permission]] = {
    RoleName.OWNER: _ALL,
    RoleName.ADMIN: _ALL - {Permission.ORG_DELETE},
    RoleName.MANAGER: frozenset({
        Permission.ORG_READ,
        Permission.TEAM_READ,
        Permission.BRANCH_READ,
        Permission.BRANCH_MANAGE,
        Permission.SERVICE_READ,
        Permission.SERVICE_MANAGE,
        Permission.STAFF_READ,
        Permission.STAFF_MANAGE,
        Permission.CUSTOMER_READ,
        Permission.CUSTOMER_MANAGE,
        Permission.APPOINTMENT_READ,
        Permission.APPOINTMENT_MANAGE,
        Permission.APPOINTMENT_CHECKIN,
        Permission.QUEUE_READ,
        Permission.QUEUE_MANAGE,
        Permission.QUEUE_OPERATE,
        Permission.QUEUE_PRIORITY_OVERRIDE,
        Permission.ANALYTICS_READ,
        Permission.NOTIFICATION_READ,
        Permission.NOTIFICATION_MANAGE,
        Permission.AUDIT_READ,
        Permission.DISPLAY_MANAGE,
        Permission.CONFIG_READ,
        Permission.CONFIG_MANAGE,
        Permission.PAGE_MANAGE,
        Permission.RESOURCE_READ,
        Permission.RESOURCE_MANAGE,
        Permission.RESERVATION_READ,
        Permission.RESERVATION_MANAGE,
        Permission.WORKFLOW_READ,
        Permission.WORKFLOW_MANAGE,
    }),
    RoleName.RECEPTIONIST: frozenset({
        Permission.ORG_READ,
        Permission.BRANCH_READ,
        Permission.SERVICE_READ,
        Permission.STAFF_READ,
        Permission.CUSTOMER_READ,
        Permission.CUSTOMER_MANAGE,
        Permission.APPOINTMENT_READ,
        Permission.APPOINTMENT_MANAGE,
        Permission.APPOINTMENT_CHECKIN,
        Permission.QUEUE_READ,
        Permission.QUEUE_OPERATE,
        Permission.NOTIFICATION_READ,
        Permission.CONFIG_READ,
        Permission.RESOURCE_READ,
        Permission.RESERVATION_READ,
        Permission.RESERVATION_MANAGE,
        Permission.WORKFLOW_READ,
        Permission.WORKFLOW_MANAGE,
    }),
    RoleName.SERVICE_PROVIDER: frozenset({
        Permission.ORG_READ,
        Permission.BRANCH_READ,
        Permission.SERVICE_READ,
        Permission.STAFF_READ,
        Permission.CUSTOMER_READ,
        Permission.APPOINTMENT_READ,
        Permission.APPOINTMENT_CHECKIN,
        Permission.QUEUE_READ,
        Permission.QUEUE_OPERATE,
        Permission.CONFIG_READ,
        Permission.RESOURCE_READ,
        Permission.RESERVATION_READ,
        Permission.WORKFLOW_READ,
        Permission.WORKFLOW_MANAGE,
    }),
    RoleName.VIEWER: frozenset({
        Permission.ORG_READ,
        Permission.BRANCH_READ,
        Permission.SERVICE_READ,
        Permission.STAFF_READ,
        Permission.APPOINTMENT_READ,
        Permission.QUEUE_READ,
        Permission.ANALYTICS_READ,
        Permission.CONFIG_READ,
        Permission.RESOURCE_READ,
        Permission.RESERVATION_READ,
        Permission.WORKFLOW_READ,
    }),
}


def has_permission(role: str | RoleName, permission: Permission) -> bool:
    try:
        role_enum = RoleName(role)
    except ValueError:
        return False
    return permission in ROLE_PERMISSIONS.get(role_enum, frozenset())
