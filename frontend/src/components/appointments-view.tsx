"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Plus, X } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";
import { formatLocalDateTime } from "@/lib/utils";

interface BranchItem { id: string; name: string; }
interface ServiceItem { id: string; name: string; }
interface StaffItem { id: string; display_name: string; }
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
  const [err, setErr] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [rescheduleTarget, setRescheduleTarget] = useState<AppointmentItem | null>(null);
  const [newDateTime, setNewDateTime] = useState("");

  const [form, setForm] = useState({
    branch_id: "",
    service_id: "",
    staff_id: "",
    customer_name: "",
    customer_phone: "",
    customer_email: "",
    start_time: "",
    notes: "",
  });

  const { data, isLoading } = useQuery<{ items: AppointmentItem[]; total: number }>({
    queryKey: ["appointments", statusFilter],
    queryFn: () => apiRequest(`/appointments${statusFilter ? `?status=${statusFilter}` : ""}`),
  });
  const { data: branches = [] } = useQuery<BranchItem[]>({ queryKey: ["branches"], queryFn: () => apiRequest<BranchItem[]>("/branches") });
  const { data: services = [] } = useQuery<ServiceItem[]>({ queryKey: ["services"], queryFn: () => apiRequest<ServiceItem[]>("/services") });
  const { data: staff = [] } = useQuery<StaffItem[]>({ queryKey: ["staff"], queryFn: () => apiRequest<StaffItem[]>("/staff") });

  const createMut = useMutation({
    mutationFn: () =>
      apiRequest("/appointments", {
        method: "POST",
        body: JSON.stringify({
          branch_id: form.branch_id || branches[0]?.id,
          service_id: form.service_id || services[0]?.id,
          staff_id: form.staff_id || undefined,
          customer_name: form.customer_name,
          customer_phone: form.customer_phone || undefined,
          customer_email: form.customer_email || undefined,
          start_time: new Date(form.start_time).toISOString(),
          notes: form.notes,
        }),
      }),
    onSuccess: () => {
      setMsg("Appointment created.");
      setErr(null);
      setShowCreate(false);
      setForm({ branch_id: "", service_id: "", staff_id: "", customer_name: "", customer_phone: "", customer_email: "", start_time: "", notes: "" });
      qc.invalidateQueries({ queryKey: ["appointments"] });
    },
    onError: (e: Error) => { setMsg(null); setErr(e.message); },
  });

  const action = useMutation({
    mutationFn: ({ id, op }: { id: string; op: "check-in" | "cancel" | "no-show" }) =>
      apiRequest(`/appointments/${id}/${op}`, { method: "POST", body: JSON.stringify({}) }),
    onSuccess: (_res, vars) => {
      setErr(null);
      setMsg(vars.op === "check-in" ? "Checked in! Queue ticket issued." : "Appointment updated.");
      qc.invalidateQueries({ queryKey: ["appointments"] });
      qc.invalidateQueries({ queryKey: ["queues"] });
    },
    onError: (e: Error) => { setMsg(null); setErr(e.message); },
  });

  const rescheduleMut = useMutation({
    mutationFn: () =>
      apiRequest(`/appointments/${rescheduleTarget!.id}/reschedule`, {
        method: "POST",
        body: JSON.stringify({ new_start_time: new Date(newDateTime).toISOString(), reason: "Rescheduled by staff" }),
      }),
    onSuccess: () => {
      setMsg("Appointment rescheduled.");
      setErr(null);
      setRescheduleTarget(null);
      setNewDateTime("");
      qc.invalidateQueries({ queryKey: ["appointments"] });
    },
    onError: (e: Error) => { setMsg(null); setErr(e.message); },
  });

  return (
    <DashboardShell title="Appointments" mode={mode}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {["", "CONFIRMED", "CHECKED_IN", "IN_SERVICE", "COMPLETED", "CANCELLED", "NO_SHOW"].map((s) => (
            <button
              key={s || "ALL"}
              onClick={() => setStatusFilter(s)}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium ${statusFilter === s ? "border-brand-600 bg-brand-600 text-white" : "border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900"}`}
            >
              {s || "ALL"}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-3">
          <span className="text-xs text-slate-500">Total: {data?.total ?? 0}</span>
          <button type="button" onClick={() => setShowCreate((v) => !v)} className="inline-flex items-center gap-1 rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-700">
            <Plus className="h-3.5 w-3.5" /> New Appointment
          </button>
        </div>
      </div>

      {msg && <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm text-emerald-800">{msg}</div>}
      {err && <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">{err}</div>}

      {showCreate && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="mb-6 grid gap-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:grid-cols-2 lg:grid-cols-4 dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="flex items-center justify-between sm:col-span-2 lg:col-span-4">
            <h2 className="text-sm font-semibold">Create Appointment</h2>
            <button type="button" onClick={() => setShowCreate(false)} className="text-slate-400"><X className="h-4 w-4" /></button>
          </div>
          <label className="block text-xs font-medium">
            Branch *
            <select value={form.branch_id || branches[0]?.id || ""} onChange={(e) => setForm({ ...form, branch_id: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
              {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          </label>
          <label className="block text-xs font-medium">
            Service *
            <select value={form.service_id || services[0]?.id || ""} onChange={(e) => setForm({ ...form, service_id: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
              {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <label className="block text-xs font-medium">
            Staff (optional)
            <select value={form.staff_id} onChange={(e) => setForm({ ...form, staff_id: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
              <option value="">First Available</option>
              {staff.map((st) => <option key={st.id} value={st.id}>{st.display_name}</option>)}
            </select>
          </label>
          <label className="block text-xs font-medium">
            Start Date &amp; Time *
            <input type="datetime-local" required value={form.start_time} onChange={(e) => setForm({ ...form, start_time: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Customer Name *
            <input required minLength={2} value={form.customer_name} onChange={(e) => setForm({ ...form, customer_name: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Phone
            <input value={form.customer_phone} onChange={(e) => setForm({ ...form, customer_phone: e.target.value })} placeholder="+251..." className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Email (optional)
            <input type="email" value={form.customer_email} onChange={(e) => setForm({ ...form, customer_email: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <div className="flex items-end">
            <button type="submit" disabled={createMut.isPending} className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60">
              {createMut.isPending ? "Creating..." : "Book Appointment"}
            </button>
          </div>
        </form>
      )}

      {rescheduleTarget && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            rescheduleMut.mutate();
          }}
          className="mb-4 flex flex-wrap items-end gap-3 rounded-2xl border border-brand-200 bg-brand-50 p-4 text-sm dark:border-brand-900 dark:bg-brand-950/30"
        >
          <div className="flex-1">
            <p className="text-xs font-semibold">Reschedule {rescheduleTarget.reference_code} ({rescheduleTarget.customer_name})</p>
            <input type="datetime-local" required value={newDateTime} onChange={(e) => setNewDateTime(e.target.value)} className="mt-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </div>
          <button type="submit" className="rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white">Save New Time</button>
          <button type="button" onClick={() => setRescheduleTarget(null)} className="rounded-lg border px-3 py-2 text-xs">Cancel</button>
        </form>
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
            {isLoading && <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-400">Loading...</td></tr>}
            {!isLoading && (data?.items.length ?? 0) === 0 && <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-400">No appointments found.</td></tr>}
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
                <td className="px-4 py-3"><span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium dark:bg-slate-800">{a.status}</span></td>
                <td className="px-4 py-3 text-right">
                  <div className="inline-flex flex-wrap justify-end gap-1.5">
                    {a.status === "CONFIRMED" && (
                      <>
                        <button onClick={() => action.mutate({ id: a.id, op: "check-in" })} className="rounded-md bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white">Check In</button>
                        <button onClick={() => setRescheduleTarget(a)} className="rounded-md border border-slate-300 px-2 py-1 text-xs dark:border-slate-700">Reschedule</button>
                        <button onClick={() => action.mutate({ id: a.id, op: "no-show" })} className="rounded-md border border-slate-300 px-2 py-1 text-xs dark:border-slate-700">No-Show</button>
                        <button onClick={() => action.mutate({ id: a.id, op: "cancel" })} className="rounded-md border border-red-200 px-2 py-1 text-xs text-red-600">Cancel</button>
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
