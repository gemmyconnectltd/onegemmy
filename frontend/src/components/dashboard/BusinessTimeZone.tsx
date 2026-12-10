"use client";
import { useEffect } from "react";
import { useCurrentTenant } from "@/lib/api/hooks";
import { setBusinessTimeZone } from "@/lib/date";

/** Makes every date and time on screen read in the business's time zone (Tenant.timezone), whatever the device is set to. */
export function BusinessTimeZone() {
  const tz = useCurrentTenant().data?.timezone;
  useEffect(() => setBusinessTimeZone(tz), [tz]);
  return null;
}
