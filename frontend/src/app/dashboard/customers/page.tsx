"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Pencil, Trash2, X } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface Customer {
  id: string;
  full_name: string;
  phone: string | null;
  email: string | null;
  preferred_language: string;
  notes?: string;
}

const EMPTY_CUST = { full_name: "", phone: "", email: "", preferred_language: "en", notes: "" };

export default function CustomersPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [form, setForm] = useState(EMPTY_CUST);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const { data } = useQuery<{ items: Customer[]; total: number }>({
    queryKey: ["customers", search],
    queryFn: () => apiRequest(`/customers${search ? `?search=${encodeURIComponent(search)}` : ""}`),
  });

  const saveMut = useMutation({
    mutationFn: () => {
      const payload = {
        full_name: form.full_name,
        phone: form.phone || null,
        email: form.email || null,
        preferred_language: form.preferred_language,
        notes: form.notes,
      };
      return editingId
        ? apiRequest(`/customers/${editingId}`, { method: "PATCH", body: JSON.stringify(payload) })
        : apiRequest("/customers", { method: "POST", body: JSON.stringify(payload) });
    },
    onSuccess: () => {
      setStatusMsg(editingId ? "Customer updated." : "Customer added.");
      setErrMsg(null);
      setEditingId(null);
      setForm(EMPTY_CUST);
      qc.invalidateQueries({ queryKey: ["customers"] });
    },
    onError: (e: Error) => {
      setStatusMsg(null);
      setErrMsg(e.message);
    },
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/customers/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setStatusMsg("Customer personal data deleted and anonymized.");
      qc.invalidateQueries({ queryKey: ["customers"] });
    },
    onError: (e: Error) => setErrMsg(e.message),
  });

  const exportCustomer = async (cust: Customer) => {
    try {
      const payload = await apiRequest(`/customers/${cust.id}/export`);
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `customer-${cust.id.slice(0, 8)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setStatusMsg(`Exported data for ${cust.full_name}.`);
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "Export failed.");
    }
  };

  return (
    <DashboardShell title="Customers">
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">{editingId ? "Edit Customer" : "Add Customer"}</h2>
            {editingId && (
              <button type="button" onClick={() => { setEditingId(null); setForm(EMPTY_CUST); }} className="text-slate-500">
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
          {errMsg && <div className="rounded-lg bg-red-50 p-2 text-xs text-red-700">{errMsg}</div>}
          {statusMsg && <div className="rounded-lg bg-emerald-50 p-2 text-xs text-emerald-700">{statusMsg}</div>}
          <label className="block text-xs font-medium">
            Full Name *
            <input required minLength={2} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} placeholder="Customer full name" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Phone Number
            <input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="+251..." className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Email Address
            <input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="optional@example.com" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Preferred Language
            <select value={form.preferred_language} onChange={(e) => setForm({ ...form, preferred_language: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
              <option value="en">English</option>
              <option value="am">አማርኛ (Amharic)</option>
            </select>
          </label>
          <label className="block text-xs font-medium">
            Scheduling Notes (no medical data)
            <textarea rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} placeholder="Contact preferences..." className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <button type="submit" disabled={saveMut.isPending} className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60">
            {saveMut.isPending ? "Saving..." : editingId ? "Update Customer" : "Save Customer"}
          </button>
        </form>

        <div className="lg:col-span-2 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold">Directory ({data?.total ?? 0})</h2>
            <input
              placeholder="Search name, phone, email..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </div>
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {(data?.items.length ?? 0) === 0 && <p className="py-8 text-center text-sm text-slate-400">No customers found.</p>}
            {data?.items.map((c) => (
              <div key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                <div>
                  <p className="font-medium">{c.full_name}</p>
                  <p className="text-xs text-slate-500">{c.phone || "No phone"} &middot; {c.email || "No email"}</p>
                </div>
                <div className="flex items-center gap-2">
                  <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs uppercase dark:bg-slate-800">{c.preferred_language}</span>
                  <button
                    type="button"
                    onClick={() => {
                      setEditingId(c.id);
                      setForm({ full_name: c.full_name, phone: c.phone || "", email: c.email || "", preferred_language: c.preferred_language, notes: c.notes || "" });
                    }}
                    className="rounded-md border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-100 dark:border-slate-700"
                    title="Edit customer"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </button>
                  <button type="button" onClick={() => exportCustomer(c)} className="rounded-md border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-100 dark:border-slate-700" title="Export customer data">
                    <Download className="h-3.5 w-3.5" />
                  </button>
                  <button type="button" onClick={() => deleteMut.mutate(c.id)} className="rounded-md border border-red-200 p-1.5 text-red-600 hover:bg-red-50 dark:border-red-900" title="Delete & anonymize customer">
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
