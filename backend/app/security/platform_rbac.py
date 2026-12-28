"""Platform-level RBAC roles and granular permissions (strictly separate from tenant RBAC)."""
from enum import StrEnum


class PlatformRoleName(StrEnum):
    PLATFORM_SUPER_ADMIN = "PLATFORM_SUPER_ADMIN"
    PLATFORM_ADMIN = "PLATFORM_ADMIN"
    PLATFORM_SUPPORT_ADMIN = "PLATFORM_SUPPORT_ADMIN"
    PLATFORM_BILLING_ADMIN = "PLATFORM_BILLING_ADMIN"
    PLATFORM_OPERATIONS_ADMIN = "PLATFORM_OPERATIONS_ADMIN"
    PLATFORM_AUDITOR = "PLATFORM_AUDITOR"


class PlatformPermission(StrEnum):
    DASHBOARD_READ = "platform.dashboard.read"
    BUSINESSES_READ = "platform.businesses.read"
    BUSINESSES_UPDATE = "platform.businesses.update"
    BUSINESSES_SUSPEND = "platform.businesses.suspend"
    USERS_READ = "platform.users.read"
    USERS_SUSPEND = "platform.users.suspend"
    BUSINESS_TYPES_MANAGE = "platform.business_types.manage"
    MODULES_MANAGE = "platform.modules.manage"
    SUBSCRIPTIONS_MANAGE = "platform.subscriptions.manage"
    ANALYTICS_READ = "platform.analytics.read"
    AUDIT_LOGS_READ = "platform.audit_logs.read"
    SETTINGS_MANAGE = "platform.settings.manage"
    ADMINS_MANAGE = "platform.admins.manage"
    SUPPORT_ACCESS_MANAGE = "platform.support_access.manage"
    HEALTH_READ = "platform.health.read"


_ALL_PLATFORM = frozenset(PlatformPermission)

PLATFORM_ROLE_PERMISSIONS: dict[PlatformRoleName, frozenset[PlatformPermission]] = {
    PlatformRoleName.PLATFORM_SUPER_ADMIN: _ALL_PLATFORM,
    PlatformRoleName.PLATFORM_ADMIN: _ALL_PLATFORM - {
        PlatformPermission.ADMINS_MANAGE,
        PlatformPermission.SETTINGS_MANAGE,
    },
    PlatformRoleName.PLATFORM_SUPPORT_ADMIN: frozenset({
        PlatformPermission.DASHBOARD_READ,
        PlatformPermission.BUSINESSES_READ,
        PlatformPermission.USERS_READ,
        PlatformPermission.AUDIT_LOGS_READ,
        PlatformPermission.SUPPORT_ACCESS_MANAGE,
        PlatformPermission.HEALTH_READ,
    }),
    PlatformRoleName.PLATFORM_BILLING_ADMIN: frozenset({
        PlatformPermission.DASHBOARD_READ,
        PlatformPermission.BUSINESSES_READ,
        PlatformPermission.SUBSCRIPTIONS_MANAGE,
        PlatformPermission.ANALYTICS_READ,
        PlatformPermission.AUDIT_LOGS_READ,
    }),
    PlatformRoleName.PLATFORM_OPERATIONS_ADMIN: frozenset({
        PlatformPermission.DASHBOARD_READ,
        PlatformPermission.BUSINESSES_READ,
        PlatformPermission.BUSINESSES_UPDATE,
        PlatformPermission.BUSINESSES_SUSPEND,
        PlatformPermission.BUSINESS_TYPES_MANAGE,
        PlatformPermission.MODULES_MANAGE,
        PlatformPermission.ANALYTICS_READ,
        PlatformPermission.HEALTH_READ,
    }),
    PlatformRoleName.PLATFORM_AUDITOR: frozenset({
        PlatformPermission.DASHBOARD_READ,
        PlatformPermission.BUSINESSES_READ,
        PlatformPermission.USERS_READ,
        PlatformPermission.ANALYTICS_READ,
        PlatformPermission.AUDIT_LOGS_READ,
        PlatformPermission.HEALTH_READ,
    }),
}

PLATFORM_ROLE_DESCRIPTIONS: dict[PlatformRoleName, str] = {
    PlatformRoleName.PLATFORM_SUPER_ADMIN: "Unrestricted platform administration including settings and admin roles.",
    PlatformRoleName.PLATFORM_ADMIN: "Full tenant, business-type, module, user, and subscription management.",
    PlatformRoleName.PLATFORM_SUPPORT_ADMIN: "Read-only tenant/user inspection and time-limited support access.",
    PlatformRoleName.PLATFORM_BILLING_ADMIN: "Subscription plans, tenant billing states, and revenue analytics.",
    PlatformRoleName.PLATFORM_OPERATIONS_ADMIN: "Tenant status, business types, modules, analytics, and system health.",
    PlatformRoleName.PLATFORM_AUDITOR: "Read-only access to platform dashboards, analytics, logs, and health.",
}
