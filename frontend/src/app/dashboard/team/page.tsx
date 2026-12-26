"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface TeamMember {
  membership_id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
}

export default function TeamPage() {
  const qc = useQueryClient();
  const [form, setForm] = useState({ email: "", full_name: "", role: "RECEPTIONIST", temporary_password: "" });
  const [err, setErr] = useState<string | null>(null);

  const { data: team = [] } = useQuery<TeamMember[]>({
    queryKey: ["team"],
    queryFn: () => apiRequest<TeamMember[]>("/organizations/current/team"),
  });

  const invite = useMutation({
    mutationFn: () =>
      apiRequest("/organizations/current/team", {
        method: "POST",
        body: JSON.stringify({ ...form, temporary_password: form.temporary_password || undefined }),
      }),
    onSuccess: () => {
      setForm({ email: "", full_name: "", role: "RECEPTIONIST", temporary_password: "" });
      setErr(null);
      qc.invalidateQueries({ queryKey: ["team"] });
    },
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <DashboardShell title="Team & Roles">
      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            invite.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="text-base font-semibold">Add Team Member</h2>
          {err && <p className="rounded-lg bg-red-50 p-2 text-xs text-red-700">{err}</p>}
          <input required placeholder="Full name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input required type="email" placeholder="Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
            {["ADMIN", "MANAGER", "RECEPTIONIST", "SERVICE_PROVIDER", "VIEWER"].map((r) => (
              <option key={r} value={r}>{r}</option>
            ))}
          </select>
          <input type="password" minLength={8} placeholder="Temp password (optional)" value={form.temporary_password} onChange={(e) => setForm({ ...form, temporary_password: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" className="w-full rounded-lg bg-brand-600 py-2 text-sm font-semibold text-white">Invite Member</button>
        </form>

        <div className="lg:col-span-2 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-3 text-base font-semibold">Members ({team.length})</h2>
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {team.map((m) => (
              <div key={m.membership_id} className="flex items-center justify-between py-3 text-sm">
                <div>
                  <p className="font-medium">{m.full_name}</p>
                  <p className="text-xs text-slate-500">{m.email}</p>
                </div>
                <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold dark:bg-slate-800">{m.role}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
