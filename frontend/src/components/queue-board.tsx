"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Play, Plus, PhoneCall, CheckCircle, SkipForward, Tv, XCircle, Trash2 } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest, buildWsUrl } from "@/lib/api";

interface BranchItem { id: string; name: string; }
interface CounterItem { id: string; branch_id: string; label: string; }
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
interface ServiceItem { id: string; name: string; }
interface DisplayTokenItem { id: string; name: string; token: string; is_active: boolean; }

export function QueueBoardView({ mode = "business" }: { mode?: "business" | "staff" }) {
  const qc = useQueryClient();
  const [selectedQueueId, setSelectedQueueId] = useState<string>("");
  const [selectedCounterId, setSelectedCounterId] = useState<string>("");
  const [walkinName, setWalkinName] = useState("");
  const [walkinPhone, setWalkinPhone] = useState("");
  const [walkinServiceId, setWalkinServiceId] = useState("");
  const [walkinNotes, setWalkinNotes] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState(false);

  const [newQueueName, setNewQueueName] = useState("");
  const [newQueuePrefix, setNewQueuePrefix] = useState("Q");
  const [newQueuePolicy, setNewQueuePolicy] = useState("APPOINTMENT_PRIORITY");
  const [newCounterLabel, setNewCounterLabel] = useState("");

  const { data: queues = [] } = useQuery<QueueItem[]>({ queryKey: ["queues"], queryFn: () => apiRequest<QueueItem[]>("/queues") });
  const { data: branches = [] } = useQuery<BranchItem[]>({ queryKey: ["branches"], queryFn: () => apiRequest<BranchItem[]>("/branches") });
  const { data: counters = [] } = useQuery<CounterItem[]>({ queryKey: ["counters"], queryFn: () => apiRequest<CounterItem[]>("/counters") });
  const { data: services = [] } = useQuery<ServiceItem[]>({ queryKey: ["services"], queryFn: () => apiRequest<ServiceItem[]>("/services") });
  const { data: displayTokens = [] } = useQuery<DisplayTokenItem[]>({
    queryKey: ["display-tokens"],
    enabled: mode === "business",
    queryFn: () => apiRequest<DisplayTokenItem[]>("/display-tokens"),
  });

  const activeQueue = queues.find((q) => q.id === selectedQueueId) || queues[0];
  const branchCounters = counters.filter((c) => !activeQueue || c.branch_id === activeQueue.branch_id);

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
    qc.invalidateQueries({ queryKey: ["counters"] });
    qc.invalidateQueries({ queryKey: ["display-tokens"] });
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
            // ignore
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
    mutationFn: () =>
      apiRequest(`/queues/${activeQueue!.id}/call-next`, {
        method: "POST",
        body: JSON.stringify({ counter_id: selectedCounterId || undefined }),
      }),
    onSuccess: (res: unknown) => {
      const t = res as TicketItem;
      setActionError(null);
      setActionMsg(`Called ticket ${t.ticket_number}.`);
      refresh();
    },
    onError: (e: Error) => { setActionMsg(null); setActionError(e.message); },
  });

  const ticketAction = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "start" | "complete" | "skip" | "cancel" | "call" }) =>
      apiRequest(`/queue-tickets/${id}/${action}`, {
        method: "POST",
        body: JSON.stringify(action === "call" || action === "start" ? { counter_id: selectedCounterId || undefined } : {}),
      }),
    onSuccess: () => { setActionError(null); refresh(); },
    onError: (e: Error) => setActionError(e.message),
  });

  const transferMut = useMutation({
    mutationFn: ({ id, target_queue_id }: { id: string; target_queue_id: string }) =>
      apiRequest(`/queue-tickets/${id}/transfer`, { method: "POST", body: JSON.stringify({ target_queue_id }) }),
    onSuccess: () => { setActionMsg("Ticket transferred."); setActionError(null); refresh(); },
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
          notes: walkinNotes || "",
        }),
      }),
    onSuccess: (res: unknown) => {
      const t = res as TicketItem;
      setWalkinName("");
      setWalkinPhone("");
      setWalkinNotes("");
      setActionError(null);
      setActionMsg(`Issued ticket ${t.ticket_number}.`);
      refresh();
    },
    onError: (e: Error) => { setActionMsg(null); setActionError(e.message); },
  });

  const createQueueMut = useMutation({
    mutationFn: () =>
      apiRequest("/queues", {
        method: "POST",
        body: JSON.stringify({
          branch_id: activeQueue?.branch_id || branches[0]?.id,
          name: newQueueName,
          ticket_prefix: newQueuePrefix.toUpperCase(),
          policy: newQueuePolicy,
        }),
      }),
    onSuccess: () => {
      setNewQueueName("");
      setActionMsg("Queue created.");
      setActionError(null);
      refresh();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const createCounterMut = useMutation({
    mutationFn: () =>
      apiRequest("/counters", {
        method: "POST",
        body: JSON.stringify({ branch_id: activeQueue?.branch_id || branches[0]?.id, label: newCounterLabel }),
      }),
    onSuccess: () => {
      setNewCounterLabel("");
      setActionMsg("Counter added.");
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
      setActionMsg(`TV Display created: ${res.display_url}`);
      refresh();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Could not create display link.");
    }
  };

  const revokeDisplay = useMutation({
    mutationFn: (id: string) => apiRequest(`/display-tokens/${id}/revoke`, { method: "POST" }),
    onSuccess: () => { setActionMsg("Display token revoked."); refresh(); },
    onError: (e: Error) => setActionError(e.message),
  });

  return (
    <DashboardShell title="Live Queue Management" mode={mode}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium dark:border-slate-700 dark:bg-slate-900">
            <span className={`h-2 w-2 rounded-full ${wsConnected ? "bg-emerald-500" : "bg-amber-500"}`} />
            {wsConnected ? "Live" : "Polling"}
          </span>
          {queues.map((q) => (
            <button
              key={q.id}
              onClick={() => setSelectedQueueId(q.id)}
              className={`rounded-xl border px-4 py-2 text-sm font-medium ${activeQueue?.id === q.id ? "border-brand-600 bg-brand-600 text-white" : "border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900"}`}
            >
              {q.name} ({q.waiting_count})
            </button>
          ))}
        </div>

        {activeQueue && (
          <div className="flex flex-wrap items-center gap-2">
            {branchCounters.length > 0 && (
              <select
                value={selectedCounterId}
                onChange={(e) => setSelectedCounterId(e.target.value)}
                className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium dark:border-slate-700 dark:bg-slate-900"
                aria-label="Serving counter"
              >
                <option value="">Any Counter</option>
                {branchCounters.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
              </select>
            )}
            <button onClick={() => callNextMut.mutate()} className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700">
              <PhoneCall className="h-4 w-4" /> Call Next
            </button>
            <button onClick={() => togglePause.mutate()} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium dark:border-slate-700 dark:bg-slate-900">
              {activeQueue.is_paused ? <Play className="h-4 w-4" /> : <Pause className="h-4 w-4" />}
              {activeQueue.is_paused ? "Resume" : "Pause"}
            </button>
            {mode === "business" && (
              <button onClick={createDisplay} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium dark:border-slate-700 dark:bg-slate-900">
                <Tv className="h-4 w-4" /> New TV Link
              </button>
            )}
          </div>
        )}
      </div>

      {actionError && <div className="mt-4 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700">{actionError}</div>}
      {actionMsg && <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">{actionMsg}</div>}

      {activeQueue && (
        <div className="mt-6 grid gap-6 lg:grid-cols-3">
          <div className="space-y-6">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                addWalkin.mutate();
              }}
              className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900"
            >
              <h2 className="flex items-center gap-2 text-base font-semibold"><Plus className="h-4 w-4" /> Issue Walk-In Ticket</h2>
              <p className="text-xs text-slate-500">
                Policy: <strong>{activeQueue.policy}</strong> &middot; Est. wait: {activeQueue.estimated_wait.range_min_minutes}–{activeQueue.estimated_wait.range_max_minutes} min
              </p>
              <label className="block text-xs font-medium">
                Service *
                <select value={walkinServiceId || services[0]?.id || ""} onChange={(e) => setWalkinServiceId(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                  {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </label>
              <label className="block text-xs font-medium">
                Customer Name
                <input placeholder="Customer name" value={walkinName} onChange={(e) => setWalkinName(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="block text-xs font-medium">
                Phone Number (optional)
                <input placeholder="Phone (optional)" value={walkinPhone} onChange={(e) => setWalkinPhone(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="block text-xs font-medium">
                Notes (optional)
                <input placeholder="Short arrival note" value={walkinNotes} onChange={(e) => setWalkinNotes(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <button type="submit" disabled={services.length === 0 || addWalkin.isPending} className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-50">
                {addWalkin.isPending ? "Issuing..." : "Generate Ticket"}
              </button>
              {services.length === 0 && <p className="text-xs text-amber-600">Create at least one service first in Services.</p>}
            </form>

            {mode === "business" && (
              <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
                <form onSubmit={(e) => { e.preventDefault(); createQueueMut.mutate(); }} className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase text-slate-500">Create Queue</h3>
                  <input required minLength={2} placeholder="Queue name (e.g., Pharmacy)" value={newQueueName} onChange={(e) => setNewQueueName(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
                  <div className="grid grid-cols-2 gap-2">
                    <input maxLength={4} value={newQueuePrefix} onChange={(e) => setNewQueuePrefix(e.target.value)} placeholder="Prefix" className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
                    <select value={newQueuePolicy} onChange={(e) => setNewQueuePolicy(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950">
                      <option value="FIFO">FIFO</option>
                      <option value="APPOINTMENT_PRIORITY">Appt Priority</option>
                      <option value="WEIGHTED_PRIORITY">Weighted</option>
                    </select>
                  </div>
                  <button type="submit" className="w-full rounded-lg border border-slate-300 py-1.5 text-xs font-semibold hover:bg-slate-50 dark:border-slate-700">Add Queue</button>
                </form>

                <form onSubmit={(e) => { e.preventDefault(); createCounterMut.mutate(); }} className="space-y-2 border-t border-slate-100 pt-3 dark:border-slate-800">
                  <h3 className="text-xs font-semibold uppercase text-slate-500">Add Counter</h3>
                  <div className="flex gap-2">
                    <input required placeholder="e.g., Counter 3" value={newCounterLabel} onChange={(e) => setNewCounterLabel(e.target.value)} className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
                    <button type="submit" className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold dark:border-slate-700">Add</button>
                  </div>
                </form>
              </div>
            )}
          </div>

          <div className="lg:col-span-2 space-y-6">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
              <h2 className="text-base font-semibold">Active Tickets ({tickets.length})</h2>
              <div className="mt-4 space-y-3">
                {tickets.length === 0 && <p className="py-10 text-center text-sm text-slate-400">No active tickets in this queue.</p>}
                {tickets.map((t) => (
                  <div key={t.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 p-4 dark:border-slate-800">
                    <div className="flex items-center gap-4">
                      <span className="queue-number text-2xl font-extrabold text-brand-600 dark:text-brand-400">{t.ticket_number}</span>
                      <div>
                        <p className="text-sm font-semibold">{t.customer_name}</p>
                        <p className="text-xs text-slate-500">
                          {t.service_name} &middot; {t.source} {t.counter_label && `· ${t.counter_label}`} &middot;{" "}
                          <a href={`/queue/${t.public_token}`} target="_blank" rel="noreferrer" className="text-brand-600 hover:underline">Live Link</a>
                        </p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold dark:bg-slate-800">{t.status}</span>
                      {queues.length > 1 && ["WAITING", "CALLED"].includes(t.status) && (
                        <select
                          defaultValue=""
                          onChange={(e) => {
                            if (e.target.value) transferMut.mutate({ id: t.id, target_queue_id: e.target.value });
                            e.target.value = "";
                          }}
                          className="rounded-lg border border-slate-200 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950"
                        >
                          <option value="">Transfer...</option>
                          {queues.filter((q) => q.id !== activeQueue.id).map((q) => (
                            <option key={q.id} value={q.id}>{q.name}</option>
                          ))}
                        </select>
                      )}
                      {t.status === "WAITING" && (
                        <button onClick={() => ticketAction.mutate({ id: t.id, action: "call" })} className="rounded-lg bg-brand-600 px-2.5 py-1 text-xs font-medium text-white">Call</button>
                      )}
                      {t.status === "CALLED" && (
                        <button onClick={() => ticketAction.mutate({ id: t.id, action: "start" })} className="rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white">Start</button>
                      )}
                      {t.status === "SERVING" && (
                        <button onClick={() => ticketAction.mutate({ id: t.id, action: "complete" })} className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white">
                          <CheckCircle className="h-3.5 w-3.5" /> Complete
                        </button>
                      )}
                      {(t.status === "WAITING" || t.status === "CALLED") && (
                        <>
                          <button onClick={() => ticketAction.mutate({ id: t.id, action: "skip" })} className="rounded-lg border border-slate-300 p-1.5 text-xs dark:border-slate-700" title="Skip"><SkipForward className="h-3.5 w-3.5" /></button>
                          <button onClick={() => ticketAction.mutate({ id: t.id, action: "cancel" })} className="rounded-lg border border-red-200 p-1.5 text-xs text-red-600" title="Cancel"><XCircle className="h-3.5 w-3.5" /></button>
                        </>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {mode === "business" && displayTokens.length > 0 && (
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
                <h2 className="mb-3 text-sm font-semibold">Public TV Display Links</h2>
                <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
                  {displayTokens.map((d) => (
                    <div key={d.id} className="flex items-center justify-between gap-2 py-2">
                      <div>
                        <span className="font-semibold">{d.name}</span>{" "}
                        {d.is_active ? (
                          <a href={`/display/${d.token}`} target="_blank" rel="noreferrer" className="ml-2 text-brand-600 hover:underline">Open Display</a>
                        ) : (
                          <span className="ml-2 text-slate-400">(Revoked)</span>
                        )}
                      </div>
                      {d.is_active && (
                        <button type="button" onClick={() => revokeDisplay.mutate(d.id)} className="inline-flex items-center gap-1 rounded border border-red-200 px-2 py-1 text-red-600 hover:bg-red-50">
                          <Trash2 className="h-3 w-3" /> Revoke
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </DashboardShell>
  );
}
