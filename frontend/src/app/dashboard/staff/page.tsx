"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarOff, Trash2 } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface StaffMember {
  id: string;
  display_name: string;
  title: string;
  email: string | null;
  is_available_now: boolean;
  is_active: boolean;
}

interface ExceptionItem {
  id: string;
  staff_id: string | null;
  exception_date: string;
  is_closed: boolean;
  reason: string;
}

export default function StaffPage() {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [title, setTitle] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [excDate, setExcDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [excReason, setExcReason] = useState("");

  const { data: staff = [] } = useQuery<StaffMember[]>({
    queryKey: ["staff"],
    queryFn: () => apiRequest<StaffMember[]>("/staff"),
  });

  const { data: exceptions = [] } = useQuery<ExceptionItem[]>({
    queryKey: ["schedule-exceptions"],
    queryFn: () => apiRequest<ExceptionItem[]>("/schedule-exceptions"),
  });

  const createMut = useMutation({
    mutationFn: () => apiRequest("/staff", { method: "POST", body: JSON.stringify({ display_name: name, title }) }),
    onSuccess: () => {
      setName("");
      setTitle("");
      setErr(null);
      qc.invalidateQueries({ queryKey: ["staff"] });
    },
    onError: (e: Error) => setErr(e.message),
  });

  const toggleAvail = useMutation({
    mutationFn: (s: StaffMember) =>
      apiRequest(`/staff/${s.id}`, { method: "PATCH", body: JSON.stringify({ is_available_now: !s.is_available_now }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["staff"] }),
  });

  const addExc = useMutation({
    mutationFn: () =>
      apiRequest("/schedule-exceptions", {
        method: "POST",
        body: JSON.stringify({ exception_date: excDate, is_closed: true, reason: excReason || "Holiday / Leave" }),
      }),
    onSuccess: () => {
      setExcReason("");
      qc.invalidateQueries({ queryKey: ["schedule-exceptions"] });
    },
  });

  const delExc = useMutation({
    mutationFn: (id: string) => apiRequest(`/schedule-exceptions/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["schedule-exceptions"] }),
  });

  return (
    <DashboardShell title="Staff Profiles & Exceptions">
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="text-base font-semibold">Add Service Provider</h2>
          {err && <p className="rounded-lg bg-red-50 p-2 text-xs text-red-700">{err}</p>}
          <input required placeholder="Full name" value={name} onChange={(e) => setName(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="Title (e.g., Specialist)" value={title} onChange={(e) => setTitle(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white">Add Staff</button>
        </form>

        <div className="lg:col-span-2 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-4 text-base font-semibold">Active Staff ({staff.length})</h2>
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {staff.map((st) => (
              <div key={st.id} className="flex items-center justify-between py-3">
                <div>
                  <p className="font-medium">{st.display_name}</p>
                  <p className="text-xs text-slate-500">{st.title || "Service Provider"}</p>
                </div>
                <button
                  onClick={() => toggleAvail.mutate(st)}
                  className={`rounded-full px-3 py-1 text-xs font-semibold ${
                    st.is_available_now ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"
                  }`}
                >
                  {st.is_available_now ? "Available" : "Away"}
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            addExc.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="flex items-center gap-2 text-base font-semibold">
            <CalendarOff className="h-4 w-4" /> Add Holiday / Leave
          </h2>
          <input type="date" required value={excDate} onChange={(e) => setExcDate(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="Reason (e.g., Public Holiday)" value={excReason} onChange={(e) => setExcReason(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" className="w-full rounded-lg bg-slate-800 py-2 text-xs font-semibold text-white dark:bg-slate-700">Block Date</button>
        </form>

        <div className="lg:col-span-2 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-3 text-base font-semibold">Schedule Exceptions ({exceptions.length})</h2>
          <div className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
            {exceptions.length === 0 && <p className="py-4 text-xs text-slate-400">No exceptions scheduled.</p>}
            {exceptions.map((ex) => (
              <div key={ex.id} className="flex items-center justify-between py-2.5">
                <div>
                  <span className="font-semibold">{ex.exception_date}</span>
                  <span className="ml-2 text-xs text-slate-500">{ex.reason || "Closed"}</span>
                </div>
                <button type="button" onClick={() => delExc.mutate(ex.id)} className="rounded p-1 text-red-600 hover:bg-red-50">
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
