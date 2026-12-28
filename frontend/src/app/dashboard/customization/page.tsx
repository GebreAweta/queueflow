"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { useBusinessConfig } from "@/lib/use-config";
import { apiRequest } from "@/lib/api";

export default function CustomizationPage() {
  const qc = useQueryClient();
  const { config } = useBusinessConfig();
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const [termLang, setTermLang] = useState<"en" | "am">("en");
  const [termKey, setTermKey] = useState("customer");
  const [termVal, setTermVal] = useState("");
  const [fieldForm, setFieldForm] = useState({ entity_type: "customer", field_key: "", label: "", field_type: "text", is_required: false });
  const [customBtName, setCustomBtName] = useState("");
  const [customBtDesc, setCustomBtDesc] = useState("");
  const [roleName, setRoleName] = useState("");
  const [rolePerms, setRolePerms] = useState<string[]>(["org:read", "appointment:read"]);

  const { data: fields = [] } = useQuery<Array<{ id: string; entity_type: string; field_key: string; label: string; field_type: string }>>({
    queryKey: ["custom-fields"],
    queryFn: () => apiRequest("/config/custom-fields"),
  });
  const { data: rolesData } = useQuery<{ roles: Array<{ id: string; name: string; permissions: string[] }>; approved_permissions: string[] }>({
    queryKey: ["custom-roles"],
    queryFn: () => apiRequest("/config/custom-roles"),
  });

  const saveTerm = useMutation({
    mutationFn: () => apiRequest("/config/terminology", { method: "PUT", body: JSON.stringify({ language: termLang, terms: { [termKey]: termVal } }) }),
    onSuccess: () => { setTermVal(""); setMsg("Terminology updated."); qc.invalidateQueries({ queryKey: ["business-config"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  const addField = useMutation({
    mutationFn: () => apiRequest("/config/custom-fields", { method: "POST", body: JSON.stringify(fieldForm) }),
    onSuccess: () => { setFieldForm({ ...fieldForm, field_key: "", label: "" }); setMsg("Custom field added."); qc.invalidateQueries({ queryKey: ["custom-fields"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  const delField = useMutation({
    mutationFn: (id: string) => apiRequest(`/config/custom-fields/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["custom-fields"] }),
  });

  const addCustomBt = useMutation({
    mutationFn: () => apiRequest("/business-types/custom", { method: "POST", body: JSON.stringify({ name: customBtName, description: customBtDesc }) }),
    onSuccess: () => { setCustomBtName(""); setCustomBtDesc(""); setMsg("Custom business type created."); qc.invalidateQueries({ queryKey: ["business-types"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  const addRole = useMutation({
    mutationFn: () => apiRequest("/config/custom-roles", { method: "POST", body: JSON.stringify({ name: roleName, permissions: rolePerms }) }),
    onSuccess: () => { setRoleName(""); setMsg("Custom role created."); qc.invalidateQueries({ queryKey: ["custom-roles"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <DashboardShell title="Customization (Terminology, Fields & Roles)">
      {err && <div className="mb-4 rounded-xl bg-red-50 p-3 text-sm text-red-700">{err}</div>}
      {msg && <div className="mb-4 rounded-xl bg-emerald-50 p-3 text-sm text-emerald-800">{msg}</div>}

      <div className="grid gap-6 lg:grid-cols-2">
        <form onSubmit={(e) => { e.preventDefault(); saveTerm.mutate(); }} className="space-y-3 rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-base font-semibold">Custom Terminology</h2>
          <p className="text-xs text-slate-500">Current English customer term: <strong>{config?.terminology.en.customer || "Customer"}</strong></p>
          <div className="grid grid-cols-2 gap-2">
            <select value={termLang} onChange={(e) => setTermLang(e.target.value as "en" | "am")} className="rounded-lg border px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-950">
              <option value="en">English (en)</option>
              <option value="am">Amharic (am)</option>
            </select>
            <select value={termKey} onChange={(e) => setTermKey(e.target.value)} className="rounded-lg border px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-950">
              {["customer", "customers", "staff", "staff_plural", "service", "services", "appointment", "appointments", "queue", "resource", "resources", "reservation", "reservations"].map((k) => <option key={k} value={k}>{k}</option>)}
            </select>
          </div>
          <input required placeholder="Custom label (e.g., Patient, Client, Citizen, Member)" value={termVal} onChange={(e) => setTermVal(e.target.value)} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" className="rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white">Save Term</button>
        </form>

        <form onSubmit={(e) => { e.preventDefault(); addCustomBt.mutate(); }} className="space-y-3 rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-base font-semibold">Create Custom Business Type</h2>
          <input required placeholder="Type name (e.g., Photography Studio)" value={customBtName} onChange={(e) => setCustomBtName(e.target.value)} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="Short description" value={customBtDesc} onChange={(e) => setCustomBtDesc(e.target.value)} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" className="rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white">Create Business Type</button>
        </form>

        <div className="space-y-3 rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-base font-semibold">Custom Field Definitions</h2>
          <form onSubmit={(e) => { e.preventDefault(); addField.mutate(); }} className="grid gap-2 sm:grid-cols-2">
            <select value={fieldForm.entity_type} onChange={(e) => setFieldForm({ ...fieldForm, entity_type: e.target.value })} className="rounded border px-2 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950">
              {["customer", "appointment", "reservation", "job", "resource"].map((et) => <option key={et} value={et}>{et}</option>)}
            </select>
            <select value={fieldForm.field_type} onChange={(e) => setFieldForm({ ...fieldForm, field_type: e.target.value })} className="rounded border px-2 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950">
              {["text", "number", "date", "checkbox"].map((ft) => <option key={ft} value={ft}>{ft}</option>)}
            </select>
            <input required pattern="^[a-z0-9_]+$" placeholder="field_key (snake_case)" value={fieldForm.field_key} onChange={(e) => setFieldForm({ ...fieldForm, field_key: e.target.value })} className="rounded border px-2 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
            <input required placeholder="Label (e.g., License Plate)" value={fieldForm.label} onChange={(e) => setFieldForm({ ...fieldForm, label: e.target.value })} className="rounded border px-2 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
            <button type="submit" className="sm:col-span-2 rounded-lg bg-brand-600 py-1.5 text-xs font-semibold text-white">Add Field</button>
          </form>
          <div className="divide-y text-xs dark:divide-slate-800">
            {fields.map((f) => (
              <div key={f.id} className="flex items-center justify-between py-2">
                <span><strong>{f.label}</strong> ({f.entity_type}.{f.field_key} · {f.field_type})</span>
                <button onClick={() => delField.mutate(f.id)} className="text-red-600"><Trash2 className="h-3.5 w-3.5" /></button>
              </div>
            ))}
          </div>
        </div>

        <div className="space-y-3 rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-base font-semibold">Custom Roles (Approved Permissions Only)</h2>
          <form onSubmit={(e) => { e.preventDefault(); addRole.mutate(); }} className="space-y-2">
            <input required placeholder="Role name (e.g., Parking Attendant)" value={roleName} onChange={(e) => setRoleName(e.target.value)} className="w-full rounded-lg border px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
            <div className="flex max-h-32 flex-wrap gap-1.5 overflow-y-auto text-[11px]">
              {rolesData?.approved_permissions.map((perm) => (
                <label key={perm} className="inline-flex items-center gap-1 rounded border px-2 py-0.5 dark:border-slate-700">
                  <input type="checkbox" checked={rolePerms.includes(perm)} onChange={(e) => setRolePerms((prev) => e.target.checked ? [...prev, perm] : prev.filter((p) => p !== perm))} />
                  {perm}
                </label>
              ))}
            </div>
            <button type="submit" className="w-full rounded-lg bg-brand-600 py-1.5 text-xs font-semibold text-white">Create Custom Role</button>
          </form>
          <div className="divide-y text-xs dark:divide-slate-800">
            {rolesData?.roles.map((r) => (
              <div key={r.id} className="py-2"><strong>{r.name}</strong> <span className="text-slate-500">({r.permissions.length} perms)</span></div>
            ))}
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
