"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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
  const qc = useQueryClient();
  const [tplForm, setTplForm] = useState({
    event_type: "QUEUE_TICKET_ISSUED",
    channel: "SMS",
    language: "en",
    subject: "Queue Ticket {ticket_number}",
    body: "Ticket {ticket_number} issued. Estimated wait ~{estimated_wait} min.",
  });
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const { data: logs = [] } = useQuery<NotificationRow[]>({
    queryKey: ["notifications"],
    queryFn: () => apiRequest<NotificationRow[]>("/notifications"),
  });

  const { data: templates } = useQuery<{
    custom: Array<{ id: string; event_type: string; channel: string; language: string; subject: string; body: string }>;
    defaults: Array<{ event_type: string; language: string; subject: string; body: string }>;
  }>({
    queryKey: ["notification-templates"],
    queryFn: () => apiRequest("/notification-templates"),
  });

  const saveTpl = useMutation({
    mutationFn: () =>
      apiRequest("/notification-templates", { method: "PUT", body: JSON.stringify(tplForm) }),
    onSuccess: () => {
      setSavedMsg("Custom notification template saved.");
      qc.invalidateQueries({ queryKey: ["notification-templates"] });
    },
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

        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveTpl.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="text-base font-semibold">Customize Notification Template</h2>
          {savedMsg && <p className="rounded-lg bg-emerald-50 p-2 text-xs text-emerald-700">{savedMsg}</p>}
          <div className="grid gap-3 sm:grid-cols-3">
            <select value={tplForm.event_type} onChange={(e) => setTplForm({ ...tplForm, event_type: e.target.value })} className="rounded-lg border border-slate-300 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-950">
              {["APPOINTMENT_CREATED", "APPOINTMENT_REMINDER", "APPOINTMENT_RESCHEDULED", "APPOINTMENT_CANCELLED", "QUEUE_TICKET_ISSUED", "QUEUE_TURN_APPROACHING", "QUEUE_TICKET_CALLED"].map((ev) => (
                <option key={ev} value={ev}>{ev}</option>
              ))}
            </select>
            <select value={tplForm.channel} onChange={(e) => setTplForm({ ...tplForm, channel: e.target.value })} className="rounded-lg border border-slate-300 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-950">
              {["EMAIL", "SMS", "TELEGRAM", "IN_APP"].map((ch) => (
                <option key={ch} value={ch}>{ch}</option>
              ))}
            </select>
            <select value={tplForm.language} onChange={(e) => setTplForm({ ...tplForm, language: e.target.value })} className="rounded-lg border border-slate-300 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-950">
              <option value="en">English</option>
              <option value="am">አማርኛ (Amharic)</option>
            </select>
          </div>
          <input value={tplForm.subject} onChange={(e) => setTplForm({ ...tplForm, subject: e.target.value })} placeholder="Subject" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <textarea rows={2} value={tplForm.body} onChange={(e) => setTplForm({ ...tplForm, body: e.target.value })} placeholder="Body" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button type="submit" className="rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white">Save Template</button>
        </form>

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
