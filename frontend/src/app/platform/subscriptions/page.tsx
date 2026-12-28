"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PlatformShell } from "@/components/platform-shell";
import { apiRequest } from "@/lib/api";

interface PlanItem {
  id: string;
  code: string;
  name: string;
  monthly_price_etb: string;
  monthly_price_usd: string;
  max_branches: number | null;
  max_staff: number | null;
  max_monthly_appointments: number | null;
  is_active: boolean;
}

interface TenantSub {
  organization_id: string;
  organization_name: string;
  organization_status: string;
  plan: string;
  status: string;
  currency: string;
  monthly_price: string;
  external_provider: string;
}

export default function PlatformSubscriptionsPage() {
  const qc = useQueryClient();
  const [feedback, setFeedback] = useState<string | null>(null);

  const plansQuery = useQuery({
    queryKey: ["platform-plans"],
    queryFn: () => apiRequest<PlanItem[]>("/platform/subscriptions/plans"),
  });

  const subsQuery = useQuery({
    queryKey: ["platform-subscriptions"],
    queryFn: () => apiRequest<{ items: TenantSub[]; total: number }>("/platform/subscriptions"),
  });

  const updateSubMut = useMutation({
    mutationFn: ({ orgId, plan, status }: { orgId: string; plan: string; status: string }) =>
      apiRequest(`/platform/subscriptions/${orgId}`, {
        method: "PATCH",
        body: JSON.stringify({ plan, status, reason: "Updated via Platform Super Admin console" }),
      }),
    onSuccess: () => {
      setFeedback("Tenant subscription updated.");
      qc.invalidateQueries({ queryKey: ["platform-subscriptions"] });
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  return (
    <PlatformShell title="Subscriptions & Plans" subtitle="Manage global plan tiers and tenant subscription states (no live payments executed)">
      {feedback && <div className="mb-4 rounded-lg border bg-white px-4 py-2 text-sm dark:border-slate-700 dark:bg-slate-900">{feedback}</div>}

      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {plansQuery.data?.map((p) => (
          <div key={p.id} className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between">
              <span className="font-semibold">{p.name}</span>
              <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[10px] dark:bg-slate-800">{p.code}</span>
            </div>
            <div className="mt-2 text-lg font-bold text-brand-600">{p.monthly_price_etb} ETB/mo</div>
            <div className="text-xs text-slate-500">${p.monthly_price_usd} USD/mo</div>
            <ul className="mt-3 space-y-1 text-xs text-slate-600 dark:text-slate-300">
              <li>Branches: {p.max_branches ?? "Custom"}</li>
              <li>Staff: {p.max_staff ?? "Custom"}</li>
              <li>Appts/mo: {p.max_monthly_appointments ?? "Custom"}</li>
            </ul>
          </div>
        ))}
      </div>

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <table className="w-full min-w-[700px] text-left text-sm">
          <thead className="border-b bg-slate-50 text-xs font-semibold uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
            <tr>
              <th className="px-4 py-3">Business</th>
              <th className="px-4 py-3">Plan</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Price</th>
              <th className="px-4 py-3">Provider</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {subsQuery.isLoading && <tr><td colSpan={5} className="px-4 py-8 text-center text-slate-500">Loading subscriptions...</td></tr>}
            {subsQuery.data?.items.map((s) => (
              <tr key={s.organization_id}>
                <td className="px-4 py-3 font-medium">{s.organization_name}</td>
                <td className="px-4 py-3">
                  <select
                    value={s.plan}
                    onChange={(e) => updateSubMut.mutate({ orgId: s.organization_id, plan: e.target.value, status: s.status })}
                    className="rounded border px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950"
                  >
                    {["FREE", "STARTER", "PRO", "BUSINESS"].map((p) => <option key={p} value={p}>{p}</option>)}
                  </select>
                </td>
                <td className="px-4 py-3">
                  <select
                    value={s.status}
                    onChange={(e) => updateSubMut.mutate({ orgId: s.organization_id, plan: s.plan, status: e.target.value })}
                    className="rounded border px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950"
                  >
                    {["TRIALING", "ACTIVE", "PAST_DUE", "SUSPENDED", "CANCELLED"].map((st) => <option key={st} value={st}>{st}</option>)}
                  </select>
                </td>
                <td className="px-4 py-3 text-xs">{s.monthly_price} {s.currency}</td>
                <td className="px-4 py-3 text-xs text-slate-500">{s.external_provider}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </PlatformShell>
  );
}
