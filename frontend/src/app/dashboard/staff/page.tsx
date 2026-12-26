"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarOff, Clock, Pencil, Trash2, X } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface BranchItem { id: string; name: string; }
interface ServiceItem { id: string; name: string; }
interface StaffMember {
  id: string;
  branch_id: string | null;
  display_name: string;
  title: string;
  bio: string;
  email: string | null;
  phone: string | null;
  is_available_now: boolean;
  is_active: boolean;
  service_ids: string[];
}
interface ExceptionItem {
  id: string;
  staff_id: string | null;
  exception_date: string;
  is_closed: boolean;
  reason: string;
}
interface ScheduleRow {
  day_of_week: number;
  start_time: string;
  end_time: string;
  break_start: string | null;
  break_end: string | null;
  is_day_off: boolean;
}

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const EMPTY_STAFF = { branch_id: "", display_name: "", title: "", bio: "", email: "", phone: "", service_ids: [] as string[] };

export default function StaffPage() {
  const qc = useQueryClient();
  const [form, setForm] = useState(EMPTY_STAFF);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [excDate, setExcDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [excStaffId, setExcStaffId] = useState("");
  const [excReason, setExcReason] = useState("");
  const [schedStaff, setSchedStaff] = useState<StaffMember | null>(null);
  const [schedule, setSchedule] = useState<ScheduleRow[]>(() =>
    DAY_NAMES.map((_, i) => ({ day_of_week: i, start_time: "08:30", end_time: "17:30", break_start: "12:30", break_end: "13:30", is_day_off: i === 6 }))
  );

  const { data: staff = [] } = useQuery<StaffMember[]>({ queryKey: ["staff"], queryFn: () => apiRequest<StaffMember[]>("/staff") });
  const { data: branches = [] } = useQuery<BranchItem[]>({ queryKey: ["branches"], queryFn: () => apiRequest<BranchItem[]>("/branches") });
  const { data: services = [] } = useQuery<ServiceItem[]>({ queryKey: ["services"], queryFn: () => apiRequest<ServiceItem[]>("/services") });
  const { data: exceptions = [] } = useQuery<ExceptionItem[]>({ queryKey: ["schedule-exceptions"], queryFn: () => apiRequest<ExceptionItem[]>("/schedule-exceptions") });

  const saveMut = useMutation({
    mutationFn: () => {
      const payload = {
        ...form,
        branch_id: form.branch_id || null,
        email: form.email || null,
        phone: form.phone || null,
      };
      return editingId
        ? apiRequest(`/staff/${editingId}`, { method: "PATCH", body: JSON.stringify(payload) })
        : apiRequest("/staff", { method: "POST", body: JSON.stringify(payload) });
    },
    onSuccess: () => {
      setMsg(editingId ? "Staff profile updated." : "Staff member added.");
      setErr(null);
      setEditingId(null);
      setForm(EMPTY_STAFF);
      qc.invalidateQueries({ queryKey: ["staff"] });
    },
    onError: (e: Error) => {
      setMsg(null);
      setErr(e.message);
    },
  });

  const toggleAvail = useMutation({
    mutationFn: (s: StaffMember) => apiRequest(`/staff/${s.id}`, { method: "PATCH", body: JSON.stringify({ is_available_now: !s.is_available_now }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["staff"] }),
  });

  const addExc = useMutation({
    mutationFn: () =>
      apiRequest("/schedule-exceptions", {
        method: "POST",
        body: JSON.stringify({
          staff_id: excStaffId || null,
          exception_date: excDate,
          is_closed: true,
          reason: excReason || "Holiday / Leave",
        }),
      }),
    onSuccess: () => {
      setExcReason("");
      setMsg("Schedule exception saved.");
      qc.invalidateQueries({ queryKey: ["schedule-exceptions"] });
    },
    onError: (e: Error) => setErr(e.message),
  });

  const delExc = useMutation({
    mutationFn: (id: string) => apiRequest(`/schedule-exceptions/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["schedule-exceptions"] }),
  });

  const openSchedule = async (st: StaffMember) => {
    setSchedStaff(st);
    const existing = await apiRequest<ScheduleRow[]>(`/staff/${st.id}/schedule`);
    if (existing.length > 0) {
      setSchedule(
        DAY_NAMES.map((_, dow) => existing.find((r) => r.day_of_week === dow) || { day_of_week: dow, start_time: "08:30", end_time: "17:30", break_start: null, break_end: null, is_day_off: dow === 6 })
      );
    } else {
      setSchedule(DAY_NAMES.map((_, i) => ({ day_of_week: i, start_time: "08:30", end_time: "17:30", break_start: "12:30", break_end: "13:30", is_day_off: i === 6 })));
    }
  };

  const saveSchedule = useMutation({
    mutationFn: () =>
      apiRequest(`/staff/${schedStaff!.id}/schedule`, {
        method: "PUT",
        body: JSON.stringify(
          schedule.map((r) => ({
            ...r,
            start_time: r.start_time.length === 5 ? `${r.start_time}:00` : r.start_time,
            end_time: r.end_time.length === 5 ? `${r.end_time}:00` : r.end_time,
            break_start: r.break_start ? (r.break_start.length === 5 ? `${r.break_start}:00` : r.break_start) : null,
            break_end: r.break_end ? (r.break_end.length === 5 ? `${r.break_end}:00` : r.break_end) : null,
          }))
        ),
      }),
    onSuccess: () => setMsg(`Saved weekly schedule for ${schedStaff!.display_name}.`),
    onError: (e: Error) => setErr(e.message),
  });

  const toggleService = (sid: string) => {
    setForm((prev) => ({
      ...prev,
      service_ids: prev.service_ids.includes(sid) ? prev.service_ids.filter((x) => x !== sid) : [...prev.service_ids, sid],
    }));
  };

  return (
    <DashboardShell title="Staff Profiles & Schedules">
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">{editingId ? "Edit Staff Member" : "Add Service Provider"}</h2>
            {editingId && (
              <button type="button" onClick={() => { setEditingId(null); setForm(EMPTY_STAFF); }} className="text-slate-500"><X className="h-4 w-4" /></button>
            )}
          </div>
          {err && <p className="rounded-lg bg-red-50 p-2 text-xs text-red-700">{err}</p>}
          {msg && <p className="rounded-lg bg-emerald-50 p-2 text-xs text-emerald-700">{msg}</p>}
          <label className="block text-xs font-medium">
            Full Name *
            <input required minLength={2} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} placeholder="Dr. / Specialist name" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Title
            <input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="e.g., Senior Consultant" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Assigned Branch
            <select value={form.branch_id} onChange={(e) => setForm({ ...form, branch_id: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
              <option value="">All Branches</option>
              {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-xs font-medium">
              Email
              <input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <label className="block text-xs font-medium">
              Phone
              <input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="+251..." className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
          </div>
          {services.length > 0 && (
            <div className="text-xs">
              <p className="font-medium">Assigned Services</p>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {services.map((s) => (
                  <label key={s.id} className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 dark:border-slate-700">
                    <input type="checkbox" checked={form.service_ids.includes(s.id)} onChange={() => toggleService(s.id)} />
                    {s.name}
                  </label>
                ))}
              </div>
            </div>
          )}
          <button type="submit" disabled={saveMut.isPending} className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60">
            {saveMut.isPending ? "Saving..." : editingId ? "Update Staff" : "Add Staff"}
          </button>
        </form>

        <div className="lg:col-span-2 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-4 text-base font-semibold">Active Staff ({staff.length})</h2>
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {staff.map((st) => (
              <div key={st.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                <div>
                  <p className="font-medium">{st.display_name}</p>
                  <p className="text-xs text-slate-500">{st.title || "Service Provider"} &middot; {st.service_ids.length} service(s)</p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setEditingId(st.id);
                      setForm({ branch_id: st.branch_id || "", display_name: st.display_name, title: st.title, bio: st.bio || "", email: st.email || "", phone: st.phone || "", service_ids: st.service_ids || [] });
                    }}
                    className="rounded-md border border-slate-200 px-2 py-1 text-xs dark:border-slate-700"
                  >
                    <Pencil className="h-3 w-3" />
                  </button>
                  <button type="button" onClick={() => openSchedule(st)} className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs dark:border-slate-700">
                    <Clock className="h-3 w-3" /> Schedule
                  </button>
                  <button onClick={() => toggleAvail.mutate(st)} className={`rounded-full px-3 py-1 text-xs font-semibold ${st.is_available_now ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"}`}>
                    {st.is_available_now ? "Available" : "Away"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {schedStaff && (
        <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-semibold">Weekly Schedule — {schedStaff.display_name}</h2>
            <button type="button" onClick={() => setSchedStaff(null)} className="text-xs text-slate-500 hover:underline">Close</button>
          </div>
          <div className="space-y-2">
            {schedule.map((r, i) => (
              <div key={r.day_of_week} className="flex flex-wrap items-center gap-2 text-xs">
                <span className="w-10 font-semibold">{DAY_NAMES[r.day_of_week]}</span>
                <label className="flex items-center gap-1">
                  <input type="checkbox" checked={r.is_day_off} onChange={(e) => { const n = [...schedule]; n[i] = { ...r, is_day_off: e.target.checked }; setSchedule(n); }} />
                  Off
                </label>
                {!r.is_day_off && (
                  <>
                    <input type="time" value={r.start_time} onChange={(e) => { const n = [...schedule]; n[i] = { ...r, start_time: e.target.value }; setSchedule(n); }} className="rounded border px-2 py-1 dark:border-slate-700 dark:bg-slate-950" />
                    <span>–</span>
                    <input type="time" value={r.end_time} onChange={(e) => { const n = [...schedule]; n[i] = { ...r, end_time: e.target.value }; setSchedule(n); }} className="rounded border px-2 py-1 dark:border-slate-700 dark:bg-slate-950" />
                    <span className="ml-2 text-slate-400">Break:</span>
                    <input type="time" value={r.break_start || ""} onChange={(e) => { const n = [...schedule]; n[i] = { ...r, break_start: e.target.value || null }; setSchedule(n); }} className="rounded border px-2 py-1 dark:border-slate-700 dark:bg-slate-950" />
                    <span>–</span>
                    <input type="time" value={r.break_end || ""} onChange={(e) => { const n = [...schedule]; n[i] = { ...r, break_end: e.target.value || null }; setSchedule(n); }} className="rounded border px-2 py-1 dark:border-slate-700 dark:bg-slate-950" />
                  </>
                )}
              </div>
            ))}
          </div>
          <button type="button" onClick={() => saveSchedule.mutate()} className="mt-4 rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white">Save Schedule</button>
        </div>
      )}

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
          <label className="block text-xs font-medium">
            Applies To
            <select value={excStaffId} onChange={(e) => setExcStaffId(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
              <option value="">Entire Organization / Holiday</option>
              {staff.map((st) => <option key={st.id} value={st.id}>{st.display_name}</option>)}
            </select>
          </label>
          <label className="block text-xs font-medium">
            Date *
            <input type="date" required value={excDate} onChange={(e) => setExcDate(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Reason
            <input value={excReason} onChange={(e) => setExcReason(e.target.value)} placeholder="e.g., Public Holiday or Leave" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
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
                <button type="button" onClick={() => delExc.mutate(ex.id)} className="rounded p-1 text-red-600 hover:bg-red-50"><Trash2 className="h-3.5 w-3.5" /></button>
              </div>
            ))}
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
