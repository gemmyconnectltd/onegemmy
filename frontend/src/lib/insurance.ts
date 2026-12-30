"use client";

import { useMyEntitlements } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth";

/** Insurance shows only where the business has Pharmacy switched on and this person may open it. */
export function useInsuranceOn(): boolean {
  const { hasModuleAccess } = useAuth();
  const { data } = useMyEntitlements();
  return data?.features?.pharmacy === true && hasModuleAccess("pharmacy");
}

export const INSURANCE_TYPES: [string, string][] = [["public", "Public / government"], ["private", "Private"], ["employer", "Employer-sponsored"], ["community", "Community"], ["other", "Other"]];
export const RELATIONSHIPS: [string, string][] = [["self", "The member"], ["spouse", "Husband or wife"], ["child", "Child"], ["parent", "Parent"], ["other", "Other dependant"]];
