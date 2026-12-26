"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Trash2 } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface Customer {
  id: string;
  full_name: string;
  phone: string | null;
  email: string | null;
  preferred_language: string;
}

export default function CustomersPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [form, setForm] = useState({ full_name: "", phone: "", email: "", preferred_language: "en" });
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const { data } = useQuery<{ items: Customer[]; total: number }>({
    queryKey: ["customers", search],
    queryFn: () => apiRequest(`/customers${search ? `?search=${encodeURIComponent(search)}` : ""}`),
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiRequest("/customers", {
        method: "POST",
        body: JSON.stringify({ ...form, email: form.email || undefined }),
      }),
    onSuccess: () => {
      setForm({ full_name: "", phone: "", email: "", preferred_language: "en" });
      setStatusMsg("Customer saved.");
      qc.invalidateQueries({ queryKey: ["customers"] });
    },
    onError: (e: Error) => setStatusMsg(e.message),
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/customers/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setStatusMsg("Customer personal data deleted and anonymized.");
      qc.invalidateQueries({ queryKey: ["customers"] });
    },
    onError: (e: Error) => setStatusMsg(e.message),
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
      setStatusMsg(e instanceof Error ? e.message : "Export failed.");
    }
  };

  return (
    <DashboardShell title="Customers">
      {statusMsg && (
        <div className="mb-4 rounded-xl border border-brand-200 bg-brand-50 px-4 py-2 text-sm text-brand-900">
          {statusMsg}
        </div>
      )}
      <div className="mb-6 grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="text-base font-semibold">Add Customer</h2>
          <input required placeholder="Full name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="Phone" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input type="email" placeholder="Email (optional)" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <select value={form.preferred_language} onChange={(e) => setForm({ ...form, preferred_language: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
            <option value="en">English</option>
            <option value="am">አማርኛ (Amharic)</option>
          </select>
          <button type="submit" disabled={createMut.isPending} className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white disabled:opacity-60">
            Save Customer
          </button>
        </form>

        <div className="lg:col-span-2 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <div className="mb-4 flex items-center justify-between gap-2">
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
                    onClick={() => exportCustomer(c)}
                    className="rounded-md border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300"
                    title="Export customer data"
                  >
                    <Download className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => deleteMut.mutate(c.id)}
                    className="rounded-md border border-red-200 p-1.5 text-red-600 hover:bg-red-50 dark:border-red-900"
                    title="Delete & anonymize customer"
                  >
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
