"use client";

import { useState } from "react";
import { PublicFooter, PublicHeader } from "@/components/public-nav";

export default function ContactPage() {
  const [submitted, setSubmitted] = useState(false);

  return (
    <div className="flex min-h-screen flex-col">
      <PublicHeader />
      <main className="mx-auto max-w-xl flex-1 px-4 py-16">
        <h1 className="text-3xl font-bold">Contact Sales &amp; Support</h1>
        <p className="mt-2 text-sm text-slate-500">
          Deploy QueueFlow for your clinics, branches, banks, or service centers.
        </p>
        {submitted ? (
          <div className="mt-6 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200">
            Thank you. For production inquiries, configure your organization&apos;s contact endpoint in deployment settings.
          </div>
        ) : (
          <form
            className="mt-6 space-y-4 rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900"
            onSubmit={(e) => {
              e.preventDefault();
              setSubmitted(true);
            }}
          >
            <div>
              <label className="block text-sm font-medium">Name</label>
              <input required className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </div>
            <div>
              <label className="block text-sm font-medium">Email</label>
              <input type="email" required className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </div>
            <div>
              <label className="block text-sm font-medium">Message</label>
              <textarea required rows={4} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
            </div>
            <button type="submit" className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white hover:bg-brand-700">
              Send Message
            </button>
          </form>
        )}
      </main>
      <PublicFooter />
    </div>
  );
}
