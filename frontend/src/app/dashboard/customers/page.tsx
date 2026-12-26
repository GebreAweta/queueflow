"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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
      qc.invalidateQueries({ queryKey: ["customers"] });
    },
  });

  return (
    <DashboardShell title="Customers">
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
          <button type="submit" className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white">Save Customer</button>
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
              <div key={c.id} className="flex items-center justify-between py-3 text-sm">
                <div>
                  <p className="font-medium">{c.full_name}</p>
                  <p className="text-xs text-slate-500">{c.phone || "No phone"} &middot; {c.email || "No email"}</p>
                </div>
                <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs uppercase dark:bg-slate-800">{c.preferred_language}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
