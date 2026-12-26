"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Clock, RefreshCw } from "lucide-react";
import { apiRequest } from "@/lib/api";
import { PublicHeader } from "@/components/public-nav";

interface PublicTicket {
  ticket_number: string;
  status: string;
  queue_name: string;
  branch_name: string;
  service_name: string;
  counter_label: string | null;
  people_ahead: number;
  is_queue_paused: boolean;
  estimated_wait: {
    estimated_minutes: number;
    range_min_minutes: number;
    range_max_minutes: number;
    is_estimate: boolean;
  };
}

export default function PublicQueueTicketPage() {
  const { publicTicketId } = useParams<{ publicTicketId: string }>();
  const { data, isLoading, error, refetch } = useQuery<PublicTicket>({
    queryKey: ["public-ticket", publicTicketId],
    queryFn: () => apiRequest<PublicTicket>(`/public/queue-tickets/${publicTicketId}`),
    refetchInterval: 8000,
  });

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 dark:bg-slate-950">
      <PublicHeader />
      <main className="mx-auto flex w-full max-w-md flex-1 items-center justify-center px-4 py-12">
        {isLoading && <p className="text-sm text-slate-500">Loading ticket status...</p>}
        {error && (
          <div className="w-full rounded-2xl border border-red-200 bg-red-50 p-6 text-center text-sm text-red-700">
            Ticket not found or link has expired.
          </div>
        )}
        {data && (
          <div className="w-full rounded-3xl border border-slate-200 bg-white p-8 text-center shadow-sm dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              {data.branch_name} &middot; {data.queue_name}
            </p>
            <p className="queue-number mt-4 text-6xl font-black text-brand-600 dark:text-brand-400">
              {data.ticket_number}
            </p>
            <span
              className={`mt-4 inline-block rounded-full px-4 py-1 text-xs font-bold ${
                data.status === "CALLED" || data.status === "SERVING"
                  ? "bg-emerald-100 text-emerald-800"
                  : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200"
              }`}
            >
              {data.status}
              {data.counter_label ? ` — ${data.counter_label}` : ""}
            </span>

            {data.is_queue_paused && (
              <p className="mt-4 rounded-lg bg-amber-50 p-2 text-xs font-medium text-amber-800">
                Queue is temporarily paused.
              </p>
            )}

            {data.status === "WAITING" && (
              <div className="mt-6 grid grid-cols-2 gap-3 rounded-2xl bg-slate-50 p-4 dark:bg-slate-800">
                <div>
                  <p className="text-xs text-slate-500">Ahead of you</p>
                  <p className="queue-number text-2xl font-bold">{data.people_ahead}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Est. wait</p>
                  <p className="queue-number text-2xl font-bold">
                    {data.estimated_wait.range_min_minutes}–{data.estimated_wait.range_max_minutes}m
                  </p>
                </div>
              </div>
            )}

            <p className="mt-4 flex items-center justify-center gap-1 text-[11px] text-slate-400">
              <Clock className="h-3 w-3" /> Wait times are estimates only and may change.
            </p>
            <button
              type="button"
              onClick={() => refetch()}
              className="mt-5 inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Refresh Now
            </button>
          </div>
        )}
      </main>
    </div>
  );
}
