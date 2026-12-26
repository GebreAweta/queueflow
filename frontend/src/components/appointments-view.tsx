"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";
import { formatLocalDateTime } from "@/lib/utils";

interface AppointmentItem {
  id: string;
  reference_code: string;
  customer_name: string;
  customer_phone: string | null;
  service_name: string;
  staff_name: string;
  branch_name: string;
  timezone: string;
  start_time: string;
  duration_minutes: number;
  status: string;
}

export function AppointmentsView({ mode = "business" }: { mode?: "business" | "staff" }) {
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const { data, isLoading } = useQuery<{ items: AppointmentItem[]; total: number }>({
    queryKey: ["appointments", statusFilter],
    queryFn: () => apiRequest(`/appointments${statusFilter ? `?status=${statusFilter}` : ""}`),
  });

  const action = useMutation({
    mutationFn: ({ id, op }: { id: string; op: "check-in" | "cancel" | "no-show" }) =>
      apiRequest(`/appointments/${id}/${op}`, { method: "POST", body: JSON.stringify({}) }),
    onSuccess: (_res, vars) => {
      setMsg(
        vars.op === "check-in"
          ? "Checked in successfully! Queue ticket issued."
          : "Appointment updated."
      );
      qc.invalidateQueries({ queryKey: ["appointments"] });
      qc.invalidateQueries({ queryKey: ["queues"] });
    },
    onError: (e: Error) => setMsg(e.message),
  });

  return (
    <DashboardShell title="Appointments" mode={mode}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {["", "CONFIRMED", "CHECKED_IN", "IN_SERVICE", "COMPLETED", "CANCELLED", "NO_SHOW"].map((s) => (
            <button
              key={s || "ALL"}
              onClick={() => setStatusFilter(s)}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium ${
                statusFilter === s
                  ? "border-brand-600 bg-brand-600 text-white"
                  : "border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900"
              }`}
            >
              {s || "ALL"}
            </button>
          ))}
        </div>
        <span className="text-xs text-slate-500">Total: {data?.total ?? 0}</span>
      </div>

      {msg && (
        <div className="mb-4 rounded-xl border border-brand-200 bg-brand-50 px-4 py-2 text-sm text-brand-900">
          {msg}
        </div>
      )}

      <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-800/50">
            <tr>
              <th className="px-4 py-3">Ref</th>
              <th className="px-4 py-3">Date &amp; Time</th>
              <th className="px-4 py-3">Customer</th>
              <th className="px-4 py-3">Service</th>
              <th className="px-4 py-3">Staff</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {isLoading && (
              <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-400">Loading...</td></tr>
            )}
            {!isLoading && (data?.items.length ?? 0) === 0 && (
              <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-400">No appointments found.</td></tr>
            )}
            {data?.items.map((a) => (
              <tr key={a.id}>
                <td className="queue-number px-4 py-3 font-semibold">{a.reference_code}</td>
                <td className="px-4 py-3 text-xs">{formatLocalDateTime(a.start_time, a.timezone)}</td>
                <td className="px-4 py-3">
                  <div className="font-medium">{a.customer_name}</div>
                  <div className="text-xs text-slate-500">{a.customer_phone}</div>
                </td>
                <td className="px-4 py-3">{a.service_name}</td>
                <td className="px-4 py-3">{a.staff_name}</td>
                <td className="px-4 py-3">
                  <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium dark:bg-slate-800">{a.status}</span>
                </td>
                <td className="px-4 py-3 text-right">
                  <div className="inline-flex gap-1.5">
                    {a.status === "CONFIRMED" && (
                      <>
                        <button
                          onClick={() => action.mutate({ id: a.id, op: "check-in" })}
                          className="rounded-md bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white"
                        >
                          Check In
                        </button>
                        <button
                          onClick={() => action.mutate({ id: a.id, op: "no-show" })}
                          className="rounded-md border border-slate-300 px-2 py-1 text-xs dark:border-slate-700"
                        >
                          No-Show
                        </button>
                        <button
                          onClick={() => action.mutate({ id: a.id, op: "cancel" })}
                          className="rounded-md border border-red-200 px-2 py-1 text-xs text-red-600"
                        >
                          Cancel
                        </button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </DashboardShell>
  );
}
