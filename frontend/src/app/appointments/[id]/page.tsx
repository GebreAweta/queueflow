"use client";

import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiRequest } from "@/lib/api";
import { formatLocalDateTime } from "@/lib/utils";
import { PublicHeader } from "@/components/public-nav";

interface PublicAppointment {
  reference_code: string;
  status: string;
  business_name: string;
  branch_name: string;
  service_name: string;
  staff_name: string;
  start_time: string;
  duration_minutes: number;
  timezone: string;
}

export default function AppointmentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const [cancelErr, setCancelErr] = useState<string | null>(null);

  const { data, isLoading, error } = useQuery<PublicAppointment>({
    queryKey: ["public-appointment", id],
    queryFn: () => apiRequest<PublicAppointment>(`/public/appointments/${id}`),
  });

  const cancelMut = useMutation({
    mutationFn: () =>
      apiRequest(`/public/appointments/${id}/cancel`, {
        method: "POST",
        body: JSON.stringify({ reason: "Cancelled by customer" }),
      }),
    onSuccess: () => {
      setCancelErr(null);
      qc.invalidateQueries({ queryKey: ["public-appointment", id] });
    },
    onError: (e: Error) => setCancelErr(e.message),
  });

  const canCancel = data && ["REQUESTED", "CONFIRMED"].includes(data.status);

  return (
    <div className="flex min-h-screen flex-col">
      <PublicHeader />
      <main className="mx-auto w-full max-w-lg flex-1 px-4 py-12">
        {isLoading && <p className="text-center text-sm text-slate-500">Loading appointment...</p>}
        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-center text-sm text-red-700">
            Appointment not found or link expired.
          </div>
        )}
        {data && (
          <div className="rounded-2xl border border-slate-200 bg-white p-8 shadow-sm dark:border-slate-800 dark:bg-slate-900">
            <span className="rounded-full bg-brand-50 px-3 py-1 text-xs font-semibold text-brand-700 dark:bg-brand-900/40 dark:text-brand-300">
              {data.status}
            </span>
            <h1 className="queue-number mt-3 text-3xl font-extrabold">{data.reference_code}</h1>
            <p className="text-sm text-slate-500">{data.business_name}</p>
            <dl className="mt-6 space-y-2 border-t border-slate-200 pt-4 text-sm dark:border-slate-800">
              <div className="flex justify-between"><dt className="text-slate-500">Branch</dt><dd className="font-medium">{data.branch_name}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Service</dt><dd className="font-medium">{data.service_name}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Provider</dt><dd className="font-medium">{data.staff_name}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Time</dt><dd className="font-medium">{formatLocalDateTime(data.start_time, data.timezone)}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Duration</dt><dd className="font-medium">{data.duration_minutes} min</dd></div>
            </dl>
            {cancelErr && <p className="mt-4 text-xs text-red-600">{cancelErr}</p>}
            {canCancel && (
              <button
                type="button"
                disabled={cancelMut.isPending}
                onClick={() => cancelMut.mutate()}
                className="mt-6 w-full rounded-lg border border-red-300 py-2 text-sm font-semibold text-red-600 hover:bg-red-50 disabled:opacity-60 dark:border-red-800 dark:hover:bg-red-950/30"
              >
                {cancelMut.isPending ? "Cancelling..." : "Cancel Appointment"}
              </button>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
