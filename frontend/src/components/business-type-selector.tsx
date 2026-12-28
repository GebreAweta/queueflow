"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Stethoscope,
  Smile,
  Hospital,
  Pill,
  Sparkles,
  Scissors,
  Flower2,
  Landmark,
  Building2,
  Globe2,
  Wrench,
  Cpu,
  Car,
  ParkingSquare,
  BedDouble,
  UtensilsCrossed,
  Dumbbell,
  PawPrint,
  GraduationCap,
  Scale,
  Briefcase,
  Shirt,
  Store,
  Laptop,
  SlidersHorizontal,
  Search,
} from "lucide-react";
import { apiRequest } from "@/lib/api";

export interface BusinessTypeItem {
  id: string;
  slug: string;
  name: string;
  name_am: string | null;
  description: string;
  icon: string;
  category: string;
  is_builtin: boolean;
  default_modules: string[];
  safety_notice?: string;
}

const ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  Stethoscope,
  Smile,
  Hospital,
  Pill,
  Sparkles,
  Scissors,
  Flower2,
  Landmark,
  Building2,
  Globe2,
  Wrench,
  Cpu,
  Car,
  ParkingSquare,
  BedDouble,
  UtensilsCrossed,
  Dumbbell,
  PawPrint,
  GraduationCap,
  Scale,
  Briefcase,
  Shirt,
  Store,
  Laptop,
  SlidersHorizontal,
};

export function BusinessTypeIcon({ name, className = "h-5 w-5" }: { name: string; className?: string }) {
  const Comp = ICONS[name] || Building2;
  return <Comp className={className} />;
}

export function BusinessTypeSelector({
  value,
  onChange,
  includeCustom = false,
}: {
  value: string;
  onChange: (bt: BusinessTypeItem) => void;
  includeCustom?: boolean;
}) {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("All");

  const { data: types = [], isLoading } = useQuery<BusinessTypeItem[]>({
    queryKey: ["business-types", includeCustom],
    queryFn: () => apiRequest<BusinessTypeItem[]>(includeCustom ? "/business-types/available" : "/business-types"),
    staleTime: 60_000,
  });

  const categories = ["All", ...Array.from(new Set(types.map((t) => t.category)))];
  const filtered = types.filter((t) => {
    const matchCat = category === "All" || t.category === category;
    const q = search.trim().toLowerCase();
    const matchSearch =
      !q || t.name.toLowerCase().includes(q) || t.description.toLowerCase().includes(q) || (t.name_am || "").includes(q);
    return matchCat && matchSearch;
  });

  return (
    <div className="space-y-3">
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search business type (e.g., clinic, salon, garage, hotel, parking)..."
          className="w-full rounded-lg border border-slate-300 bg-white py-2 pl-9 pr-3 text-sm dark:border-slate-700 dark:bg-slate-950"
          aria-label="Search business types"
        />
      </div>

      <div className="flex flex-wrap gap-1.5">
        {categories.map((cat) => (
          <button
            key={cat}
            type="button"
            onClick={() => setCategory(cat)}
            className={`rounded-full px-3 py-1 text-xs font-medium transition ${
              category === cat
                ? "bg-brand-600 text-white"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300"
            }`}
          >
            {cat}
          </button>
        ))}
      </div>

      {isLoading ? (
        <p className="py-6 text-center text-xs text-slate-500">Loading business types...</p>
      ) : (
        <div className="grid max-h-72 gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
          {filtered.map((bt) => {
            const selected = value === bt.slug;
            return (
              <button
                key={bt.slug}
                type="button"
                onClick={() => onChange(bt)}
                className={`flex items-start gap-3 rounded-xl border p-3 text-left transition ${
                  selected
                    ? "border-brand-600 bg-brand-50 ring-1 ring-brand-600 dark:bg-brand-900/30"
                    : "border-slate-200 bg-white hover:border-brand-300 dark:border-slate-700 dark:bg-slate-900"
                }`}
              >
                <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-brand-600 dark:bg-slate-800 dark:text-brand-400">
                  <BusinessTypeIcon name={bt.icon} className="h-4 w-4" />
                </span>
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold">{bt.name}</p>
                  <p className="line-clamp-2 text-[11px] text-slate-500">{bt.description}</p>
                </div>
              </button>
            );
          })}
          {filtered.length === 0 && (
            <p className="col-span-full py-6 text-center text-xs text-slate-400">No matching business types.</p>
          )}
        </div>
      )}
    </div>
  );
}
