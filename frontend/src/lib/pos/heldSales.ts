import type { HeldOrder } from "@/components/pos/types";

/** Held sales stay on this computer, so a refresh or a closed browser doesn't lose them. Each person sees only what they held, in the
 *  branch they held it in. After a day they go: prices and stock have moved on. */
export const HELD_FOR_MS = 24 * 60 * 60 * 1000;

export const heldKey = (tenantId: string | null | undefined, userId: string | null | undefined, branchId: string | null) =>
  tenantId && userId ? `pesaa.pos.held:${tenantId}:${userId}:${branchId ?? "all"}` : null;

/** What is held, newest first; null when this browser can't say (storage blocked, or unreadable data). */
export function readHeld(key: string | null, now = Date.now()): HeldOrder[] | null {
  if (!key) return null;
  try {
    const found: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
    if (!Array.isArray(found)) return null;
    return (found as HeldOrder[]).filter((h) => h && typeof h.id === "string" && Array.isArray(h.cart) && typeof h.heldAt === "number" && now - h.heldAt < HELD_FOR_MS);
  } catch {
    return null;
  }
}

export function writeHeld(key: string | null, orders: HeldOrder[]): void {
  if (!key) return;
  try {
    if (orders.length) localStorage.setItem(key, JSON.stringify(orders));
    else localStorage.removeItem(key);
  } catch { /* storage blocked or full: they stay held until the page closes */ }
}
