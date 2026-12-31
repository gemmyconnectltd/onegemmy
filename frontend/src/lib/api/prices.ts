import { request, downloadFile, qs } from "./client";
import { FILE_TIMEOUT_MS } from "./errors";
import type { SingleResponse } from "./types";
import type { PriceOrigin } from "@/lib/pricing";

/** One price as Inventory > Price lists shows it: what the till charges in the chosen branch, where it comes from, and the
 *  price set at this level itself (`own`; null = it follows the default or is derived). */
export type PriceCell = { amount: number | null; source: PriceOrigin | null; own: number | null; min: number | null };

export type ApiPriceLine = {
  product_id: string; sku: string | null; name: string; base_unit: string;
  packaging_id: string | null; unit_name: string; units_per_package: number;
  retail: PriceCell; wholesale: PriceCell;
};

export type ApiPriceList = {
  items: ApiPriceLine[]; total: number; page: number; page_size: number;
  summary: { currency: string; branch_pricing: boolean; editable: boolean; branches: { id: string; name: string; editable: boolean }[] };
};

/** One product's prices: columns are the default, then each branch; each line (base unit, each package) has a cell per column. */
export type ApiProductPrices = {
  currency: string; branch_pricing: boolean;
  columns: { id: string | null; name: string; editable: boolean }[];
  /** False with a package size: wholesale is priced on the packages only, never per base unit. */
  loose_wholesale?: boolean;
  lines: { packaging_id: string | null; unit_name: string; units_per_package: number; base_unit: string;
    cells: Record<string, { retail: PriceCell; wholesale: PriceCell }> }[];
};

export type PriceChangeInput = {
  product_id: string; packaging_id: string | null; branch_id: string | null; mode: "retail" | "wholesale";
  amount: number | null; wholesale_min_qty?: number | null;
};

export type PriceImportResult = { lines: number; valid: number; saved: number; errors: { line: number; error: string }[] };

const BASE = "/tenants/inventory/prices";

export const pricesApi = {
  list: (page: number, pageSize: number, branchId: string | null, search?: string) =>
    request<SingleResponse<ApiPriceList>>(`${BASE}${qs({ page, page_size: pageSize, branch_id: branchId ?? undefined, search })}`),
  product: (productId: string) => request<SingleResponse<ApiProductPrices>>(`/tenants/inventory/products/${productId}/prices`),
  save: (changes: PriceChangeInput[]) =>
    request<SingleResponse<{ saved: number }>>(BASE, { method: "PUT", body: JSON.stringify({ changes }) }),
  openingStock: (productId: string, entries: { branch_id: string; packaging_id: string | null; quantity: number; batches?: import("@/lib/batches").BatchInput[] }[]) =>
    request<SingleResponse<unknown>>(`/tenants/inventory/products/${productId}/opening-stock`, { method: "POST", body: JSON.stringify({ entries }) }),
  exportCsv: () => downloadFile(`${BASE}/export`, "prices.csv"),
  importCsv: (file: File, apply: boolean) => {
    const form = new FormData();
    form.append("file", file);
    return request<SingleResponse<PriceImportResult>>(`${BASE}/import${qs({ apply: apply ? "true" : "false" })}`, { method: "POST", body: form }, FILE_TIMEOUT_MS);
  },
};
