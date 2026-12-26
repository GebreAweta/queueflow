"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Pencil, X } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface BranchItem {
  id: string;
  name: string;
  slug: string;
  address: string;
  city: string;
  country: string;
  phone: string | null;
  email: string | null;
  timezone: string;
  is_active: boolean;
  is_default: boolean;
}

interface WorkingHourRow {
  day_of_week: number;
  start_time: string;
  end_time: string;
  is_closed: boolean;
}

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const TIMEZONES = ["Africa/Addis_Ababa", "UTC", "Africa/Nairobi", "Africa/Cairo", "Europe/London", "Europe/Berlin", "America/New_York", "Asia/Dubai"];
const EMPTY_BRANCH = { name: "", address: "", city: "Addis Ababa", country: "Ethiopia", phone: "", email: "", timezone: "Africa/Addis_Ababa" };

export default function BranchesPage() {
  const qc = useQueryClient();
  const [form, setForm] = useState(EMPTY_BRANCH);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [editingHoursBranch, setEditingHoursBranch] = useState<BranchItem | null>(null);
  const [hours, setHours] = useState<WorkingHourRow[]>(() =>
    DAY_NAMES.map((_, i) => ({ day_of_week: i, start_time: "08:30", end_time: "17:30", is_closed: i === 6 }))
  );

  const { data: branches = [] } = useQuery<BranchItem[]>({
    queryKey: ["branches"],
    queryFn: () => apiRequest<BranchItem[]>("/branches"),
  });

  const saveMut = useMutation({
    mutationFn: () => {
      const payload = {
        ...form,
        phone: form.phone || null,
        email: form.email || null,
      };
      return editingId
        ? apiRequest(`/branches/${editingId}`, { method: "PATCH", body: JSON.stringify(payload) })
        : apiRequest("/branches", { method: "POST", body: JSON.stringify(payload) });
    },
    onSuccess: () => {
      setMsg(editingId ? "Branch updated." : "Branch created.");
      setErr(null);
      setEditingId(null);
      setForm(EMPTY_BRANCH);
      qc.invalidateQueries({ queryKey: ["branches"] });
    },
    onError: (e: Error) => {
      setMsg(null);
      setErr(e.message);
    },
  });

  const openHours = async (branch: BranchItem) => {
    setEditingHoursBranch(branch);
    setMsg(null);
    setErr(null);
    const existing = await apiRequest<WorkingHourRow[]>(`/branches/${branch.id}/working-hours`);
    if (existing.length > 0) {
      setHours(
        DAY_NAMES.map((_, dow) => existing.find((r) => r.day_of_week === dow) || { day_of_week: dow, start_time: "08:30", end_time: "17:30", is_closed: dow === 6 })
      );
    } else {
      setHours(DAY_NAMES.map((_, i) => ({ day_of_week: i, start_time: "08:30", end_time: "17:30", is_closed: i === 6 })));
    }
  };

  const saveHours = useMutation({
    mutationFn: () =>
      apiRequest(`/branches/${editingHoursBranch!.id}/working-hours`, {
        method: "PUT",
        body: JSON.stringify(
          hours.map((h) => ({
            ...h,
            start_time: h.start_time.length === 5 ? `${h.start_time}:00` : h.start_time,
            end_time: h.end_time.length === 5 ? `${h.end_time}:00` : h.end_time,
          }))
        ),
      }),
    onSuccess: () => setMsg("Working hours saved."),
    onError: (e: Error) => setErr(e.message),
  });

  const startEdit = (b: BranchItem) => {
    setEditingId(b.id);
    setForm({
      name: b.name,
      address: b.address || "",
      city: b.city,
      country: b.country,
      phone: b.phone || "",
      email: b.email || "",
      timezone: b.timezone,
    });
  };

  return (
    <DashboardShell title="Branches">
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">{editingId ? "Edit Branch" : "Add Branch"}</h2>
            {editingId && (
              <button type="button" onClick={() => { setEditingId(null); setForm(EMPTY_BRANCH); }} className="text-slate-500">
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
          {err && <p className="rounded-lg bg-red-50 p-2 text-xs text-red-700">{err}</p>}
          {msg && <p className="rounded-lg bg-emerald-50 p-2 text-xs text-emerald-700">{msg}</p>}
          <label className="block text-xs font-medium">
            Branch Name *
            <input required minLength={2} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g., Bole Main Branch" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Street Address
            <input value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} placeholder="Building / street" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-xs font-medium">
              City
              <input value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <label className="block text-xs font-medium">
              Country
              <input value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-xs font-medium">
              Phone
              <input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="+251..." className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <label className="block text-xs font-medium">
              Email
              <input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="branch@..." className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
          </div>
          <label className="block text-xs font-medium">
            Timezone
            <select value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
              {TIMEZONES.map((tz) => (
                <option key={tz} value={tz}>{tz}</option>
              ))}
            </select>
          </label>
          <button type="submit" disabled={saveMut.isPending} className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60">
            {saveMut.isPending ? "Saving..." : editingId ? "Update Branch" : "Create Branch"}
          </button>
        </form>

        <div className="lg:col-span-2 grid gap-4 sm:grid-cols-2 content-start">
          {branches.map((b) => (
            <div key={b.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold">{b.name}</h3>
                {b.is_default && <span className="rounded-md bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700">Default</span>}
              </div>
              <p className="mt-1 text-xs text-slate-500">{b.address ? `${b.address}, ` : ""}{b.city}, {b.country}</p>
              {(b.phone || b.email) && <p className="mt-1 text-xs text-slate-500">{b.phone} {b.email && `· ${b.email}`}</p>}
              <p className="mt-2 text-xs text-slate-400">TZ: {b.timezone} &middot; /{b.slug}</p>
              <div className="mt-3 flex gap-2">
                <button type="button" onClick={() => startEdit(b)} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700">
                  <Pencil className="h-3 w-3" /> Edit
                </button>
                <button type="button" onClick={() => openHours(b)} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700">
                  <Clock className="h-3.5 w-3.5" /> Working Hours
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {editingHoursBranch && (
        <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-semibold">Working Hours — {editingHoursBranch.name}</h2>
            <button type="button" onClick={() => setEditingHoursBranch(null)} className="text-xs text-slate-500 hover:underline">Close</button>
          </div>
          <div className="space-y-2">
            {hours.map((row, idx) => (
              <div key={row.day_of_week} className="flex flex-wrap items-center gap-3 text-sm">
                <span className="w-10 font-medium">{DAY_NAMES[row.day_of_week]}</span>
                <label className="flex items-center gap-1.5 text-xs">
                  <input type="checkbox" checked={row.is_closed} onChange={(e) => { const next = [...hours]; next[idx] = { ...row, is_closed: e.target.checked }; setHours(next); }} />
                  Closed
                </label>
                {!row.is_closed && (
                  <>
                    <input type="time" value={row.start_time} onChange={(e) => { const next = [...hours]; next[idx] = { ...row, start_time: e.target.value }; setHours(next); }} className="rounded-md border border-slate-300 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950" />
                    <span className="text-xs text-slate-400">to</span>
                    <input type="time" value={row.end_time} onChange={(e) => { const next = [...hours]; next[idx] = { ...row, end_time: e.target.value }; setHours(next); }} className="rounded-md border border-slate-300 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950" />
                  </>
                )}
              </div>
            ))}
          </div>
          <button type="button" disabled={saveHours.isPending} onClick={() => saveHours.mutate()} className="mt-4 rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white">
            {saveHours.isPending ? "Saving..." : "Save Working Hours"}
          </button>
        </div>
      )}
    </DashboardShell>
  );
}
