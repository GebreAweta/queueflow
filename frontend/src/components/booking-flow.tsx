"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { CheckCircle2, Clock, MapPin } from "lucide-react";
import { apiRequest } from "@/lib/api";
import { formatCurrency } from "@/lib/utils";
import { PublicHeader } from "@/components/public-nav";
import { useLocale } from "@/components/providers";
import { t } from "@/lib/i18n";

interface BusinessData {
  name: string;
  slug: string;
  description: string;
  default_timezone: string;
  default_currency: string;
  branches: Array<{ id: string; name: string; slug: string; city: string; address: string; timezone: string }>;
  services: Array<{
    id: string;
    branch_id: string | null;
    name: string;
    name_am: string | null;
    duration_minutes: number;
    price: string;
    currency: string;
    color: string;
  }>;
  staff: Array<{ id: string; branch_id: string | null; display_name: string; title: string }>;
}

interface Slot {
  start_time: string;
  end_time: string;
  local_start: string;
  local_end: string;
  timezone: string;
  staff_id: string;
  staff_name: string;
}

export function BookingFlow({ presetBranchSlug }: { presetBranchSlug?: string }) {
  const params = useParams<{ businessSlug: string }>();
  const { locale } = useLocale();
  const slug = params.businessSlug;

  const { data: biz, isLoading, error } = useQuery<BusinessData>({
    queryKey: ["public-biz", slug],
    queryFn: () => apiRequest<BusinessData>(`/public/businesses/${slug}`),
  });

  const [branchId, setBranchId] = useState<string>("");
  const [serviceId, setServiceId] = useState<string>("");
  const [staffId, setStaffId] = useState<string>("");
  const [selectedDate, setSelectedDate] = useState<string>(() => {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    return d.toISOString().slice(0, 10);
  });
  const [selectedSlot, setSelectedSlot] = useState<Slot | null>(null);
  const [customerName, setCustomerName] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");
  const [customerEmail, setCustomerEmail] = useState("");
  const [notes, setNotes] = useState("");
  const [bookingError, setBookingError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [confirmation, setConfirmation] = useState<{
    reference_code: string;
    public_token: string;
    service_name: string;
    branch_name: string;
    staff_name: string;
    start_time: string;
    timezone: string;
  } | null>(null);

  const effectiveBranchId =
    branchId ||
    biz?.branches.find((b) => presetBranchSlug && b.slug === presetBranchSlug)?.id ||
    biz?.branches[0]?.id ||
    "";

  const { data: avail, isFetching: slotsLoading, refetch: refetchSlots } = useQuery<{ slots: Slot[] }>({
    queryKey: ["public-avail", slug, effectiveBranchId, serviceId, selectedDate, staffId],
    enabled: Boolean(biz && effectiveBranchId && serviceId && selectedDate),
    queryFn: () => {
      const qs = new URLSearchParams({
        business_slug: slug,
        branch_id: effectiveBranchId,
        service_id: serviceId,
        date: selectedDate,
      });
      if (staffId) qs.set("staff_id", staffId);
      return apiRequest<{ slots: Slot[] }>(`/public/availability?${qs.toString()}`);
    },
  });

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedSlot) return;
    setBookingError(null);
    setSubmitting(true);
    try {
      const res = await apiRequest<typeof confirmation>("/public/appointments", {
        method: "POST",
        body: JSON.stringify({
          business_slug: slug,
          branch_id: effectiveBranchId,
          service_id: serviceId,
          staff_id: selectedSlot.staff_id,
          start_time: selectedSlot.start_time,
          customer_name: customerName,
          customer_phone: customerPhone,
          customer_email: customerEmail || undefined,
          customer_language: locale,
          notes,
        }),
      });
      setConfirmation(res);
    } catch (err) {
      setBookingError(err instanceof Error ? err.message : "Could not complete booking.");
      setSelectedSlot(null);
      refetchSlots();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 dark:bg-slate-950">
      <PublicHeader />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-8">
        {isLoading && <div className="py-12 text-center text-sm text-slate-500">{t(locale, "loading")}</div>}
        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-center text-sm text-red-700">
            Business not found or unavailable.
          </div>
        )}
        {confirmation ? (
          <div className="rounded-2xl border border-emerald-200 bg-white p-8 text-center shadow-sm dark:border-emerald-900 dark:bg-slate-900">
            <CheckCircle2 className="mx-auto h-12 w-12 text-emerald-600" />
            <h1 className="mt-4 text-2xl font-bold">Appointment Confirmed</h1>
            <p className="mt-2 text-sm text-slate-500">Reference Code</p>
            <p className="queue-number mt-1 text-3xl font-extrabold text-brand-600">{confirmation.reference_code}</p>
            <div className="mx-auto mt-6 max-w-sm space-y-1 rounded-xl bg-slate-50 p-4 text-left text-sm dark:bg-slate-800">
              <p><strong>Branch:</strong> {confirmation.branch_name}</p>
              <p><strong>Service:</strong> {confirmation.service_name}</p>
              <p><strong>Staff:</strong> {confirmation.staff_name}</p>
              <p><strong>Time:</strong> {new Date(confirmation.start_time).toLocaleString()} ({confirmation.timezone})</p>
            </div>
            <Link
              href={`/appointments/${confirmation.public_token}`}
              className="mt-6 inline-block rounded-lg bg-brand-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-brand-700"
            >
              View Appointment Link
            </Link>
          </div>
        ) : (
          biz && (
            <div className="space-y-6">
              <div>
                <h1 className="text-2xl font-bold text-slate-900 dark:text-white">{biz.name}</h1>
                <p className="mt-1 text-sm text-slate-500">{biz.description || t(locale, "bookNow")}</p>
              </div>

              <div className="space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900">
                <div>
                  <label className="text-sm font-semibold">{t(locale, "selectBranch")}</label>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    {biz.branches.map((b) => (
                      <button
                        key={b.id}
                        type="button"
                        onClick={() => {
                          setBranchId(b.id);
                          setSelectedSlot(null);
                        }}
                        className={`rounded-xl border p-3 text-left text-sm transition ${
                          effectiveBranchId === b.id
                            ? "border-brand-600 bg-brand-50 dark:bg-brand-900/30"
                            : "border-slate-200 hover:border-slate-300 dark:border-slate-700"
                        }`}
                      >
                        <div className="font-semibold">{b.name}</div>
                        <div className="mt-0.5 flex items-center gap-1 text-xs text-slate-500">
                          <MapPin className="h-3 w-3" /> {b.city} &middot; {b.timezone}
                        </div>
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="text-sm font-semibold">{t(locale, "selectService")}</label>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    {biz.services
                      .filter((s) => !s.branch_id || s.branch_id === effectiveBranchId)
                      .map((s) => (
                        <button
                          key={s.id}
                          type="button"
                          onClick={() => {
                            setServiceId(s.id);
                            setSelectedSlot(null);
                          }}
                          className={`rounded-xl border p-3 text-left text-sm transition ${
                            serviceId === s.id
                              ? "border-brand-600 bg-brand-50 dark:bg-brand-900/30"
                              : "border-slate-200 hover:border-slate-300 dark:border-slate-700"
                          }`}
                        >
                          <div className="font-semibold">{locale === "am" && s.name_am ? s.name_am : s.name}</div>
                          <div className="mt-1 flex items-center justify-between text-xs text-slate-500">
                            <span className="flex items-center gap-1"><Clock className="h-3 w-3" /> {s.duration_minutes} min</span>
                            <span className="font-semibold text-slate-700 dark:text-slate-200">
                              {formatCurrency(s.price, s.currency)}
                            </span>
                          </div>
                        </button>
                      ))}
                  </div>
                </div>

                {serviceId && (
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div>
                      <label className="block text-sm font-semibold">{t(locale, "selectStaff")}</label>
                      <select
                        value={staffId}
                        onChange={(e) => {
                          setStaffId(e.target.value);
                          setSelectedSlot(null);
                        }}
                        className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                      >
                        <option value="">{t(locale, "firstAvailable")}</option>
                        {biz.staff
                          .filter((st) => !st.branch_id || st.branch_id === effectiveBranchId)
                          .map((st) => (
                            <option key={st.id} value={st.id}>{st.display_name}</option>
                          ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-sm font-semibold">{t(locale, "selectDate")}</label>
                      <input
                        type="date"
                        value={selectedDate}
                        onChange={(e) => {
                          setSelectedDate(e.target.value);
                          setSelectedSlot(null);
                        }}
                        className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                      />
                    </div>
                  </div>
                )}

                {serviceId && (
                  <div>
                    <label className="text-sm font-semibold">{t(locale, "selectTime")}</label>
                    {slotsLoading ? (
                      <p className="mt-2 text-xs text-slate-500">Checking live availability...</p>
                    ) : (avail?.slots?.length ?? 0) === 0 ? (
                      <p className="mt-2 rounded-lg bg-slate-100 p-3 text-xs text-slate-500 dark:bg-slate-800">
                        No open slots for this date. Try another day.
                      </p>
                    ) : (
                      <div className="mt-2 grid grid-cols-3 gap-2 sm:grid-cols-4">
                        {avail?.slots.map((sl) => (
                          <button
                            key={`${sl.start_time}-${sl.staff_id}`}
                            type="button"
                            onClick={() => setSelectedSlot(sl)}
                            className={`rounded-lg border px-2 py-2 text-center text-xs font-semibold transition ${
                              selectedSlot?.start_time === sl.start_time && selectedSlot?.staff_id === sl.staff_id
                                ? "border-brand-600 bg-brand-600 text-white"
                                : "border-slate-200 hover:border-brand-400 dark:border-slate-700"
                            }`}
                          >
                            <div>{sl.local_start}</div>
                            <div className="truncate text-[10px] font-normal opacity-80">{sl.staff_name}</div>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {selectedSlot && (
                  <form onSubmit={handleConfirm} className="space-y-3 border-t border-slate-200 pt-5 dark:border-slate-800">
                    <h2 className="text-sm font-semibold">{t(locale, "yourDetails")}</h2>
                    {bookingError && (
                      <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                        {bookingError}
                      </div>
                    )}
                    <div className="grid gap-3 sm:grid-cols-2">
                      <input
                        required
                        placeholder={t(locale, "fullName")}
                        value={customerName}
                        onChange={(e) => setCustomerName(e.target.value)}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                      />
                      <input
                        required
                        placeholder={t(locale, "phone")}
                        value={customerPhone}
                        onChange={(e) => setCustomerPhone(e.target.value)}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                      />
                      <input
                        type="email"
                        placeholder={t(locale, "email")}
                        value={customerEmail}
                        onChange={(e) => setCustomerEmail(e.target.value)}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2 dark:border-slate-700 dark:bg-slate-950"
                      />
                      <textarea
                        rows={2}
                        placeholder={t(locale, "notes")}
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2 dark:border-slate-700 dark:bg-slate-950"
                      />
                    </div>
                    <button
                      type="submit"
                      disabled={submitting}
                      className="w-full rounded-xl bg-brand-600 py-3 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
                    >
                      {submitting ? "Booking..." : t(locale, "confirmBooking")}
                    </button>
                  </form>
                )}
              </div>
            </div>
          )
        )}
      </main>
    </div>
  );
}
