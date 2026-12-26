"use client";

import Link from "next/link";
import { ArrowRight, CalendarCheck, Clock, Globe2, ListOrdered, ShieldCheck, Tv } from "lucide-react";
import { PublicFooter, PublicHeader } from "@/components/public-nav";
import { useLocale } from "@/components/providers";
import { t } from "@/lib/i18n";

export default function HomePage() {
  const { locale } = useLocale();
  const features = [
    {
      icon: CalendarCheck,
      title: "Conflict-Free Online Booking",
      desc: "PostgreSQL exclusion constraints guarantee zero double bookings even during traffic spikes.",
    },
    {
      icon: ListOrdered,
      title: "Smart Queue & Walk-Ins",
      desc: "Atomic daily ticket sequences with FIFO, appointment priority, and anti-starvation weighted policies.",
    },
    {
      icon: Tv,
      title: "Zero-PII Waiting Room TV",
      desc: "Fullscreen live display boards update in real time over WebSockets without exposing customer data.",
    },
    {
      icon: Clock,
      title: "Estimated Wait Times",
      desc: "Dynamic wait estimates derived from available staff, queue depth, and recent service durations.",
    },
    {
      icon: Globe2,
      title: "Ethiopia-Ready & Global",
      desc: "English & Amharic localization, ETB & international currencies, Africa/Addis_Ababa & any IANA timezone.",
    },
    {
      icon: ShieldCheck,
      title: "Tenant Isolation & Security",
      desc: "Argon2id hashing, HttpOnly cookie auth, CSRF protection, Row-Level Security, and privileged audit logs.",
    },
  ];

  return (
    <div className="flex min-h-screen flex-col">
      <PublicHeader />
      <main className="flex-1">
        <section className="relative overflow-hidden bg-gradient-to-b from-brand-50 via-white to-slate-50 py-20 sm:py-28 dark:from-slate-900 dark:via-slate-950 dark:to-slate-950">
          <div className="mx-auto max-w-5xl px-4 text-center sm:px-6">
            <span className="inline-flex items-center rounded-full border border-brand-200 bg-brand-50 px-3 py-1 text-xs font-semibold text-brand-700 dark:border-brand-800 dark:bg-brand-900/40 dark:text-brand-300">
              Multi-tenant Appointment &amp; Queue SaaS
            </span>
            <h1 className="mt-6 text-4xl font-extrabold tracking-tight text-slate-900 sm:text-6xl dark:text-white">
              Eliminate long lines.
              <span className="block text-brand-600 dark:text-brand-400">Serve customers on time.</span>
            </h1>
            <p className="mx-auto mt-6 max-w-2xl text-lg text-slate-600 dark:text-slate-300">
              {t(locale, "tagline")}
            </p>
            <div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row">
              <Link
                href="/register"
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-brand-600 px-6 py-3 text-base font-semibold text-white shadow-md hover:bg-brand-700"
              >
                {t(locale, "getStarted")} <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                href="/book/addis-care-clinic"
                className="inline-flex items-center justify-center rounded-xl border border-slate-300 bg-white px-6 py-3 text-base font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
              >
                Try Demo Booking
              </Link>
            </div>
          </div>
        </section>

        <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8">
          <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {features.map((f) => {
              const Icon = f.icon;
              return (
                <div
                  key={f.title}
                  className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
                >
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-600 dark:bg-brand-900/40 dark:text-brand-400">
                    <Icon className="h-5 w-5" />
                  </span>
                  <h2 className="mt-4 text-lg font-semibold text-slate-900 dark:text-white">{f.title}</h2>
                  <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">{f.desc}</p>
                </div>
              );
            })}
          </div>
        </section>
      </main>
      <PublicFooter />
    </div>
  );
}
