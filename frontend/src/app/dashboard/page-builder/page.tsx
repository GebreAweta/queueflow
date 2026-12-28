"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, ExternalLink, RotateCcw, Send } from "lucide-react";
import { DashboardShell } from "@/components/dashboard-shell";
import { apiRequest } from "@/lib/api";

interface PageBlock {
  id: string;
  type: string;
  enabled: boolean;
  order: number;
  content: Record<string, unknown>;
}
interface PageConfigData {
  draft_blocks: PageBlock[];
  seo_title: string;
  seo_description: string;
  booking_instructions: string;
  published_at: string | null;
  public_url: string;
}
interface ThemeData {
  theme: { preset: string; primary_color: string; accent_color: string; background_style: string; logo_url: string | null; cover_image_url: string | null; map_url: string | null };
  presets: Record<string, { primary_color: string; accent_color: string; background_style: string }>;
}

export default function PageBuilderPage() {
  const qc = useQueryClient();
  const { data: pageCfg } = useQuery<PageConfigData>({ queryKey: ["page-config"], queryFn: () => apiRequest<PageConfigData>("/config/page") });
  const { data: themeData } = useQuery<ThemeData>({ queryKey: ["theme-config"], queryFn: () => apiRequest<ThemeData>("/config/theme") });

  const [blocks, setBlocks] = useState<PageBlock[]>([]);
  const [seoTitle, setSeoTitle] = useState("");
  const [seoDesc, setSeoDesc] = useState("");
  const [instructions, setInstructions] = useState("");
  const [theme, setTheme] = useState<ThemeData["theme"] | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (pageCfg) {
      setBlocks(pageCfg.draft_blocks || []);
      setSeoTitle(pageCfg.seo_title || "");
      setSeoDesc(pageCfg.seo_description || "");
      setInstructions(pageCfg.booking_instructions || "");
    }
  }, [pageCfg]);

  useEffect(() => {
    if (themeData && !theme) setTheme(themeData.theme);
  }, [themeData, theme]);

  const saveDraft = useMutation({
    mutationFn: () => apiRequest("/config/page", { method: "PUT", body: JSON.stringify({ draft_blocks: blocks.map((b, i) => ({ ...b, order: i })), seo_title: seoTitle, seo_description: seoDesc, booking_instructions: instructions }) }),
    onSuccess: () => { setMsg("Draft saved. Preview or publish when ready."); setErr(null); qc.invalidateQueries({ queryKey: ["page-config"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  const publish = useMutation({
    mutationFn: async () => {
      await apiRequest("/config/page", { method: "PUT", body: JSON.stringify({ draft_blocks: blocks.map((b, i) => ({ ...b, order: i })), seo_title: seoTitle, seo_description: seoDesc, booking_instructions: instructions }) });
      return apiRequest("/config/page/publish", { method: "POST" });
    },
    onSuccess: () => { setMsg("Public business page published!"); setErr(null); qc.invalidateQueries({ queryKey: ["page-config"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  const reset = useMutation({
    mutationFn: () => apiRequest<{ draft_blocks: PageBlock[] }>("/config/page/reset", { method: "POST" }),
    onSuccess: (res) => { setBlocks(res.draft_blocks); setMsg("Restored industry default layout."); },
  });

  const saveTheme = useMutation({
    mutationFn: () => apiRequest("/config/theme", { method: "PUT", body: JSON.stringify(theme) }),
    onSuccess: () => { setMsg("Brand theme saved."); qc.invalidateQueries({ queryKey: ["business-config"] }); },
    onError: (e: Error) => setErr(e.message),
  });

  const move = (idx: number, dir: -1 | 1) => {
    const next = [...blocks];
    const swap = idx + dir;
    if (swap < 0 || swap >= next.length) return;
    [next[idx], next[swap]] = [next[swap], next[idx]];
    setBlocks(next);
  };

  return (
    <DashboardShell title="Public Page Builder & Branding">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => saveDraft.mutate()} className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold dark:border-slate-700 dark:bg-slate-900">Save Draft</button>
          <button type="button" onClick={() => publish.mutate()} className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white">
            <Send className="h-3.5 w-3.5" /> Publish Changes
          </button>
          <button type="button" onClick={() => reset.mutate()} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-2 text-xs dark:border-slate-700">
            <RotateCcw className="h-3.5 w-3.5" /> Restore Default
          </button>
        </div>
        {pageCfg && (
          <div className="flex gap-2 text-xs">
            <a href={`${pageCfg.public_url}?preview=1`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-lg border px-3 py-2 font-medium hover:bg-slate-100 dark:border-slate-700">
              Preview Draft <ExternalLink className="h-3 w-3" />
            </a>
            <a href={pageCfg.public_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-2 font-semibold text-white">
              Live Page <ExternalLink className="h-3 w-3" />
            </a>
          </div>
        )}
      </div>

      {err && <div className="mb-4 rounded-xl bg-red-50 p-3 text-sm text-red-700">{err}</div>}
      {msg && <div className="mb-4 rounded-xl bg-emerald-50 p-3 text-sm text-emerald-800">{msg}</div>}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6">
          {theme && (
            <section className="space-y-3 rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <h2 className="text-sm font-semibold">Theme &amp; Branding</h2>
              <label className="block text-xs font-medium">
                Theme Preset
                <select
                  value={theme.preset}
                  onChange={(e) => {
                    const p = themeData?.presets[e.target.value];
                    setTheme({ ...theme, preset: e.target.value, ...(p || {}) });
                  }}
                  className="mt-1 w-full rounded-lg border px-2 py-2 text-xs dark:border-slate-700 dark:bg-slate-950"
                >
                  {Object.keys(themeData?.presets || {}).map((k) => <option key={k} value={k}>{k}</option>)}
                </select>
              </label>
              <div className="grid grid-cols-2 gap-2">
                <label className="block text-xs font-medium">Primary <input type="color" value={theme.primary_color} onChange={(e) => setTheme({ ...theme, primary_color: e.target.value })} className="mt-1 h-8 w-full rounded border" /></label>
                <label className="block text-xs font-medium">Accent <input type="color" value={theme.accent_color} onChange={(e) => setTheme({ ...theme, accent_color: e.target.value })} className="mt-1 h-8 w-full rounded border" /></label>
              </div>
              <input placeholder="Logo URL (https://...)" value={theme.logo_url || ""} onChange={(e) => setTheme({ ...theme, logo_url: e.target.value || null })} className="w-full rounded-lg border px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
              <input placeholder="Cover Image URL (https://...)" value={theme.cover_image_url || ""} onChange={(e) => setTheme({ ...theme, cover_image_url: e.target.value || null })} className="w-full rounded-lg border px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
              <input placeholder="Map Link URL (https://maps...)" value={theme.map_url || ""} onChange={(e) => setTheme({ ...theme, map_url: e.target.value || null })} className="w-full rounded-lg border px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
              <button type="button" onClick={() => saveTheme.mutate()} className="w-full rounded-lg bg-slate-900 py-2 text-xs font-semibold text-white dark:bg-slate-700">Save Theme</button>
            </section>
          )}

          <section className="space-y-3 rounded-2xl border bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="text-sm font-semibold">SEO &amp; Instructions</h2>
            <input placeholder="SEO Title" value={seoTitle} onChange={(e) => setSeoTitle(e.target.value)} className="w-full rounded-lg border px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
            <textarea rows={2} placeholder="SEO Description" value={seoDesc} onChange={(e) => setSeoDesc(e.target.value)} className="w-full rounded-lg border px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
            <textarea rows={2} placeholder="Booking Instructions" value={instructions} onChange={(e) => setInstructions(e.target.value)} className="w-full rounded-lg border px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950" />
          </section>
        </div>

        <div className="lg:col-span-2 space-y-2">
          <h2 className="text-sm font-semibold">Page Blocks (Structured &amp; XSS-Safe — No Arbitrary HTML/JS)</h2>
          {blocks.map((b, i) => (
            <div key={b.id} className="rounded-xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center justify-between gap-2">
                <label className="flex items-center gap-2 text-sm font-semibold">
                  <input type="checkbox" checked={b.enabled} onChange={(e) => { const n = [...blocks]; n[i] = { ...b, enabled: e.target.checked }; setBlocks(n); }} />
                  <span className="uppercase text-brand-600">{b.type}</span>
                </label>
                <div className="flex gap-1">
                  <button type="button" onClick={() => move(i, -1)} className="rounded border p-1 dark:border-slate-700"><ArrowUp className="h-3 w-3" /></button>
                  <button type="button" onClick={() => move(i, 1)} className="rounded border p-1 dark:border-slate-700"><ArrowDown className="h-3 w-3" /></button>
                </div>
              </div>
              <div className="mt-2 grid gap-2 sm:grid-cols-2">
                {typeof b.content.heading === "string" && (
                  <input value={b.content.heading} placeholder="Heading" onChange={(e) => { const n = [...blocks]; n[i] = { ...b, content: { ...b.content, heading: e.target.value } }; setBlocks(n); }} className="rounded border px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950" />
                )}
                {typeof b.content.title === "string" && (
                  <input value={b.content.title} placeholder="Title" onChange={(e) => { const n = [...blocks]; n[i] = { ...b, content: { ...b.content, title: e.target.value } }; setBlocks(n); }} className="rounded border px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950" />
                )}
                {typeof b.content.subtitle === "string" && (
                  <input value={b.content.subtitle} placeholder="Subtitle" onChange={(e) => { const n = [...blocks]; n[i] = { ...b, content: { ...b.content, subtitle: e.target.value } }; setBlocks(n); }} className="rounded border px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950" />
                )}
                {typeof b.content.body === "string" && (
                  <input value={b.content.body} placeholder="Body text" onChange={(e) => { const n = [...blocks]; n[i] = { ...b, content: { ...b.content, body: e.target.value } }; setBlocks(n); }} className="rounded border px-2 py-1 text-xs sm:col-span-2 dark:border-slate-700 dark:bg-slate-950" />
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </DashboardShell>
  );
}
