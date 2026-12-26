"use client";

import Link from "next/link";
import { DashboardShell } from "@/components/dashboard-shell";

export default function StaffHomePage() {
  return (
    <DashboardShell title="Staff Workspace" mode="staff">
      <div className="grid gap-4 sm:grid-cols-3">
        <Link href="/staff/queue" className="rounded-2xl border border-slate-200 bg-white p-6 hover:border-brand-500 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="font-semibold">Queue Console</h2>
          <p className="mt-1 text-sm text-slate-500">Call next, start, complete, or skip waiting tickets.</p>
        </Link>
        <Link href="/staff/appointments" className="rounded-2xl border border-slate-200 bg-white p-6 hover:border-brand-500 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="font-semibold">Appointments</h2>
          <p className="mt-1 text-sm text-slate-500">Check in confirmed bookings and track status.</p>
        </Link>
        <Link href="/staff/schedule" className="rounded-2xl border border-slate-200 bg-white p-6 hover:border-brand-500 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="font-semibold">Schedule</h2>
          <p className="mt-1 text-sm text-slate-500">View daily working hours and exceptions.</p>
        </Link>
      </div>
    </DashboardShell>
  );
}
