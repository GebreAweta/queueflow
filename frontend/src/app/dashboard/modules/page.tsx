"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { BusinessTypeSelector, type BusinessTypeItem } from "@/components/business-type-selector";
import { useBusinessConfig } from "@/lib/use-config";
import { apiRequest } from "@/lib/api";

interface PreviewData {
  target_business_type: { slug: string; name: string; description: string };
  modules_to_enable: string[];
  new_resource_types: string[];
  new_workflow: string | null;
  note: string;
}

export default function ModulesPage() {
  const qc = useQueryClient();
  const { config, refetch } = useBusinessConfig();
  const [selectedSlug, setSelectedSlug] = useState("");
  const [preview, setPreview] = useState<PreviewData | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const toggleMod = useMutation({
    mutationFn: ({ key, enabled }: { key: string; enabled: boolean }) =>
      apiRequest(`/config/modules/${key}`, { method: "PUT", body: JSON.stringify({ is_enabled: enabled }) }),
    onSuccess: () => {
      setMsg("Module updated.");
      qc.invalidateQueries({ queryKey: ["business-config"] });
    },
    onError: (e: Error) => setErr(e.message),
  });

  const previewSwitch = async (bt: BusinessTypeItem) => {
    setSelectedSlug(bt.slug);
    setErr(null);
    setMsg(null);
    try {
      const res = await apiRequest<PreviewData>("/config/change-business-type/preview", {
        method: "POST",
        body: JSON.stringify({ business_type_slug: bt.slug }),
      });
      setPreview(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not preview switch.");
    }
  };

  const applySwitch = useMutation({
    mutationFn: () =>
      apiRequest("/config/change-business-type", {
        method: "POST",
        body: JSON.stringify({ business_type_slug: selectedSlug, confirmed: true }),
      }),
    onSuccess: () => {
      setPreview(null);
      setMsg("Business type updated safely. No existing records were deleted.");
      refetch();
      qc.invalidateQueries();
    },
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <DashboardShell title="Modules & Business Type">
      {err && <div className="mb-4 rounded-xl bg-red-50 p-3 text-sm text-red-700">{err}</div>}
      {msg && <div className="mb-4 rounded-xl bg-emerald-50 p-3 text-sm text-emerald-800">{msg}</div>}

      <div className="space-y-6">
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-base font-semibold">Enabled Modules</h2>
          <p className="mt-1 text-xs text-slate-500">
            Current business type: <strong>{config?.business_type.name}</strong> ({config?.business_type.category})
          </p>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {config &&
              Object.entries(config.module_catalog).map(([key, meta]) => {
                const enabled = Boolean(config.modules[key]);
                return (
                  <label
                    key={key}
                    className={`flex cursor-pointer items-start justify-between gap-3 rounded-xl border p-4 transition ${
                      enabled ? "border-brand-300 bg-brand-50/40 dark:bg-brand-900/20" : "border-slate-200 dark:border-slate-800"
                    }`}
                  >
                    <div>
                      <p className="text-sm font-semibold">{meta.name}</p>
                      <p className="text-xs text-slate-500">{meta.description}</p>
                    </div>
                    <input
                      type="checkbox"
                      checked={enabled}
                      onChange={(e) => toggleMod.mutate({ key, enabled: e.target.checked })}
                      className="mt-1 h-4 w-4 accent-brand-600"
                    />
                  </label>
                );
              })}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-base font-semibold">Change Business Type (Non-Destructive)</h2>
          <p className="mt-1 text-xs text-slate-500">
            Select a new business type to preview module, terminology, and workflow updates before confirming. Existing data is never deleted.
          </p>
          <div className="mt-4">
            <BusinessTypeSelector value={selectedSlug || config?.business_type.slug || ""} onChange={previewSwitch} includeCustom />
          </div>

          {preview && (
            <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm dark:border-amber-900 dark:bg-amber-950/30">
              <h3 className="font-bold">Preview switch to {preview.target_business_type.name}</h3>
              <p className="mt-1 text-xs text-amber-900 dark:text-amber-200">{preview.note}</p>
              <ul className="mt-2 space-y-1 text-xs">
                <li><strong>Modules to enable:</strong> {preview.modules_to_enable.join(", ") || "None (already enabled)"}</li>
                <li><strong>Resource types to add:</strong> {preview.new_resource_types.join(", ") || "None"}</li>
                {preview.new_workflow && <li><strong>Workflow to add:</strong> {preview.new_workflow}</li>}
              </ul>
              <div className="mt-4 flex gap-2">
                <button type="button" disabled={applySwitch.isPending} onClick={() => applySwitch.mutate()} className="rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white">
                  Confirm Switch
                </button>
                <button type="button" onClick={() => setPreview(null)} className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs">
                  Cancel
                </button>
              </div>
            </div>
          )}
        </section>
      </div>
    </DashboardShell>
  );
}
