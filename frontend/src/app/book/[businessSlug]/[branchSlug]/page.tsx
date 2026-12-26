"use client";

import { useParams } from "next/navigation";
import { BookingFlow } from "@/components/booking-flow";

export default function BranchBookingPage() {
  const params = useParams<{ branchSlug: string }>();
  return <BookingFlow presetBranchSlug={params.branchSlug} />;
}
