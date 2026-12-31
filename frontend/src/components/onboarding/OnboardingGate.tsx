"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useBillingOverview } from "@/lib/api/hooks";

/** Sends the owner of a business that has never chosen a plan to onboarding. Rendered only for people with billing:read,
 *  so staff of such a business keep working (the backend still decides what a business without a plan may change). */
export function OnboardingGate() {
  const router = useRouter();
  const overview = useBillingOverview();
  const required = overview.data?.onboarding_required;
  useEffect(() => { if (required) router.replace("/onboarding"); }, [required, router]);
  return null;
}
