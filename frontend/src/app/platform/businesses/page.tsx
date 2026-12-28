"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PlatformShell } from "@/components/platform-shell";
import { apiRequest } from "@/lib/api";

interface BusinessSummary {
  id: string;
  name: string;
  slug: string;
  business_type_slug: string;
  status: string;
  suspension_reason: string | null;
  owner: { id: string; full_name: string; email: string } | null;
  subscription: { plan: string; status: string; currency: string; monthly_price: string } | null;
  counts: { branches: number; staff: number; appointments: number };
  created_at: string;
}

export default function PlatformBusinessesPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [actionTarget, setActionTarget] = useState<{ org: BusinessSummary; action: string } | null>(null);
  const [reason, setReason] = useState("");
  const [suspendMsg, setSuspendMsg] = useState("");
  const [policy, setPolicy] = useState({
    disable_admin: true,
    disable_appointments: true,
    disable_reservations: true,
    disable_queue: true,
  });
  const [transferTarget, setTransferTarget] = useState<BusinessSummary | null>(null);
  const [newOwnerEmail, setNewOwnerEmail] = useState("");
  const [transferReason, setTransferReason] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  if (search.trim()) params.set("search", search.trim());
  if (statusFilter) params.set("status", statusFilter);

  const { data, isLoading, error } = useQuery({
    queryKey: ["platform-businesses", search, statusFilter, page],
    queryFn: () => apiRequest<{ items: BusinessSummary[]; total: number }>(`/platform/businesses?${params}`),
  });

  const statusMut = useMutation({
    mutationFn: () =>
      apiRequest(`/platform/businesses/${actionTarget!.org.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({
          action: actionTarget!.action,
          reason,
          suspension_message: suspendMsg || undefined,
          suspension_policy: actionTarget!.action === "suspend" ? policy : undefined,
        }),
      }),
    onSuccess: () => {
      setFeedback("Business status updated.");
      setActionTarget(null);
      setReason("");
      setSuspendMsg("");
      qc.invalidateQueries({ queryKey: ["platform-businesses"] });
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  const transferMut = useMutation({
    mutationFn: () =>
      apiRequest(`/platform/businesses/${transferTarget!.id}/transfer-ownership`, {
        method: "POST",
        body: JSON.stringify({ new_owner_email: newOwnerEmail, reason: transferReason }),
      }),
    onSuccess: () => {
      setFeedback("Business ownership transferred.");
      setTransferTarget(null);
      setNewOwnerEmail("");
      setTransferReason("");
      qc.invalidateQueries({ queryKey: ["platform-businesses"] });
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  return (
    <PlatformShell title="Business & Tenant Management" subtitle="Inspect, approve, suspend, archive, or transfer ownership across all tenants">
      {feedback && (
        <div className="mb-4 flex items-center justify-between rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-sm dark:border-slate-700 dark:bg-slate-900">
          <span>{feedback}</span>
          <button type="button" onClick={() => setFeedback(null)} className="text-xs text-slate-500 hover:underline">Dismiss</button>
        </div>
      )}

      <div className="mb-4 flex flex-wrap gap-3">
        <input
          value={search}
          onChange={(e) => { setSearch(e.target.value); setPage(1); }}
          placeholder="Search business name or slug..."
          className="w-full max-w-xs rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
        />
        <select
          value={statusFilter}
          onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
        >
          <option value="">All statuses</option>
          <option value="ACTIVE">Active</option>
          <option value="PENDING">Pending</option>
          <option value="SUSPENDED">Suspended</option>
          <option value="ARCHIVED">Archived</option>
          <option value="REJECTED">Rejected</option>
        </select>
      </div>

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <table className="w-full min-w-[780px] text-left text-sm">
          <thead className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950">
            <tr>
              <th className="px-4 py-3">Business</th>
              <th className="px-4 py-3">Industry</th>
              <th className="px-4 py-3">Owner</th>
              <th className="px-4 py-3">Plan</th>
              <th className="px-4 py-3">Usage</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {isLoading && (
              <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-500">Loading businesses...</td></tr>
            )}
            {error && (
              <tr><td colSpan={7} className="px-4 py-8 text-center text-red-600">{(error as Error).message}</td></tr>
            )}
            {data?.items.length === 0 && (
              <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-500">No businesses match your filters.</td></tr>
            )}
            {data?.items.map((org) => (
              <tr key={org.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                <td className="px-4 py-3">
                  <div className="font-semibold text-slate-900 dark:text-white">{org.name}</div>
                  <div className="text-xs text-slate-500">/{org.slug}</div>
                </td>
                <td className="px-4 py-3 text-xs">{org.business_type_slug}</td>
                <td className="px-4 py-3 text-xs">
                  {org.owner ? (
                    <>
                      <div className="font-medium">{org.owner.full_name}</div>
                      <div className="text-slate-500">{org.owner.email}</div>
                    </>
                  ) : "—"}
                </td>
                <td className="px-4 py-3 text-xs font-medium">{org.subscription?.plan ?? "NONE"}</td>
                <td className="px-4 py-3 text-xs text-slate-600 dark:text-slate-300">
                  {org.counts.branches} br · {org.counts.staff} staff · {org.counts.appointments} appts
                </td>
                <td className="px-4 py-3">
                  <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                    org.status === "ACTIVE" ? "bg-emerald-50 text-emerald-700"
                    : org.status === "SUSPENDED" ? "bg-red-50 text-red-700"
                    : org.status === "PENDING" ? "bg-amber-50 text-amber-700"
                    : "bg-slate-100 text-slate-700"
                  }`}>
                    {org.status}
                  </span>
                </td>
                <td className="space-x-2 px-4 py-3 text-right text-xs">
                  {org.status === "PENDING" && (
                    <button type="button" onClick={() => setActionTarget({ org, action: "approve" })} className="font-medium text-emerald-600 hover:underline">
                      Approve
                    </button>
                  )}
                  {org.status === "ACTIVE" ? (
                    <button type="button" onClick={() => setActionTarget({ org, action: "suspend" })} className="font-medium text-red-600 hover:underline">
                      Suspend
                    </button>
                  ) : (
                    <button type="button" onClick={() => setActionTarget({ org, action: "reactivate" })} className="font-medium text-emerald-600 hover:underline">
                      Reactivate
                    </button>
                  )}
                  <button type="button" onClick={() => setTransferTarget(org)} className="font-medium text-brand-600 hover:underline">
                    Transfer
                  </button>
                  {org.status !== "ARCHIVED" && (
                    <button type="button" onClick={() => setActionTarget({ org, action: "archive" })} className="font-medium text-slate-500 hover:underline">
                      Archive
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {data && data.total > 20 && (
        <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
          <span>Total: {data.total} businesses</span>
          <div className="flex gap-2">
            <button disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="rounded border px-3 py-1 disabled:opacity-40">Prev</button>
            <button disabled={page * 20 >= data.total} onClick={() => setPage((p) => p + 1)} className="rounded border px-3 py-1 disabled:opacity-40">Next</button>
          </div>
        </div>
      )}

      {actionTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-md rounded-xl bg-white p-6 shadow-xl dark:bg-slate-900">
            <h2 className="text-base font-semibold capitalize">
              {actionTarget.action} — {actionTarget.org.name}
            </h2>
            <p className="mt-1 text-xs text-slate-500">Existing records are preserved. This action is logged in platform audit logs.</p>
            <div className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium">Reason (required)</label>
                <input value={reason} onChange={(e) => setReason(e.target.value)} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" placeholder="Compliance review, billing hold, etc." />
              </div>
              {actionTarget.action === "suspend" && (
                <>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Public suspension message</label>
                    <input value={suspendMsg} onChange={(e) => setSuspendMsg(e.target.value)} className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" placeholder="Temporarily unavailable for maintenance." />
                  </div>
                  <div className="space-y-1.5 text-xs">
                    {Object.entries(policy).map(([k, v]) => (
                      <label key={k} className="flex items-center gap-2">
                        <input type="checkbox" checked={v} onChange={(e) => setPolicy((p) => ({ ...p, [k]: e.target.checked }))} />
                        <span>{k.replace(/_/g, " ")}</span>
                      </label>
                    ))}
                  </div>
                </>
              )}
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button type="button" onClick={() => setActionTarget(null)} className="rounded-lg border px-3 py-1.5 text-xs">Cancel</button>
              <button
                type="button"
                disabled={reason.trim().length < 3 || statusMut.isPending}
                onClick={() => statusMut.mutate()}
                className="rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
              >
                Confirm {actionTarget.action}
              </button>
            </div>
          </div>
        </div>
      )}

      {transferTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-md rounded-xl bg-white p-6 shadow-xl dark:bg-slate-900">
            <h2 className="text-base font-semibold">Transfer Ownership — {transferTarget.name}</h2>
            <div className="mt-4 space-y-3">
              <input value={newOwnerEmail} onChange={(e) => setNewOwnerEmail(e.target.value)} placeholder="New owner email" className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              <input value={transferReason} onChange={(e) => setTransferReason(e.target.value)} placeholder="Reason for transfer (required)" className="w-full rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button type="button" onClick={() => setTransferTarget(null)} className="rounded-lg border px-3 py-1.5 text-xs">Cancel</button>
              <button
                type="button"
                disabled={!newOwnerEmail.includes("@") || transferReason.trim().length < 3 || transferMut.isPending}
                onClick={() => transferMut.mutate()}
                className="rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
              >
                Transfer Ownership
              </button>
            </div>
          </div>
        </div>
      )}
    </PlatformShell>
  );
}
