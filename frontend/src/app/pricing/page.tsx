import Link from "next/link";
import { Check } from "lucide-react";
import { PublicFooter, PublicHeader } from "@/components/public-nav";

const PLANS = [
  { name: "Free", etb: "0 ETB", usd: "$0", features: ["1 branch", "1 staff member", "50 appointments / month", "Basic queue management"] },
  { name: "Starter", etb: "1,500 ETB", usd: "$19", features: ["1 branch", "5 staff members", "500 appointments / month", "Appointment reminders", "Basic analytics"] },
  { name: "Pro", etb: "4,500 ETB", usd: "$49", popular: true, features: ["5 branches", "25 staff members", "Advanced analytics", "Public queue displays", "Telegram notifications"] },
  { name: "Business", etb: "12,000 ETB", usd: "$129", features: ["Multiple branches", "Extended staff limits", "Advanced permissions", "API access", "Priority support"] },
];

export default function PricingPage() {
  return (
    <div className="flex min-h-screen flex-col">
      <PublicHeader />
      <main className="mx-auto max-w-6xl flex-1 px-4 py-16">
        <div className="text-center">
          <h1 className="text-3xl font-bold">Simple, Configurable Plans</h1>
          <p className="mt-2 text-sm text-slate-500">
            Indicative product assumptions — configurable in ETB or international currencies. External payment gateways are abstracted until configured.
          </p>
        </div>
        <div className="mt-12 grid gap-6 md:grid-cols-2 lg:grid-cols-4">
          {PLANS.map((p) => (
            <div
              key={p.name}
              className={`flex flex-col rounded-2xl border p-6 ${
                p.popular
                  ? "border-brand-500 bg-brand-50/40 shadow-md dark:bg-brand-950/20"
                  : "border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900"
              }`}
            >
              <h2 className="text-lg font-semibold">{p.name}</h2>
              <p className="mt-3 text-2xl font-bold">{p.etb}<span className="text-xs font-normal text-slate-500"> / mo</span></p>
              <p className="text-xs text-slate-500">or {p.usd} / mo</p>
              <ul className="mt-5 flex-1 space-y-2 text-sm text-slate-600 dark:text-slate-300">
                {p.features.map((f) => (
                  <li key={f} className="flex items-start gap-2">
                    <Check className="mt-0.5 h-4 w-4 shrink-0 text-brand-600" />
                    {f}
                  </li>
                ))}
              </ul>
              <Link
                href="/register"
                className="mt-6 rounded-lg bg-brand-600 py-2 text-center text-sm font-semibold text-white hover:bg-brand-700"
              >
                Choose {p.name}
              </Link>
            </div>
          ))}
        </div>
      </main>
      <PublicFooter />
    </div>
  );
}
