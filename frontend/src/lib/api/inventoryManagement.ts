"use client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { qs, request } from "./client";
import type { ApiPackage } from "./inventory";
import type { PaginatedResponse, SingleResponse } from "./types";

/** Inventory Management: packaging, stock adjustments and inventory reports (backend app/modules/inventory). */
const BASE = "/tenants/inventory";

export interface Package extends ApiPackage { unit_name: string | null; is_active: boolean; sort_order: number; used_on: number; locked: boolean }
export interface ProductPackaging {
  product_id: string; product_name: string; base_unit: string | null; base_unit_id: string | null; price: number; cost: number;
  wholesale_price: number | null; stock: number; stock_display: string; packages: Package[];
}
export interface PackagingRow {
  product_id: string; name: string; sku: string | null; image_url: string | null; base_unit: string | null; base_unit_id: string | null;
  price: number; stock: number; stock_display: string; packages: Package[];
}
export interface PackageInput {
  name: string; unit_id?: string | null; units_per_package: number; barcode?: string | null; retail_price?: number | null;
  wholesale_price?: number | null; wholesale_min_qty?: number | null; is_purchase_default?: boolean; can_sell?: boolean; can_purchase?: boolean;
}

export type AdjustmentReason = "damaged" | "expired" | "lost" | "theft" | "found" | "count_correction" | "opening_stock" | "internal_use" | "sample" | "spillage" | "preparation_waste" | "returned_food" | "other";
export type AdjustmentStatus = "pending" | "posted" | "rejected" | "cancelled";
export interface Adjustment {
  id: string; number: string; product_id: string; variant_id: string | null; product_name: string; warehouse_id: string | null; warehouse: string | null;
  branch_id: string | null; direction: "increase" | "decrease"; quantity: number; signed_quantity: number; base_unit: string | null;
  packaging_id: string | null; unit_name: string | null; units_per_package: number | null; package_quantity: number | null; entered: string;
  reason: AdjustmentReason; reason_label: string; note: string | null; attachment_url: string | null; status: AdjustmentStatus;
  stock_before: number | null; stock_after: number | null; unit_cost: number | null; cost_value: number | null; approval_request_id: string | null;
  requested_by: string | null; requested_by_name: string | null; decided_by: string | null; decided_by_name: string | null; decided_at: string | null;
  decision_note: string | null; posted_at: string | null; created_at: string;
  /** Approved, but it could not be posted: an approver can try again. */
  posting_failed?: boolean;
}
export interface AdjustmentSummary { pending: number; posted: number; rejected: number; cancelled: number; increase_cost_value: number | null; decrease_cost_value: number | null }
export interface AdjustmentInput {
  product_id: string; variant_id?: string | null; warehouse_id?: string | null; direction: "increase" | "decrease"; quantity: number;
  packaging_id?: string | null; reason: AdjustmentReason; note?: string | null; attachment_url?: string | null;
}
export interface AdjustmentPreview { before: number; after: number; change: number; base_unit: string | null; warehouse_id: string | null; before_display: string; after_display: string; cost_value: number | null }
export interface AdjustmentFilters { status?: string; direction?: string; reason?: string; product_id?: string; warehouse_id?: string; search?: string; from_date?: string; to_date?: string }
export const REASONS: { key: AdjustmentReason; label: string; only: "increase" | "decrease" | null }[] = [
  { key: "damaged", label: "Damaged", only: "decrease" }, { key: "expired", label: "Expired", only: "decrease" }, { key: "lost", label: "Lost", only: "decrease" },
  { key: "theft", label: "Theft", only: "decrease" }, { key: "internal_use", label: "Internal use", only: "decrease" }, { key: "sample", label: "Sample or gift", only: "decrease" },
  { key: "spillage", label: "Spilled or broken", only: "decrease" }, { key: "preparation_waste", label: "Preparation waste", only: "decrease" }, { key: "returned_food", label: "Sent back by a guest", only: "decrease" },
  { key: "found", label: "Found", only: "increase" }, { key: "opening_stock", label: "Opening stock", only: "increase" },
  { key: "count_correction", label: "Count correction", only: null }, { key: "other", label: "Other", only: null },
];

