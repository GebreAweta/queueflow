"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { useBusinessConfig } from "@/lib/use-config";
import { apiRequest } from "@/lib/api";
import { formatCurrency, formatLocalDateTime } from "@/lib/utils";

interface ResourceItem { id: string; code: string; name: string; capacity: number; }
interface ReservationItem {
  id: string;
  reference_code: string;
  resource_name: string;
  start_time: string;
  end_time: string;
  party_size: number;
  vehicle_plate: string | null;
  status: string;
  total_price: string;
  currency: string;
}
interface Utilization { total_resources: number; occupied_resources: number; available_resources: number; active_reservations: number; utilization_percent: number; }

export default function ReservationsPage() {
  const qc = useQueryClient();
  const { term } = useBusinessConfig();
  const [form, setForm] = useState({ resource_id: "", customer_name: "", customer_phone: "", start_time: "", end_time: "", party_size: 1, vehicle_plate: "", notes: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const { data: resources = [] } = useQuery<ResourceItem[]>({ queryKey: ["resources"], queryFn: () => apiRequest<ResourceItem[]>("/resources") });
  const { data: reservations = [] } = useQuery<ReservationItem[]>({ queryKey: ["reservations"], queryFn: () => apiRequest<ReservationItem[]>("/reservations") });
  const { data: util } = useQuery<Utilization>({ queryKey: ["reservation-util"], queryFn: () => apiRequest<Utilization>("/reservations/analytics") });

  const createMut = useMutation({
    mutationFn: () =>
      apiRequest("/reservations", {
        method: "POST",
        body: JSON.stringify({
          resource_id: form.resource_id || resources[0]?.id,
          customer_name: form.customer_name || undefined,
          customer_phone: form.customer_phone || undefined,
          start_time: new Date(form.start_time).toISOString(),
          end_time: new Date(form.end_time).toISOString(),
          party_size: Number(form.party_size),
          vehicle_plate: form.vehicle_plate || undefined,
          notes: form.notes,
        }),
      }),
    onSuccess: () => {
      setMsg("Reservation confirmed.");
      setErr(null);
      setForm({ ...form, customer_name: "", customer_phone: "", vehicle_plate: "", notes: "" });
      qc.invalidateQueries({ queryKey: ["reservations"] });
      qc.invalidateQueries({ queryKey: ["reservation-util"] });
    },
    onError: (e: Error) => { setMsg(null); setErr(e.message); },
  });

  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) => apiRequest(`/reservations/${id}/status`, { method: "POST", body: JSON.stringify({ status }) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["reservations"] });
      qc.invalidateQueries({ queryKey: ["resources"] });
      qc.invalidateQueries({ queryKey: ["reservation-util"] });
    },
  });

  return (
    <DashboardShell title={term("reservations", "Reservations")}>
      {util && (
        <div className="mb-6 grid gap-4 sm:grid-cols-4">
          <div className="rounded-xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900"><p className="text-xs text-slate-500">Total {term("resources", "Resources")}</p><p className="text-2xl font-bold">{util.total_resources}</p></div>
          <div className="rounded-xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900"><p className="text-xs text-slate-500">Occupied</p><p className="text-2xl font-bold text-amber-600">{util.occupied_resources}</p></div>
          <div className="rounded-xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900"><p className="text-xs text-slate-500">Active Reservations</p><p className="text-2xl font-bold text-brand-600">{util.active_reservations}</p></div>
          <div className="rounded-xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900"><p className="text-xs text-slate-500">Utilization</p><p className="text-2xl font-bold text-emerald-600">{util.utilization_percent}%</p></div>
        </div>
      )}

      {err && <div className="mb-4 rounded-xl bg-red-50 p-3 text-sm text-red-700">{err}</div>}
      {msg && <div className="mb-4 rounded-xl bg-emerald-50 p-3 text-sm text-emerald-800">{msg}</div>}

      <div className="grid gap-6 lg:grid-cols-3">
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-base font-semibold">New {term("reservation", "Reservation")}</h2>
          <label className="block text-xs font-medium">
            {term("resource", "Resource")} *
            <select value={form.resource_id || resources[0]?.id || ""} onChange={(e) => setForm({ ...form, resource_id: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
              {resources.map((r) => <option key={r.id} value={r.id}>{r.code} — {r.name} (cap {r.capacity})</option>)}
            </select>
          </label>
          <label className="block text-xs font-medium">
            Start Time *
            <input type="datetime-local" required value={form.start_time} onChange={(e) => setForm({ ...form, start_time: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            End Time *
            <input type="datetime-local" required value={form.end_time} onChange={(e) => setForm({ ...form, end_time: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-xs font-medium">
              Party Size
              <input type="number" min={1} value={form.party_size} onChange={(e) => setForm({ ...form, party_size: Number(e.target.value) })} className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
            <label className="block text-xs font-medium">
              Vehicle Plate (opt)
              <input value={form.vehicle_plate} onChange={(e) => setForm({ ...form, vehicle_plate: e.target.value.toUpperCase() })} placeholder="AA-12345" className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </label>
          </div>
          <input placeholder={`${term("customer", "Guest")} name`} value={form.customer_name} onChange={(e) => setForm({ ...form, customer_name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="Phone" value={form.customer_phone} onChange={(e) => setForm({ ...form, customer_phone: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" disabled={resources.length === 0 || createMut.isPending} className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white disabled:opacity-50">
            Confirm Reservation
          </button>
        </form>

        <div className="lg:col-span-2 overflow-x-auto rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-3 text-base font-semibold">Active &amp; Recent ({reservations.length})</h2>
          <table className="w-full text-left text-xs">
            <thead className="border-b text-slate-500 dark:border-slate-800">
              <tr><th className="py-2 pr-2">Ref</th><th className="py-2 pr-2">Resource</th><th className="py-2 pr-2">Window</th><th className="py-2 pr-2">Details</th><th className="py-2 pr-2">Status</th><th className="py-2 text-right">Action</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {reservations.length === 0 && <tr><td colSpan={6} className="py-8 text-center text-slate-400">No reservations yet.</td></tr>}
              {reservations.map((res) => (
                <tr key={res.id}>
                  <td className="queue-number py-2.5 pr-2 font-semibold">{res.reference_code}</td>
                  <td className="py-2.5 pr-2">{res.resource_name}</td>
                  <td className="py-2.5 pr-2">{formatLocalDateTime(res.start_time)}<br />{formatLocalDateTime(res.end_time)}</td>
                  <td className="py-2.5 pr-2">Size: {res.party_size}{res.vehicle_plate ? ` · ${res.vehicle_plate}` : ""}<br />{formatCurrency(res.total_price, res.currency)}</td>
                  <td className="py-2.5 pr-2"><span className="rounded-full bg-slate-100 px-2 py-0.5 font-semibold dark:bg-slate-800">{res.status}</span></td>
                  <td className="py-2.5 text-right">
                    <select value={res.status} onChange={(e) => setStatus.mutate({ id: res.id, status: e.target.value })} className="rounded border px-1.5 py-1 text-[11px] dark:border-slate-700 dark:bg-slate-950">
                      {["CONFIRMED", "CHECKED_IN", "COMPLETED", "CANCELLED", "NO_SHOW", "EXPIRED"].map((st) => <option key={st} value={st}>{st}</option>)}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </DashboardShell>
  );
}
