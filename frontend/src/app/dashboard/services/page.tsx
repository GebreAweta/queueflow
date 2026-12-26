"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, X } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";
import { formatCurrency } from "@/lib/utils";

interface BranchItem {
  id: string;
  name: string;
}

interface ServiceItem {
  id: string;
  branch_id: string | null;
  name: string;
  name_am: string | null;
  description: string;
  duration_minutes: number;
  buffer_minutes: number;
  price: string;
  currency: string;
  capacity: number;
  ticket_prefix: string;
  color: string;
  allow_online_booking: boolean;
  allow_walk_in: boolean;
  is_active: boolean;
}

const EMPTY_FORM = {
  branch_id: "",
  name: "",
  name_am: "",
  description: "",
  duration_minutes: 30,
  buffer_minutes: 5,
  price: "300",
  currency: "ETB",
  capacity: 1,
  ticket_prefix: "A",
  color: "#2563eb",
  allow_online_booking: true,
  allow_walk_in: true,
};

export default function ServicesPage() {
  const qc = useQueryClient();
  const [form, setForm] = useState(EMPTY_FORM);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const { data: services = [] } = useQuery<ServiceItem[]>({
    queryKey: ["services"],
    queryFn: () => apiRequest<ServiceItem[]>("/services"),
  });
  const { data: branches = [] } = useQuery<BranchItem[]>({
    queryKey: ["branches"],
    queryFn: () => apiRequest<BranchItem[]>("/branches"),
  });

  const saveMut = useMutation({
    mutationFn: () => {
      const payload = {
        ...form,
        branch_id: form.branch_id || null,
        name_am: form.name_am || null,
        duration_minutes: Number(form.duration_minutes),
        buffer_minutes: Number(form.buffer_minutes),
        capacity: Number(form.capacity),
        price: String(form.price),
      };
      return editingId
        ? apiRequest(`/services/${editingId}`, { method: "PATCH", body: JSON.stringify(payload) })
        : apiRequest("/services", { method: "POST", body: JSON.stringify(payload) });
    },
    onSuccess: () => {
      setMsg(editingId ? "Service updated successfully." : "Service created successfully.");
      setErr(null);
      setEditingId(null);
      setForm(EMPTY_FORM);
      qc.invalidateQueries({ queryKey: ["services"] });
    },
    onError: (e: Error) => {
      setMsg(null);
      setErr(e.message);
    },
  });

  const toggleActive = useMutation({
    mutationFn: (s: ServiceItem) =>
      apiRequest(`/services/${s.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !s.is_active }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["services"] }),
    onError: (e: Error) => setErr(e.message),
  });

  const startEdit = (s: ServiceItem) => {
    setEditingId(s.id);
    setMsg(null);
    setErr(null);
    setForm({
      branch_id: s.branch_id || "",
      name: s.name,
      name_am: s.name_am || "",
      description: s.description || "",
      duration_minutes: s.duration_minutes,
      buffer_minutes: s.buffer_minutes,
      price: s.price,
      currency: s.currency,
      capacity: s.capacity,
      ticket_prefix: s.ticket_prefix,
      color: s.color || "#2563eb",
      allow_online_booking: s.allow_online_booking,
      allow_walk_in: s.allow_walk_in,
    });
  };

  return (
    <DashboardShell title="Services">
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">{editingId ? "Edit Service" : "Add Service"}</h2>
            {editingId && (
              <button
                type="button"
                onClick={() => {
                  setEditingId(null);
                  setForm(EMPTY_FORM);
                }}
                className="text-xs text-slate-500 hover:text-slate-800"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
          {err && <div className="rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-700">{err}</div>}
          {msg && <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-2.5 text-xs text-emerald-700">{msg}</div>}

          <label className="block text-xs font-medium">
            Service Name (English) *
            <input required minLength={2} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g., General Consultation" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Service Name (አማርኛ)
            <input value={form.name_am} onChange={(e) => setForm({ ...form, name_am: e.target.value })} placeholder="ለምሳሌ፡ አጠቃላይ ምክክር" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Branch Scope
            <select value={form.branch_id} onChange={(e) => setForm({ ...form, branch_id: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
              <option value="">All Branches</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>{b.name}</option>
              ))}
            </select>
          </label>
          <label className="block text-xs font-medium">
            Description
            <textarea rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="Brief overview for customers" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <div className="grid grid-cols-3 gap-2">
            <label className="block text-xs font-medium">
              Duration (min)
              <input type="number" min={5} max={480} required value={form.duration_minutes} onChange={(e) => setForm({ ...form, duration_minutes: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <label className="block text-xs font-medium">
              Buffer (min)
              <input type="number" min={0} max={120} value={form.buffer_minutes} onChange={(e) => setForm({ ...form, buffer_minutes: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <label className="block text-xs font-medium">
              Capacity
              <input type="number" min={1} max={50} value={form.capacity} onChange={(e) => setForm({ ...form, capacity: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <label className="block text-xs font-medium">
              Price
              <input type="number" step="0.01" min={0} required value={form.price} onChange={(e) => setForm({ ...form, price: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <label className="block text-xs font-medium">
              Currency
              <select value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                <option value="ETB">ETB</option>
                <option value="USD">USD</option>
                <option value="EUR">EUR</option>
                <option value="GBP">GBP</option>
                <option value="KES">KES</option>
              </select>
            </label>
            <label className="block text-xs font-medium">
              Prefix
              <input maxLength={4} required value={form.ticket_prefix} onChange={(e) => setForm({ ...form, ticket_prefix: e.target.value.toUpperCase() })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
          </div>
          <div className="flex items-center justify-between gap-2 pt-1 text-xs">
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={form.allow_online_booking} onChange={(e) => setForm({ ...form, allow_online_booking: e.target.checked })} />
              Online booking
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={form.allow_walk_in} onChange={(e) => setForm({ ...form, allow_walk_in: e.target.checked })} />
              Walk-in queue
            </label>
            <label className="flex items-center gap-1">
              <input type="color" value={form.color} onChange={(e) => setForm({ ...form, color: e.target.value })} className="h-6 w-8 rounded border border-slate-300" />
            </label>
          </div>
          <button type="submit" disabled={saveMut.isPending} className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60">
            {saveMut.isPending ? "Saving..." : editingId ? "Update Service" : "Create Service"}
          </button>
        </form>

        <div className="lg:col-span-2 grid gap-4 sm:grid-cols-2 content-start">
          {services.length === 0 && (
            <p className="col-span-full rounded-2xl border border-dashed border-slate-300 p-10 text-center text-sm text-slate-400">
              No services yet. Add your first service using the form.
            </p>
          )}
          {services.map((s) => (
            <div key={s.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: s.color || "#2563eb" }} />
                    <h3 className="font-semibold">{s.name}</h3>
                  </div>
                  {s.name_am && <p className="text-xs text-slate-500">{s.name_am}</p>}
                </div>
                <span className="queue-number rounded-md bg-brand-50 px-2 py-0.5 text-xs font-bold text-brand-700">
                  {s.ticket_prefix}
                </span>
              </div>
              {s.description && <p className="mt-2 text-xs text-slate-500">{s.description}</p>}
              <p className="mt-3 text-sm text-slate-600 dark:text-slate-300">
                {s.duration_minutes} min (+{s.buffer_minutes}m buffer) &middot; cap {s.capacity}
              </p>
              <p className="mt-1 font-semibold">{formatCurrency(s.price, s.currency)}</p>
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3 text-xs dark:border-slate-800">
                <div className="flex gap-1.5">
                  {s.allow_online_booking && <span className="rounded bg-blue-50 px-2 py-0.5 text-blue-700">Online</span>}
                  {s.allow_walk_in && <span className="rounded bg-emerald-50 px-2 py-0.5 text-emerald-700">Walk-in</span>}
                </div>
                <div className="flex items-center gap-2">
                  <button type="button" onClick={() => startEdit(s)} className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 hover:bg-slate-50 dark:border-slate-700">
                    <Pencil className="h-3 w-3" /> Edit
                  </button>
                  <button
                    type="button"
                    onClick={() => toggleActive.mutate(s)}
                    className={`rounded-full px-2.5 py-1 font-semibold ${s.is_active ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"}`}
                  >
                    {s.is_active ? "Active" : "Paused"}
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </DashboardShell>
  );
}
