"use client";
import { useAuth } from "@/lib/auth";

/** The permission that shows cost prices. The server removes costs from its answers for everyone else (see
 *  backend app/core/cost_visibility.py); screens use this to hide the empty cost fields, columns and margins. */
export const COST_PERMISSION = "cost_prices:read";

/** Same rule as the server: business owners, administrators and roles granted "See cost prices". */
export function canSeeCost(user: { isSuperuser?: boolean; role?: string | null; permissions?: string[] } | null | undefined): boolean {
  if (!user) return false;
  if (user.isSuperuser) return true;
  const role = (user.role ?? "").toLowerCase();
  if (role === "admin" || role === "owner") return true;
  return (user.permissions ?? []).includes(COST_PERMISSION);
}

export function useCanSeeCost(): boolean {
  return canSeeCost(useAuth().user);
}

/** A figure worked out from costs (stock value at cost): "—" when the server left it out for this person. */
export const atCost = (value: number | null | undefined, money: (n: number) => string): string => (value == null ? "—" : money(value));
