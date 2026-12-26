"use client";

import { useQuery } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

export default function AdminSubscriptionsPage() {
  const { data = [] } = useQuery<Array<{ id: string; organization_name: string; plan: string; status: string; monthly_price: string; currency: string }>>({
    queryKey: ["admin-subscriptions"],
    queryFn: () => apiRequest("/admin/subscriptions"),
  });

  return (
    <DashboardShell title="Subscriptions" mode="admin">
      <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <div className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
          {data.map((s) => (
            <div key={s.id} className="flex items-center justify-between py-3">
              <span className="font-medium">{s.organization_name}</span>
              <span>{s.plan} ({s.status})</span>
              <span className="font-semibold">{s.monthly_price} {s.currency}</span>
            </div>
          ))}
        </div>
      </div>
    </DashboardShell>
  );
}
