"use client";

import { useQuery } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

export default function StaffSchedulePage() {
  const { data: exceptions = [] } = useQuery<Array<{ id: string; exception_date: string; is_closed: boolean; reason: string }>>({
    queryKey: ["schedule-exceptions"],
    queryFn: () => apiRequest("/schedule-exceptions"),
  });

  return (
    <DashboardShell title="Schedule & Exceptions" mode="staff">
      <div className="rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="text-base font-semibold">Upcoming Holidays / Exceptions</h2>
        <div className="mt-4 divide-y divide-slate-100 text-sm dark:divide-slate-800">
          {exceptions.length === 0 && <p className="py-6 text-slate-400">No schedule exceptions configured.</p>}
          {exceptions.map((e) => (
            <div key={e.id} className="flex justify-between py-2.5">
              <span className="font-medium">{e.exception_date}</span>
              <span className="text-slate-500">{e.reason || (e.is_closed ? "Closed" : "Modified hours")}</span>
            </div>
          ))}
        </div>
      </div>
    </DashboardShell>
  );
}
