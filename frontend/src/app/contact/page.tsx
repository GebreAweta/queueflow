"use client";

import { useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { PublicFooter, PublicHeader } from "@/components/public-nav";
import { apiRequest } from "@/lib/api";

export default function ContactPage() {
  const [form, setForm] = useState({ name: "", email: "", organization: "", phone: "", message: "" });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reference, setReference] = useState<string | null>(null);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await apiRequest<{ reference: string; message: string }>("/public/contact", {
        method: "POST",
        body: JSON.stringify({
          name: form.name,
          email: form.email,
          organization: form.organization || undefined,
          phone: form.phone || undefined,
          message: form.message,
        }),
      });
      setReference(res.reference);
      setForm({ name: "", email: "", organization: "", phone: "", message: "" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send message. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col">
      <PublicHeader />
      <main className="mx-auto w-full max-w-xl flex-1 px-4 py-16">
        <h1 className="text-3xl font-bold">Contact Sales &amp; Support</h1>
        <p className="mt-2 text-sm text-slate-500">
          Deploy QueueFlow for your clinics, branches, banks, or service centers.
        </p>

        {reference ? (
          <div className="mt-6 rounded-2xl border border-emerald-200 bg-emerald-50 p-6 text-center dark:border-emerald-800 dark:bg-emerald-950/40">
            <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600" />
            <h2 className="mt-3 text-lg font-bold text-emerald-900 dark:text-emerald-200">Inquiry Received</h2>
            <p className="mt-1 text-sm text-emerald-800 dark:text-emerald-300">
              Reference: <strong className="queue-number">{reference}</strong>
            </p>
            <button
              type="button"
              onClick={() => setReference(null)}
              className="mt-4 rounded-lg border border-emerald-300 px-4 py-1.5 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
            >
              Send Another Message
            </button>
          </div>
        ) : (
          <form
            onSubmit={onSubmit}
            className="mt-6 space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
          >
            {error && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>
            )}
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="contact-name" className="block text-sm font-medium">Full Name *</label>
                <input
                  id="contact-name"
                  required
                  minLength={2}
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
              <div>
                <label htmlFor="contact-email" className="block text-sm font-medium">Email *</label>
                <input
                  id="contact-email"
                  type="email"
                  required
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
              <div>
                <label htmlFor="contact-org" className="block text-sm font-medium">Organization</label>
                <input
                  id="contact-org"
                  value={form.organization}
                  onChange={(e) => setForm({ ...form, organization: e.target.value })}
                  placeholder="Clinic or company name"
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
              <div>
                <label htmlFor="contact-phone" className="block text-sm font-medium">Phone</label>
                <input
                  id="contact-phone"
                  value={form.phone}
                  onChange={(e) => setForm({ ...form, phone: e.target.value })}
                  placeholder="+251..."
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
            </div>
            <div>
              <label htmlFor="contact-message" className="block text-sm font-medium">Message *</label>
              <textarea
                id="contact-message"
                required
                minLength={5}
                rows={4}
                value={form.message}
                onChange={(e) => setForm({ ...form, message: e.target.value })}
                placeholder="Tell us about your branches, daily volume, and scheduling needs..."
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
            >
              {loading ? "Sending..." : "Send Message"}
            </button>
          </form>
        )}
      </main>
      <PublicFooter />
    </div>
  );
}
