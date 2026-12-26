"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface BillingData {
  subscription: { plan: string; status: string; currency: string; monthly_price: string; external_provider: string };
  limits: { max_branches: number | null; max_staff: number | null; max_monthly_appointments: number | null };
  usage: { appointments_this_month: number; period: string };
  plans: Array<{ code: string; name: string; suggested_price_etb: string; suggested_price_usd: string; max_branches: number | null; max_staff: number | null; max_monthly_appointments: number | null }>;
  invoices: Array<{ invoice_number: string; amount: string; currency: string; status: string; provider: string }>;
}

export default function BillingPage() {
  const qc = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [currency, setCurrency] = useState<"ETB" | "USD">("ETB");

  const { data } = useQuery<BillingData>({
    queryKey: ["billing"],
    queryFn: () => apiRequest<BillingData>("/billing"),
  });

  const upgrade = useMutation({
    mutationFn: (plan: string) =>
      apiRequest<{ checkout: { message: string } }>("/billing/upgrade-request", {
        method: "POST",
        body: JSON.stringify({ plan, currency }),
      }),
    onSuccess: (res) => {
      setErr(null);
      setNotice(res.checkout.message);
      qc.invalidateQueries({ queryKey: ["billing"] });
    },
    onError: (e: Error) => {
      setNotice(null);
      setErr(e.message);
    },
  });

  return (
    <DashboardShell title="Billing & Subscription">
      {err && <div className="mb-4 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">{err}</div>}
      {notice && <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">{notice}</div>}
      {data && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Current Plan</p>
              <p className="mt-1 text-2xl font-bold">{data.subscription.plan}</p>
              <p className="text-xs text-emerald-600">{data.subscription.status}</p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Appointments ({data.usage.period})</p>
              <p className="queue-number mt-1 text-2xl font-bold">
                {data.usage.appointments_this_month} / {data.limits.max_monthly_appointments ?? "∞"}
              </p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <label className="block text-xs text-slate-500">
                Invoice Currency
                <select value={currency} onChange={(e) => setCurrency(e.target.value as "ETB" | "USD")} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-semibold text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100">
                  <option value="ETB">ETB — Ethiopian Birr</option>
                  <option value="USD">USD — US Dollar</option>
                </select>
              </label>
              <p className="mt-1 text-[11px] text-slate-400">Provider: {data.subscription.external_provider.toUpperCase()}</p>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-4">
            {data.plans.map((p) => (
              <div key={p.code} className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
                <h3 className="font-bold">{p.name}</h3>
                <p className="mt-2 text-lg font-semibold">
                  {currency === "ETB" ? `${p.suggested_price_etb} ETB` : `$${p.suggested_price_usd}`}
                </p>
                <p className="text-xs text-slate-500">
                  {p.max_branches ?? "Multi"} branch &middot; {p.max_staff ?? "Extended"} staff
                </p>
                <button
                  disabled={data.subscription.plan === p.code || upgrade.isPending}
                  onClick={() => upgrade.mutate(p.code)}
                  className="mt-4 w-full rounded-lg bg-brand-600 py-1.5 text-xs font-semibold text-white disabled:opacity-40"
                >
                  {data.subscription.plan === p.code ? "Active Plan" : "Request Upgrade"}
                </button>
              </div>
            ))}
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="mb-3 text-base font-semibold">Invoices</h2>
            {data.invoices.length === 0 ? (
              <p className="text-sm text-slate-400">No invoices yet.</p>
            ) : (
              <div className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
                {data.invoices.map((inv) => (
                  <div key={inv.invoice_number} className="flex justify-between py-2">
                    <span className="font-medium">{inv.invoice_number}</span>
                    <span>{inv.amount} {inv.currency}</span>
                    <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">{inv.status}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </DashboardShell>
  );
}
