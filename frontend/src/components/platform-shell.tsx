"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import {
  ShieldAlert,
  LayoutDashboard,
  Building2,
  Users,
  Layers,
  Boxes,
  CreditCard,
  BarChart3,
  ScrollText,
  Settings,
  LogOut,
  Menu,
  X,
  ArrowLeft,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { usePlatformSession } from "@/lib/use-platform-session";
import { apiRequest } from "@/lib/api";
import { useQueryClient } from "@tanstack/react-query";

interface NavItem {
  href: string;
  label: string;
  icon: typeof LayoutDashboard;
  permission: string;
}

const NAV_ITEMS: NavItem[] = [
  { href: "/platform", label: "Overview", icon: LayoutDashboard, permission: "platform.dashboard.read" },
  { href: "/platform/businesses", label: "Businesses", icon: Building2, permission: "platform.businesses.read" },
  { href: "/platform/users", label: "Global Users", icon: Users, permission: "platform.users.read" },
  { href: "/platform/business-types", label: "Business Types", icon: Layers, permission: "platform.dashboard.read" },
  { href: "/platform/modules", label: "Modules", icon: Boxes, permission: "platform.dashboard.read" },
  { href: "/platform/subscriptions", label: "Subscriptions", icon: CreditCard, permission: "platform.dashboard.read" },
  { href: "/platform/analytics", label: "Analytics", icon: BarChart3, permission: "platform.analytics.read" },
  { href: "/platform/audit-logs", label: "Audit Logs", icon: ScrollText, permission: "platform.audit_logs.read" },
  { href: "/platform/settings", label: "Settings & Health", icon: Settings, permission: "platform.health.read" },
];

export function PlatformShell({
  children,
  title,
  subtitle,
}: {
  children: ReactNode;
  title: string;
  subtitle?: string;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  const { me, roles, hasPermission, isLoading, isUnauthorized, isForbidden, error } = usePlatformSession();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 dark:bg-slate-950">
        <div className="text-sm text-slate-500">Verifying platform administrator session...</div>
      </div>
    );
  }

  if (isUnauthorized) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-slate-50 p-6 text-center dark:bg-slate-950">
        <ShieldAlert className="h-10 w-10 text-amber-500" />
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">Sign in required</h1>
        <p className="max-w-md text-sm text-slate-500">
          Authenticate with a provisioned Platform Administrator account to access the control plane.
        </p>
        <Link href="/login" className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700">
          Go to Sign In
        </Link>
      </div>
    );
  }

  if (isForbidden || !me) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-slate-50 p-6 text-center dark:bg-slate-950">
        <ShieldAlert className="h-10 w-10 text-red-500" />
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">Platform access denied</h1>
        <p className="max-w-md text-sm text-slate-500">
          {error?.message || "Your account does not hold any active platform administration role."}
        </p>
        <Link href="/dashboard" className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200">
          Return to Business Workspace
        </Link>
      </div>
    );
  }

  const visibleNav = NAV_ITEMS.filter((item) => hasPermission(item.permission));

  const handleLogout = async () => {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
    } catch {
      // ignore logout error
    }
    qc.clear();
    router.push("/login");
  };

  return (
    <div className="flex min-h-screen bg-slate-50 dark:bg-slate-950">
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/50 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-64 flex-col bg-slate-900 text-slate-100 transition-transform lg:static lg:translate-x-0",
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-800 px-5">
          <Link href="/platform" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-600 text-xs font-bold text-white">
              PF
            </span>
            <div>
              <div className="text-sm font-semibold leading-tight text-white">QueueFlow Control</div>
              <div className="text-[11px] text-slate-400">Platform Super Admin</div>
            </div>
          </Link>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            className="rounded-lg p-1 text-slate-400 hover:text-white lg:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
          {visibleNav.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/platform"
                ? pathname === "/platform"
                : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setSidebarOpen(false)}
                className={cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                  active
                    ? "bg-brand-600 text-white"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="space-y-2 border-t border-slate-800 p-4">
          <div className="rounded-lg bg-slate-800/70 p-2.5 text-xs">
            <div className="truncate font-semibold text-white">{me.user.full_name}</div>
            <div className="truncate text-slate-400">{me.user.email}</div>
            <div className="mt-1.5 flex flex-wrap gap-1">
              {roles.map((r) => (
                <span key={r} className="rounded bg-brand-600/30 px-1.5 py-0.5 text-[10px] font-medium text-brand-200">
                  {r.replace("PLATFORM_", "")}
                </span>
              ))}
            </div>
          </div>
          <Link
            href="/dashboard"
            className="flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800 hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Business Workspace
          </Link>
          <button
            type="button"
            onClick={handleLogout}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-medium text-red-400 hover:bg-red-950/40"
          >
            <LogOut className="h-3.5 w-3.5" /> Sign Out
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-slate-200 bg-white/95 px-4 backdrop-blur sm:px-6 dark:border-slate-800 dark:bg-slate-900/95">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="rounded-lg p-1.5 hover:bg-slate-100 lg:hidden dark:hover:bg-slate-800"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div>
              <h1 className="truncate text-lg font-semibold text-slate-900 dark:text-white">{title}</h1>
              {subtitle && <p className="hidden text-xs text-slate-500 sm:block">{subtitle}</p>}
            </div>
          </div>
          <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300">
            Platform Scope
          </span>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}
