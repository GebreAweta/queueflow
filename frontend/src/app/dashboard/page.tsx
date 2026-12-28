"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { CalendarCheck, CheckCircle2, Clock, Users, AlertTriangle } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";
import { formatLocalTime } from "@/lib/utils";
import { useBusinessConfig } from "@/lib/use-config";
import { useLocale } from "@/components/providers";
import { t } from "@/lib/i18n";

interface Overview {
  date: string;
  timezone: string;
  todays_appointments: number;
  waiting_customers: number;
  currently_serving: number;
  average_wait_minutes: number;
  average_service_minutes: number;
  completed_services: number;
  no_shows: number;
  cancelled_appointments: number;
  staff_utilization_percent: number;
  upcoming_appointments: Array<{ id: string; reference_code: string; start_time: string; status: string; duration_minutes: number }>;
  live_queue: Array<{ id: string; ticket_number: string; status: string; source: string; estimated_wait_minutes: number | null }>;
}

export default function DashboardPage() {
  const { locale } = useLocale();
  const { config, term, isModuleEnabled } = useBusinessConfig();
  const { data, isLoading, error, refetch } = useQuery<Overview>({
    queryKey: ["dashboard-overview"],
    queryFn: () => apiRequest<Overview>("/dashboard/overview"),
    refetchInterval: 15_000,
  });

  const stats = [
    { label: `Today's ${term("appointments", t(locale, "appointments"))}`, value: data?.todays_appointments ?? "—", icon: CalendarCheck, color: "text-brand-600" },
    { label: `Waiting ${term("customers", t(locale, "waitingCustomers"))}`, value: data?.waiting_customers ?? "—", icon: Users, color: "text-amber-600" },
    { label: t(locale, "averageWait"), value: data ? `${data.average_wait_minutes} min` : "—", icon: Clock, color: "text-indigo-600" },
    { label: t(locale, "completedServices"), value: data?.completed_services ?? "—", icon: CheckCircle2, color: "text-emerald-600" },
  ];

  return (
    <DashboardShell title={`${config?.business_type.name || "Business"} ${t(locale, "dashboard")}`}>
      {config?.safety_notice && (
        <div className="mb-4 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{config.safety_notice}</span>
        </div>
      )}

      {error && (
        <div className="mb-4 flex items-center justify-between rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          <span>Failed to load dashboard overview.</span>
          <button onClick={() => refetch()} className="font-semibold underline">{t(locale, "retry")}</button>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {stats.map((s) => {
          const Icon = s.icon;
          return (
            <div key={s.label} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-500">{s.label}</span>
                <Icon className={`h-4 w-4 ${s.color}`} />
              </div>
              <p className="queue-number mt-3 text-3xl font-bold">{isLoading ? "..." : s.value}</p>
            </div>
          );
        })}
      </div>

      <div className="mt-6 flex flex-wrap gap-2">
        <Link href="/dashboard/modules" className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900">
          Modules &amp; Business Type
        </Link>
        {isModuleEnabled("resources") && (
          <Link href="/dashboard/resources" className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900">
            Manage {term("resources", "Resources")}
          </Link>
        )}
        {isModuleEnabled("reservations") && (
          <Link href="/dashboard/reservations" className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900">
            Manage {term("reservations", "Reservations")}
          </Link>
        )}
        {isModuleEnabled("workflows") && (
          <Link href="/dashboard/workflows" className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900">
            Workflows &amp; Jobs
          </Link>
        )}
        {isModuleEnabled("public_page") && (
          <Link href="/dashboard/page-builder" className="rounded-lg border border-brand-200 bg-brand-50 px-3 py-1.5 text-xs font-semibold text-brand-700 dark:bg-brand-900/30 dark:text-brand-300">
            Customize Public Page
          </Link>
        )}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">{term("appointments", t(locale, "appointments"))}</h2>
            <Link href="/dashboard/appointments" className="text-xs font-medium text-brand-600 hover:underline">View all</Link>
          </div>
          <div className="mt-4 divide-y divide-slate-100 dark:divide-slate-800">
            {data?.upcoming_appointments.length === 0 && <p className="py-6 text-center text-sm text-slate-400">{t(locale, "noData")}</p>}
            {data?.upcoming_appointments.map((a) => (
              <div key={a.id} className="flex items-center justify-between py-3 text-sm">
                <div>
                  <span className="queue-number font-semibold">{formatLocalTime(a.start_time, data.timezone)}</span>
                  <span className="ml-3 text-slate-500">{a.reference_code}</span>
                </div>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium dark:bg-slate-800">{a.status}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">{term("queue", t(locale, "liveQueue"))}</h2>
            <Link href="/dashboard/queue" className="text-xs font-medium text-brand-600 hover:underline">Manage queue</Link>
          </div>
          <div className="mt-4 divide-y divide-slate-100 dark:divide-slate-800">
            {data?.live_queue.length === 0 && <p className="py-6 text-center text-sm text-slate-400">Queue is empty right now.</p>}
            {data?.live_queue.map((q) => (
              <div key={q.id} className="flex items-center justify-between py-3 text-sm">
                <div className="flex items-center gap-3">
                  <span className="queue-number text-lg font-bold text-brand-600 dark:text-brand-400">{q.ticket_number}</span>
                  <span className="text-xs text-slate-500">{q.source}</span>
                </div>
                <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${q.status === "SERVING" || q.status === "CALLED" ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"}`}>
                  {q.status}
                </span>
              </div>
            ))}
          </div>
        </section>
      </div>
    </DashboardShell>
  );
}
