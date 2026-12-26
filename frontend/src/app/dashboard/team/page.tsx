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

const ROLE_DESCRIPTIONS: Record<string, string> = {
  OWNER: "Full access including billing & ownership",
  ADMIN: "Manage branches, staff, services, team & settings",
  MANAGER: "Manage schedules, queues, priority & analytics",
  RECEPTIONIST: "Manage appointments, check-in & walk-in queues",
  SERVICE_PROVIDER: "View schedule and operate assigned queues",
  VIEWER: "Read-only access to dashboards & analytics",
};

export default function TeamPage() {
  const qc = useQueryClient();
  const [form, setForm] = useState({ email: "", full_name: "", role: "RECEPTIONIST", temporary_password: "" });
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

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
      setMsg("Team member added successfully.");
      qc.invalidateQueries({ queryKey: ["team"] });
    },
    onError: (e: Error) => {
      setMsg(null);
      setErr(e.message);
    },
  });

  const updateMember = useMutation({
    mutationFn: ({ id, role, is_active }: { id: string; role?: string; is_active?: boolean }) =>
      apiRequest(`/organizations/current/team/${id}`, { method: "PATCH", body: JSON.stringify({ role, is_active }) }),
    onSuccess: () => {
      setMsg("Member updated.");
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
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="text-base font-semibold">Add Team Member</h2>
          {err && <p className="rounded-lg bg-red-50 p-2 text-xs text-red-700">{err}</p>}
          {msg && <p className="rounded-lg bg-emerald-50 p-2 text-xs text-emerald-700">{msg}</p>}
          <label className="block text-xs font-medium">
            Full Name *
            <input required minLength={2} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} placeholder="Staff member name" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Email Address *
            <input required type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="name@example.com" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <label className="block text-xs font-medium">
            Role
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
              {["ADMIN", "MANAGER", "RECEPTIONIST", "SERVICE_PROVIDER", "VIEWER"].map((r) => (
                <option key={r} value={r}>{r}</option>
              ))}
            </select>
            <span className="mt-1 block text-[11px] font-normal text-slate-500">{ROLE_DESCRIPTIONS[form.role]}</span>
          </label>
          <label className="block text-xs font-medium">
            Temporary Password (optional, 8+ chars)
            <input type="password" minLength={8} value={form.temporary_password} onChange={(e) => setForm({ ...form, temporary_password: e.target.value })} placeholder="Auto-generated if blank" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          </label>
          <button type="submit" disabled={invite.isPending} className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60">
            {invite.isPending ? "Adding..." : "Add Member"}
          </button>
        </form>

        <div className="lg:col-span-2 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-3 text-base font-semibold">Members ({team.length})</h2>
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {team.map((m) => (
              <div key={m.membership_id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                <div>
                  <p className="font-medium">{m.full_name}</p>
                  <p className="text-xs text-slate-500">{m.email}</p>
                </div>
                <div className="flex items-center gap-2">
                  {m.role === "OWNER" ? (
                    <span className="rounded-full bg-brand-50 px-3 py-1 text-xs font-semibold text-brand-700">OWNER</span>
                  ) : (
                    <>
                      <select
                        value={m.role}
                        onChange={(e) => updateMember.mutate({ id: m.membership_id, role: e.target.value })}
                        className="rounded-md border border-slate-300 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950"
                      >
                        {["ADMIN", "MANAGER", "RECEPTIONIST", "SERVICE_PROVIDER", "VIEWER"].map((r) => (
                          <option key={r} value={r}>{r}</option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={() => updateMember.mutate({ id: m.membership_id, is_active: !m.is_active })}
                        className={`rounded-full px-2.5 py-1 text-xs font-semibold ${m.is_active ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"}`}
                      >
                        {m.is_active ? "Active" : "Inactive"}
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
