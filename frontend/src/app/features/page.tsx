import Link from "next/link";
import { PublicFooter, PublicHeader } from "@/components/public-nav";

const items = [
  ["Multi-Branch Operations", "Manage locations, custom working hours, holidays, and staff schedules per branch."],
  ["Service & Staff Assignments", "Configure durations, buffer periods, capacities, ETB or international pricing, and Amharic names."],
  ["Atomic Queue Management", "Issue walk-in tickets or check in appointments with FIFO, priority, or weighted anti-starvation ordering."],
  ["Real-Time WebSocket Updates", "Redis pub/sub keeps staff desks, dashboards, and TV displays synchronized with REST fallback."],
  ["Bilingual Notifications", "English and Amharic templates across Email, SMS adapter, Telegram bot API, and in-app alerts."],
  ["Operational Analytics", "Transparent SQL-backed wait times, service durations, no-show rates, and peak-hour distributions."],
];

export default function FeaturesPage() {
  return (
    <div className="flex min-h-screen flex-col">
      <PublicHeader />
      <main className="mx-auto max-w-5xl flex-1 px-4 py-16">
        <h1 className="text-3xl font-bold">Platform Features</h1>
        <p className="mt-3 text-slate-600 dark:text-slate-400">
          Every workflow is backed by transactional PostgreSQL APIs and tenant-scoped security controls.
        </p>
        <div className="mt-10 grid gap-6 md:grid-cols-2">
          {items.map(([title, desc]) => (
            <div key={title} className="rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
              <h2 className="text-lg font-semibold">{title}</h2>
              <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">{desc}</p>
            </div>
          ))}
        </div>
        <div className="mt-12 text-center">
          <Link href="/register" className="rounded-xl bg-brand-600 px-6 py-3 text-sm font-semibold text-white hover:bg-brand-700">
            Create Your Free Workspace
          </Link>
        </div>
      </main>
      <PublicFooter />
    </div>
  );
}
