"use client";
import { useAuth } from "@/lib/auth";

/** The permission that shows cost prices. The server removes costs from its answers for everyone else (see
 *  backend app/core/cost_visibility.py); screens use this to hide the empty cost fields, columns and margins. */
export const COST_PERMISSION = "cost_prices:read";
/** Entering or changing a purchase price: its own grant, separate from seeing it (the server refuses a cost from anyone else). */
export const COST_CHANGE_PERMISSION = "cost_prices:update";

/** Same rule as the server: business owners, administrators and roles granted "See cost prices". */
type Person = { isSuperuser?: boolean; role?: string | null; permissions?: string[] } | null | undefined;

function allowed(user: Person, permission: string): boolean {
  if (!user) return false;
  if (user.isSuperuser) return true;
  const role = (user.role ?? "").toLowerCase();
  if (role === "admin" || role === "owner") return true;
  return (user.permissions ?? []).includes(permission);
}

export const canSeeCost = (user: Person): boolean => allowed(user, COST_PERMISSION);
export const canChangeCost = (user: Person): boolean => allowed(user, COST_CHANGE_PERMISSION);

export function useCanSeeCost(): boolean {
  return canSeeCost(useAuth().user);
}

/** Purchase-price boxes are shown only to people who may change costs ("Change cost prices"). */
export function useCanChangeCost(): boolean {
  return canChangeCost(useAuth().user);
}

/** A figure worked out from costs (stock value at cost): "—" when the server left it out for this person. */
export const atCost = (value: number | null | undefined, money: (n: number) => string): string => (value == null ? "—" : money(value));
