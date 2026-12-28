"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";
import { formatCurrency } from "@/lib/utils";

interface WorkflowItem {
  id: string;
  name: string;
  entity_type: string;
  statuses: Array<{ id: string; key: string; label: string; color: string; is_initial: boolean; is_terminal: boolean }>;
}
interface WorkflowRecordItem {
  id: string;
  workflow_id: string;
  reference_code: string;
  title: string;
  description: string;
  current_status_key: string;
  estimated_cost: string;
  currency: string;
}

export default function WorkflowsPage() {
  const qc = useQueryClient();
  const [selectedWfId, setSelectedWfId] = useState("");
  const [form, setForm] = useState({ title: "", description: "", customer_name: "", customer_phone: "", estimated_cost: "0" });
  const [wfName, setWfName] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const { data: workflows = [] } = useQuery<WorkflowItem[]>({ queryKey: ["workflows"], queryFn: () => apiRequest<WorkflowItem[]>("/workflows") });
  const activeWf = workflows.find((w) => w.id === selectedWfId) || workflows[0];

  const { data: records = [] } = useQuery<WorkflowRecordItem[]>({
    queryKey: ["workflow-records", activeWf?.id],
    enabled: Boolean(activeWf?.id),
    queryFn: () => apiRequest<WorkflowRecordItem[]>(`/workflow-records?workflow_id=${activeWf!.id}`),
  });

  const createWf = useMutation({
    mutationFn: () => apiRequest("/workflows", { method: "POST", body: JSON.stringify({ name: wfName, entity_type: "job" }) }),
    onSuccess: () => { setWfName(""); setMsg("Workflow created."); qc.invalidateQueries({ queryKey: ["workflows"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  const createRec = useMutation({
    mutationFn: () => apiRequest("/workflow-records", { method: "POST", body: JSON.stringify({ workflow_id: activeWf!.id, ...form, estimated_cost: String(form.estimated_cost) }) }),
    onSuccess: () => { setForm({ title: "", description: "", customer_name: "", customer_phone: "", estimated_cost: "0" }); setMsg("Job ticket created."); qc.invalidateQueries({ queryKey: ["workflow-records"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  const moveRec = useMutation({
    mutationFn: ({ id, status_key }: { id: string; status_key: string }) => apiRequest(`/workflow-records/${id}/transition`, { method: "POST", body: JSON.stringify({ status_key }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["workflow-records"] }),
  });

  return (
    <DashboardShell title="Operational Workflows & Jobs">
      {err && <div className="mb-4 rounded-xl bg-red-50 p-3 text-sm text-red-700">{err}</div>}
      {msg && <div className="mb-4 rounded-xl bg-emerald-50 p-3 text-sm text-emerald-800">{msg}</div>}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        {workflows.map((wf) => (
          <button key={wf.id} onClick={() => setSelectedWfId(wf.id)} className={`rounded-xl border px-4 py-2 text-sm font-medium ${activeWf?.id === wf.id ? "border-brand-600 bg-brand-600 text-white" : "bg-white dark:border-slate-700 dark:bg-slate-900"}`}>
            {wf.name}
          </button>
        ))}
        <form onSubmit={(e) => { e.preventDefault(); createWf.mutate(); }} className="ml-auto flex gap-2">
          <input required placeholder="New workflow name" value={wfName} onChange={(e) => setWfName(e.target.value)} className="rounded-lg border px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" className="rounded-lg border px-3 py-1.5 text-xs font-semibold dark:border-slate-700">Add</button>
        </form>
      </div>

      {activeWf && (
        <div className="grid gap-6 lg:grid-cols-3">
          <form onSubmit={(e) => { e.preventDefault(); createRec.mutate(); }} className="space-y-3 rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="text-base font-semibold">New Job / Case Ticket</h2>
            <input required placeholder="Title (e.g., iPhone Screen Repair)" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <textarea rows={2} placeholder="Issue description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <input placeholder="Customer name" value={form.customer_name} onChange={(e) => setForm({ ...form, customer_name: e.target.value })} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <input placeholder="Phone" value={form.customer_phone} onChange={(e) => setForm({ ...form, customer_phone: e.target.value })} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <input type="number" step="0.01" min={0} placeholder="Estimated cost" value={form.estimated_cost} onChange={(e) => setForm({ ...form, estimated_cost: e.target.value })} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <button type="submit" className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white">Create Ticket</button>
          </form>

          <div className="lg:col-span-2 space-y-3">
            {records.length === 0 && <p className="rounded-2xl border border-dashed p-10 text-center text-sm text-slate-400">No active job tickets in {activeWf.name}.</p>}
            {records.map((rec) => {
              const cur = activeWf.statuses.find((s) => s.key === rec.current_status_key);
              return (
                <div key={rec.id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                  <div>
                    <span className="queue-number text-xs font-bold text-brand-600">{rec.reference_code}</span>
                    <h3 className="font-semibold">{rec.title}</h3>
                    <p className="text-xs text-slate-500">{rec.description} {Number(rec.estimated_cost) > 0 && `· Est. ${formatCurrency(rec.estimated_cost, rec.currency)}`}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="rounded-full px-2.5 py-0.5 text-xs font-semibold text-white" style={{ backgroundColor: cur?.color || "#2563eb" }}>
                      {cur?.label || rec.current_status_key}
                    </span>
                    <select value={rec.current_status_key} onChange={(e) => moveRec.mutate({ id: rec.id, status_key: e.target.value })} className="rounded border px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950">
                      {activeWf.statuses.map((st) => <option key={st.key} value={st.key}>{st.label}</option>)}
                    </select>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </DashboardShell>
  );
}
