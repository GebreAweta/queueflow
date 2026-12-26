"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";
import { formatLocalTime } from "@/lib/utils";

interface AppointmentItem {
  id: string;
  reference_code: string;
  customer_name: string;
  service_name: string;
  service_color: string;
  staff_name: string;
  start_time: string;
  duration_minutes: number;
  status: string;
  timezone: string;
}

export default function CalendarPage() {
  const [selectedDate, setSelectedDate] = useState(() => new Date().toISOString().slice(0, 10));
  const { data } = useQuery<{ items: AppointmentItem[] }>({
    queryKey: ["calendar-day", selectedDate],
    queryFn: () => apiRequest(`/appointments?date=${selectedDate}&page_size=100`),
  });

  return (
    <DashboardShell title="Scheduling Calendar">
      <div className="mb-4 flex items-center gap-3">
        <label className="text-sm font-medium">Date:</label>
        <input
          type="date"
          value={selectedDate}
          onChange={(e) => setSelectedDate(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900"
        />
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <h2 className="text-base font-semibold">Daily Timeline — {selectedDate}</h2>
        <div className="mt-4 space-y-3">
          {(data?.items.length ?? 0) === 0 && (
            <p className="py-10 text-center text-sm text-slate-400">No appointments scheduled for this day.</p>
          )}
          {data?.items.map((a) => (
            <div
              key={a.id}
              className="flex items-center justify-between rounded-xl border-l-4 bg-slate-50 p-4 dark:bg-slate-800/60"
              style={{ borderLeftColor: a.service_color || "#2563eb" }}
            >
              <div>
                <p className="queue-number text-sm font-bold">
                  {formatLocalTime(a.start_time, a.timezone)} ({a.duration_minutes}m)
                </p>
                <p className="text-sm font-medium">{a.customer_name} — {a.service_name}</p>
                <p className="text-xs text-slate-500">Staff: {a.staff_name} &middot; {a.reference_code}</p>
              </div>
              <span className="rounded-full bg-white px-3 py-1 text-xs font-semibold shadow-sm dark:bg-slate-900">
                {a.status}
              </span>
            </div>
          ))}
        </div>
      </div>
    </DashboardShell>
  );
}
