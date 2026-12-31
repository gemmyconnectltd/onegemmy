"use client";

import { Suspense } from "react";
import { ExpiryManagement } from "@/components/inventory/ExpiryManagement";
import { PageLoader } from "@/components/ui/PageLoader";

/** Pharmacies only: the menu entry's feature keeps every other business out (see ModuleAvailabilityGuard). */
export default function ExpiryPage() {
  return <Suspense fallback={<PageLoader variant="page" />}><ExpiryManagement /></Suspense>;
}