export interface AbcRow { product_id: string; name: string; sku: string | null; category: string | null; quantity_sold: number; revenue: number; share: number; cumulative: number; class: "A" | "B" | "C"; stock: number; cost_value: number | null }
export interface AgeingRow { product_id: string; name: string; sku: string | null; category: string | null; stock: number; stock_display: string; cost_value: number | null; last_in: string | null; last_out: string | null; days_since_out: number | null; bucket: string }
export interface WarehouseValue { warehouse_id: string; warehouse: string; code: string; branch: string | null; products: number; units: number; cost_value: number | null }
export interface CategoryValue { category_id: string | null; category: string; products: number; units: number; cost_value: number | null; retail_value: number }
export interface AlertRow {
  product_id: string; variant_id: string | null; name: string; sku: string | null; category: string | null; warehouse_id: string | null; warehouse: string | null;
  stock: number; stock_display: string; reorder_level: number; status: "low" | "out"; suggested: number; suggested_display: string; unit: string | null;
}

const enc = (v: string) => encodeURIComponent(v);

export const inventoryManagementApi = {
  packaging: (page: number, pageSize: number, search?: string, onlyPackaged?: boolean) =>
    request<PaginatedResponse<PackagingRow>>(`${BASE}/packaging${qs({ page, page_size: pageSize, search, only_packaged: onlyPackaged ? "true" : undefined })}`),
  productPackaging: (productId: string, includeArchived = false) =>
    request<SingleResponse<ProductPackaging>>(`${BASE}/products/${enc(productId)}/packaging${qs({ include_archived: includeArchived ? "true" : undefined })}`),
  addPackage: (productId: string, data: PackageInput) =>
    request<SingleResponse<ProductPackaging>>(`${BASE}/products/${enc(productId)}/packaging`, { method: "POST", body: JSON.stringify(data) }),
  updatePackage: (productId: string, id: string, data: Partial<PackageInput>) =>
    request<SingleResponse<ProductPackaging>>(`${BASE}/products/${enc(productId)}/packaging/${enc(id)}`, { method: "PATCH", body: JSON.stringify(data) }),
  /** Never used: deleted. Used on past records: archived instead; `outcome` says which. Owners and administrators only. */
  deletePackage: (productId: string, id: string) =>
    request<SingleResponse<ProductPackaging & { outcome: "deleted" | "archived"; used: number }>>(`${BASE}/products/${enc(productId)}/packaging/${enc(id)}`, { method: "DELETE" }),
  archivePackage: (productId: string, id: string, restore = false) =>
    request<SingleResponse<ProductPackaging>>(`${BASE}/products/${enc(productId)}/packaging/${enc(id)}/${restore ? "restore" : "archive"}`, { method: "POST" }),

  adjustments: (page: number, pageSize: number, f: AdjustmentFilters = {}) =>
    request<PaginatedResponse<Adjustment> & { data: { summary?: AdjustmentSummary } }>(`${BASE}/stock-adjustments${qs({ page, page_size: pageSize, ...f })}`),
  adjustment: (id: string) => request<SingleResponse<Adjustment>>(`${BASE}/stock-adjustments/${enc(id)}`),
  previewAdjustment: (data: AdjustmentInput) => request<SingleResponse<AdjustmentPreview>>(`${BASE}/stock-adjustments/preview`, { method: "POST", body: JSON.stringify(data) }),
  createAdjustment: (data: AdjustmentInput) => request<SingleResponse<Adjustment>>(`${BASE}/stock-adjustments`, { method: "POST", body: JSON.stringify(data) }),
  approveAdjustment: (id: string, note?: string) => request<SingleResponse<Adjustment>>(`${BASE}/stock-adjustments/${enc(id)}/approve`, { method: "POST", body: JSON.stringify({ note: note || null }) }),
  rejectAdjustment: (id: string, note: string) => request<SingleResponse<Adjustment>>(`${BASE}/stock-adjustments/${enc(id)}/reject`, { method: "POST", body: JSON.stringify({ note }) }),
  retryAdjustment: (id: string) => request<SingleResponse<Adjustment>>(`${BASE}/stock-adjustments/${enc(id)}/retry`, { method: "POST" }),
  cancelAdjustment: (id: string) => request<SingleResponse<Adjustment>>(`${BASE}/stock-adjustments/${enc(id)}/cancel`, { method: "POST" }),

  abc: (from: string, to: string) => request<SingleResponse<{ rows: AbcRow[]; totals: Record<"A" | "B" | "C", { products: number; revenue: number }>; revenue: number }>>(`${BASE}/reports/abc${qs({ from_date: from, to_date: to })}`),
  ageing: () => request<SingleResponse<{ rows: AgeingRow[]; buckets: { bucket: string; products: number; cost_value: number | null }[] }>>(`${BASE}/reports/ageing`),
  valueByCategory: () => request<SingleResponse<CategoryValue[]>>(`${BASE}/reports/valuation-by-category`),
  valueByWarehouse: () => request<SingleResponse<WarehouseValue[]>>(`${BASE}/reports/valuation-by-warehouse`),
  alerts: (status?: "low" | "out", warehouseId?: string) => request<SingleResponse<{ rows: AlertRow[]; low: number; out: number }>>(`${BASE}/reports/alerts${qs({ status, warehouse_id: warehouseId })}`),
};

