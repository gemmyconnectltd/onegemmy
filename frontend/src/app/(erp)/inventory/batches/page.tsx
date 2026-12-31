"use client";

import { Suspense } from "react";
import { BatchManagement } from "@/components/inventory/BatchManagement";
import { PageLoader } from "@/components/ui/PageLoader";

/** A pharmacy's Batch management. Other businesses are taken to their batches under Stock (`instead` in lib/navigation.ts). */
export default function BatchesPage() {
  return <Suspense fallback={<PageLoader variant="page" />}><BatchManagement /></Suspense>;
}
