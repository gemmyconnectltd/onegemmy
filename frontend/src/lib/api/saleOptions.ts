"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "./client";
import type { SingleResponse } from "./types";

/** Manufacturing sale options (backend app/modules/manufacturing/service/sale_options.py): one product sold as a Refill or with a
 *  New container, each with its own price and the packaging taken at the sale. Manufacturing businesses only. */
const BASE = "/tenants/manufacturing";
const enc = encodeURIComponent;

export type SaleOptionKind = "refill" | "exchange" | "new_container";
/** Refill and Exchange sell the contents only (water, cap, seal, label): the full product never leaves stock and its cost never counts. */
export const CONTENTS_KINDS: SaleOptionKind[] = ["refill", "exchange"];
export interface SaleOptionMaterial { id: string; material_id: string; name: string; sku: string | null; item_type: string | null; quantity: number; unit_cost: number; cost: number; on_hand: number;
  /** Saved earlier as "comes back" (an empty bottle on a material line): no longer used, remove it. */
  comes_back?: boolean }
export interface SaleOption {
  id: string; product_id: string; name: string; kind: SaleOptionKind; kind_label: string; price: number; sort_order: number; is_active: boolean;
  materials: SaleOptionMaterial[]; materials_cost: number; product_cost: number; cost: number; margin: number; margin_pct: number | null;
  /** average: the stock on hand's average cost; made_at_sale: its recipe at today's cost. estimated: the average blends older stock. */
  cost_basis: "average" | "made_at_sale" | "contents"; cost_estimated: boolean; contents_only: boolean; cost_note: string; recipe_unit_cost: number | null;
  materials_available: number | null; limiting_material: string | null;
}
export interface ProductSaleOptions {
  product_id: string; product_name: string; items: SaleOption[]; outcome?: "deleted" | "archived";
  cost: { unit_cost: number; basis: string; estimated: boolean; note: string; recipe_unit_cost: number | null };
}
export interface SaleOptionInput { name: string; kind: SaleOptionKind; price: number; is_active?: boolean; materials: { material_id: string; quantity: number }[] }
export interface TillSaleOption { id: string; name: string; kind: SaleOptionKind; kind_label: string; price: number; cost: number; materials_available: number | null; limiting_material: string | null }
export interface TillSaleOptions { product_id: string; product_name: string; options: TillSaleOption[] }

export const saleOptionsApi = {
  list: (productId: string) => request<SingleResponse<ProductSaleOptions>>(`${BASE}/products/${enc(productId)}/sale-options`),
  create: (productId: string, data: SaleOptionInput) =>
    request<SingleResponse<ProductSaleOptions>>(`${BASE}/products/${enc(productId)}/sale-options`, { method: "POST", body: JSON.stringify(data) }),
  update: (id: string, data: Partial<SaleOptionInput>) =>
    request<SingleResponse<ProductSaleOptions>>(`${BASE}/sale-options/${enc(id)}`, { method: "PATCH", body: JSON.stringify(data) }),
  remove: (id: string) => request<SingleResponse<ProductSaleOptions>>(`${BASE}/sale-options/${enc(id)}`, { method: "DELETE" }),
  till: () => request<SingleResponse<TillSaleOptions[]>>(`${BASE}/sale-options/till`),
  shortSales: () => request<SingleResponse<ShortSales>>(`${BASE}/sale-options/short-sales`),
};

/** The short-stock report: refills and exchanges sold while a material showed short (allowed in Manufacturing › Settings), and materials
 *  now below zero. */
export interface ShortSales {
  lines: { order_id: string; order_number: string; ordered_at: string | null; status: string; product_name: string; option_name: string | null;
    quantity: number; short: { name: string; needed: number; on_hand: number; short_by: number }[] }[];
  negative_stock: { product_id: string; name: string; sku: string | null; stock: number }[];
}

export function useShortSales(enabled = true) {
  return useQuery({ queryKey: ["manufacturing", "sale-options", "short-sales"], queryFn: () => saleOptionsApi.shortSales().then((r) => r.data), enabled });
}

const KEY = ["manufacturing", "sale-options"] as const;

export function useProductSaleOptions(productId: string | null | undefined, enabled = true) {
  return useQuery({ queryKey: [...KEY, productId], queryFn: () => saleOptionsApi.list(productId!).then((r) => r.data), enabled: !!productId && enabled });
}

/** The till: every product with active sale options, with their prices (empty for a business without Manufacturing). */
export function useTillSaleOptions(enabled: boolean) {
  return useQuery({ queryKey: [...KEY, "till"], queryFn: () => saleOptionsApi.till().then((r) => r.data), enabled, staleTime: 60_000 });
}

export function useSaleOptionMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (a: { productId: string; id?: string; data?: Partial<SaleOptionInput>; remove?: boolean }) => {
      if (a.remove) return (await saleOptionsApi.remove(a.id!)).data;
      if (a.id) return (await saleOptionsApi.update(a.id, a.data ?? {})).data;
      return (await saleOptionsApi.create(a.productId, a.data as SaleOptionInput)).data;
    },
    onSuccess: () => { void qc.invalidateQueries({ queryKey: KEY }); },
  });
}
