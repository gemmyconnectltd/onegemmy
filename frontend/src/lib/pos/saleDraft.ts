import type { HeldOrder } from "@/components/pos/types";
import { HELD_FOR_MS } from "./heldSales";

/** The sale being rung up, kept in this browser tab so a refresh or a look at another page doesn't lose it. The cash typed is not kept:
 *  it is counted again. */
export type SaleDraft = Pick<HeldOrder, "cart" | "channel" | "customerId" | "customerName" | "insuranceCardId" | "notes" | "payment" | "dueDate" | "discountContext"> & {
  savedAt: number; branchId: string | null; saleAt: string | null; backdateReason: string; salespersonId: string; empties: string; deposit: string;
  /** The reference the sale was sent with: if it was saved just before the refresh, the server recognises it and never sells it twice. */
  reference: string;
};

export const draftKey = (tenantId: string | null | undefined, userId: string | null | undefined) => (tenantId && userId ? `pesaa.pos.sale:${tenantId}:${userId}` : null);

export function readDraft(key: string | null, branchId: string | null, now = Date.now()): SaleDraft | null {
  if (!key) return null;
  try {
    const d = JSON.parse(sessionStorage.getItem(key) ?? "null") as SaleDraft | null;
    // Another branch has its own prices and stock.
    return d && Array.isArray(d.cart) && typeof d.savedAt === "number" && now - d.savedAt < HELD_FOR_MS && d.branchId === branchId ? d : null;
  } catch {
    return null;
  }
}

export function writeDraft(key: string | null, draft: SaleDraft | null): void {
  if (!key) return;
  try {
    if (draft && (draft.cart.length || draft.customerId)) sessionStorage.setItem(key, JSON.stringify(draft));
    else sessionStorage.removeItem(key);
  } catch { /* storage blocked or full: the sale goes on as before */ }
}
