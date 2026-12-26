"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface SettingsData {
  booking_notice_minutes: number;
  max_booking_horizon_days: number;
  cancellation_notice_minutes: number;
  slot_interval_minutes: number;
  allow_walk_ins: boolean;
  auto_confirm_appointments: boolean;
  require_phone_for_booking: boolean;
  require_email_for_booking: boolean;
}

export default function SettingsPage() {
  const { data } = useQuery<SettingsData>({
    queryKey: ["org-settings"],
    queryFn: () => apiRequest<SettingsData>("/organizations/current/settings"),
  });
  const [form, setForm] = useState<SettingsData | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (data && !form) setForm(data);
  }, [data, form]);

  const saveMut = useMutation({
    mutationFn: () =>
      apiRequest("/organizations/current/settings", { method: "PATCH", body: JSON.stringify(form) }),
    onSuccess: () => setSaved(true),
  });

  return (
    <DashboardShell title="Business Settings">
      {form && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setSaved(false);
            saveMut.mutate();
          }}
          className="max-w-xl space-y-4 rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900"
        >
          {saved && <div className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-700">Settings saved.</div>}
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="text-sm">
              <span className="font-medium">Booking Notice (min)</span>
              <input type="number" value={form.booking_notice_minutes} onChange={(e) => setForm({ ...form, booking_notice_minutes: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <label className="text-sm">
              <span className="font-medium">Max Horizon (days)</span>
              <input type="number" value={form.max_booking_horizon_days} onChange={(e) => setForm({ ...form, max_booking_horizon_days: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <label className="text-sm">
              <span className="font-medium">Slot Interval (min)</span>
              <input type="number" value={form.slot_interval_minutes} onChange={(e) => setForm({ ...form, slot_interval_minutes: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <label className="text-sm">
              <span className="font-medium">Cancel Notice (min)</span>
              <input type="number" value={form.cancellation_notice_minutes} onChange={(e) => setForm({ ...form, cancellation_notice_minutes: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-950" />
            </label>
          </div>
          <div className="space-y-2 text-sm">
            <label className="flex items-center gap-2"><input type="checkbox" checked={form.allow_walk_ins} onChange={(e) => setForm({ ...form, allow_walk_ins: e.target.checked })} /> Allow walk-in queue tickets</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={form.auto_confirm_appointments} onChange={(e) => setForm({ ...form, auto_confirm_appointments: e.target.checked })} /> Auto-confirm online bookings</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={form.require_phone_for_booking} onChange={(e) => setForm({ ...form, require_phone_for_booking: e.target.checked })} /> Require phone number for public booking</label>
          </div>
          <button type="submit" className="rounded-lg bg-brand-600 px-5 py-2 text-sm font-semibold text-white">Save Settings</button>
        </form>
      )}
    </DashboardShell>
  );
}
