"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PlatformShell } from "@/components/platform-shell";
import { apiRequest } from "@/lib/api";

interface PlatformAnalytics {
  range_days: number;
  appointments: {
    total: number;
    completed: number;
    cancelled: number;
    no_show: number;
    completion_rate_pct: number;
    cancellation_rate_pct: number;
    no_show_rate_pct: number;
  };
  queues: { total_tickets: number; avg_estimated_wait_minutes: number };
  verified_revenue: { currency: string; amount: string }[];
  module_adoption: { module_key: string; tenants: number }[];
  notifications: { total: number; failed: number; failure_rate_pct: number };
}

export default function PlatformAnalyticsPage() {
  const [days, setDays] = useState(30);
  const { data, isLoading } = useQuery({
    queryKey: ["platform-analytics", days],
    queryFn: () => apiRequest<PlatformAnalytics>(`/platform/analytics?days=${days}`),
  });

  return (
    <PlatformShell title="Platform Analytics" subtitle="Aggregated cross-tenant operational metrics (zero customer PII exposed)">
      <div className="mb-4 flex justify-end">
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded-lg border bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900">
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
          <option value={365}>Last 365 days</option>
        </select>
      </div>

      {isLoading && <div className="py-10 text-center text-sm text-slate-500">Loading analytics...</div>}
      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="text-xs text-slate-500">Appointments ({data.range_days}d)</div>
              <div className="mt-1 text-2xl font-bold">{data.appointments.total}</div>
              <div className="text-xs text-slate-500">{data.appointments.completion_rate_pct}% completed · {data.appointments.no_show_rate_pct}% no-show</div>
            </div>
            <div className="rounded-xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="text-xs text-slate-500">Queue Tickets</div>
              <div className="mt-1 text-2xl font-bold">{data.queues.total_tickets}</div>
              <div className="text-xs text-slate-500">Est. avg wait: {data.queues.avg_estimated_wait_minutes} min</div>
            </div>
            <div className="rounded-xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="text-xs text-slate-500">Verified PAID Revenue</div>
              {data.verified_revenue.length === 0 ? (
                <div className="mt-2 text-sm font-medium text-slate-500">0.00 (no paid invoices)</div>
              ) : (
                data.verified_revenue.map((r) => (
                  <div key={r.currency} className="mt-1 text-xl font-bold">{r.amount} {r.currency}</div>
                ))
              )}
            </div>
            <div className="rounded-xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="text-xs text-slate-500">Notification Failure Rate</div>
              <div className="mt-1 text-2xl font-bold">{data.notifications.failure_rate_pct}%</div>
              <div className="text-xs text-slate-500">{data.notifications.failed} failed of {data.notifications.total}</div>
            </div>
          </div>

          <div className="mt-6 rounded-xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="mb-4 text-sm font-semibold">Module Adoption Across Tenants</h2>
            {data.module_adoption.length === 0 ? (
              <p className="py-6 text-center text-sm text-slate-500">No module adoption data yet.</p>
            ) : (
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.module_adoption}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="module_key" tick={{ fontSize: 11 }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="tenants" fill="#059669" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        </>
      )}
    </PlatformShell>
  );
}
