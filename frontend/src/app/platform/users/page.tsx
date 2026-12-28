"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PlatformShell } from "@/components/platform-shell";
import { apiRequest } from "@/lib/api";

interface GlobalUser {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_email_verified: boolean;
  platform_roles: string[];
  memberships: { organization_id: string; organization_name: string; role: string }[];
  last_login_at: string | null;
  created_at: string;
}

const PLATFORM_ROLES = [
  "PLATFORM_SUPER_ADMIN",
  "PLATFORM_ADMIN",
  "PLATFORM_SUPPORT_ADMIN",
  "PLATFORM_BILLING_ADMIN",
  "PLATFORM_OPERATIONS_ADMIN",
  "PLATFORM_AUDITOR",
];

export default function PlatformUsersPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [roleTarget, setRoleTarget] = useState<GlobalUser | null>(null);
  const [selectedRole, setSelectedRole] = useState("PLATFORM_SUPPORT_ADMIN");
  const [reason, setReason] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  if (search.trim()) params.set("search", search.trim());

  const { data, isLoading } = useQuery({
    queryKey: ["platform-users", search, page],
    queryFn: () => apiRequest<{ items: GlobalUser[]; total: number }>(`/platform/users?${params}`),
  });

  const statusMut = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      apiRequest(`/platform/users/${id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ is_active, reason: is_active ? "Account reactivated by admin" : "Account suspended by admin" }),
      }),
    onSuccess: () => {
      setFeedback("User account status updated.");
      qc.invalidateQueries({ queryKey: ["platform-users"] });
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  const revokeMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/platform/users/${id}/revoke-sessions`, { method: "POST" }),
    onSuccess: () => setFeedback("All active sessions revoked immediately."),
    onError: (e: Error) => setFeedback(e.message),
  });

  const assignRoleMut = useMutation({
    mutationFn: () =>
      apiRequest(`/platform/users/${roleTarget!.id}/platform-roles`, {
        method: "POST",
        body: JSON.stringify({ role_name: selectedRole, reason }),
      }),
    onSuccess: () => {
      setFeedback("Platform role assigned.");
      setRoleTarget(null);
      setReason("");
      qc.invalidateQueries({ queryKey: ["platform-users"] });
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  const removeRoleMut = useMutation({
    mutationFn: ({ id, role }: { id: string; role: string }) =>
      apiRequest(`/platform/users/${id}/platform-roles/${role}`, { method: "DELETE" }),
    onSuccess: () => {
      setFeedback("Platform role removed and user sessions revoked.");
      qc.invalidateQueries({ queryKey: ["platform-users"] });
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  return (
    <PlatformShell title="Global Users" subtitle="Manage accounts, revoke sessions, and assign granular platform roles">
      {feedback && (
        <div className="mb-4 flex items-center justify-between rounded-lg border bg-white px-4 py-2 text-sm dark:border-slate-700 dark:bg-slate-900">
          <span>{feedback}</span>
          <button type="button" onClick={() => setFeedback(null)} className="text-xs text-slate-500">Dismiss</button>
        </div>
      )}

      <div className="mb-4">
        <input
          value={search}
          onChange={(e) => { setSearch(e.target.value); setPage(1); }}
          placeholder="Search by name or email..."
          className="w-full max-w-sm rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
        />
      </div>

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <table className="w-full min-w-[780px] text-left text-sm">
          <thead className="border-b bg-slate-50 text-xs font-semibold uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
            <tr>
              <th className="px-4 py-3">User</th>
              <th className="px-4 py-3">Tenant Memberships</th>
              <th className="px-4 py-3">Platform Roles</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {isLoading && <tr><td colSpan={5} className="px-4 py-8 text-center text-slate-500">Loading users...</td></tr>}
            {data?.items.map((u) => (
              <tr key={u.id}>
                <td className="px-4 py-3">
                  <div className="font-semibold">{u.full_name}</div>
                  <div className="text-xs text-slate-500">{u.email}</div>
                </td>
                <td className="px-4 py-3 text-xs">
                  {u.memberships.length === 0 ? "—" : u.memberships.map((m) => (
                    <div key={`${m.organization_id}-${m.role}`}>{m.organization_name} ({m.role})</div>
                  ))}
                </td>
                <td className="px-4 py-3">
                  <div className="flex flex-wrap gap-1">
                    {u.platform_roles.map((r) => (
                      <span key={r} className="inline-flex items-center gap-1 rounded bg-brand-50 px-2 py-0.5 text-[11px] font-medium text-brand-700 dark:bg-brand-950 dark:text-brand-300">
                        {r.replace("PLATFORM_", "")}
                        <button
                          type="button"
                          onClick={() => removeRoleMut.mutate({ id: u.id, role: r })}
                          className="ml-0.5 text-brand-500 hover:text-red-600"
                          title="Remove role"
                        >
                          ×
                        </button>
                      </span>
                    ))}
                  </div>
                </td>
                <td className="px-4 py-3">
                  <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${u.is_active ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700"}`}>
                    {u.is_active ? "ACTIVE" : "DISABLED"}
                  </span>
                </td>
                <td className="space-x-2 px-4 py-3 text-right text-xs">
                  <button type="button" onClick={() => setRoleTarget(u)} className="font-medium text-brand-600 hover:underline">Add Role</button>
                  <button type="button" onClick={() => revokeMut.mutate(u.id)} className="font-medium text-amber-600 hover:underline">Revoke</button>
                  <button
                    type="button"
                    onClick={() => statusMut.mutate({ id: u.id, is_active: !u.is_active })}
                    className={`font-medium hover:underline ${u.is_active ? "text-red-600" : "text-emerald-600"}`}
                  >
                    {u.is_active ? "Suspend" : "Activate"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {roleTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-md rounded-xl bg-white p-6 shadow-xl dark:bg-slate-900">
            <h2 className="text-base font-semibold">Assign Platform Role — {roleTarget.email}</h2>
            <div className="mt-4 space-y-3">
              <select value={selectedRole} onChange={(e) => setSelectedRole(e.target.value)} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                {PLATFORM_ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
              <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Justification (required)" className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button type="button" onClick={() => setRoleTarget(null)} className="rounded-lg border px-3 py-1.5 text-xs">Cancel</button>
              <button disabled={reason.trim().length < 3 || assignRoleMut.isPending} onClick={() => assignRoleMut.mutate()} className="rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50">
                Assign Role
              </button>
            </div>
          </div>
        </div>
      )}
    </PlatformShell>
  );
}
