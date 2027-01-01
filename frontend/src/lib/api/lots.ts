"use client";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { downloadFile, qs, request } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

/** A pharmacy's medicine batches: Batch management and Expiry management (backend app/modules/inventory/routes/lots.py). */
const BASE = "/tenants/inventory/lots";
const enc = encodeURIComponent;

export type LotState = "active" | "near" | "expired" | "quarantined" | "finished";
export type HoldReason = "expired" | "damaged" | "recalled" | "other";
export type DisposalMethod = "destroyed" | "returned" | "handed_over" | "other";
export type LotWindow = "30" | "60" | "90" | "soon" | "expired" | "watch";
export type LotStatus = "in_stock" | "active" | "near" | "expired" | "quarantined" | "disposal" | "finished" | "all";

export interface Lot {
  id: string; product_id: string; variant_id: string | null; product_name: string; unit: string | null; batch_number: string;
  supplier_id: string | null; supplier_name: string | null; branch_id: string | null; branch_name: string | null; received_at: string | null;
  manufactured_date: string | null; expiry_date: string | null; days_left: number | null; quantity: number; remaining: number; on_hold: number; disposed: number;
  /** Null for people who may not see cost prices. */
  unit_cost: number | null; cost_value: number | null;
  state: LotState; hold_reason: HoldReason | null; hold_reason_label: string | null;
  disposal_requested_at: string | null; disposal_requested_by: string | null; disposal_method: DisposalMethod | null; disposal_method_label: string | null; disposal_note: string | null;
}
export interface LotMovement { id: string; kind: string; label: string; change: number; left: number; reason: string | null; by: string | null; at: string }
export interface LotDetail extends Lot {
  purchase_order_id: string | null; purchase_reference: string | null; received_note: string | null; notes: string | null; can_approve: boolean;
  movements: LotMovement[]; other_branches: Lot[];
}
export interface LotFigure { batches: number; cost_value: number | null }
export type LotSummary = Record<"active" | "near" | "within_30" | "within_60" | "within_90" | "expired" | "quarantined" | "past" | "hold_expired" | "hold_damaged" | "disposal", LotFigure> & { medicines: number };
export interface ProductLots {
  tracked: boolean; on_hand: number; sellable: number; expired: number; quarantined: number; no_batch: number; nearest_expiry: string | null; nearest_days: number | null;
  /** Null where this person has no access to sales, purchases or costs. */
  last_30: { sold: number | null; received: number | null; daily: number | null; days_of_stock: number | null;
    last_purchase: { order_id: string; reference: string; supplier: string | null; on: string; unit_cost: number | null; currency: string | null } | null;
    /** The last purchase price against the purchase before it. */
    price_change: { percent: number; since: string } | null };
}
/** A batch the till may sell, in the order a sale takes them. */
export interface TillLot { product_id: string; variant_id: string | null; batch_number: string; expiry_date: string | null; days_left: number | null; remaining: number }
export interface LotFilters { search?: string; product_id?: string; supplier_id?: string; window?: LotWindow; status?: LotStatus; sort?: "expiry" | "received" }

const post = (id: string, action: string, body: object) => request<SingleResponse<LotDetail>>(`${BASE}/${enc(id)}/${action}`, { method: "POST", body: JSON.stringify(body) }).then((r) => r.data);

export const lotsApi = {
  list: (page: number, pageSize: number, f: LotFilters = {}) => request<PaginatedResponse<Lot>>(`${BASE}${qs({ page, page_size: pageSize, ...f })}`),
  summary: () => request<SingleResponse<LotSummary>>(`${BASE}/summary`),
  suppliers: () => request<SingleResponse<{ id: string; name: string }[]>>(`${BASE}/suppliers`),
  product: (id: string) => request<SingleResponse<ProductLots>>(`${BASE}/product/${enc(id)}`),
  till: (ids: string[]) => request<SingleResponse<TillLot[]>>(`${BASE}/till?${ids.map((id) => `product_id=${enc(id)}`).join("&")}`),
  get: (id: string) => request<SingleResponse<LotDetail>>(`${BASE}/${enc(id)}`),
  report: (window: LotWindow) => downloadFile(`${BASE}/expiry-report${qs({ window })}`, "expiry-report.pdf"),
  quarantine: (id: string, body: { reason: HoldReason; quantity: string | null; note: string | null }) => post(id, "quarantine", body),
  release: (id: string, note: string) => post(id, "release", { note }),
  dispose: (id: string, body: { method: DisposalMethod; note: string }) => post(id, "disposal", body),
  approve: (id: string) => post(id, "disposal/approve", {}),
  refuse: (id: string, note: string) => post(id, "disposal/refuse", { note }),
};

// Under ["inventory"], so every stock change refreshes them too (useInventoryRefresh).
const KEY = ["inventory", "lots"] as const;
export const useLots = (page: number, pageSize: number, f: LotFilters, enabled = true) =>
  useQuery({ queryKey: [...KEY, "list", page, pageSize, f], queryFn: () => lotsApi.list(page, pageSize, f).then((r) => r.data), placeholderData: keepPreviousData, enabled });
export const useLotSummary = (enabled = true) => useQuery({ queryKey: [...KEY, "summary"], queryFn: () => lotsApi.summary().then((r) => r.data), enabled });
export const useLotSuppliers = () => useQuery({ queryKey: [...KEY, "suppliers"], queryFn: () => lotsApi.suppliers().then((r) => r.data) });
export const useProductLots = (id: string, enabled = true) => useQuery({ queryKey: [...KEY, "product", id], queryFn: () => lotsApi.product(id).then((r) => r.data), enabled });
export const useLot = (id: string | null) => useQuery({ queryKey: [...KEY, "one", id], queryFn: () => lotsApi.get(id!).then((r) => r.data), enabled: !!id });
/** The batches of the medicines in the cart. Never an earlier sale's figures for long: read again each time the cart's products change. */
export const useTillLots = (productIds: string[], enabled: boolean) => {
  const ids = [...new Set(productIds)].sort().slice(0, 100);
  return useQuery({ queryKey: [...KEY, "till", ids], queryFn: () => lotsApi.till(ids).then((r) => r.data), enabled: enabled && ids.length > 0, staleTime: 0, gcTime: 0, placeholderData: keepPreviousData });
};
