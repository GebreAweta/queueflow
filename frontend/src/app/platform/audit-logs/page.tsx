"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { PlatformShell } from "@/components/platform-shell";
import { apiRequest } from "@/lib/api";

interface AuditEntry {
  id: string;
  actor_email: string | null;
  action: string;
  target_type: string;
  target_id: string | null;
  outcome: string;
  request_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export default function PlatformAuditLogsPage() {
  const [actionFilter, setActionFilter] = useState("");
  const [page, setPage] = useState(1);

  const params = new URLSearchParams({ page: String(page), page_size: "25" });
  if (actionFilter.trim()) params.set("action", actionFilter.trim());

  const { data, isLoading } = useQuery({
    queryKey: ["platform-audit-logs", actionFilter, page],
    queryFn: () => apiRequest<{ items: AuditEntry[]; total: number }>(`/platform/audit-logs?${params}`),
  });

  return (
    <PlatformShell title="Platform Audit Logs" subtitle="Immutable, redacted record of privileged administrative actions">
      <div className="mb-4">
        <input
          value={actionFilter}
          onChange={(e) => { setActionFilter(e.target.value); setPage(1); }}
          placeholder="Filter by action (e.g., BUSINESS_SUSPEND)..."
          className="w-full max-w-sm rounded-lg border bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
        />
      </div>

      <div className="overflow-x-auto rounded-xl border bg-white dark:border-slate-800 dark:bg-slate-900">
        <table className="w-full min-w-[760px] text-left text-xs">
          <thead className="border-b bg-slate-50 font-semibold uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
            <tr>
              <th className="px-4 py-3">Timestamp</th>
              <th className="px-4 py-3">Actor</th>
              <th className="px-4 py-3">Action</th>
              <th className="px-4 py-3">Target</th>
              <th className="px-4 py-3">Outcome</th>
              <th className="px-4 py-3">Metadata</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {isLoading && <tr><td colSpan={6} className="px-4 py-8 text-center text-slate-500">Loading audit logs...</td></tr>}
            {data?.items.length === 0 && <tr><td colSpan={6} className="px-4 py-8 text-center text-slate-500">No audit entries found.</td></tr>}
            {data?.items.map((a) => (
              <tr key={a.id}>
                <td className="whitespace-nowrap px-4 py-3 text-slate-500">{new Date(a.created_at).toLocaleString()}</td>
                <td className="px-4 py-3">{a.actor_email || "system"}</td>
                <td className="px-4 py-3 font-mono font-semibold">{a.action}</td>
                <td className="px-4 py-3">{a.target_type} {a.target_id ? `(${a.target_id.slice(0, 8)})` : ""}</td>
                <td className="px-4 py-3">
                  <span className="rounded bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700">{a.outcome}</span>
                </td>
                <td className="max-w-xs truncate px-4 py-3 font-mono text-[11px] text-slate-500">{JSON.stringify(a.metadata)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </PlatformShell>
  );
}
