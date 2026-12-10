import { request } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

export interface ApiProductionItem {
  id: string;
  production_order_id: string;
  product_id: string | null;
  product_name: string | null;
  /** Total for the whole order (not per unit). */
  quantity_required: number;
  wastage_quantity?: number;
  bom_qty_per_unit?: number | null;
  is_variance?: boolean;
  damaged_qty?: number;
  issued_cost?: string | null;
}

export type WorkOrderStatus = "draft" | "submitted" | "approved" | "in_progress" | "completed" | "reconciled" | "closed" | "cancelled";

export interface ApiProductionOrder {
  /** Approved or reconciled by the owner who created / completed it (Business Settings › Approvals). */
  self_approved?: boolean;
  id: string;
  tenant_id: string;
  order_number: string;
  product_id: string | null;
  product_name: string | null;
  quantity: number;
  status: string;
  scheduled_date: string | null;
  completed_at: string | null;
  notes: string | null;
  items: ApiProductionItem[];
  bom_id?: string | null;
  bom_name?: string | null;
  bom_version?: number | null;
  shift?: string | null;
  line_equipment?: string | null;
  planned_litres?: string | null;
  water_allocation_litres?: string | null;
  created_by?: string | null;
  completed_by?: string | null;
  good_qty?: number | null;
  rejected_qty?: number | null;
  actual_water_litres?: string | null;
  downtime_minutes?: number | null;
  variance_reason?: string | null;
  cancel_reason?: string | null;
  material_cost?: string | null;
  reconciliation?: Record<string, unknown> | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface ProductionCompletion {
  good_qty: number;
  rejected_qty: number;
  damaged: { item_id: string; quantity: number }[];
  actual_water_litres?: number | null;
  downtime_minutes?: number | null;
  variance_reason?: string | null;
}

export type WorkOrderAction = "submit" | "approve" | "start" | "reconcile" | "close" | "cancel";

export interface ApiBatch {
  id: string; batch_number: string; product_id: string; product_name: string | null; status: string; source: string;
  quantity: string; quantity_remaining: string; qty_on_hold: string; qty_rejected: string; unit_cost: string;
  branch_id: string | null; production_order_id: string | null; parent_batch_id: string | null; shift: string | null;
  manufactured_date: string | null; expiry_date: string | null; notes: string | null; created_at: string | null;
  /** Released by the owner who produced it (Business Settings › Approvals). */
  self_approved?: boolean;
}

export interface ApiQualityCheck {
  id: string; batch_id: string; name: string; method: string | null; result_value: string | null; unit: string | null;
  acceptable_range: string | null; sample_id: string | null; attachment_url: string | null; result: "pending" | "pass" | "fail";
  required: boolean; due_at: string | null; notes: string | null; created_at: string | null;
}

export interface ApiBatchEvent {
  id: string; kind: string; from_status: string | null; to_status: string | null; quantity: string; available_before: string;
  available_after: string; hold_before: string; hold_after: string; reason: string | null; user_id: string | null; created_at: string;
}

export interface ApiBatchDetail { batch: ApiBatch; release_blocker: string | null; checks: ApiQualityCheck[]; events: ApiBatchEvent[] }

export interface ApiBomItem {
  id: string;
  bom_id: string;
  component_product_id: string | null;
  component_product_name: string | null;
  quantity_required: number;
  unit_of_measure: string | null;
  unit_cost: number | null;
}

export interface ApiBom {
  id: string;
  tenant_id: string;
  name: string;
  version: number;
  status: string;
  effective_from: string | null;
  effective_to: string | null;
  approved_by: string | null;
  approved_at: string | null;
  product_id: string | null;
  product_name: string | null;
  notes: string | null;
  items: ApiBomItem[];
  created_at: string | null;
  updated_at: string | null;
}

export interface ApiSkuProfile {
  id: string;
  tenant_id: string;
  product_id: string;
  product_name: string | null;
  sku: string | null;
  nominal_volume_ml: number | null;
  packaging_type: string | null;
  container_model: string;
  is_returnable: boolean;
  container_asset_type: string | null;
  batch_tracking: boolean;
  expiry_policy_days: number | null;
  quality_spec_ref: string | null;
  default_bom_id: string | null;
  notes: string | null;
  is_active: boolean;
  created_at: string | null;
  updated_at: string | null;
}

/** What a source supplies and a meter measures, and the units each can be counted in (base unit first). */
export const RESOURCES = ["water", "electricity", "gas", "fuel", "raw_material", "other"] as const;
export const RESOURCE_UNITS: Record<string, string[]> = {
  water: ["L", "m3"], electricity: ["kWh"], gas: ["L", "m3", "kg"], fuel: ["L", "m3", "kg", "t"], raw_material: ["kg", "t", "L", "m3", "unit"], other: ["unit", "L", "m3", "kWh", "kg", "t"],
};
export const BASE_UNIT: Record<string, string> = { water: "L", fuel: "L", gas: "L", electricity: "kWh", raw_material: "kg", other: "unit" };

export interface ApiSupplySource {
  id: string;
  tenant_id: string;
  branch_id: string | null;
  name: string;
  resource: string;
  requires_permit: boolean;
  source_type: string;
  source_ref: string | null;
  supplier_owner: string | null;
  permit_reference: string | null;
  approved_use: string | null;
  status: string;
  is_verified: boolean;
  verified_by: string | null;
  verified_at: string | null;
  notes: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface ApiMeter {
  id: string;
  tenant_id: string;
  branch_id: string | null;
  source_id: string;
  supply_source_name: string | null;
  meter_ref: string;
  serial_number: string | null;
  unit: string;
  opening_reading: number;
  calibration_date: string | null;
  calibration_due_date: string | null;
  calibration_days_left?: number | null;
  calibration_warning?: string | null;
  status: string;
  replaces_meter_id: string | null;
  notes: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface ApiMeterReading {
  id: string;
  tenant_id: string;
  meter_id: string;
  reading_at: string;
  reading_type: string;
  previous_reading: number;
  current_reading: number;
  consumption: number;
  consumption_base: number;
  unit: string;
  operator_id: string | null;
  evidence_url: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  status: string;
  correction_reason: string | null;
  notes: string | null;
  created_at: string | null;
}

export interface ApiMaterialIntake {
  id: string;
  tenant_id: string;
  branch_id: string | null;
  source_id: string;
  supply_source_name: string | null;
  meter_id: string | null;
  meter_reading_id: string | null;
  intake_at: string;
  product_id: string | null;
  quantity: number;
  unit: string;
  quantity_base: number;
  storage_ref: string | null;
  storage_capacity: number | null;
  status: string;
  recorded_by: string | null;
  notes: string | null;
  created_at: string | null;
}

export interface ApiUsageEntry {
  id: string;
  tenant_id: string;
  branch_id: string | null;
  period_date: string;
  category: string;
  resource: string;
  quantity_base: number;
  source_id: string | null;
  meter_reading_id: string | null;
  recorded_by: string | null;
  notes: string | null;
  created_at: string | null;
}

export interface ApiUsageSummary {
  resource: string;
  unit: string;
  branch_id: string | null;
  period_start: string;
  period_end: string;
  metered_base: number;
  intake_base: number;
  allocated_by_category: Record<string, number>;
  allocated_base: number;
  unallocated_base: number;
  exceptions: string[];
}

export interface BomFilters {
  productId?: string;
  status?: string;
}

function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const s = search.toString();
  return s ? `?${s}` : "";
}

const BASE = "/tenants/manufacturing";

/** Segregation of duties (Business Settings › Approvals). */
export interface ApiSegregationPolicy {
  actions: { key: string; label: string; enforced: boolean }[];
  rules: Record<string, boolean>;
  branches: Record<string, Record<string, boolean>>;
  owner_self_approve: boolean;
}

export const manufacturingApi = {
  getSegregation: () => request<SingleResponse<ApiSegregationPolicy>>(`${BASE}/controls/segregation`),
  setSegregation: (data: { rules: Record<string, boolean>; branches: Record<string, Record<string, boolean>>; owner_self_approve: boolean }) =>
    request<SingleResponse<ApiSegregationPolicy>>(`${BASE}/controls/segregation`, { method: "PUT", body: JSON.stringify(data) }),
  listProductionOrders: (page = 1, pageSize = 100) =>
    request<PaginatedResponse<ApiProductionOrder>>(`${BASE}/orders?page=${page}&page_size=${pageSize}`),
  createProductionOrder: (data: object) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders`, { method: "POST", body: JSON.stringify(data) }),
  getProductionOrder: (id: string) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}`),
  updateProductionOrder: (id: string, data: object) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  completeProductionOrder: (id: string, data: ProductionCompletion) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}/complete`, { method: "POST", body: JSON.stringify(data) }),
  productionOrderAction: (id: string, action: WorkOrderAction, reason?: string) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}/${action}`, {
      method: "POST", ...(reason !== undefined ? { body: JSON.stringify({ reason }) } : {}),
    }),

  listQualityBatches: (page = 1, pageSize = 100, status?: string) =>
    request<PaginatedResponse<ApiBatch>>(`${BASE}/quality/batches${qs({ page, page_size: pageSize, status })}`),
  getQualityBatch: (id: string) => request<SingleResponse<ApiBatchDetail>>(`${BASE}/quality/batches/${id}`),
  recordQualityCheck: (id: string, data: object) =>
    request<SingleResponse<ApiQualityCheck>>(`${BASE}/quality/batches/${id}/checks`, { method: "POST", body: JSON.stringify(data) }),
  batchAction: (id: string, action: "release" | "hold" | "reject" | "rework", data: object) =>
    request<SingleResponse<ApiBatch>>(`${BASE}/quality/batches/${id}/${action}`, { method: "POST", body: JSON.stringify(data) }),
  batchGenealogy: (id: string) => request<SingleResponse<Record<string, unknown>>>(`${BASE}/quality/batches/${id}/genealogy`),
  deleteProductionOrder: (id: string) =>
    request<SingleResponse<null>>(`${BASE}/orders/${id}`, { method: "DELETE" }),

  listBoms: (page = 1, pageSize = 100, filters: BomFilters = {}) =>
    request<PaginatedResponse<ApiBom>>(
      `${BASE}/boms${qs({ page, page_size: pageSize, product_id: filters.productId, status: filters.status })}`,
    ),
  createBom: (data: object) =>
    request<SingleResponse<ApiBom>>(`${BASE}/boms`, { method: "POST", body: JSON.stringify(data) }),
  updateBom: (id: string, data: object) =>
    request<SingleResponse<ApiBom>>(`${BASE}/boms/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  approveBom: (id: string) =>
    request<SingleResponse<ApiBom>>(`${BASE}/boms/${id}/approve`, { method: "POST" }),
  deleteBom: (id: string) =>
    request<SingleResponse<null>>(`${BASE}/boms/${id}`, { method: "DELETE" }),

  listSkuProfiles: (page = 1, pageSize = 100, isActive?: boolean) =>
    request<PaginatedResponse<ApiSkuProfile>>(
      `${BASE}/sku-profiles${qs({ page, page_size: pageSize, is_active: isActive })}`,
    ),
  createSkuProfile: (data: object) =>
    request<SingleResponse<ApiSkuProfile>>(`${BASE}/sku-profiles`, { method: "POST", body: JSON.stringify(data) }),
  updateSkuProfile: (id: string, data: object) =>
    request<SingleResponse<ApiSkuProfile>>(`${BASE}/sku-profiles/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteSkuProfile: (id: string) =>
    request<SingleResponse<null>>(`${BASE}/sku-profiles/${id}`, { method: "DELETE" }),

  listSupplySources: (page = 1, pageSize = 100, status?: string) =>
    request<PaginatedResponse<ApiSupplySource>>(
      `${BASE}/sources${qs({ page, page_size: pageSize, status })}`,
    ),
  createSupplySource: (data: object) =>
    request<SingleResponse<ApiSupplySource>>(`${BASE}/sources`, { method: "POST", body: JSON.stringify(data) }),
  updateSupplySource: (id: string, data: object) =>
    request<SingleResponse<ApiSupplySource>>(`${BASE}/sources/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteSupplySource: (id: string) =>
    request<SingleResponse<null>>(`${BASE}/sources/${id}`, { method: "DELETE" }),

  listMeters: (page = 1, pageSize = 100, waterSourceId?: string) =>
    request<PaginatedResponse<ApiMeter>>(
      `${BASE}/meters${qs({ page, page_size: pageSize, source_id: waterSourceId })}`,
    ),
  createMeter: (data: object) =>
    request<SingleResponse<ApiMeter>>(`${BASE}/meters`, { method: "POST", body: JSON.stringify(data) }),
  updateMeter: (id: string, data: object) =>
    request<SingleResponse<ApiMeter>>(`${BASE}/meters/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteMeter: (id: string) =>
    request<SingleResponse<null>>(`${BASE}/meters/${id}`, { method: "DELETE" }),

  listMeterReadings: (page = 1, pageSize = 100, meterId?: string, status?: string) =>
    request<PaginatedResponse<ApiMeterReading>>(
      `${BASE}/meter-readings${qs({ page, page_size: pageSize, meter_id: meterId, status })}`,
    ),
  createMeterReading: (meterId: string, data: object) =>
    request<SingleResponse<ApiMeterReading>>(`${BASE}/meters/${meterId}/readings`, { method: "POST", body: JSON.stringify(data) }),
  reviewMeterReading: (id: string, data: object) =>
    request<SingleResponse<ApiMeterReading>>(`${BASE}/meter-readings/${id}/review`, { method: "POST", body: JSON.stringify(data) }),

  listMaterialIntakes: (page = 1, pageSize = 100, waterSourceId?: string) =>
    request<PaginatedResponse<ApiMaterialIntake>>(
      `${BASE}/intakes${qs({ page, page_size: pageSize, source_id: waterSourceId })}`,
    ),
  createMaterialIntake: (data: object) =>
    request<SingleResponse<ApiMaterialIntake>>(`${BASE}/intakes`, { method: "POST", body: JSON.stringify(data) }),

  listUsage: (page = 1, pageSize = 100, category?: string, periodStart?: string, periodEnd?: string) =>
    request<PaginatedResponse<ApiUsageEntry>>(
      `${BASE}/usage${qs({ page, page_size: pageSize, category, period_start: periodStart, period_end: periodEnd })}`,
    ),
  createUsage: (data: object) =>
    request<SingleResponse<ApiUsageEntry>>(`${BASE}/usage`, { method: "POST", body: JSON.stringify(data) }),
  usageSummary: (periodStart: string, periodEnd: string, resource = "water") =>
    request<SingleResponse<ApiUsageSummary>>(
      `${BASE}/usage/summary${qs({ period_start: periodStart, period_end: periodEnd, resource })}`,
    ),
};
