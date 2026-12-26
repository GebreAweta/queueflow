"use client";

import { useQuery } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

export default function AdminOverviewPage() {
  const { data, error } = useQuery<{ database: string; redis: string; organizations_total: number; users_total: number }>({
    queryKey: ["admin-health"],
    queryFn: () => apiRequest("/admin/system-health"),
  });

  return (
    <DashboardShell title="Platform Admin" mode="admin">
      {error && <div className="rounded-xl bg-red-50 p-4 text-sm text-red-700">Platform administrator access required.</div>}
      {data && (
        <div className="grid gap-4 sm:grid-cols-4">
          <div className="rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900"><p className="text-xs text-slate-500">Database</p><p className="mt-1 text-xl font-bold uppercase text-emerald-600">{data.database}</p></div>
          <div className="rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900"><p className="text-xs text-slate-500">Redis</p><p className="mt-1 text-xl font-bold uppercase">{data.redis}</p></div>
          <div className="rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900"><p className="text-xs text-slate-500">Organizations</p><p className="mt-1 text-2xl font-bold">{data.organizations_total}</p></div>
          <div className="rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900"><p className="text-xs text-slate-500">Users</p><p className="mt-1 text-2xl font-bold">{data.users_total}</p></div>
        </div>
      )}
    </DashboardShell>
  );
}
