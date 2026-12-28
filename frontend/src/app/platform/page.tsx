"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Building2, Users, CreditCard, CalendarCheck, ListOrdered, Activity } from "lucide-react";
import { PlatformShell } from "@/components/platform-shell";
import { apiRequest } from "@/lib/api";

interface PlatformDashboard {
  range_days: number;
  kpis: Record<string, number>;
  businesses_by_industry: { business_type: string; count: number }[];
  subscription_distribution: { plan: string; count: number }[];
  recent_businesses: {
    id: string;
    name: string;
    slug: string;
    business_type_slug: string;
    status: string;
    created_at: string;
  }[];
  recent_audit_actions: {
    id: string;
    action: string;
    target_type: string;
    target_id: string | null;
    outcome: string;
    created_at: string;
  }[];
  health: Record<string, { status: string }>;
}

const PIE_COLORS = ["#2563eb", "#059669", "#d97706", "#7c3aed", "#dc2626", "#0891b2"];

export default function PlatformOverviewPage() {
  const [days, setDays] = useState(30);
  const { data, isLoading, error } = useQuery({
    queryKey: ["platform-dashboard", days],
    queryFn: () => apiRequest<PlatformDashboard>(`/platform/dashboard?days=${days}`),
  });

  const kpis = data?.kpis;

  return (
    <PlatformShell title="Platform Overview" subtitle="Live cross-tenant operational metrics from PostgreSQL and Redis">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {data?.health &&
            Object.entries(data.health).map(([svc, info]) => (
              <span
                key={svc}
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                  info.status === "healthy"
                    ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300"
                    : "bg-red-50 text-red-700 dark:bg-red-950/50 dark:text-red-300"
                }`}
              >
                <Activity className="h-3 w-3" />
                {svc}: {info.status}
              </span>
            ))}
        </div>
        <select
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900"
        >
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
          <option value={365}>Last 365 days</option>
        </select>
      </div>

      {isLoading && <div className="py-12 text-center text-sm text-slate-500">Loading platform metrics...</div>}
      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          Failed to load platform dashboard: {(error as Error).message}
        </div>
      )}

      {kpis && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {[
              { label: "Total Businesses", value: kpis.total_businesses, sub: `${kpis.active_businesses} active · ${kpis.suspended_businesses} suspended`, icon: Building2 },
              { label: "Total Users", value: kpis.total_users, sub: `${kpis.pending_businesses} pending approvals`, icon: Users },
              { label: "Subscriptions", value: kpis.active_subscriptions, sub: `${kpis.trial_subscriptions} on trial`, icon: CreditCard },
              { label: "Appointments", value: kpis.total_appointments, sub: `${kpis.total_branches} branches`, icon: CalendarCheck },
              { label: "Queue Tickets", value: kpis.total_queue_tickets, sub: `${kpis.total_reservations} reservations`, icon: ListOrdered },
            ].map((card) => {
              const Icon = card.icon;
              return (
                <div
                  key={card.label}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900"
                >
                  <div className="flex items-center justify-between text-xs font-medium text-slate-500">
                    <span>{card.label}</span>
                    <Icon className="h-4 w-4 text-brand-600" />
                  </div>
                  <div className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">{card.value}</div>
                  <div className="mt-1 text-xs text-slate-500">{card.sub}</div>
                </div>
              );
            })}
          </div>

          <div className="mt-6 grid gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <h2 className="mb-4 text-sm font-semibold text-slate-900 dark:text-white">Businesses by Industry</h2>
              {data.businesses_by_industry.length === 0 ? (
                <p className="py-8 text-center text-sm text-slate-500">No businesses registered yet.</p>
              ) : (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.businesses_by_industry}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="business_type" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#2563eb" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <h2 className="mb-4 text-sm font-semibold text-slate-900 dark:text-white">Subscription Distribution</h2>
              {data.subscription_distribution.length === 0 ? (
                <p className="py-8 text-center text-sm text-slate-500">No subscriptions yet.</p>
              ) : (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={data.subscription_distribution} dataKey="count" nameKey="plan" outerRadius={90} label>
                        {data.subscription_distribution.map((_, idx) => (
                          <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          </div>

          <div className="mt-6 grid gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-white">Recent Business Registrations</h2>
                <Link href="/platform/businesses" className="text-xs font-medium text-brand-600 hover:underline">
                  View all
                </Link>
              </div>
              <div className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.recent_businesses.map((b) => (
                  <div key={b.id} className="flex items-center justify-between py-2.5 text-sm">
                    <div>
                      <div className="font-medium text-slate-900 dark:text-white">{b.name}</div>
                      <div className="text-xs text-slate-500">{b.business_type_slug} · /{b.slug}</div>
                    </div>
                    <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                      b.status === "ACTIVE" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"
                    }`}>
                      {b.status}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-white">Recent Platform Audit Actions</h2>
                <Link href="/platform/audit-logs" className="text-xs font-medium text-brand-600 hover:underline">
                  View logs
                </Link>
              </div>
              <div className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.recent_audit_actions.length === 0 ? (
                  <p className="py-6 text-center text-xs text-slate-500">No platform audit entries recorded yet.</p>
                ) : (
                  data.recent_audit_actions.map((a) => (
                    <div key={a.id} className="flex items-center justify-between py-2.5 text-xs">
                      <div>
                        <div className="font-mono font-semibold text-slate-800 dark:text-slate-200">{a.action}</div>
                        <div className="text-slate-500">{a.target_type} {a.target_id ? `· ${a.target_id.slice(0, 8)}` : ""}</div>
                      </div>
                      <span className="text-slate-400">{new Date(a.created_at).toLocaleString()}</span>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </>
      )}
    </PlatformShell>
  );
}
