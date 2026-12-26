"use client";

import { useQuery } from "@tanstack/react-query";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface NotificationRow {
  id: string;
  event_type: string;
  channel: string;
  language: string;
  recipient: string;
  subject: string;
  status: string;
  provider_name: string;
  attempts: number;
  last_error: string | null;
}

export default function NotificationsPage() {
  const { data: logs = [] } = useQuery<NotificationRow[]>({
    queryKey: ["notifications"],
    queryFn: () => apiRequest<NotificationRow[]>("/notifications"),
  });

  const { data: templates } = useQuery<{ defaults: Array<{ event_type: string; language: string; subject: string; body: string }> }>({
    queryKey: ["notification-templates"],
    queryFn: () => apiRequest("/notification-templates"),
  });

  return (
    <DashboardShell title="Notifications">
      <div className="space-y-6">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-3 text-base font-semibold">Delivery History</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500 dark:border-slate-800">
                <tr>
                  <th className="py-2 pr-3">Event</th>
                  <th className="py-2 pr-3">Channel</th>
                  <th className="py-2 pr-3">Lang</th>
                  <th className="py-2 pr-3">Recipient</th>
                  <th className="py-2 pr-3">Provider</th>
                  <th className="py-2 pr-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {logs.length === 0 && (
                  <tr><td colSpan={6} className="py-6 text-center text-slate-400">No notifications recorded yet.</td></tr>
                )}
                {logs.map((n) => (
                  <tr key={n.id}>
                    <td className="py-2 pr-3 font-medium">{n.event_type}</td>
                    <td className="py-2 pr-3">{n.channel}</td>
                    <td className="py-2 pr-3 uppercase">{n.language}</td>
                    <td className="py-2 pr-3">{n.recipient}</td>
                    <td className="py-2 pr-3">{n.provider_name}</td>
                    <td className="py-2 pr-3">
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 font-semibold dark:bg-slate-800">{n.status}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-3 text-base font-semibold">Default Bilingual Templates (EN / አማርኛ)</h2>
          <div className="grid gap-3 md:grid-cols-2">
            {templates?.defaults.slice(0, 8).map((tpl) => (
              <div key={`${tpl.event_type}-${tpl.language}`} className="rounded-xl border border-slate-200 p-3 text-xs dark:border-slate-800">
                <div className="flex justify-between font-semibold">
                  <span>{tpl.event_type}</span>
                  <span className="uppercase text-brand-600">{tpl.language}</span>
                </div>
                <p className="mt-1 text-slate-500">{tpl.body}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </DashboardShell>
  );
}
