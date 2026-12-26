"use client";

import { useQuery } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

export default function AdminAuditLogsPage() {
  const { data = [] } = useQuery<Array<{ id: string; action: string; resource_type: string; created_at: string }>>({
    queryKey: ["admin-audit-logs"],
    queryFn: () => apiRequest("/admin/audit-logs"),
  });

  return (
    <DashboardShell title="Audit Logs" mode="admin">
      <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
          {data.map((l) => (
            <div key={l.id} className="flex justify-between py-2.5">
              <span className="font-semibold">{l.action}</span>
              <span className="text-slate-500">{l.resource_type}</span>
              <span className="text-slate-400">{new Date(l.created_at).toLocaleString()}</span>
            </div>
          ))}
        </div>
      </div>
    </DashboardShell>
  );
}
