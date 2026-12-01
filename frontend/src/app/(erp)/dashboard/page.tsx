"use client";

import { Suspense } from "react";
import { Overview } from "@/components/dashboard/Overview";
import { PageLoader } from "@/components/ui/PageLoader";

/** Overview: the business owner's dashboard, for all branches or the branch picked in the workspace (see Overview). */
export default function DashboardPage() {
  return <Suspense fallback={<PageLoader variant="page" />}><Overview /></Suspense>;
}
