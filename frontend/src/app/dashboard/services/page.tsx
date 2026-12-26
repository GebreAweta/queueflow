"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";
import { formatCurrency } from "@/lib/utils";

interface ServiceItem {
  id: string;
  name: string;
  name_am: string | null;
  duration_minutes: number;
  buffer_minutes: number;
  price: string;
  currency: string;
  ticket_prefix: string;
  is_active: boolean;
}

export default function ServicesPage() {
  const qc = useQueryClient();
  const [form, setForm] = useState({
    name: "",
    name_am: "",
    duration_minutes: 30,
    buffer_minutes: 5,
    price: "300",
    currency: "ETB",
    ticket_prefix: "A",
  });
  const [err, setErr] = useState<string | null>(null);

  const { data: services = [] } = useQuery<ServiceItem[]>({
    queryKey: ["services"],
    queryFn: () => apiRequest<ServiceItem[]>("/services"),
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiRequest("/services", {
        method: "POST",
        body: JSON.stringify({
          ...form,
          duration_minutes: Number(form.duration_minutes),
          buffer_minutes: Number(form.buffer_minutes),
          price: String(form.price),
        }),
      }),
    onSuccess: () => {
      setForm({ ...form, name: "", name_am: "" });
      setErr(null);
      qc.invalidateQueries({ queryKey: ["services"] });
    },
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <DashboardShell title="Services">
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="text-base font-semibold">Add Service</h2>
          {err && <p className="text-xs text-red-600">{err}</p>}
          <input required placeholder="Service name (EN)" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="Service name (አማርኛ)" value={form.name_am} onChange={(e) => setForm({ ...form, name_am: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <div className="grid grid-cols-2 gap-2">
            <input type="number" min={5} value={form.duration_minutes} onChange={(e) => setForm({ ...form, duration_minutes: Number(e.target.value) })} placeholder="Minutes" className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <input type="number" min={0} value={form.buffer_minutes} onChange={(e) => setForm({ ...form, buffer_minutes: Number(e.target.value) })} placeholder="Buffer" className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </div>
          <div className="grid grid-cols-3 gap-2">
            <input value={form.price} onChange={(e) => setForm({ ...form, price: e.target.value })} placeholder="Price" className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <input value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value })} placeholder="ETB" className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            <input maxLength={4} value={form.ticket_prefix} onChange={(e) => setForm({ ...form, ticket_prefix: e.target.value })} placeholder="Prefix" className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </div>
          <button type="submit" className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white">Create Service</button>
        </form>

        <div className="lg:col-span-2 grid gap-4 sm:grid-cols-2">
          {services.map((s) => (
            <div key={s.id} className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="font-semibold">{s.name}</h3>
                  {s.name_am && <p className="text-xs text-slate-500">{s.name_am}</p>}
                </div>
                <span className="queue-number rounded-md bg-brand-50 px-2 py-0.5 text-xs font-bold text-brand-700">
                  {s.ticket_prefix}
                </span>
              </div>
              <p className="mt-3 text-sm text-slate-600 dark:text-slate-300">
                {s.duration_minutes} min (+{s.buffer_minutes}m buffer)
              </p>
              <p className="mt-1 font-semibold">{formatCurrency(s.price, s.currency)}</p>
            </div>
          ))}
        </div>
      </div>
    </DashboardShell>
  );
}
