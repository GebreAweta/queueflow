import { PublicFooter, PublicHeader } from "@/components/public-nav";

export default function AboutPage() {
  return (
    <div className="flex min-h-screen flex-col">
      <PublicHeader />
      <main className="mx-auto max-w-3xl flex-1 px-4 py-16">
        <h1 className="text-3xl font-bold">About QueueFlow</h1>
        <p className="mt-4 text-slate-600 dark:text-slate-300">
          QueueFlow is a multi-tenant appointment scheduling and smart queue management platform engineered for
          high reliability in low-bandwidth environments while supporting global businesses.
        </p>
        <p className="mt-4 text-slate-600 dark:text-slate-300">
          Built with strict tenant isolation, database-level double-booking prevention, privacy-first public waiting
          room displays, and bilingual English and Amharic support.
        </p>
        <div className="mt-8 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
          <strong>Privacy Notice for Clinics:</strong> QueueFlow intentionally collects only scheduling contact
          details and does not store diagnoses, prescriptions, or medical records by default.
        </div>
      </main>
      <PublicFooter />
    </div>
  );
}
