"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Play, Plus, PhoneCall, CheckCircle, SkipForward, Tv, XCircle } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest, buildWsUrl } from "@/lib/api";

interface QueueItem {
  id: string;
  branch_id: string;
  branch_name: string;
  name: string;
  policy: string;
  is_paused: boolean;
  waiting_count: number;
  estimated_wait: { range_min_minutes: number; range_max_minutes: number };
}

interface TicketItem {
  id: string;
  ticket_number: string;
  public_token: string;
  customer_name: string;
  service_name: string;
  status: string;
  source: string;
  counter_label: string | null;
  estimated_wait_minutes: number | null;
}

interface ServiceItem {
  id: string;
  name: string;
}

export function QueueBoardView({ mode = "business" }: { mode?: "business" | "staff" }) {
  const qc = useQueryClient();
  const [selectedQueueId, setSelectedQueueId] = useState<string>("");
  const [walkinName, setWalkinName] = useState("");
  const [walkinPhone, setWalkinPhone] = useState("");
  const [walkinServiceId, setWalkinServiceId] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [displayMsg, setDisplayMsg] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState(false);

  const { data: queues = [] } = useQuery<QueueItem[]>({
    queryKey: ["queues"],
    queryFn: () => apiRequest<QueueItem[]>("/queues"),
  });

  const activeQueue = queues.find((q) => q.id === selectedQueueId) || queues[0];

  const { data: services = [] } = useQuery<ServiceItem[]>({
    queryKey: ["services"],
    queryFn: () => apiRequest<ServiceItem[]>("/services"),
  });

  const { data: tickets = [] } = useQuery<TicketItem[]>({
    queryKey: ["queue-tickets", activeQueue?.id],
    enabled: Boolean(activeQueue?.id),
    queryFn: () => apiRequest<TicketItem[]>(`/queues/${activeQueue!.id}/tickets`),
    refetchInterval: wsConnected ? 20_000 : 5_000,
  });

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["queues"] });
    qc.invalidateQueries({ queryKey: ["queue-tickets"] });
    qc.invalidateQueries({ queryKey: ["dashboard-overview"] });
  };

  useEffect(() => {
    const branchId = activeQueue?.branch_id;
    if (!branchId) return;
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let cancelled = false;

    const connect = () => {
      if (cancelled) return;
      try {
        ws = new WebSocket(buildWsUrl(`/branch/${branchId}`));
        ws.onopen = () => {
          setWsConnected(true);
          pingTimer = setInterval(() => {
            if (ws?.readyState === WebSocket.OPEN) ws.send("ping");
          }, 25_000);
        };
        ws.onmessage = (evt) => {
          try {
            const msg = JSON.parse(evt.data) as { type?: string };
            if (msg.type && !["pong", "heartbeat", "CONNECTED"].includes(msg.type)) {
              qc.invalidateQueries({ queryKey: ["queues"] });
              qc.invalidateQueries({ queryKey: ["queue-tickets"] });
              qc.invalidateQueries({ queryKey: ["dashboard-overview"] });
            }
          } catch {
            // ignore non-JSON frame
          }
        };
        ws.onclose = () => {
          setWsConnected(false);
          if (pingTimer) clearInterval(pingTimer);
          if (!cancelled) reconnectTimer = setTimeout(connect, 4000);
        };
        ws.onerror = () => ws?.close();
      } catch {
        setWsConnected(false);
      }
    };

    connect();
    return () => {
      cancelled = true;
      if (pingTimer) clearInterval(pingTimer);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [activeQueue?.branch_id, qc]);

  const callNextMut = useMutation({
    mutationFn: () => apiRequest(`/queues/${activeQueue!.id}/call-next`, { method: "POST", body: JSON.stringify({}) }),
    onSuccess: () => {
      setActionError(null);
      refresh();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const ticketAction = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "start" | "complete" | "skip" | "cancel" | "call" }) =>
      apiRequest(`/queue-tickets/${id}/${action}`, { method: "POST", body: JSON.stringify({}) }),
    onSuccess: () => {
      setActionError(null);
      refresh();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const togglePause = useMutation({
    mutationFn: () =>
      apiRequest(`/queues/${activeQueue!.id}/${activeQueue!.is_paused ? "resume" : "pause"}`, {
        method: "POST",
        body: JSON.stringify({ reason: "Temporary hold by staff" }),
      }),
    onSuccess: refresh,
    onError: (e: Error) => setActionError(e.message),
  });

  const addWalkin = useMutation({
    mutationFn: () =>
      apiRequest("/queue-tickets", {
        method: "POST",
        body: JSON.stringify({
          queue_id: activeQueue!.id,
          service_id: walkinServiceId || services[0]?.id,
          customer_name: walkinName || "Walk-in Guest",
          customer_phone: walkinPhone || undefined,
        }),
      }),
    onSuccess: () => {
      setWalkinName("");
      setWalkinPhone("");
      setActionError(null);
      refresh();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const createDisplay = async () => {
    if (!activeQueue) return;
    try {
      const res = await apiRequest<{ display_url: string }>("/display-tokens", {
        method: "POST",
        body: JSON.stringify({ branch_id: activeQueue.branch_id, queue_id: activeQueue.id, name: `${activeQueue.name} TV` }),
      });
      setDisplayMsg(res.display_url);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Could not create display link.");
    }
  };

  return (
    <DashboardShell title="Live Queue Management" mode={mode}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium dark:border-slate-700 dark:bg-slate-900"
            title={wsConnected ? "WebSocket connected" : "Using REST polling fallback"}
          >
            <span className={`h-2 w-2 rounded-full ${wsConnected ? "bg-emerald-500" : "bg-amber-500"}`} />
            {wsConnected ? "Live" : "Polling"}
          </span>
          {queues.map((q) => (
            <button
              key={q.id}
              onClick={() => setSelectedQueueId(q.id)}
              className={`rounded-xl border px-4 py-2 text-sm font-medium ${
                activeQueue?.id === q.id
                  ? "border-brand-600 bg-brand-600 text-white"
                  : "border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900"
              }`}
            >
              {q.name} ({q.waiting_count})
            </button>
          ))}
        </div>

        {activeQueue && (
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => callNextMut.mutate()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700"
            >
              <PhoneCall className="h-4 w-4" /> Call Next
            </button>
            <button
              onClick={() => togglePause.mutate()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium dark:border-slate-700 dark:bg-slate-900"
            >
              {activeQueue.is_paused ? <Play className="h-4 w-4" /> : <Pause className="h-4 w-4" />}
              {activeQueue.is_paused ? "Resume" : "Pause"}
            </button>
            {mode === "business" && (
              <button
                onClick={createDisplay}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium dark:border-slate-700 dark:bg-slate-900"
              >
                <Tv className="h-4 w-4" /> TV Display Link
              </button>
            )}
          </div>
        )}
      </div>

      {actionError && (
        <div className="mt-4 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700">{actionError}</div>
      )}
      {displayMsg && (
        <div className="mt-4 rounded-xl border border-brand-200 bg-brand-50 px-4 py-2.5 text-sm text-brand-900">
          Public TV Display created:{" "}
          <a href={displayMsg} target="_blank" rel="noreferrer" className="font-semibold underline">
            {displayMsg}
          </a>
        </div>
      )}

      {activeQueue && (
        <div className="mt-6 grid gap-6 lg:grid-cols-3">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
            <h2 className="flex items-center gap-2 text-base font-semibold">
              <Plus className="h-4 w-4" /> Issue Walk-In Ticket
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Policy: <strong>{activeQueue.policy}</strong> &middot; Est. wait: {activeQueue.estimated_wait.range_min_minutes}–{activeQueue.estimated_wait.range_max_minutes} min
            </p>
            <div className="mt-4 space-y-3">
              <select
                value={walkinServiceId || services[0]?.id || ""}
                onChange={(e) => setWalkinServiceId(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              >
                {services.map((s) => (
                  <option key={s.id} value={s.id}>{s.name}</option>
                ))}
              </select>
              <input
                placeholder="Customer name"
                value={walkinName}
                onChange={(e) => setWalkinName(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              />
              <input
                placeholder="Phone (optional)"
                value={walkinPhone}
                onChange={(e) => setWalkinPhone(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              />
              <button
                disabled={services.length === 0 || addWalkin.isPending}
                onClick={() => addWalkin.mutate()}
                className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
              >
                {addWalkin.isPending ? "Issuing..." : "Generate Ticket"}
              </button>
              {services.length === 0 && (
                <p className="text-xs text-amber-600">Create at least one service first in Services.</p>
              )}
            </div>
          </div>

          <div className="lg:col-span-2 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
            <h2 className="text-base font-semibold">Active Tickets ({tickets.length})</h2>
            <div className="mt-4 space-y-3">
              {tickets.length === 0 && (
                <p className="py-10 text-center text-sm text-slate-400">No active tickets in this queue.</p>
              )}
              {tickets.map((t) => (
                <div
                  key={t.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 p-4 dark:border-slate-800"
                >
                  <div className="flex items-center gap-4">
                    <span className="queue-number text-2xl font-extrabold text-brand-600 dark:text-brand-400">
                      {t.ticket_number}
                    </span>
                    <div>
                      <p className="text-sm font-semibold">{t.customer_name}</p>
                      <p className="text-xs text-slate-500">
                        {t.service_name} &middot; {t.source} &middot;{" "}
                        <a href={`/queue/${t.public_token}`} target="_blank" rel="noreferrer" className="text-brand-600 hover:underline">
                          Live Link
                        </a>
                      </p>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold dark:bg-slate-800">
                      {t.status}
                    </span>
                    {t.status === "WAITING" && (
                      <button
                        onClick={() => ticketAction.mutate({ id: t.id, action: "call" })}
                        className="rounded-lg bg-brand-600 px-2.5 py-1 text-xs font-medium text-white"
                      >
                        Call
                      </button>
                    )}
                    {t.status === "CALLED" && (
                      <button
                        onClick={() => ticketAction.mutate({ id: t.id, action: "start" })}
                        className="rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white"
                      >
                        Start
                      </button>
                    )}
                    {t.status === "SERVING" && (
                      <button
                        onClick={() => ticketAction.mutate({ id: t.id, action: "complete" })}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white"
                      >
                        <CheckCircle className="h-3.5 w-3.5" /> Complete
                      </button>
                    )}
                    {(t.status === "WAITING" || t.status === "CALLED") && (
                      <>
                        <button
                          onClick={() => ticketAction.mutate({ id: t.id, action: "skip" })}
                          className="rounded-lg border border-slate-300 p-1.5 text-xs dark:border-slate-700"
                          title="Skip"
                        >
                          <SkipForward className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => ticketAction.mutate({ id: t.id, action: "cancel" })}
                          className="rounded-lg border border-red-200 p-1.5 text-xs text-red-600"
                          title="Cancel"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </DashboardShell>
  );
}
