"use client";

import Link from "next/link";
import { Globe, Moon, Sun, Layers } from "lucide-react";
import { useLocale, useTheme } from "./providers";
import { t } from "@/lib/i18n";

export function PublicHeader() {
  const { locale, setLocale } = useLocale();
  const { dark, toggleDark } = useTheme();

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/90 backdrop-blur dark:border-slate-800 dark:bg-slate-950/90">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        <Link href="/" className="flex items-center gap-2 font-bold text-slate-900 dark:text-white">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-600 text-white shadow-sm">
            <Layers className="h-5 w-5" />
          </span>
          <span className="text-lg tracking-tight">{t(locale, "brand")}</span>
        </Link>

        <nav className="hidden items-center gap-6 text-sm font-medium text-slate-600 md:flex dark:text-slate-300">
          <Link href="/features" className="hover:text-brand-600 dark:hover:text-brand-400">
            {t(locale, "features")}
          </Link>
          <Link href="/pricing" className="hover:text-brand-600 dark:hover:text-brand-400">
            {t(locale, "pricing")}
          </Link>
          <Link href="/about" className="hover:text-brand-600 dark:hover:text-brand-400">
            {t(locale, "about")}
          </Link>
          <Link href="/contact" className="hover:text-brand-600 dark:hover:text-brand-400">
            {t(locale, "contact")}
          </Link>
        </nav>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setLocale(locale === "en" ? "am" : "en")}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
            aria-label="Toggle language"
          >
            <Globe className="h-3.5 w-3.5" />
            {locale === "en" ? "አማርኛ" : "EN"}
          </button>
          <button
            type="button"
            onClick={toggleDark}
            className="rounded-lg border border-slate-200 p-1.5 text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
            aria-label="Toggle dark mode"
          >
            {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
          <Link
            href="/login"
            className="rounded-lg px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            {t(locale, "signIn")}
          </Link>
          <Link
            href="/register"
            className="rounded-lg bg-brand-600 px-3.5 py-2 text-sm font-semibold text-white shadow-sm hover:bg-brand-700"
          >
            {t(locale, "getStarted")}
          </Link>
        </div>
      </div>
    </header>
  );
}

export function PublicFooter() {
  return (
    <footer className="border-t border-slate-200 bg-white py-10 dark:border-slate-800 dark:bg-slate-950">
      <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-4 px-4 text-sm text-slate-500 sm:flex-row sm:px-6 lg:px-8">
        <p>&copy; {new Date().getFullYear()} QueueFlow. Built for clinics, banks, offices &amp; service centers.</p>
        <div className="flex gap-5">
          <Link href="/features" className="hover:text-slate-900 dark:hover:text-white">Features</Link>
          <Link href="/pricing" className="hover:text-slate-900 dark:hover:text-white">Pricing</Link>
          <Link href="/about" className="hover:text-slate-900 dark:hover:text-white">About</Link>
          <Link href="/contact" className="hover:text-slate-900 dark:hover:text-white">Contact</Link>
        </div>
      </div>
    </footer>
  );
}
