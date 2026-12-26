"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { PublicHeader } from "@/components/public-nav";

export default function AppointmentsLookupPage() {
  const router = useRouter();
  const [token, setToken] = useState("");

  return (
    <div className="flex min-h-screen flex-col">
      <PublicHeader />
      <main className="mx-auto max-w-md flex-1 px-4 py-16">
        <h1 className="text-2xl font-bold">Track Your Appointment</h1>
        <p className="mt-2 text-sm text-slate-500">
          Enter the private confirmation token from your booking receipt.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (token.trim()) router.push(`/appointments/${token.trim()}`);
          }}
          className="mt-6 space-y-3"
        >
          <input
            required
            placeholder="Paste appointment token..."
            value={token}
            onChange={(e) => setToken(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
          />
          <button type="submit" className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white">
            View Appointment
          </button>
        </form>
        <p className="mt-6 text-center text-xs text-slate-500">
          Business staff? <Link href="/dashboard/appointments" className="text-brand-600 hover:underline">Open Dashboard</Link>
        </p>
      </main>
    </div>
  );
}
