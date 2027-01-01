import { beforeEach, describe, expect, it, vi } from "vitest";
import type { HeldOrder } from "@/components/pos/types";
import { matchesCustomer } from "./customerSearch";
import { HELD_FOR_MS, heldKey, readHeld, writeHeld } from "./heldSales";
import { batchesForCart } from "./cartBatches";
import { draftKey, readDraft, writeDraft, type SaleDraft } from "./saleDraft";
import { cardForSale } from "./insuranceCard";

describe("the customer's insurance", () => {
  const good = { id: "a", unusable_reason: null }, late = { id: "b", unusable_reason: "expired" }, other = { id: "c", unusable_reason: null };
  it("is used by itself only when one card can be used", () => {
    expect(cardForSale(undefined, undefined)).toBeNull();
    expect(cardForSale(undefined, [])).toBeNull();
    expect(cardForSale(undefined, [good])).toBe("a");
    expect(cardForSale(undefined, [late])).toBeNull();
    expect(cardForSale(undefined, [late, good])).toBe("a");
    expect(cardForSale(undefined, [good, other])).toBeNull();
  });
  it("keeps what the cashier chose", () => {
    expect(cardForSale(null, [good])).toBeNull();
    expect(cardForSale("c", [good, other])).toBe("c");
  });
});

describe("finding a customer", () => {
  const aline = { name: "Aline Uwase", email: "aline@example.com", phone: "0788 123 456" }, eric = { name: "Eric", email: null, phone: "+250788123456" };
  it("finds a phone however it is written", () => {
    for (const q of ["0788123456", "0788 123 456", "788-123", "123456"]) { expect(matchesCustomer(aline, q)).toBe(true); expect(matchesCustomer(eric, q)).toBe(true); }
    expect(matchesCustomer(aline, "0789")).toBe(false);
  });
  it("finds a name or email, and shows everyone before anything is typed", () => {
    expect(matchesCustomer(aline, "uwa")).toBe(true);
    expect(matchesCustomer(aline, "ALINE@")).toBe(true);
    expect(matchesCustomer(aline, " ")).toBe(true);
    expect(matchesCustomer(aline, "Ward 1")).toBe(false);
    expect(matchesCustomer({ name: "Walk", phone: null }, "0")).toBe(false);
  });
});

describe("held sales", () => {
  const store = new Map<string, string>();
  beforeEach(() => {
    store.clear();
    vi.stubGlobal("localStorage", { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v), removeItem: (k: string) => store.delete(k) });
  });
  const held = (id: string, heldAt: number) => ({ id, heldAt, cart: [], label: id, time: "", customerName: "", notes: "" }) as HeldOrder;
  it("come back for the same person in the same branch only", () => {
    const key = heldKey("t", "u", "b");
    writeHeld(key, [held("H-1", 1000)]);
    expect(readHeld(key, 2000)?.map((h) => h.id)).toEqual(["H-1"]);
    for (const elsewhere of [heldKey("t", "other", "b"), heldKey("t", "u", null), heldKey("t2", "u", "b")]) expect(readHeld(elsewhere, 2000)).toEqual([]);
    expect(heldKey(null, "u", "b")).toBeNull();
    writeHeld(key, []);
    expect(store.size).toBe(0);
  });
  it("go after a day, and damaged data is ignored", () => {
    const key = heldKey("t", "u", null)!;
    writeHeld(key, [held("new", 5000), held("old", 0)]);
    expect(readHeld(key, HELD_FOR_MS)?.map((h) => h.id)).toEqual(["new"]);
    store.set(key, "{not json");
    expect(readHeld(key)).toBeNull();
    store.set(key, '[null,{"id":"x"}]');
    expect(readHeld(key)).toEqual([]);
  });
});

describe("the sale in progress", () => {
  const store = new Map<string, string>();
  beforeEach(() => {
    store.clear();
    vi.stubGlobal("sessionStorage", { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v), removeItem: (k: string) => store.delete(k) });
  });
  const draft = (over: Partial<SaleDraft>) => ({ cart: [{ id: "p" }], savedAt: 0, branchId: "b", customerName: "", reference: "R-1", ...over }) as SaleDraft;
  it("comes back in the same branch with its reference, for a day", () => {
    const key = draftKey("t", "u");
    writeDraft(key, draft({}));
    expect(readDraft(key, "b", 1000)?.reference).toBe("R-1");
    expect(readDraft(key, "other", 1000)).toBeNull();
    expect(readDraft(key, "b", HELD_FOR_MS)).toBeNull();
    expect(readDraft(draftKey("t", "someone"), "b", 1000)).toBeNull();
  });
  it("is forgotten once there is nothing in it, and damaged data is ignored", () => {
    const key = draftKey("t", "u")!;
    writeDraft(key, draft({}));
    writeDraft(key, draft({ cart: [] }));
    expect(store.size).toBe(0);
    store.set(key, "{broken");
    expect(readDraft(key, "b")).toBeNull();
  });
  it("keeps the difference between no choice and No insurance", () => {
    const key = draftKey("t", "u");
    writeDraft(key, draft({ insuranceCardId: null }));
    expect(readDraft(key, "b", 1)?.insuranceCardId).toBeNull();
    writeDraft(key, draft({ insuranceCardId: undefined }));
    expect(readDraft(key, "b", 1)?.insuranceCardId).toBeUndefined();
  });
});

describe("the batch to take", () => {
  const lot = (batch_number: string, remaining: number, variant_id: string | null = null) => ({ product_id: "p", variant_id, batch_number, remaining, expiry_date: "2027-01-20", days_left: 20 });
  const names = (cart: Parameters<typeof batchesForCart>[0], lots: Parameters<typeof batchesForCart>[1]) => batchesForCart(cart, lots).map((l) => l.map((b) => [b.number, b.take]));
  it("is the one that expires first, then the next, shared by the lines of one medicine", () => {
    const lots = [lot("B", 5), lot("A", 10)];
    expect(names([{ product_id: "p", qty: 3 }], lots)).toEqual([[["B", 3]]]);
    expect(names([{ product_id: "p", qty: 7 }], lots)).toEqual([[["B", 5], ["A", 2]]]);
    expect(names([{ product_id: "p", qty: 4 }, { product_id: "p", qty: 1, units_per_package: 6 }], lots)).toEqual([[["B", 4]], [["B", 1], ["A", 5]]]);
  });
  it("ignores other products and variants, and names nothing where there is no batch", () => {
    expect(names([{ product_id: "x", qty: 1 }, { product_id: "p", variant_id: "v", qty: 1 }, { qty: 1 }], [lot("B", 5)])).toEqual([[], [], []]);
    expect(names([{ product_id: "p", qty: 9 }], [lot("B", 5)])).toEqual([[["B", 5]]]);
  });
});

describe("a replaced insurance card", () => {
  it("gives way to the customer's new card, also when the cashier had chosen it", () => {
    const cards = [{ id: "new", unusable_reason: null, replaced_at: null }, { id: "old", unusable_reason: "replaced", replaced_at: "2027-01-02T08:00:00Z" }];
    expect(cardForSale("old", cards)).toBe("new");
    expect(cardForSale(null, cards)).toBeNull();
    expect(cardForSale(undefined, cards)).toBe("new");
  });
});
