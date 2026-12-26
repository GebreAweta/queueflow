"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiRequest, buildWsUrl } from "@/lib/api";

interface DisplayQueue {
  queue_id: string;
  name: string;
  is_paused: boolean;
  pause_reason: string | null;
  serving: Array<{ ticket_number: string; counter: string }>;
  recently_called: Array<{ ticket_number: string; counter: string }>;
  waiting_numbers: string[];
  waiting_count: number;
  estimated_wait: { range_min_minutes: number; range_max_minutes: number };
}

interface DisplaySnapshot {
  branch_name: string;
  timezone: string;
  updated_at: string;
  queues: DisplayQueue[];
}

export default function PublicDisplayPage() {
  const { displayToken } = useParams<{ displayToken: string }>();
  const [wsConnected, setWsConnected] = useState(false);

  const { data, refetch, error } = useQuery<DisplaySnapshot>({
    queryKey: ["public-display", displayToken],
    queryFn: () => apiRequest<DisplaySnapshot>(`/public/displays/${displayToken}`),
    refetchInterval: wsConnected ? 30_000 : 5_000,
  });

  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;

    const connect = () => {
      if (cancelled) return;
      try {
        ws = new WebSocket(buildWsUrl(`/display/${displayToken}`));
        ws.onopen = () => setWsConnected(true);
        ws.onmessage = () => {
          refetch();
        };
        ws.onclose = () => {
          setWsConnected(false);
          if (!cancelled) timer = setTimeout(connect, 4000);
        };
        ws.onerror = () => ws?.close();
      } catch {
        setWsConnected(false);
      }
    };

    connect();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      ws?.close();
    };
  }, [displayToken, refetch]);

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 p-8 text-center text-white">
        <div>
          <h1 className="text-3xl font-bold text-red-400">Display Unavailable</h1>
          <p className="mt-2 text-slate-400">This display token is invalid or has been revoked.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-slate-950 p-6 text-white sm:p-10">
      <header className="flex items-center justify-between border-b border-slate-800 pb-6">
        <div>
          <p className="text-sm font-semibold uppercase tracking-widest text-brand-400">QueueFlow Live Display</p>
          <h1 className="mt-1 text-3xl font-bold sm:text-5xl">{data?.branch_name || "Loading..."}</h1>
        </div>
        <div className="flex items-center gap-2 rounded-full border border-slate-700 px-4 py-1.5 text-sm">
          <span className={`h-2.5 w-2.5 rounded-full ${wsConnected ? "bg-emerald-400" : "bg-amber-400"}`} />
          {wsConnected ? "Live" : "Syncing"}
        </div>
      </header>

      <main className="mt-8 grid flex-1 gap-8 lg:grid-cols-2">
        {data?.queues.map((q) => (
          <section key={q.queue_id} className="flex flex-col rounded-3xl border border-slate-800 bg-slate-900 p-6 sm:p-8">
            <div className="flex items-center justify-between">
              <h2 className="text-2xl font-bold text-slate-100">{q.name}</h2>
              {q.is_paused && (
                <span className="rounded-full bg-amber-500/20 px-3 py-1 text-xs font-semibold text-amber-300">
                  PAUSED
                </span>
              )}
            </div>

            <div className="mt-6">
              <p className="text-sm font-medium uppercase tracking-wider text-emerald-400">Now Serving</p>
              <div className="mt-3 grid gap-4 sm:grid-cols-2">
                {q.serving.length === 0 && q.recently_called.length === 0 && (
                  <p className="text-2xl font-semibold text-slate-500">—</p>
                )}
                {[...q.serving, ...q.recently_called].slice(0, 4).map((t) => (
                  <div
                    key={`${t.ticket_number}-${t.counter}`}
                    className="rounded-2xl bg-emerald-500/15 p-5 ring-1 ring-emerald-500/40"
                  >
                    <p className="queue-number text-5xl font-black text-emerald-300 sm:text-6xl">
                      {t.ticket_number}
                    </p>
                    <p className="mt-2 text-lg font-semibold text-emerald-100">{t.counter}</p>
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-8 border-t border-slate-800 pt-6">
              <div className="flex items-center justify-between">
                <p className="text-sm font-medium uppercase tracking-wider text-slate-400">
                  Waiting ({q.waiting_count})
                </p>
                <p className="text-xs text-slate-400">
                  Est. wait: {q.estimated_wait.range_min_minutes}–{q.estimated_wait.range_max_minutes} min (estimate)
                </p>
              </div>
              <div className="mt-4 flex flex-wrap gap-3">
                {q.waiting_numbers.map((num) => (
                  <span
                    key={num}
                    className="queue-number rounded-xl bg-slate-800 px-4 py-2 text-2xl font-bold text-slate-100"
                  >
                    {num}
                  </span>
                ))}
                {q.waiting_numbers.length === 0 && <span className="text-slate-500">No waiting tickets</span>}
              </div>
            </div>
          </section>
        ))}
      </main>
    </div>
  );
}
