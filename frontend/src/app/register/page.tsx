"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiRequest, setActiveOrgId } from "@/lib/api";
import { PublicHeader } from "@/components/public-nav";
import { BusinessTypeSelector, type BusinessTypeItem } from "@/components/business-type-selector";

export default function RegisterPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [selectedType, setSelectedType] = useState<BusinessTypeItem | null>(null);
  const [form, setForm] = useState({
    full_name: "",
    business_name: "",
    business_type_slug: "medical_clinic",
    email: "",
    phone: "",
    password: "",
    default_currency: "ETB",
    default_timezone: "Africa/Addis_Ababa",
    preferred_language: "en",
  });
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.business_type_slug) {
      setError("Please select a business type.");
      return;
    }
    setError(null);
    setLoading(true);
    try {
      const res = await apiRequest<{ user: { active_organization?: { id: string } | null } }>("/auth/register", {
        method: "POST",
        body: JSON.stringify(form),
      });
      if (res.user.active_organization?.id) {
        setActiveOrgId(res.user.active_organization.id);
      }
      qc.setQueryData(["auth", "me"], res.user);
      qc.invalidateQueries({ queryKey: ["business-config"] });
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 dark:bg-slate-950">
      <PublicHeader />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-10">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8 dark:border-slate-800 dark:bg-slate-900">
          <h1 className="text-2xl font-bold">Create your QueueFlow workspace</h1>
          <p className="mt-1 text-sm text-slate-500">
            Select your business type to automatically configure dashboards, terminology, modules, workflows, and your public page.
          </p>
          {error && (
            <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>
          )}

          <form onSubmit={onSubmit} className="mt-6 space-y-6">
            <div>
              <label className="mb-2 block text-sm font-semibold">1. Choose Your Business Type *</label>
              <BusinessTypeSelector
                value={form.business_type_slug}
                onChange={(bt) => {
                  setSelectedType(bt);
                  setForm((prev) => ({ ...prev, business_type_slug: bt.slug }));
                }}
              />
              {selectedType?.safety_notice && (
                <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
                  {selectedType.safety_notice}
                </p>
              )}
              {selectedType && (
                <p className="mt-2 text-xs text-slate-500">
                  Default modules enabled: {selectedType.default_modules.join(", ")}
                </p>
              )}
            </div>

            <div className="grid gap-4 border-t border-slate-200 pt-5 sm:grid-cols-2 dark:border-slate-800">
              <div className="sm:col-span-2">
                <h2 className="text-sm font-semibold">2. Account &amp; Business Details</h2>
              </div>
              <label className="block text-sm font-medium">
                Your Full Name *
                <input required minLength={2} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="block text-sm font-medium">
                Business Name *
                <input required minLength={2} value={form.business_name} onChange={(e) => setForm({ ...form, business_name: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="block text-sm font-medium">
                Email *
                <input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="block text-sm font-medium">
                Phone
                <input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="+251..." className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <label className="block text-sm font-medium">
                Currency
                <select value={form.default_currency} onChange={(e) => setForm({ ...form, default_currency: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                  <option value="ETB">ETB — Ethiopian Birr</option>
                  <option value="USD">USD — US Dollar</option>
                  <option value="EUR">EUR — Euro</option>
                  <option value="GBP">GBP — British Pound</option>
                  <option value="KES">KES — Kenyan Shilling</option>
                </select>
              </label>
              <label className="block text-sm font-medium">
                Timezone
                <select value={form.default_timezone} onChange={(e) => setForm({ ...form, default_timezone: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950">
                  <option value="Africa/Addis_Ababa">Africa/Addis_Ababa (UTC+3)</option>
                  <option value="UTC">UTC</option>
                  <option value="Africa/Nairobi">Africa/Nairobi</option>
                  <option value="Europe/London">Europe/London</option>
                  <option value="America/New_York">America/New_York</option>
                </select>
              </label>
              <label className="block text-sm font-medium sm:col-span-2">
                Password (min 8 characters) *
                <input type="password" minLength={8} required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
            </div>

            <button type="submit" disabled={loading} className="w-full rounded-xl bg-brand-600 py-3 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60">
              {loading ? "Provisioning workspace..." : "Create Business Workspace"}
            </button>
          </form>
          <p className="mt-5 text-center text-sm text-slate-500">
            Already have an account?{" "}
            <Link href="/login" className="font-medium text-brand-600 hover:underline">Sign in</Link>
          </p>
        </div>
      </main>
    </div>
  );
}
