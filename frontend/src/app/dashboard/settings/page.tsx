"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";
import { useSession } from "@/lib/use-session";

interface OrgProfile {
  id: string;
  name: string;
  industry: string;
  description: string;
  default_timezone: string;
  default_currency: string;
  default_language: string;
  contact_email: string | null;
  contact_phone: string | null;
}

interface SettingsData {
  booking_notice_minutes: number;
  max_booking_horizon_days: number;
  cancellation_notice_minutes: number;
  slot_interval_minutes: number;
  reminder_hours_before: number;
  retention_days: number;
  allow_walk_ins: boolean;
  auto_confirm_appointments: boolean;
  require_phone_for_booking: boolean;
  require_email_for_booking: boolean;
}

export default function SettingsPage() {
  const qc = useQueryClient();
  const { user } = useSession();
  const orgId = user?.active_organization?.id;

  const { data: org } = useQuery<OrgProfile>({
    queryKey: ["org-profile", orgId],
    enabled: Boolean(orgId),
    queryFn: () => apiRequest<OrgProfile>(`/organizations/${orgId}`),
  });
  const { data: settingsData } = useQuery<SettingsData>({
    queryKey: ["org-settings"],
    queryFn: () => apiRequest<SettingsData>("/organizations/current/settings"),
  });

  const [orgForm, setOrgForm] = useState<OrgProfile | null>(null);
  const [form, setForm] = useState<SettingsData | null>(null);
  const [orgSaved, setOrgSaved] = useState<string | null>(null);
  const [orgErr, setOrgErr] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (org && !orgForm) setOrgForm(org);
  }, [org, orgForm]);

  useEffect(() => {
    if (settingsData && !form) setForm(settingsData);
  }, [settingsData, form]);

  const saveOrg = useMutation({
    mutationFn: () =>
      apiRequest(`/organizations/${orgId}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: orgForm!.name,
          industry: orgForm!.industry,
          description: orgForm!.description,
          default_timezone: orgForm!.default_timezone,
          default_currency: orgForm!.default_currency,
          default_language: orgForm!.default_language,
          contact_email: orgForm!.contact_email || null,
          contact_phone: orgForm!.contact_phone || null,
        }),
      }),
    onSuccess: () => {
      setOrgSaved("Business profile saved.");
      setOrgErr(null);
      qc.invalidateQueries({ queryKey: ["auth", "me"] });
    },
    onError: (e: Error) => {
      setOrgSaved(null);
      setOrgErr(e.message);
    },
  });

  const saveMut = useMutation({
    mutationFn: () =>
      apiRequest("/organizations/current/settings", { method: "PATCH", body: JSON.stringify(form) }),
    onSuccess: () => {
      setSaved("Booking & queue policies saved.");
      setErr(null);
    },
    onError: (e: Error) => {
      setSaved(null);
      setErr(e.message);
    },
  });

  return (
    <DashboardShell title="Business Settings">
      <div className="grid gap-6 lg:grid-cols-2">
        {orgForm && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              saveOrg.mutate();
            }}
            className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
          >
            <h2 className="text-base font-semibold">Organization Profile</h2>
            {orgSaved && <div className="rounded-lg bg-emerald-50 p-3 text-xs text-emerald-700">{orgSaved}</div>}
            {orgErr && <div className="rounded-lg bg-red-50 p-3 text-xs text-red-700">{orgErr}</div>}
            <label className="block text-xs font-medium">
              Business Name *
              <input required minLength={2} value={orgForm.name} onChange={(e) => setOrgForm({ ...orgForm, name: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-xs font-medium">
                Industry
                <select value={orgForm.industry} onChange={(e) => setOrgForm({ ...orgForm, industry: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                  {["general", "healthcare", "banking", "government", "salon", "consulting", "retail"].map((ind) => (
                    <option key={ind} value={ind}>{ind}</option>
                  ))}
                </select>
              </label>
              <label className="block text-xs font-medium">
                Default Currency
                <select value={orgForm.default_currency} onChange={(e) => setOrgForm({ ...orgForm, default_currency: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                  <option value="ETB">ETB</option>
                  <option value="USD">USD</option>
                  <option value="EUR">EUR</option>
                  <option value="GBP">GBP</option>
                  <option value="KES">KES</option>
                </select>
              </label>
              <label className="block text-xs font-medium">
                Default Timezone
                <select value={orgForm.default_timezone} onChange={(e) => setOrgForm({ ...orgForm, default_timezone: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                  {["Africa/Addis_Ababa", "UTC", "Africa/Nairobi", "Europe/London", "America/New_York"].map((tz) => (
                    <option key={tz} value={tz}>{tz}</option>
                  ))}
                </select>
              </label>
              <label className="block text-xs font-medium">
                Default Language
                <select value={orgForm.default_language} onChange={(e) => setOrgForm({ ...orgForm, default_language: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                  <option value="en">English</option>
                  <option value="am">አማርኛ (Amharic)</option>
                </select>
              </label>
              <label className="block text-xs font-medium">
                Contact Email
                <input type="email" value={orgForm.contact_email || ""} onChange={(e) => setOrgForm({ ...orgForm, contact_email: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="block text-xs font-medium">
                Contact Phone
                <input value={orgForm.contact_phone || ""} onChange={(e) => setOrgForm({ ...orgForm, contact_phone: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
            </div>
            <label className="block text-xs font-medium">
              Public Description
              <textarea rows={2} value={orgForm.description} onChange={(e) => setOrgForm({ ...orgForm, description: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <button type="submit" disabled={saveOrg.isPending} className="rounded-lg bg-brand-600 px-5 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60">
              {saveOrg.isPending ? "Saving..." : "Save Profile"}
            </button>
          </form>
        )}

        {form && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              saveMut.mutate();
            }}
            className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
          >
            <h2 className="text-base font-semibold">Booking &amp; Queue Policies</h2>
            {saved && <div className="rounded-lg bg-emerald-50 p-3 text-xs text-emerald-700">{saved}</div>}
            {err && <div className="rounded-lg bg-red-50 p-3 text-xs text-red-700">{err}</div>}
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-xs font-medium">
                Booking Notice (min)
                <input type="number" min={0} value={form.booking_notice_minutes} onChange={(e) => setForm({ ...form, booking_notice_minutes: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="text-xs font-medium">
                Max Horizon (days)
                <input type="number" min={1} max={365} value={form.max_booking_horizon_days} onChange={(e) => setForm({ ...form, max_booking_horizon_days: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="text-xs font-medium">
                Slot Interval (min)
                <input type="number" min={5} max={120} value={form.slot_interval_minutes} onChange={(e) => setForm({ ...form, slot_interval_minutes: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="text-xs font-medium">
                Cancel Notice (min)
                <input type="number" min={0} value={form.cancellation_notice_minutes} onChange={(e) => setForm({ ...form, cancellation_notice_minutes: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="text-xs font-medium">
                Reminder Lead (hours)
                <input type="number" min={1} max={168} value={form.reminder_hours_before} onChange={(e) => setForm({ ...form, reminder_hours_before: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="text-xs font-medium">
                Data Retention (days)
                <input type="number" min={30} max={3650} value={form.retention_days} onChange={(e) => setForm({ ...form, retention_days: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
            </div>
            <div className="space-y-2 text-sm">
              <label className="flex items-center gap-2"><input type="checkbox" checked={form.allow_walk_ins} onChange={(e) => setForm({ ...form, allow_walk_ins: e.target.checked })} /> Allow walk-in queue tickets</label>
              <label className="flex items-center gap-2"><input type="checkbox" checked={form.auto_confirm_appointments} onChange={(e) => setForm({ ...form, auto_confirm_appointments: e.target.checked })} /> Auto-confirm online bookings</label>
              <label className="flex items-center gap-2"><input type="checkbox" checked={form.require_phone_for_booking} onChange={(e) => setForm({ ...form, require_phone_for_booking: e.target.checked })} /> Require phone number for public booking</label>
              <label className="flex items-center gap-2"><input type="checkbox" checked={form.require_email_for_booking} onChange={(e) => setForm({ ...form, require_email_for_booking: e.target.checked })} /> Require email address for public booking</label>
            </div>
            <button type="submit" disabled={saveMut.isPending} className="rounded-lg bg-brand-600 px-5 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60">
              {saveMut.isPending ? "Saving..." : "Save Policies"}
            </button>
          </form>
        )}
      </div>
    </DashboardShell>
  );
}