const KEY = ["inventory", "management"] as const;

export function useProductPackaging(productId: string | null | undefined, includeArchived = false) {
  return useQuery({ queryKey: [...KEY, "product-packaging", productId, includeArchived], queryFn: () => inventoryManagementApi.productPackaging(productId!, includeArchived).then((r) => r.data), enabled: !!productId });
}
export function usePackagingList(page: number, search: string, onlyPackaged: boolean) {
  return useQuery({ queryKey: [...KEY, "packaging", page, search, onlyPackaged], queryFn: () => inventoryManagementApi.packaging(page, 25, search || undefined, onlyPackaged).then((r) => r.data), placeholderData: keepPreviousData });
}
export function useAdjustments(page: number, f: AdjustmentFilters) {
  return useQuery({ queryKey: [...KEY, "adjustments", page, f], queryFn: () => inventoryManagementApi.adjustments(page, 25, f).then((r) => r.data), placeholderData: keepPreviousData });
}
export function useAbc(from: string, to: string) {
  return useQuery({ queryKey: [...KEY, "abc", from, to], queryFn: () => inventoryManagementApi.abc(from, to).then((r) => r.data) });
}
export function useAgeing(enabled = true) {
  return useQuery({ queryKey: [...KEY, "ageing"], queryFn: () => inventoryManagementApi.ageing().then((r) => r.data), enabled });
}
export function useValueByWarehouse(enabled = true) {
  return useQuery({ queryKey: [...KEY, "by-warehouse"], queryFn: () => inventoryManagementApi.valueByWarehouse().then((r) => r.data), enabled });
}
export function useValueByCategory(enabled = true) {
  return useQuery({ queryKey: [...KEY, "by-category"], queryFn: () => inventoryManagementApi.valueByCategory().then((r) => r.data), enabled });
}
export function useStockAlerts(status?: "low" | "out", warehouseId?: string, enabled = true) {
  return useQuery({ queryKey: [...KEY, "alerts", status, warehouseId], queryFn: () => inventoryManagementApi.alerts(status, warehouseId).then((r) => r.data), enabled });
}

/** After a change, refresh everything that shows stock or packages (lists, the till's products, overview). */
export function useInventoryRefresh() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["inventory"] });  // products, stock, movements, overview and this module
    void qc.invalidateQueries({ queryKey: ["approvals"] });
  };
}
export function usePackageMutation() {
  const refresh = useInventoryRefresh();
  return useMutation({
    mutationFn: async (a: { productId: string; id?: string; data?: Partial<PackageInput>; archive?: boolean; restore?: boolean; remove?: boolean }) => {
      if (a.remove) return (await inventoryManagementApi.deletePackage(a.productId, a.id!)).data;
      if (a.archive || a.restore) return (await inventoryManagementApi.archivePackage(a.productId, a.id!, !!a.restore)).data;
      if (a.id) return (await inventoryManagementApi.updatePackage(a.productId, a.id, a.data ?? {})).data;
      return (await inventoryManagementApi.addPackage(a.productId, a.data as PackageInput)).data;
    },
    onSuccess: refresh,
  });
}

/** "2 Carton + 4 Piece": a base quantity as packages and loose units (the same rule as the server's describe()). */
export function describeQuantity(quantity: number, packages: { name: string; units_per_package: number }[] | undefined, baseUnit: string | null | undefined): string {
  const unit = baseUnit || "unit";
  const fmt = (n: number) => Number(n.toFixed(3)).toLocaleString("en");
  if (!(quantity > 0)) return `${fmt(quantity || 0)} ${unit}`;
  const sizes = (packages ?? []).filter((p) => p.units_per_package > 1).sort((a, b) => b.units_per_package - a.units_per_package);
  const parts: string[] = [];
  let left = Math.round(quantity * 1000) / 1000;
  for (const p of sizes) {
    const whole = Math.floor((left + 1e-9) / p.units_per_package);
    if (whole > 0) { parts.push(`${fmt(whole)} ${p.name}`); left = Math.round((left - whole * p.units_per_package) * 1000) / 1000; }
  }
  if (left > 0 || parts.length === 0) parts.push(`${fmt(left)} ${unit}`);
  return parts.join(" + ");
}
