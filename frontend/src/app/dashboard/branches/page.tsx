"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface BranchItem {
  id: string;
  name: string;
  slug: string;
  city: string;
  country: string;
  timezone: string;
  is_default: boolean;
}

export default function BranchesPage() {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [city, setCity] = useState("Addis Ababa");
  const [timezone, setTimezone] = useState("Africa/Addis_Ababa");
  const [err, setErr] = useState<string | null>(null);

  const { data: branches = [] } = useQuery<BranchItem[]>({
    queryKey: ["branches"],
    queryFn: () => apiRequest<BranchItem[]>("/branches"),
  });

  const createMut = useMutation({
    mutationFn: () => apiRequest("/branches", { method: "POST", body: JSON.stringify({ name, city, timezone }) }),
    onSuccess: () => {
      setName("");
      setErr(null);
      qc.invalidateQueries({ queryKey: ["branches"] });
    },
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <DashboardShell title="Branches">
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="text-base font-semibold">Add Branch</h2>
          {err && <p className="rounded-lg bg-red-50 p-2 text-xs text-red-700">{err}</p>}
          <input required placeholder="Branch name" value={name} onChange={(e) => setName(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="City" value={city} onChange={(e) => setCity(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="Timezone" value={timezone} onChange={(e) => setTimezone(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white">Create Branch</button>
        </form>

        <div className="lg:col-span-2 grid gap-4 sm:grid-cols-2">
          {branches.map((b) => (
            <div key={b.id} className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold">{b.name}</h3>
                {b.is_default && <span className="rounded-md bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700">Default</span>}
              </div>
              <p className="mt-1 text-xs text-slate-500">{b.city}, {b.country}</p>
              <p className="mt-2 text-xs text-slate-400">TZ: {b.timezone} &middot; /{b.slug}</p>
            </div>
          ))}
        </div>
      </div>
    </DashboardShell>
  );
}
