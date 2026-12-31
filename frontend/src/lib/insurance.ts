"use client";

import { useMyEntitlements } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth";

/** Insurance shows only where the business has it switched on and this person may open it. */
export function useInsuranceOn(): boolean {
  const { hasModuleAccess } = useAuth();
  const { data } = useMyEntitlements();
  return data?.features?.insurance === true && hasModuleAccess("insurance");
}
