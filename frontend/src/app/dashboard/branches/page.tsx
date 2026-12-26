"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface BranchItem {
  id: string;
  name: string;
  slug: string;
  city: string;
  country: string;
  timezone: string;
  is_default: boolean;
}

interface WorkingHourRow {
  day_of_week: number;
  start_time: string;
  end_time: string;
  is_closed: boolean;
}

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function BranchesPage() {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [city, setCity] = useState("Addis Ababa");
  const [timezone, setTimezone] = useState("Africa/Addis_Ababa");
  const [err, setErr] = useState<string | null>(null);
  const [editingBranch, setEditingBranch] = useState<BranchItem | null>(null);
  const [hours, setHours] = useState<WorkingHourRow[]>(() =>
    DAY_NAMES.map((_, i) => ({ day_of_week: i, start_time: "08:30", end_time: "17:30", is_closed: i === 6 }))
  );
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const { data: branches = [] } = useQuery<BranchItem[]>({
    queryKey: ["branches"],
    queryFn: () => apiRequest<BranchItem[]>("/branches"),
  });

  const createMut = useMutation({
    mutationFn: () => apiRequest("/branches", { method: "POST", body: JSON.stringify({ name, city, timezone }) }),
    onSuccess: () => {
      setName("");
      setErr(null);
      qc.invalidateQueries({ queryKey: ["branches"] });
    },
    onError: (e: Error) => setErr(e.message),
  });

  const openHours = async (branch: BranchItem) => {
    setEditingBranch(branch);
    setSavedMsg(null);
    const existing = await apiRequest<WorkingHourRow[]>(`/branches/${branch.id}/working-hours`);
    if (existing.length > 0) {
      const merged = DAY_NAMES.map((_, dow) => {
        const found = existing.find((r) => r.day_of_week === dow);
        return found || { day_of_week: dow, start_time: "08:30", end_time: "17:30", is_closed: dow === 6 };
      });
      setHours(merged);
    } else {
      setHours(DAY_NAMES.map((_, i) => ({ day_of_week: i, start_time: "08:30", end_time: "17:30", is_closed: i === 6 })));
    }
  };

  const saveHours = useMutation({
    mutationFn: () =>
      apiRequest(`/branches/${editingBranch!.id}/working-hours`, {
        method: "PUT",
        body: JSON.stringify(
          hours.map((h) => ({
            ...h,
            start_time: h.start_time.length === 5 ? `${h.start_time}:00` : h.start_time,
            end_time: h.end_time.length === 5 ? `${h.end_time}:00` : h.end_time,
          }))
        ),
      }),
    onSuccess: () => setSavedMsg("Working hours saved."),
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <DashboardShell title="Branches">
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="text-base font-semibold">Add Branch</h2>
          {err && <p className="rounded-lg bg-red-50 p-2 text-xs text-red-700">{err}</p>}
          <input required placeholder="Branch name" value={name} onChange={(e) => setName(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="City" value={city} onChange={(e) => setCity(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="Timezone" value={timezone} onChange={(e) => setTimezone(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white">Create Branch</button>
        </form>

        <div className="lg:col-span-2 grid gap-4 sm:grid-cols-2">
          {branches.map((b) => (
            <div key={b.id} className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold">{b.name}</h3>
                {b.is_default && <span className="rounded-md bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700">Default</span>}
              </div>
              <p className="mt-1 text-xs text-slate-500">{b.city}, {b.country}</p>
              <p className="mt-2 text-xs text-slate-400">TZ: {b.timezone} &middot; /{b.slug}</p>
              <button
                type="button"
                onClick={() => openHours(b)}
                className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700"
              >
                <Clock className="h-3.5 w-3.5" /> Working Hours
              </button>
            </div>
          ))}
        </div>
      </div>

      {editingBranch && (
        <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-semibold">Working Hours — {editingBranch.name}</h2>
            <button type="button" onClick={() => setEditingBranch(null)} className="text-xs text-slate-500 hover:underline">Close</button>
          </div>
          {savedMsg && <p className="mb-3 rounded-lg bg-emerald-50 p-2 text-xs text-emerald-700">{savedMsg}</p>}
          <div className="space-y-2">
            {hours.map((row, idx) => (
              <div key={row.day_of_week} className="flex flex-wrap items-center gap-3 text-sm">
                <span className="w-10 font-medium">{DAY_NAMES[row.day_of_week]}</span>
                <label className="flex items-center gap-1.5 text-xs">
                  <input
                    type="checkbox"
                    checked={row.is_closed}
                    onChange={(e) => {
                      const next = [...hours];
                      next[idx] = { ...row, is_closed: e.target.checked };
                      setHours(next);
                    }}
                  />
                  Closed
                </label>
                {!row.is_closed && (
                  <>
                    <input
                      type="time"
                      value={row.start_time}
                      onChange={(e) => {
                        const next = [...hours];
                        next[idx] = { ...row, start_time: e.target.value };
                        setHours(next);
                      }}
                      className="rounded-md border border-slate-300 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950"
                    />
                    <span className="text-xs text-slate-400">to</span>
                    <input
                      type="time"
                      value={row.end_time}
                      onChange={(e) => {
                        const next = [...hours];
                        next[idx] = { ...row, end_time: e.target.value };
                        setHours(next);
                      }}
                      className="rounded-md border border-slate-300 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950"
                    />
                  </>
                )}
              </div>
            ))}
          </div>
          <button
            type="button"
            disabled={saveHours.isPending}
            onClick={() => saveHours.mutate()}
            className="mt-4 rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white"
          >
            Save Working Hours
          </button>
        </div>
      )}
    </DashboardShell>
  );
}
