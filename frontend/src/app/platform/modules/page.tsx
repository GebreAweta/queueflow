"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PlatformShell } from "@/components/platform-shell";
import { apiRequest } from "@/lib/api";

interface GlobalModule {
  id: string;
  module_key: string;
  name: string;
  description: string;
  is_available: boolean;
  default_enabled: boolean;
  dependencies: string[];
  min_plan_code: string;
  active_tenants: number;
}

export default function PlatformModulesPage() {
  const qc = useQueryClient();
  const [feedback, setFeedback] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["platform-modules"],
    queryFn: () => apiRequest<GlobalModule[]>("/platform/modules"),
  });

  const updateMut = useMutation({
    mutationFn: ({ key, patch }: { key: string; patch: Record<string, unknown> }) =>
      apiRequest(`/platform/modules/${key}`, { method: "PATCH", body: JSON.stringify(patch) }),
    onSuccess: () => {
      setFeedback("Module registry updated.");
      qc.invalidateQueries({ queryKey: ["platform-modules"] });
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  return (
    <PlatformShell title="Global Module Registry" subtitle="Control platform availability, plan requirements, and module dependencies">
      {feedback && <div className="mb-4 rounded-lg border bg-white px-4 py-2 text-sm dark:border-slate-700 dark:bg-slate-900">{feedback}</div>}

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="border-b bg-slate-50 text-xs font-semibold uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
            <tr>
              <th className="px-4 py-3">Module</th>
              <th className="px-4 py-3">Dependencies</th>
              <th className="px-4 py-3">Min Plan</th>
              <th className="px-4 py-3">Active Tenants</th>
              <th className="px-4 py-3 text-right">Availability</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {isLoading && <tr><td colSpan={5} className="px-4 py-8 text-center text-slate-500">Loading modules...</td></tr>}
            {data?.map((m) => (
              <tr key={m.module_key}>
                <td className="px-4 py-3">
                  <div className="font-semibold">{m.name}</div>
                  <div className="text-xs text-slate-500">{m.description}</div>
                </td>
                <td className="px-4 py-3 text-xs">{m.dependencies.length ? m.dependencies.join(", ") : "None"}</td>
                <td className="px-4 py-3">
                  <select
                    value={m.min_plan_code}
                    onChange={(e) => updateMut.mutate({ key: m.module_key, patch: { min_plan_code: e.target.value } })}
                    className="rounded border px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950"
                  >
                    {["FREE", "STARTER", "PRO", "BUSINESS"].map((p) => <option key={p} value={p}>{p}</option>)}
                  </select>
                </td>
                <td className="px-4 py-3 text-xs font-medium">{m.active_tenants}</td>
                <td className="px-4 py-3 text-right">
                  <button
                    type="button"
                    onClick={() => updateMut.mutate({ key: m.module_key, patch: { is_available: !m.is_available } })}
                    className={`rounded-full px-3 py-1 text-xs font-semibold ${m.is_available ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700"}`}
                  >
                    {m.is_available ? "Available" : "Disabled"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </PlatformShell>
  );
}
