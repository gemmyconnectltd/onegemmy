import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { tillManagementEnabled } from "@/lib/features";

/** Till Management is behind NEXT_PUBLIC_FEATURE_TILL_MANAGEMENT: off, this page redirects on the server to Undeposited Funds. */
export default function TillOnly({ children }: { children: ReactNode }) {
  if (!tillManagementEnabled) redirect("/cash-management/undeposited");
  return children;
}
