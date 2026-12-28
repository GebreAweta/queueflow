"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { useBusinessConfig } from "@/lib/use-config";
import { apiRequest } from "@/lib/api";
import { formatCurrency } from "@/lib/utils";

interface ResourceTypeItem { id: string; key: string; name: string; capacity_mode: string; default_capacity: number; }
interface ResourceItem {
  id: string;
  resource_type_name: string;
  capacity_mode: string;
  code: string;
  name: string;
  capacity: number;
  rate_amount: string;
  currency: string;
  status: string;
}

export default function ResourcesPage() {
  const qc = useQueryClient();
  const { term } = useBusinessConfig();
  const [rtForm, setRtForm] = useState({ name: "", capacity_mode: "EXCLUSIVE", default_capacity: 1 });
  const [rForm, setRForm] = useState({ resource_type_id: "", code: "", name: "", capacity: 1, rate_amount: "0", currency: "ETB" });
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const { data: rtypes = [] } = useQuery<ResourceTypeItem[]>({ queryKey: ["resource-types"], queryFn: () => apiRequest<ResourceTypeItem[]>("/resource-types") });
  const { data: resources = [] } = useQuery<ResourceItem[]>({ queryKey: ["resources"], queryFn: () => apiRequest<ResourceItem[]>("/resources") });

  const addType = useMutation({
    mutationFn: () => apiRequest("/resource-types", { method: "POST", body: JSON.stringify({ ...rtForm, default_capacity: Number(rtForm.default_capacity) }) }),
    onSuccess: () => { setRtForm({ name: "", capacity_mode: "EXCLUSIVE", default_capacity: 1 }); setMsg("Resource type created."); setErr(null); qc.invalidateQueries({ queryKey: ["resource-types"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  const addResource = useMutation({
    mutationFn: () => apiRequest("/resources", { method: "POST", body: JSON.stringify({ ...rForm, resource_type_id: rForm.resource_type_id || rtypes[0]?.id, capacity: Number(rForm.capacity), rate_amount: String(rForm.rate_amount) }) }),
    onSuccess: () => { setRForm({ ...rForm, code: "", name: "" }); setMsg("Resource added."); setErr(null); qc.invalidateQueries({ queryKey: ["resources"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  const updateStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) => apiRequest(`/resources/${id}`, { method: "PATCH", body: JSON.stringify({ status }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["resources"] }),
  });

  const delResource = useMutation({
    mutationFn: (id: string) => apiRequest(`/resources/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["resources"] }),
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <DashboardShell title={term("resources", "Resources & Inventory")}>
      {err && <div className="mb-4 rounded-xl bg-red-50 p-3 text-sm text-red-700">{err}</div>}
      {msg && <div className="mb-4 rounded-xl bg-emerald-50 p-3 text-sm text-emerald-800">{msg}</div>}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6">
          <form onSubmit={(e) => { e.preventDefault(); addResource.mutate(); }} className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
            <h2 className="text-base font-semibold">Add {term("resource", "Resource")}</h2>
            <label className="block text-xs font-medium">
              Type *
              <select value={rForm.resource_type_id || rtypes[0]?.id || ""} onChange={(e) => setRForm({ ...rForm, resource_type_id: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                {rtypes.map((rt) => <option key={rt.id} value={rt.id}>{rt.name} ({rt.capacity_mode})</option>)}
              </select>
            </label>
            <div className="grid grid-cols-3 gap-2">
              <label className="block text-xs font-medium">
                Code *
                <input required value={rForm.code} onChange={(e) => setRForm({ ...rForm, code: e.target.value })} placeholder="R-101" className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="col-span-2 block text-xs font-medium">
                Name *
                <input required value={rForm.name} onChange={(e) => setRForm({ ...rForm, name: e.target.value })} placeholder="Room 101 / Table 4 / Spot A1" className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
            </div>
            <div className="grid grid-cols-3 gap-2">
              <label className="block text-xs font-medium">
                Capacity
                <input type="number" min={1} value={rForm.capacity} onChange={(e) => setRForm({ ...rForm, capacity: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="block text-xs font-medium">
                Rate / hr
                <input type="number" step="0.01" min={0} value={rForm.rate_amount} onChange={(e) => setRForm({ ...rForm, rate_amount: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="block text-xs font-medium">
                Currency
                <input value={rForm.currency} onChange={(e) => setRForm({ ...rForm, currency: e.target.value.toUpperCase() })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
            </div>
            <button type="submit" disabled={rtypes.length === 0} className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white">Add {term("resource", "Resource")}</button>
          </form>

          <form onSubmit={(e) => { e.preventDefault(); addType.mutate(); }} className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
            <h2 className="text-sm font-semibold">New Resource Type</h2>
            <input required placeholder="e.g., Parking Zone, Suite, Studio" value={rtForm.name} onChange={(e) => setRtForm({ ...rtForm, name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <select value={rtForm.capacity_mode} onChange={(e) => setRtForm({ ...rtForm, capacity_mode: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-950">
              <option value="EXCLUSIVE">EXCLUSIVE (rooms, tables, single spots)</option>
              <option value="CAPACITY">CAPACITY (parking zones, gym classes)</option>
            </select>
            <button type="submit" className="w-full rounded-lg border border-slate-300 py-2 text-xs font-semibold dark:border-slate-700">Create Type</button>
          </form>
        </div>

        <div className="lg:col-span-2 grid gap-4 sm:grid-cols-2 content-start">
          {resources.length === 0 && (
            <p className="col-span-full rounded-2xl border border-dashed border-slate-300 p-10 text-center text-sm text-slate-400">
              No {term("resources", "resources").toLowerCase()} added yet.
            </p>
          )}
          {resources.map((r) => (
            <div key={r.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-start justify-between">
                <div>
                  <span className="queue-number text-xs font-bold text-brand-600">{r.code}</span>
                  <h3 className="font-semibold">{r.name}</h3>
                  <p className="text-xs text-slate-500">{r.resource_type_name} &middot; {r.capacity_mode} &middot; cap {r.capacity}</p>
                </div>
                <button onClick={() => delResource.mutate(r.id)} className="rounded p-1 text-red-600 hover:bg-red-50"><Trash2 className="h-3.5 w-3.5" /></button>
              </div>
              <p className="mt-2 text-sm font-semibold">{formatCurrency(r.rate_amount, r.currency)} / hr</p>
              <div className="mt-3">
                <select value={r.status} onChange={(e) => updateStatus.mutate({ id: r.id, status: e.target.value })} className="rounded-md border border-slate-300 px-2 py-1 text-xs font-medium dark:border-slate-700 dark:bg-slate-950">
                  {["AVAILABLE", "OCCUPIED", "RESERVED", "HOUSEKEEPING", "MAINTENANCE"].map((st) => <option key={st} value={st}>{st}</option>)}
                </select>
              </div>
            </div>
          ))}
        </div>
      </div>
    </DashboardShell>
  );
}
