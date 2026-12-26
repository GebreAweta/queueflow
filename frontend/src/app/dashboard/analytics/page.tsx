"use client";

import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { DashboardShell } from "@/components/dashboard-shell";
import { API_BASE, apiRequest } from "@/lib/api";

interface AnalyticsData {
  range: { start: string; end: string; timezone: string };
  metrics: {
    average_wait_minutes: number;
    median_wait_minutes: number;
    average_service_minutes: number;
    queue_abandonment_rate: number;
    appointment_completion_rate: number;
    no_show_rate: number;
    total_appointments: number;
    total_tickets: number;
  };
  metric_definitions: Record<string, string>;
  peak_hours: Array<{ hour: string; count: number }>;
  daily_trends: Array<{ date: string; appointments: number; walk_ins: number; completed: number }>;
  service_demand: Array<{ service: string; count: number }>;
  branch_performance: Array<{ branch: string; appointments: number; tickets: number; completed: number }>;
}

export default function AnalyticsPage() {
  const { data, isLoading } = useQuery<AnalyticsData>({
    queryKey: ["dashboard-analytics"],
    queryFn: () => apiRequest<AnalyticsData>("/dashboard/analytics"),
  });

  const kpis = data
    ? [
        ["Avg Wait", `${data.metrics.average_wait_minutes}m`],
        ["Median Wait", `${data.metrics.median_wait_minutes}m`],
        ["Avg Service", `${data.metrics.average_service_minutes}m`],
        ["Completion Rate", `${data.metrics.appointment_completion_rate}%`],
        ["No-Show Rate", `${data.metrics.no_show_rate}%`],
        ["Abandonment Rate", `${data.metrics.queue_abandonment_rate}%`],
      ]
    : [];

  return (
    <DashboardShell title="Operational Analytics">
      {isLoading && <p className="text-sm text-slate-500">Loading analytics...</p>}
      {data && (
        <div className="space-y-6">
          <div className="flex items-center justify-between">
            <p className="text-xs text-slate-500">
              {data.range.start} to {data.range.end} ({data.range.timezone})
            </p>
            <button
              type="button"
              onClick={async () => {
                const res = await fetch(`${API_BASE}/dashboard/analytics/export`, { credentials: "include" });
                if (!res.ok) return;
                const blob = await res.blob();
                const url = URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = `queueflow-analytics-${data.range.start}-to-${data.range.end}.csv`;
                a.click();
                URL.revokeObjectURL(url);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900"
            >
              <Download className="h-3.5 w-3.5" /> Export CSV
            </button>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
            {kpis.map(([label, val]) => (
              <div key={label} className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                <p className="text-xs text-slate-500">{label}</p>
                <p className="queue-number mt-1 text-2xl font-bold">{val}</p>
              </div>
            ))}
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <h2 className="mb-4 text-sm font-semibold">Daily Volume Trend</h2>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={data.daily_trends}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="appointments" stroke="#2563eb" strokeWidth={2} />
                    <Line type="monotone" dataKey="walk_ins" stroke="#059669" strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <h2 className="mb-4 text-sm font-semibold">Peak Hours ({data.range.timezone})</h2>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.peak_hours}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="hour" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="count" fill="#2563eb" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <h2 className="mb-3 text-sm font-semibold">Service Demand</h2>
              <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
                {data.service_demand.length === 0 && <p className="py-4 text-slate-400">No demand data yet.</p>}
                {data.service_demand.map((s) => (
                  <div key={s.service} className="flex justify-between py-2">
                    <span className="font-medium">{s.service}</span>
                    <span className="queue-number font-bold">{s.count}</span>
                  </div>
                ))}
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <h2 className="mb-3 text-sm font-semibold">Branch Performance</h2>
              <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
                {data.branch_performance.length === 0 && <p className="py-4 text-slate-400">No branch data yet.</p>}
                {data.branch_performance.map((b) => (
                  <div key={b.branch} className="flex justify-between py-2">
                    <span className="font-medium">{b.branch}</span>
                    <span className="text-slate-500">
                      {b.appointments} appts &middot; {b.tickets} tickets &middot; {b.completed} done
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="text-sm font-semibold">Metric Definitions</h2>
            <dl className="mt-3 grid gap-2 text-xs text-slate-600 sm:grid-cols-2 dark:text-slate-400">
              {Object.entries(data.metric_definitions).map(([k, v]) => (
                <div key={k}><strong className="text-slate-800 dark:text-slate-200">{k}:</strong> {v}</div>
              ))}
            </dl>
          </div>
        </div>
      )}
    </DashboardShell>
  );
}
