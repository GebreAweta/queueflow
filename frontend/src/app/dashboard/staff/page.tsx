"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface StaffMember {
  id: string;
  display_name: string;
  title: string;
  email: string | null;
  is_available_now: boolean;
  is_active: boolean;
}

export default function StaffPage() {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [title, setTitle] = useState("");
  const [err, setErr] = useState<string | null>(null);

  const { data: staff = [] } = useQuery<StaffMember[]>({
    queryKey: ["staff"],
    queryFn: () => apiRequest<StaffMember[]>("/staff"),
  });

  const createMut = useMutation({
    mutationFn: () => apiRequest("/staff", { method: "POST", body: JSON.stringify({ display_name: name, title }) }),
    onSuccess: () => {
      setName("");
      setTitle("");
      setErr(null);
      qc.invalidateQueries({ queryKey: ["staff"] });
    },
    onError: (e: Error) => setErr(e.message),
  });

  const toggleAvail = useMutation({
    mutationFn: (s: StaffMember) =>
      apiRequest(`/staff/${s.id}`, { method: "PATCH", body: JSON.stringify({ is_available_now: !s.is_available_now }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["staff"] }),
  });

  return (
    <DashboardShell title="Staff Profiles">
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="text-base font-semibold">Add Service Provider</h2>
          {err && <p className="rounded-lg bg-red-50 p-2 text-xs text-red-700">{err}</p>}
          <input required placeholder="Full name" value={name} onChange={(e) => setName(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input placeholder="Title (e.g., Specialist)" value={title} onChange={(e) => setTitle(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white">Add Staff</button>
        </form>

        <div className="lg:col-span-2 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-4 text-base font-semibold">Active Staff ({staff.length})</h2>
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {staff.map((st) => (
              <div key={st.id} className="flex items-center justify-between py-3">
                <div>
                  <p className="font-medium">{st.display_name}</p>
                  <p className="text-xs text-slate-500">{st.title || "Service Provider"}</p>
                </div>
                <button
                  onClick={() => toggleAvail.mutate(st)}
                  className={`rounded-full px-3 py-1 text-xs font-semibold ${
                    st.is_available_now ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"
                  }`}
                >
                  {st.is_available_now ? "Available" : "Away"}
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
