"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PlatformShell } from "@/components/platform-shell";
import { apiRequest } from "@/lib/api";

interface GlobalBusinessType {
  id: string;
  slug: string;
  name: string;
  name_am: string | null;
  description: string;
  category: string;
  is_builtin: boolean;
  is_active: boolean;
  config_version: number;
}

export default function PlatformBusinessTypesPage() {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [category, setCategory] = useState("General");
  const [description, setDescription] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["platform-business-types"],
    queryFn: () => apiRequest<GlobalBusinessType[]>("/platform/business-types"),
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiRequest("/platform/business-types", {
        method: "POST",
        body: JSON.stringify({ name, category, description }),
      }),
    onSuccess: () => {
      setFeedback("Global business type created.");
      setName("");
      setDescription("");
      qc.invalidateQueries({ queryKey: ["platform-business-types"] });
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  const toggleMut = useMutation({
    mutationFn: (id: string) => apiRequest(`/platform/business-types/${id}/toggle`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["platform-business-types"] }),
    onError: (e: Error) => setFeedback(e.message),
  });

  return (
    <PlatformShell title="Global Business Types" subtitle="Manage versioned industry templates without overwriting tenant customizations">
      {feedback && <div className="mb-4 rounded-lg border bg-white px-4 py-2 text-sm dark:border-slate-700 dark:bg-slate-900">{feedback}</div>}

      <div className="mb-6 rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="mb-3 text-sm font-semibold">Add Global Business Type Template</h2>
        <div className="grid gap-3 sm:grid-cols-4">
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name (e.g., Optical Clinic)" className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input value={category} onChange={(e) => setCategory(e.target.value)} placeholder="Category" className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Description" className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
          <button disabled={name.trim().length < 2 || createMut.isPending} onClick={() => createMut.mutate()} className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
            Create Template
          </button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {isLoading && <p className="text-sm text-slate-500">Loading templates...</p>}
        {data?.map((bt) => (
          <div key={bt.id} className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="font-semibold text-slate-900 dark:text-white">{bt.name}</div>
                <div className="text-xs text-slate-500">{bt.category} · v{bt.config_version}</div>
              </div>
              <button
                type="button"
                onClick={() => toggleMut.mutate(bt.id)}
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${bt.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}`}
              >
                {bt.is_active ? "ENABLED" : "DISABLED"}
              </button>
            </div>
            <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">{bt.description || "—"}</p>
            <div className="mt-2 font-mono text-[11px] text-slate-400">{bt.slug}</div>
          </div>
        ))}
      </div>
    </PlatformShell>
  );
}
