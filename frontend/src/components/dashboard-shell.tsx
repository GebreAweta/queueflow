"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import {
  LayoutDashboard,
  Calendar,
  CalendarCheck,
  ListOrdered,
  Users,
  Briefcase,
  UserCheck,
  Building2,
  BarChart3,
  Bell,
  Shield,
  CreditCard,
  Settings,
  LogOut,
  Menu,
  X,
  Globe,
  Moon,
  Sun,
  Layers,
  Boxes,
  BookmarkCheck,
  GitBranch,
  Palette,
  SlidersHorizontal,
  LayoutGrid,
  ExternalLink,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { setActiveOrgId } from "@/lib/api";
import { useSession } from "@/lib/use-session";
import { useBusinessConfig } from "@/lib/use-config";
import { useLocale, useTheme } from "./providers";
import { t } from "@/lib/i18n";
import { useQueryClient } from "@tanstack/react-query";

export function DashboardShell({
  children,
  title,
  mode = "business",
}: {
  children: ReactNode;
  title?: string;
  mode?: "business" | "staff" | "admin";
}) {
  const pathname = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  const { user, isLoading, logout } = useSession();
  const { config, term, isModuleEnabled } = useBusinessConfig(Boolean(user && mode === "business"));
  const { locale, setLocale } = useLocale();
  const { dark, toggleDark } = useTheme();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const businessNav = [
    { href: "/dashboard", label: t(locale, "dashboard"), icon: LayoutDashboard, show: true },
    { href: "/dashboard/calendar", label: t(locale, "calendar"), icon: Calendar, show: isModuleEnabled("appointments") },
    { href: "/dashboard/appointments", label: term("appointments", t(locale, "appointments")), icon: CalendarCheck, show: isModuleEnabled("appointments") },
    { href: "/dashboard/queue", label: term("queue", t(locale, "liveQueue")), icon: ListOrdered, show: isModuleEnabled("queue") || isModuleEnabled("walk_ins") },
    { href: "/dashboard/resources", label: term("resources", "Resources"), icon: Boxes, show: isModuleEnabled("resources") },
    { href: "/dashboard/reservations", label: term("reservations", "Reservations"), icon: BookmarkCheck, show: isModuleEnabled("reservations") },
    { href: "/dashboard/workflows", label: "Workflows & Jobs", icon: GitBranch, show: isModuleEnabled("workflows") },
    { href: "/dashboard/customers", label: term("customers", t(locale, "customers")), icon: Users, show: isModuleEnabled("customers") },
    { href: "/dashboard/services", label: term("services", t(locale, "services")), icon: Briefcase, show: isModuleEnabled("services") },
    { href: "/dashboard/staff", label: term("staff_plural", t(locale, "staff")), icon: UserCheck, show: isModuleEnabled("staff") },
    { href: "/dashboard/branches", label: term("branches", t(locale, "branches")), icon: Building2, show: true },
    { href: "/dashboard/analytics", label: t(locale, "analytics"), icon: BarChart3, show: isModuleEnabled("analytics") },
    { href: "/dashboard/notifications", label: t(locale, "notifications"), icon: Bell, show: isModuleEnabled("notifications") },
    { href: "/dashboard/modules", label: "Modules & Type", icon: LayoutGrid, show: true },
    { href: "/dashboard/page-builder", label: "Page Builder", icon: Palette, show: isModuleEnabled("public_page") },
    { href: "/dashboard/customization", label: "Customization", icon: SlidersHorizontal, show: true },
    { href: "/dashboard/team", label: t(locale, "team"), icon: Shield, show: true },
    { href: "/dashboard/billing", label: t(locale, "billing"), icon: CreditCard, show: isModuleEnabled("billing") },
    { href: "/dashboard/settings", label: t(locale, "settings"), icon: Settings, show: true },
  ].filter((i) => i.show);

  const items =
    mode === "staff"
      ? [
          { href: "/staff", label: "Staff Overview", icon: LayoutDashboard },
          { href: "/staff/queue", label: "Queue Console", icon: ListOrdered },
          { href: "/staff/appointments", label: "My Appointments", icon: CalendarCheck },
          { href: "/staff/schedule", label: "Schedule", icon: Calendar },
        ]
      : mode === "admin"
      ? [
          { href: "/admin", label: "Admin Overview", icon: Shield },
          { href: "/admin/businesses", label: "Businesses", icon: Building2 },
          { href: "/admin/subscriptions", label: "Subscriptions", icon: CreditCard },
          { href: "/admin/audit-logs", label: "Audit Logs", icon: ListOrdered },
          { href: "/admin/system-health", label: "System Health", icon: BarChart3 },
        ]
      : businessNav;

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 dark:bg-slate-950">
        <div className="text-sm text-slate-500">{t(locale, "loading")}</div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-slate-50 p-6 text-center dark:bg-slate-950">
        <h1 className="text-xl font-semibold">Sign in required</h1>
        <p className="max-w-sm text-sm text-slate-500">
          Please sign in with your QueueFlow business account to access this workspace.
        </p>
        <Link href="/login" className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700">
          Go to Sign In
        </Link>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen bg-slate-50 dark:bg-slate-950">
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-slate-200 bg-white transition-transform lg:static lg:translate-x-0 dark:border-slate-800 dark:bg-slate-900",
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-200 px-4 dark:border-slate-800">
          <Link href="/dashboard" className="flex items-center gap-2 font-bold">
            <span
              className="flex h-8 w-8 items-center justify-center rounded-lg text-white"
              style={{ backgroundColor: config?.theme.primary_color || "#2563eb" }}
            >
              <Layers className="h-4 w-4" />
            </span>
            <span>QueueFlow</span>
          </Link>
          <button type="button" onClick={() => setSidebarOpen(false)} className="lg:hidden">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <p className="truncate text-[11px] font-medium uppercase tracking-wider text-slate-400">
            {mode === "admin"
              ? "Platform Admin"
              : mode === "staff"
              ? "Staff Workspace"
              : config?.business_type.name || "Organization"}
          </p>
          {user.organizations && user.organizations.length > 1 ? (
            <select
              value={user.active_organization?.id || ""}
              onChange={(e) => {
                setActiveOrgId(e.target.value);
                qc.invalidateQueries();
              }}
              className="mt-1 w-full rounded-md border border-slate-200 bg-white px-2 py-1 text-xs font-semibold dark:border-slate-700 dark:bg-slate-950"
            >
              {user.organizations.map((org) => (
                <option key={org.id} value={org.id}>{org.name}</option>
              ))}
            </select>
          ) : (
            <p className="truncate text-sm font-semibold text-slate-900 dark:text-slate-100">
              {user.active_organization?.name || user.full_name}
            </p>
          )}
          <p className="text-xs text-slate-500">
            {user.role || "MEMBER"} &middot; {user.active_organization?.default_currency || "ETB"}
          </p>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-3">
          {items.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setSidebarOpen(false)}
                className={cn(
                  "flex items-center gap-2.5 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors",
                  active
                    ? "bg-brand-50 text-brand-700 dark:bg-brand-900/40 dark:text-brand-300"
                    : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="space-y-1 border-t border-slate-200 p-3 dark:border-slate-800">
          {user.active_organization && (
            <Link
              href={`/business/${user.active_organization.slug}`}
              className="flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-medium text-brand-600 hover:bg-brand-50 dark:text-brand-400 dark:hover:bg-slate-800"
            >
              <ExternalLink className="h-3.5 w-3.5" /> Public Business Page
            </Link>
          )}
          <div className="flex gap-2 px-1">
            <button
              type="button"
              onClick={() => setLocale(locale === "en" ? "am" : "en")}
              className="flex flex-1 items-center justify-center gap-1 rounded-lg border border-slate-200 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
            >
              <Globe className="h-3.5 w-3.5" />
              {locale === "en" ? "አማርኛ" : "EN"}
            </button>
            <button
              type="button"
              onClick={toggleDark}
              className="flex items-center justify-center rounded-lg border border-slate-200 px-2.5 py-1.5 hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
            >
              {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            </button>
          </div>
          <button
            type="button"
            onClick={async () => {
              await logout();
              router.push("/login");
            }}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/30"
          >
            <LogOut className="h-4 w-4" />
            {t(locale, "logout")}
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-slate-200 bg-white/95 px-4 backdrop-blur sm:px-6 dark:border-slate-800 dark:bg-slate-900/95">
          <div className="flex items-center gap-3">
            <button type="button" onClick={() => setSidebarOpen(true)} className="rounded-lg p-1.5 hover:bg-slate-100 lg:hidden dark:hover:bg-slate-800">
              <Menu className="h-5 w-5" />
            </button>
            <h1 className="truncate text-lg font-semibold text-slate-900 dark:text-white">{title || "Dashboard"}</h1>
          </div>
          <div className="flex items-center gap-3 text-xs text-slate-500">
            <span className="hidden sm:inline">{user.email}</span>
            {user.is_platform_admin && (
              <Link href="/platform" className="rounded-md bg-brand-600 px-2.5 py-1 font-semibold text-white hover:bg-brand-700">
                Platform Admin
              </Link>
            )}
            <Link href="/staff/queue" className="rounded-md bg-slate-100 px-2 py-1 font-medium text-slate-700 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-200">
              Staff View
            </Link>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}
