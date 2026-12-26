"use client";

import { useQuery } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

export default function AdminBusinessesPage() {
  const { data = [] } = useQuery<Array<{ id: string; name: string; slug: string; default_currency: string; default_timezone: string }>>({
    queryKey: ["admin-businesses"],
    queryFn: () => apiRequest("/admin/businesses"),
  });

  return (
    <DashboardShell title="Businesses" mode="admin">
      <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <div className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
          {data.map((b) => (
            <div key={b.id} className="flex justify-between py-3">
              <div><p className="font-semibold">{b.name}</p><p className="text-xs text-slate-500">/{b.slug}</p></div>
              <span className="text-xs text-slate-500">{b.default_currency} &middot; {b.default_timezone}</span>
            </div>
          ))}
        </div>
      </div>
    </DashboardShell>
  );
}
