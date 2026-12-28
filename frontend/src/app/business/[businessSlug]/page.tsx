"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Clock, MapPin, Phone, Mail, AlertTriangle, CheckCircle2 } from "lucide-react";
import { apiRequest } from "@/lib/api";
import { formatCurrency } from "@/lib/utils";
import { PublicFooter, PublicHeader } from "@/components/public-nav";
import { useLocale } from "@/components/providers";

interface PublicPageData {
  organization: { name: string; slug: string; description: string; default_timezone: string; default_currency: string; contact_email: string | null; contact_phone: string | null; };
  business_type: { slug: string; name: string; icon: string };
  safety_notice: string;
  theme: { primary_color: string; accent_color: string; logo_url: string | null; cover_image_url: string | null; map_url: string | null; };
  seo: { title: string; description: string; booking_instructions: string };
  blocks: Array<{ id: string; type: string; enabled: boolean; content: Record<string, unknown> }>;
  branches: Array<{ id: string; name: string; slug: string; address: string; city: string; timezone: string }>;
  services: Array<{ id: string; name: string; name_am: string | null; description: string; duration_minutes: number; price: string; currency: string; color: string }>;
  staff: Array<{ id: string; display_name: string; title: string }>;
  queues: Array<{ id: string; name: string; waiting_count: number; estimated_wait: { range_min_minutes: number; range_max_minutes: number }; is_paused: boolean }>;
  resources: Array<{ id: string; code: string; name: string; capacity: number; rate_amount: string; currency: string; status: string }>;
  working_hours: Array<{ day_of_week: number; start_time: string; end_time: string; is_closed: boolean }>;
}

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function PublicBusinessPage() {
  const { businessSlug } = useParams<{ businessSlug: string }>();
  const search = useSearchParams();
  const isPreview = search.get("preview") === "1";
  const { locale } = useLocale();

  const [qForm, setQForm] = useState({ queue_id: "", service_id: "", customer_name: "", customer_phone: "" });
  const [issuedTicket, setIssuedTicket] = useState<{ ticket_number: string; public_token: string } | null>(null);
  const [resForm, setResForm] = useState({ resource_id: "", start_time: "", end_time: "", party_size: 1, vehicle_plate: "", customer_name: "", customer_phone: "" });
  const [resDone, setResDone] = useState<{ reference_code: string } | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const { data, isLoading, error } = useQuery<PublicPageData>({
    queryKey: ["public-business-page", businessSlug, isPreview],
    queryFn: () => apiRequest<PublicPageData>(`/public/business-pages/${businessSlug}${isPreview ? "?preview=true" : ""}`),
  });

  const issueQueue = useMutation({
    mutationFn: () =>
      apiRequest<{ ticket_number: string; public_token: string }>(`/public/business-pages/${businessSlug}/queue-ticket`, {
        method: "POST",
        body: JSON.stringify({
          queue_id: qForm.queue_id || data?.queues[0]?.id,
          service_id: qForm.service_id || data?.services[0]?.id,
          customer_name: qForm.customer_name || "Guest",
          customer_phone: qForm.customer_phone || undefined,
        }),
      }),
    onSuccess: (res) => { setIssuedTicket(res); setActionErr(null); },
    onError: (e: Error) => setActionErr(e.message),
  });

  const makeReservation = useMutation({
    mutationFn: () =>
      apiRequest<{ reference_code: string }>(`/public/business-pages/${businessSlug}/reservations`, {
        method: "POST",
        body: JSON.stringify({
          resource_id: resForm.resource_id || data?.resources[0]?.id,
          start_time: new Date(resForm.start_time).toISOString(),
          end_time: new Date(resForm.end_time).toISOString(),
          party_size: Number(resForm.party_size),
          vehicle_plate: resForm.vehicle_plate || undefined,
          customer_name: resForm.customer_name,
          customer_phone: resForm.customer_phone,
        }),
      }),
    onSuccess: (res) => { setResDone(res); setActionErr(null); },
    onError: (e: Error) => setActionErr(e.message),
  });

  if (isLoading) return <div className="p-16 text-center text-sm text-slate-500">Loading business page...</div>;
  if (error || !data) return <div className="p-16 text-center text-sm text-red-600">Business page not found.</div>;

  const primary = data.theme.primary_color || "#2563eb";
  const accent = data.theme.accent_color || "#059669";

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 dark:bg-slate-950">
      <PublicHeader />
      {isPreview && (
        <div className="bg-amber-100 py-1.5 text-center text-xs font-semibold text-amber-900">PREVIEW MODE — Showing unpublished draft layout</div>
      )}
      {data.safety_notice && (
        <div className="bg-amber-50 px-4 py-2 text-center text-xs text-amber-900 border-b border-amber-200">
          <AlertTriangle className="mr-1 inline h-3.5 w-3.5" />{data.safety_notice}
        </div>
      )}

      <main className="mx-auto w-full max-w-5xl flex-1 space-y-8 px-4 py-8">
        {actionErr && <div className="rounded-xl bg-red-50 p-3 text-sm text-red-700">{actionErr}</div>}

        {data.blocks.map((block) => {
          const c = block.content || {};
          switch (block.type) {
            case "hero":
              return (
                <section
                  key={block.id}
                  className="overflow-hidden rounded-3xl p-8 text-white shadow-md sm:p-12"
                  style={{ background: `linear-gradient(135deg, ${primary}, ${accent})` }}
                >
                  <p className="text-xs font-semibold uppercase tracking-widest opacity-80">{data.business_type.name}</p>
                  <h1 className="mt-2 text-3xl font-extrabold sm:text-5xl">{String(c.title || data.organization.name)}</h1>
                  <p className="mt-3 max-w-2xl text-base opacity-90">{String(c.subtitle || data.organization.description)}</p>
                  <div className="mt-6 flex flex-wrap gap-3">
                    <Link href={`/book/${data.organization.slug}`} className="rounded-xl bg-white px-5 py-2.5 text-sm font-bold text-slate-900 shadow-sm hover:opacity-90">
                      {String(c.cta_label || "Book Now")}
                    </Link>
                    {data.theme.map_url && (
                      <a href={data.theme.map_url} target="_blank" rel="noreferrer" className="rounded-xl border border-white/40 px-5 py-2.5 text-sm font-semibold text-white">
                        View Map
                      </a>
                    )}
                  </div>
                </section>
              );
            case "about":
              return (
                <section key={block.id} className="rounded-2xl border bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                  <h2 className="text-xl font-bold">{String(c.heading || "About")}</h2>
                  <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{String(c.body || data.organization.description)}</p>
                </section>
              );
            case "services":
              return (
                <section key={block.id} className="space-y-4">
                  <h2 className="text-xl font-bold">{String(c.heading || "Services")}</h2>
                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                    {data.services.map((s) => (
                      <div key={s.id} className="rounded-2xl border bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
                        <h3 className="font-semibold">{locale === "am" && s.name_am ? s.name_am : s.name}</h3>
                        {s.description && <p className="mt-1 text-xs text-slate-500">{s.description}</p>}
                        <div className="mt-3 flex items-center justify-between text-sm">
                          <span className="flex items-center gap-1 text-xs text-slate-500"><Clock className="h-3.5 w-3.5" /> {s.duration_minutes} min</span>
                          {c.show_prices !== false && <span className="font-bold">{formatCurrency(s.price, s.currency)}</span>}
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
              );
            case "staff":
              if (data.staff.length === 0) return null;
              return (
                <section key={block.id} className="space-y-4">
                  <h2 className="text-xl font-bold">{String(c.heading || "Team")}</h2>
                  <div className="grid gap-4 sm:grid-cols-3">
                    {data.staff.map((st) => (
                      <div key={st.id} className="rounded-2xl border bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                        <p className="font-semibold">{st.display_name}</p>
                        <p className="text-xs text-slate-500">{st.title}</p>
                      </div>
                    ))}
                  </div>
                </section>
              );
            case "booking":
              return (
                <section id="booking" key={block.id} className="rounded-2xl border bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                  <h2 className="text-xl font-bold">{String(c.heading || "Book Online")}</h2>
                  <p className="mt-1 text-sm text-slate-500">{data.seo.booking_instructions || String(c.instructions || "Pick your branch, service, and preferred time.")}</p>
                  <Link href={`/book/${data.organization.slug}`} className="mt-4 inline-block rounded-xl px-5 py-2.5 text-sm font-semibold text-white" style={{ backgroundColor: primary }}>
                    Open Booking Calendar
                  </Link>
                </section>
              );
            case "queue_registration":
              if (data.queues.length === 0 || data.services.length === 0) return null;
              return (
                <section key={block.id} className="rounded-2xl border bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                  <h2 className="text-xl font-bold">{String(c.heading || "Join Live Queue")}</h2>
                  <div className="mt-3 flex flex-wrap gap-3">
                    {data.queues.map((q) => (
                      <div key={q.id} className="rounded-xl bg-slate-50 px-4 py-2 text-xs dark:bg-slate-800">
                        <strong>{q.name}</strong> &middot; {q.waiting_count} waiting &middot; est. {q.estimated_wait.range_min_minutes}–{q.estimated_wait.range_max_minutes}m
                      </div>
                    ))}
                  </div>
                  {issuedTicket ? (
                    <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
                      <CheckCircle2 className="mr-1 inline h-4 w-4 text-emerald-600" />
                      Your ticket is <strong className="queue-number text-lg">{issuedTicket.ticket_number}</strong>.{" "}
                      <Link href={`/queue/${issuedTicket.public_token}`} className="font-semibold underline">Track Live Status</Link>
                    </div>
                  ) : (
                    <form onSubmit={(e) => { e.preventDefault(); issueQueue.mutate(); }} className="mt-4 grid gap-3 sm:grid-cols-4">
                      <select value={qForm.service_id || data.services[0]?.id} onChange={(e) => setQForm({ ...qForm, service_id: e.target.value })} className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                        {data.services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                      </select>
                      <input required placeholder="Your Name" value={qForm.customer_name} onChange={(e) => setQForm({ ...qForm, customer_name: e.target.value })} className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
                      <input placeholder="Phone (optional)" value={qForm.customer_phone} onChange={(e) => setQForm({ ...qForm, customer_phone: e.target.value })} className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
                      <button type="submit" className="rounded-lg px-4 py-2 text-sm font-semibold text-white" style={{ backgroundColor: accent }}>Get Ticket</button>
                    </form>
                  )}
                </section>
              );
            case "reservation":
              if (data.resources.length === 0) return null;
              return (
                <section key={block.id} className="rounded-2xl border bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                  <h2 className="text-xl font-bold">{String(c.heading || "Make a Reservation")}</h2>
                  {resDone ? (
                    <div className="mt-4 rounded-xl bg-emerald-50 p-4 text-sm text-emerald-800">
                      Reservation confirmed! Ref: <strong className="queue-number">{resDone.reference_code}</strong>
                    </div>
                  ) : (
                    <form onSubmit={(e) => { e.preventDefault(); makeReservation.mutate(); }} className="mt-4 grid gap-3 sm:grid-cols-3">
                      <select value={resForm.resource_id || data.resources[0]?.id} onChange={(e) => setResForm({ ...resForm, resource_id: e.target.value })} className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                        {data.resources.map((r) => <option key={r.id} value={r.id}>{r.name} (cap {r.capacity})</option>)}
                      </select>
                      <input type="datetime-local" required value={resForm.start_time} onChange={(e) => setResForm({ ...resForm, start_time: e.target.value })} className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
                      <input type="datetime-local" required value={resForm.end_time} onChange={(e) => setResForm({ ...resForm, end_time: e.target.value })} className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
                      <input required placeholder="Full Name" value={resForm.customer_name} onChange={(e) => setResForm({ ...resForm, customer_name: e.target.value })} className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
                      <input required placeholder="Phone" value={resForm.customer_phone} onChange={(e) => setResForm({ ...resForm, customer_phone: e.target.value })} className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
                      <input placeholder="Plate / Party note (opt)" value={resForm.vehicle_plate} onChange={(e) => setResForm({ ...resForm, vehicle_plate: e.target.value })} className="rounded-lg border px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
                      <button type="submit" className="sm:col-span-3 rounded-lg py-2.5 text-sm font-semibold text-white" style={{ backgroundColor: primary }}>Reserve Now</button>
                    </form>
                  )}
                </section>
              );
            case "hours":
              if (data.working_hours.length === 0) return null;
              return (
                <section key={block.id} className="rounded-2xl border bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                  <h2 className="text-xl font-bold">{String(c.heading || "Opening Hours")}</h2>
                  <div className="mt-3 grid gap-2 text-sm sm:grid-cols-2">
                    {data.working_hours.slice(0, 7).map((h) => (
                      <div key={h.day_of_week} className="flex justify-between border-b border-slate-100 py-1 dark:border-slate-800">
                        <span className="font-medium">{DAYS[h.day_of_week]}</span>
                        <span className="text-slate-500">{h.is_closed ? "Closed" : `${h.start_time} – ${h.end_time}`}</span>
                      </div>
                    ))}
                  </div>
                </section>
              );
            case "contact":
              return (
                <section key={block.id} className="rounded-2xl border bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                  <h2 className="text-xl font-bold">{String(c.heading || "Contact & Branches")}</h2>
                  <div className="mt-3 grid gap-4 text-sm sm:grid-cols-2">
                    {data.branches.map((b) => (
                      <div key={b.id} className="space-y-1">
                        <p className="font-semibold">{b.name}</p>
                        <p className="flex items-center gap-1 text-xs text-slate-500"><MapPin className="h-3.5 w-3.5" /> {b.address ? `${b.address}, ` : ""}{b.city}</p>
                      </div>
                    ))}
                  </div>
                  <div className="mt-4 flex flex-wrap gap-4 text-xs text-slate-600 dark:text-slate-300">
                    {data.organization.contact_phone && <span className="flex items-center gap-1"><Phone className="h-3.5 w-3.5" /> {data.organization.contact_phone}</span>}
                    {data.organization.contact_email && <span className="flex items-center gap-1"><Mail className="h-3.5 w-3.5" /> {data.organization.contact_email}</span>}
                  </div>
                </section>
              );
            case "faq":
              return (
                <section key={block.id} className="rounded-2xl border bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                  <h2 className="text-xl font-bold">{String(c.heading || "FAQ")}</h2>
                  <div className="mt-3 space-y-3 text-sm">
                    {Array.isArray(c.items) && c.items.map((item: unknown, idx: number) => {
                      const o = item as { q?: string; a?: string };
                      return (
                        <div key={idx}>
                          <p className="font-semibold">{o.q}</p>
                          <p className="text-slate-600 dark:text-slate-400">{o.a}</p>
                        </div>
                      );
                    })}
                  </div>
                </section>
              );
            case "custom_section":
              return (
                <section key={block.id} className="rounded-2xl border bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                  <h2 className="text-xl font-bold">{String(c.heading || "Info")}</h2>
                  <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{String(c.body || "")}</p>
                </section>
              );
            default:
              return null;
          }
        })}
      </main>
      <PublicFooter />
    </div>
  );
}
