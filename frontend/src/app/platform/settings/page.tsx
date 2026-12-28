"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PlatformShell } from "@/components/platform-shell";
import { usePlatformSession } from "@/lib/use-platform-session";
import { apiRequest } from "@/lib/api";

interface PlatformConfig {
  platform_name: string;
  support_email: string;
  default_language: string;
  default_timezone: string;
  allow_business_registration: boolean;
  require_business_approval: boolean;
  default_trial_days: number;
  min_password_length: number;
  maintenance_mode: boolean;
  maintenance_message: string;
  data_retention_days: number;
  provider_configuration: Record<string, string | boolean>;
}

interface HealthResponse {
  api: { status: string; environment: string };
  database: { status: string };
  redis: { status: string };
  notifications: { status: string; pending: number; failed: number };
  websocket: { status: string };
  checked_at: string;
}

interface SupportSession {
  id: string;
  admin_email: string;
  organization_name: string;
  reason: string;
  expires_at: string;
  is_currently_active: boolean;
}

export default function PlatformSettingsPage() {
  const qc = useQueryClient();
  const { hasPermission } = usePlatformSession();
  const canSettings = hasPermission("platform.settings.manage");
  const canSupport = hasPermission("platform.support_access.manage");

  const healthQuery = useQuery({
    queryKey: ["platform-health"],
    queryFn: () => apiRequest<HealthResponse>("/platform/health"),
    refetchInterval: 30_000,
  });

  const cfgQuery = useQuery({
    queryKey: ["platform-settings"],
    queryFn: () => apiRequest<PlatformConfig>("/platform/settings"),
    enabled: canSettings,
  });

  const supportQuery = useQuery({
    queryKey: ["platform-support-access"],
    queryFn: () => apiRequest<SupportSession[]>("/platform/support-access"),
    enabled: canSupport,
  });

  const [form, setForm] = useState<Partial<PlatformConfig>>({});
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    if (cfgQuery.data) setForm(cfgQuery.data);
  }, [cfgQuery.data]);

  const saveMut = useMutation({
    mutationFn: () =>
      apiRequest("/platform/settings", {
        method: "PUT",
        body: JSON.stringify({
          platform_name: form.platform_name,
          support_email: form.support_email,
          default_language: form.default_language,
          default_timezone: form.default_timezone,
          allow_business_registration: form.allow_business_registration,
          require_business_approval: form.require_business_approval,
          default_trial_days: Number(form.default_trial_days),
          min_password_length: Number(form.min_password_length),
          maintenance_mode: form.maintenance_mode,
          maintenance_message: form.maintenance_message,
          data_retention_days: Number(form.data_retention_days),
        }),
      }),
    onSuccess: () => {
      setFeedback("Global platform settings saved.");
      qc.invalidateQueries({ queryKey: ["platform-settings"] });
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  const terminateMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/platform/support-access/${id}/terminate`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["platform-support-access"] }),
  });

  return (
    <PlatformShell title="Settings, Health & Support Access" subtitle="Global policy configuration, real infrastructure health, and audited support sessions">
      {feedback && <div className="mb-4 rounded-lg border bg-white px-4 py-2 text-sm dark:border-slate-700 dark:bg-slate-900">{feedback}</div>}

      <section className="mb-6 rounded-xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="mb-3 text-sm font-semibold">Live System Health</h2>
        {healthQuery.data ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {[
              { name: "API", status: healthQuery.data.api.status, meta: healthQuery.data.api.environment },
              { name: "PostgreSQL", status: healthQuery.data.database.status },
              { name: "Redis", status: healthQuery.data.redis.status },
              { name: "WebSockets", status: healthQuery.data.websocket.status },
              { name: "Notifications", status: healthQuery.data.notifications.status, meta: `${healthQuery.data.notifications.pending} pending · ${healthQuery.data.notifications.failed} failed` },
            ].map((s) => (
              <div key={s.name} className="rounded-lg border border-slate-200 p-3 dark:border-slate-700">
                <div className="text-xs font-medium text-slate-500">{s.name}</div>
                <div className={`mt-1 text-sm font-bold uppercase ${s.status === "healthy" ? "text-emerald-600" : "text-amber-600"}`}>
                  {s.status}
                </div>
                {s.meta && <div className="text-[11px] text-slate-500">{s.meta}</div>}
              </div>
            ))}
          </div>
        ) : <p className="text-xs text-slate-500">Checking services...</p>}
      </section>

      {canSettings && cfgQuery.data && (
        <section className="mb-6 rounded-xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-4 text-sm font-semibold">Global Platform Configuration</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Platform Name</label>
              <input value={form.platform_name || ""} onChange={(e) => setForm((f) => ({ ...f, platform_name: e.target.value }))} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Support Email</label>
              <input value={form.support_email || ""} onChange={(e) => setForm((f) => ({ ...f, support_email: e.target.value }))} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Default Trial Days</label>
              <input type="number" value={form.default_trial_days ?? 14} onChange={(e) => setForm((f) => ({ ...f, default_trial_days: Number(e.target.value) }))} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Minimum Password Length</label>
              <input type="number" min={8} max={64} value={form.min_password_length ?? 8} onChange={(e) => setForm((f) => ({ ...f, min_password_length: Number(e.target.value) }))} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={Boolean(form.allow_business_registration)} onChange={(e) => setForm((f) => ({ ...f, allow_business_registration: e.target.checked }))} />
              Allow new business registrations
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={Boolean(form.require_business_approval)} onChange={(e) => setForm((f) => ({ ...f, require_business_approval: e.target.checked }))} />
              Require manual approval for new businesses
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={Boolean(form.maintenance_mode)} onChange={(e) => setForm((f) => ({ ...f, maintenance_mode: e.target.checked }))} />
              Maintenance mode
            </label>
            <div>
              <label className="mb-1 block text-xs font-medium">Data Retention (Days)</label>
              <input type="number" value={form.data_retention_days ?? 365} onChange={(e) => setForm((f) => ({ ...f, data_retention_days: Number(e.target.value) }))} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </div>
          </div>

          <div className="mt-4 rounded-lg bg-slate-50 p-3 text-xs dark:bg-slate-950">
            <div className="mb-1 font-semibold">Provider Configuration Status (secrets managed via environment variables only)</div>
            <div className="flex flex-wrap gap-3 text-slate-600 dark:text-slate-300">
              {Object.entries(cfgQuery.data.provider_configuration).map(([k, v]) => (
                <span key={k} className="font-mono">{k}: {String(v)}</span>
              ))}
            </div>
          </div>

          <div className="mt-4 flex justify-end">
            <button type="button" onClick={() => saveMut.mutate()} disabled={saveMut.isPending} className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700">
              Save Global Settings
            </button>
          </div>
        </section>
      )}

      {canSupport && (
        <section className="rounded-xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-3 text-sm font-semibold">Audited Support Access Sessions</h2>
          {supportQuery.data?.length === 0 ? (
            <p className="text-xs text-slate-500">No support access sessions recorded.</p>
          ) : (
            <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
              {supportQuery.data?.map((s) => (
                <div key={s.id} className="flex items-center justify-between py-2.5">
                  <div>
                    <span className="font-semibold">{s.organization_name}</span> · {s.admin_email}
                    <div className="text-slate-500">{s.reason} · expires {new Date(s.expires_at).toLocaleString()}</div>
                  </div>
                  {s.is_currently_active ? (
                    <button type="button" onClick={() => terminateMut.mutate(s.id)} className="rounded border border-red-300 px-2 py-1 text-red-600 hover:bg-red-50">
                      Terminate
                    </button>
                  ) : (
                    <span className="text-slate-400">Ended</span>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </PlatformShell>
  );
}
