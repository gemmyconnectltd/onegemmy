"use client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

/** Pesaa Shop, the business's online store (backend app/modules/shop/merchant.py). Pesaa switches it on per business; the
 *  business sets it up here: shop details, delivery and pickup, and which products sell online or are featured. */
export interface ShopSettings {
  opened_by_pesaa: boolean; slug: string;
  is_visible: boolean; description: string | null; banner_title: string | null; banner_text: string | null;
  contact_phone: string | null; contact_email: string | null; contact_address: string | null;
  delivery_enabled: boolean; delivery_fee: number; delivery_note: string | null;
  pickup_enabled: boolean; pickup_branch_id: string | null; pickup_note: string | null; policies: string | null;
  branches: { id: string; name: string }[];
  defaults: { phone: string | null; email: string | null; address: string | null };
}
export type ShopSettingsInput = Partial<Omit<ShopSettings, "opened_by_pesaa" | "slug" | "branches" | "defaults">>;
export interface ShopProduct { id: string; name: string; sku: string | null; image_url: string | null; price: number; category: string | null; sell_online: boolean; featured_online: boolean }
export type ShopProductFilter = "online" | "hidden" | "featured" | "";

const KEY = ["shop-settings"] as const;
const PRODUCTS = ["shop-products"] as const;

export const shopApi = {
  settings: () => request<SingleResponse<ShopSettings>>("/shop/settings"),
  save: (data: ShopSettingsInput) => request<SingleResponse<ShopSettings>>("/shop/settings", { method: "PUT", body: JSON.stringify(data) }),
  products: (q: string, only: ShopProductFilter, page: number, perPage: number) => {
    const params = new URLSearchParams({ page: String(page), per_page: String(perPage) });
    if (q) params.set("q", q);
    if (only) params.set("only", only);
    return request<PaginatedResponse<ShopProduct>>(`/shop/products?${params}`);
  },
  setProducts: (body: { product_ids: string[]; sell_online?: boolean; featured_online?: boolean }) =>
    request<SingleResponse<{ changed: number }>>("/shop/products", { method: "PATCH", body: JSON.stringify(body) }),
};

/** Where customers find the shop: NEXT_PUBLIC_SHOP_URL with {slug}, e.g. https://{slug}.shop.pesaa.io or http://localhost:3004/{slug}. */
export function shopUrl(slug: string): string {
  return (process.env.NEXT_PUBLIC_SHOP_URL || "https://{slug}.shop.pesaa.io").replace("{slug}", encodeURIComponent(slug));
}

export const useShopSettings = () => useQuery({ queryKey: KEY, queryFn: shopApi.settings, select: (r) => r.data });
export function useSaveShopSettings() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: shopApi.save, onSuccess: (r) => qc.setQueryData(KEY, r) });
}
export const useShopProducts = (q: string, only: ShopProductFilter, page: number, perPage: number, enabled = true) =>
  useQuery({ queryKey: [...PRODUCTS, q, only, page, perPage], queryFn: () => shopApi.products(q, only, page, perPage), select: (r) => r.data,
    placeholderData: keepPreviousData, enabled });
export function useSetShopProducts() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: shopApi.setProducts, onSuccess: () => qc.invalidateQueries({ queryKey: PRODUCTS }) });
}
