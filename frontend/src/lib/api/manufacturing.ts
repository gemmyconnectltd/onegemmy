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
  /** Issued to the order (material issuance), used by its runs (actual consumption) and returned unused. */
  issued_qty?: number;
  actual_quantity?: number | null;
  returned_quantity?: number;
  unit_of_measure?: string | null;
  is_optional?: boolean;
  expected_wastage?: number;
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
  kind?: "standard" | "rework";
  rework_of_batch_id?: string | null;
  work_centre_id?: string | null;
  planned_start_at?: string | null;
  planned_end_at?: string | null;
  crew_size?: number | null;
  produced_good_qty?: number;
  produced_rejected_qty?: number;
  cancelled_qty?: number;
  completion_count?: number;
  estimated_cost?: string | null;
  labour_cost?: string | null;
  machine_cost?: string | null;
  overhead_cost?: string | null;
  byproduct_credit?: string | null;
  total_cost?: string | null;
  priority?: "low" | "normal" | "high" | "urgent";
  responsible_id?: string | null;
  production_warehouse_id?: string | null;
  paused_at?: string | null;
  pause_reason?: string | null;
  started_at?: string | null;
  plan_id?: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface MaterialUse { item_id: string; used: number; wastage?: number; damaged?: number }
export interface CostInput { rate_id?: string | null; quantity?: number | null; description?: string | null; amount?: number | null }

export interface ProductionCompletion {
  good_qty: number;
  rejected_qty: number;
  damaged: { item_id: string; quantity: number }[];
  actual_water_litres?: number | null;
  downtime_minutes?: number | null;
  variance_reason?: string | null;
  /** Only for businesses that switched these workflows on (refused otherwise). */
  materials?: MaterialUse[];
  labour?: CostInput[];
  machine?: CostInput[];
  overhead?: CostInput[];
}

/** One output run (partial production); `finish` makes it the last. */
export interface OutputRun extends ProductionCompletion { notes?: string | null; finish?: boolean; cancel_reason?: string | null }

export const MFG_SWITCHES = ["reservations_binding", "actual_consumption", "partial_production", "conversion_costing", "material_issuance",
  "rework_orders", "mrp", "scheduling", "routing", "refills_allow_short"] as const;
export type MfgSwitch = typeof MFG_SWITCHES[number];
export type MfgTerm = "bom" | "sku_profile" | "components" | "finished_product" | "good_units" | "container";
export type MfgFieldGroup = "volume" | "container" | "expiry" | "batch_tracking" | "packaging" | "water_source";
export interface ApiMfgTerms {
  industry: string;
  words: Record<MfgTerm, Record<"en" | "rw" | "sw", { one: string; other: string }>>;
  fields: Record<MfgFieldGroup, "show" | "more">;
  quality_checks: string[];
}

export interface ApiMfgSettings {
  settings: Record<MfgSwitch, boolean> & { industry: string };
  switches: { key: MfgSwitch; label: string; help: string }[];
  industries: string[];
  can_change: boolean;
}

export interface ApiRun {
  id: string; run_number: number; good_qty: number; rejected_qty: number; batch_id: string | null; batch_number: string | null;
  material_cost: string; labour_cost: string; machine_cost: string; overhead_cost: string; byproduct_credit: string; total_cost: string;
  unit_cost: string; downtime_minutes: number | null; notes: string | null; is_final: boolean; created_at: string;
}
export interface ApiMaterialMove {
  id: string; kind: "issue" | "return" | "consume" | "wastage" | "damage"; item_id: string | null; material: string | null; quantity: string;
  planned_quantity: string | null; cost: string; from_wip: boolean; reason: string | null; output_id: string | null; created_at: string;
}
export interface ApiCostEntry { id: string; kind: string; description: string; basis: string; quantity: string; rate: string; amount: string; created_at: string }
export interface ApiRuns { remaining: number; wip_value: string; runs: ApiRun[]; moves: ApiMaterialMove[]; costs: ApiCostEntry[] }

export interface ApiReservationMaterial {
  product_id: string; name: string; on_hand: string; reserved: string; free: string; short: boolean;
  reservations: { id: string; production_order_id: string; order_number: string; order_status: string; branch_id: string | null; quantity: string;
    created_at: string; expires_at: string | null }[];
}

export interface ApiCostRate {
  id: string; kind: "labour" | "machine" | "overhead"; name: string; basis: "per_hour" | "per_unit" | "per_order" | "percent_of_material";
  rate: string; work_centre_id: string | null; branch_id: string | null; auto_apply: boolean; is_active: boolean;
}

export interface ApiWorkCentre {
  id: string; code: string; name: string; kind: string; branch_id: string | null; capacity_per_hour: string | null; max_parallel: number;
  hours_per_day: string; working_days: string; cost_rate_per_hour: string | null; is_active: boolean;
}
export interface ApiScheduleCard {
  id: string; order_number: string; product_name: string | null; quantity: number; status: string; kind: string;
  planned_start_at: string | null; planned_end_at: string | null; scheduled_date: string | null; crew_size: number | null; late: boolean;
}
export interface ApiSchedule {
  centres: (ApiWorkCentre & { orders: ApiScheduleCard[]; downtimes: { id: string; kind: string; starts_at: string; ends_at: string; reason: string | null }[] })[];
  unscheduled: ApiScheduleCard[];
}

export interface ApiMrpMaterial {
  product_id: string; name: string; sku: string | null; demand: string; on_hand: string; on_order: string; on_order_date: string | null;
  projected: string; shortage: string; suggested_quantity: string; min_stock: string; need_by: string | null; lead_time_days: number | null;
  expected_date: string | null; status: "ok" | "short" | "late"; orders: string[]; via: string[]; supplier_id: string | null;
}
export interface ApiMrp {
  horizon_days: number; orders: number; shortages: number; materials: ApiMrpMaterial[];
  make: { product_id: string; name: string; quantity: string; bom_id: string; need_by: string | null; orders: string[] }[];
}

export interface ApiMfgDashboard {
  total_orders: number; by_status: Record<string, number>; open_orders: number; in_progress_orders: number; completed_orders: number;
  delayed_orders: number; planned_units: number; good_units: number; rejected_units: number; cancelled_units: number; yield_pct: number | null;
  wastage_quantity: string; wastage_cost: string; material_cost: string; labour_cost: string; machine_cost: string; overhead_cost: string;
  total_cost: string; cost_per_good_unit: string | null; downtime_minutes: number;
  recent: { id: string; order_number: string; product_name: string | null; status: string; quantity: number; good: number; scheduled_date: string | null; delayed: boolean }[];
  pending_inspections?: number; material_shortages?: number | null;
  trends?: { month: string; good: number; rejected: number; material_cost: string; total_cost: string; materials: string }[];
  upcoming?: { id: string; order_number: string; product_name: string | null; quantity: number; status: string; starts: string; priority: string }[];
  alerts?: { kind: string; tone: "warning" | "error" | "info"; text: string }[];
}
export const MFG_REPORTS = ["performance", "plan_vs_actual", "consumption", "wastage", "issuance", "quality", "rework", "wip", "costing", "labour", "machines", "losses",
  "made_at_sale"] as const;
export interface MfgFilters { from?: string; to?: string; product_id?: string; status?: string; work_centre_id?: string; warehouse_id?: string }

export interface ApiMfgOverview extends ApiMfgDashboard {
  previous: Pick<ApiMfgDashboard, "total_orders" | "in_progress_orders" | "completed_orders" | "yield_pct" | "total_cost" | "cost_per_good_unit"> | null;
  planned_vs_actual: { month: string; planned: number; actual: number; good: number; yield_pct: number | null }[];
  by_product: { product: string; good: number; rejected: number }[];
  orders_table: { id: string; order_number: string; product_name: string | null; planned: number; actual: number; good: number; status: string; paused: boolean;
    progress_pct: number; expected: string | null; delayed: boolean; priority: string }[];
  materials_table: { product_id: string; material: string | null; unit: string | null; required: string; available: string; reserved: string; shortage: string; orders: string[] }[];
  quality_table: { id: string; batch_number: string; product_name: string | null; inspected: string; accepted: string; rejected: string; on_hold: string; result: string; created_at: string }[];
  costing: { total_cost: string; cost_per_good_unit: string | null; material_cost: string; labour_cost: string; machine_cost: string; overhead_cost: string;
    estimated_cost: string | null; variance: string | null };
  activity: { at: string; action: string; summary: string; by: string | null }[];
}

export interface ApiOrderPreview {
  bom: { id: string; name: string; version: number; output_quantity: string; yield_percent: string | null } | null;
  materials: { product_id: string; name: string | null; unit: string | null; required: string; wastage: string; on_hand: string; reserved: string;
    available: string; shortage: string; optional: boolean; estimated_cost: string }[];
  estimate: { materials: string; labour: string; machine: string; overhead: string; total: string; per_unit: string; hourly_rates_excluded: boolean } | null;
  short_materials: number;
}
export interface ApiOrderBatch {
  id: string; batch_number: string; status: string; quantity: string; released: string; on_hold: string; rejected: string; unit_cost: string;
  manufactured_date: string | null; expiry_date: string | null; created_at: string;
  checks: { id: string; name: string; stage: string; acceptable_range: string | null; result_value: string | null; result: string; created_at: string }[];
}

export interface ApiPlanLine {
  id?: string; product_id: string; product_name?: string | null; bom_id?: string | null; quantity: number; start_date: string | null; due_date: string | null;
  work_centre_id: string | null; priority: string; source?: string | null; production_order_id?: string | null;
}
export interface ApiPlan {
  id: string; reference: string; name: string; status: "draft" | "approved" | "generated" | "cancelled"; notes: string | null; branch_id: string | null;
  created_by: string | null; approved_by: string | null; approved_at: string | null; cancel_reason: string | null; created_at: string; lines: ApiPlanLine[];
}
export interface ApiDemand {
  product_id: string; name: string; sku: string | null; bom_id: string; bom: string; on_hand: string; in_production: string; sales_demand: string;
  sales_orders: number; earliest_due: string | null; min_stock: string; suggested: number; source: "sales" | "reorder";
}
export interface ApiPlanCheck {
  materials: { product_id: string; name: string; needed: string; on_hand: string; committed: string; free: string; short: string; for: string[] }[];
  short_materials: number; capacity: { work_centre_id: string; name: string; hours_needed: string | null; hours_available: string | null; over: boolean }[];
  over_capacity: number;
}
export interface ApiWip {
  active_orders: number; units_in_progress: number; wip_value: string; issued_not_used: string; stages_in_progress: number; delayed: number;
  orders: { id: string; order_number: string; product_name: string | null; status: string; stage: string | null; paused: boolean; planned: number; completed: number;
    remaining: number; materials_issued: string; materials_used: string; wip_value: string; accumulated_cost: string; last_activity: string | null; delayed: boolean }[];
}
export interface ApiQualitySummary {
  checks_pending: number; checks_passed: number; checks_failed: number; by_stage: Record<string, { pending: number; pass: number; fail: number }>;
  batches_pending: number; batches_on_hold: number; rework_required: number; rejection_rate_pct: number | null;
}
export type MfgReport = typeof MFG_REPORTS[number];

export interface ApiStage {
  id: string; sequence: number; name: string; work_centre_id: string | null; planned_minutes: string; status: "pending" | "in_progress" | "done" | "skipped";
  started_at: string | null; finished_at: string | null; actual_minutes: number | null; good_qty: number | null; rejected_qty: number | null; notes: string | null;
}

export interface ApiBomCost {
  quantity: string; material_cost: string; unit_cost: string; expected_good: string; cost_per_good_unit: string | null;
  lines: { product_id: string; name: string; quantity: string; wastage: string; unit_cost: string; cost: string; level: number; via: string[]; missing_cost: boolean }[];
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
  wastage_percent?: number | null;
  is_optional?: boolean;
  is_alternative?: boolean;
  alternative_group?: string | null;
  packaging_id?: string | null;
  notes?: string | null;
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
  /** How much one run of the recipe makes (1 = quantities per unit) and the expected good share. */
  output_quantity?: number;
  instructions?: string | null;
  quality_specs?: string | null;
  yield_percent?: number | null;
  operations?: { id: string; sequence: number; name: string; work_centre_id: string | null; minutes_per_unit: number; setup_minutes: number }[];
  outputs?: { id: string; product_id: string | null; product_name: string | null; kind: "by_product" | "co_product"; quantity: number; cost_share_percent: number | null }[];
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
  /** Sold as a refill too: the product sold into the customer's own container (the till asks which). */
  refill_product_id?: string | null;
  refill_product_name?: string | null;
  /** "ahead": production orders and its own stock; "at_sale": made when sold, the sale uses its recipe's materials. */
  make_mode?: "ahead" | "at_sale";
  /** Linked as a refill but made ahead without an approved recipe. */
  needs_recipe?: boolean;
  has_approved_recipe?: boolean;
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

  getBomCost: (id: string, quantity = 1) => request<SingleResponse<ApiBomCost>>(`${BASE}/boms/${id}/cost${qs({ quantity })}`),

  // Newer workflows: each also needs its switch in Manufacturing › Settings (the server refuses otherwise).
  getSettings: () => request<SingleResponse<ApiMfgSettings>>(`${BASE}/settings`),
  getTerms: () => request<SingleResponse<ApiMfgTerms>>(`${BASE}/terms`),
  updateSettings: (data: Partial<Record<MfgSwitch, boolean>> & { industry?: string }) =>
    request<SingleResponse<ApiMfgSettings>>(`${BASE}/settings`, { method: "PUT", body: JSON.stringify(data) }),
  getDashboard: (f: MfgFilters = {}) => request<SingleResponse<ApiMfgDashboard>>(`${BASE}/dashboard${qs({ from_date: f.from, to_date: f.to, product_id: f.product_id,
    status: f.status, work_centre_id: f.work_centre_id, warehouse_id: f.warehouse_id })}`),
  getReport: (kind: MfgReport, page = 1, pageSize = 50, f: MfgFilters = {}) =>
    request<PaginatedResponse<Record<string, unknown>> & { data: { summary?: Record<string, unknown> } }>(
      `${BASE}/reports/${kind}${qs({ page, page_size: pageSize, from_date: f.from, to_date: f.to, product_id: f.product_id, status: f.status })}`),
  reportCsvPath: (kind: MfgReport, f: MfgFilters = {}) =>
    `${BASE}/reports/${kind}${qs({ format: "csv", from_date: f.from, to_date: f.to, product_id: f.product_id, status: f.status })}`,
  pauseOrder: (id: string, reason: string) => request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}/pause`, { method: "POST", body: JSON.stringify({ reason }) }),
  resumeOrder: (id: string) => request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}/resume`, { method: "POST" }),
  copyBom: (id: string, data: { product_id?: string | null; name?: string | null } = {}) =>
    request<SingleResponse<ApiBom>>(`${BASE}/boms/${id}/copy`, { method: "POST", body: JSON.stringify(data) }),
  setBomActive: (id: string, active: boolean) => request<SingleResponse<ApiBom>>(`${BASE}/boms/${id}/${active ? "activate" : "archive"}`, { method: "POST" }),
  getOverview: (f: MfgFilters = {}) => request<SingleResponse<ApiMfgOverview>>(`${BASE}/overview${qs({ from_date: f.from, to_date: f.to, product_id: f.product_id,
    status: f.status, warehouse_id: f.warehouse_id })}`),
  previewOrder: (data: { product_id: string; quantity: number; bom_id?: string | null; production_warehouse_id?: string | null }) =>
    request<SingleResponse<ApiOrderPreview>>(`${BASE}/orders/preview`, { method: "POST", body: JSON.stringify(data) }),
  orderActivity: (id: string) => request<SingleResponse<{ at: string; action: string; summary: string; by: string | null }[]>>(`${BASE}/orders/${id}/activity`),
  orderBatches: (id: string) => request<SingleResponse<ApiOrderBatch[]>>(`${BASE}/orders/${id}/batches`),
  getDemand: () => request<SingleResponse<ApiDemand[]>>(`${BASE}/planning/demand`),
  listPlans: (page = 1, pageSize = 50, status?: string) => request<PaginatedResponse<ApiPlan>>(`${BASE}/plans${qs({ page, page_size: pageSize, status })}`),
  savePlan: (data: { name?: string; notes?: string | null; lines?: ApiPlanLine[] }, id?: string) =>
    request<SingleResponse<ApiPlan>>(id ? `${BASE}/plans/${id}` : `${BASE}/plans`, { method: id ? "PATCH" : "POST", body: JSON.stringify(data) }),
  checkPlan: (id: string) => request<SingleResponse<ApiPlanCheck>>(`${BASE}/plans/${id}/check`),
  planAction: (id: string, action: "approve" | "generate" | "cancel", reason?: string) =>
    request<SingleResponse<unknown>>(`${BASE}/plans/${id}/${action}`, { method: "POST", ...(reason !== undefined ? { body: JSON.stringify({ reason }) } : {}) }),
  getWip: () => request<SingleResponse<ApiWip>>(`${BASE}/wip`),
  getQualitySummary: () => request<SingleResponse<ApiQualitySummary>>(`${BASE}/quality/summary`),
  getRuns: (id: string) => request<SingleResponse<ApiRuns>>(`${BASE}/orders/${id}/runs`),
  recordOutput: (id: string, data: OutputRun) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}/outputs`, { method: "POST", body: JSON.stringify(data) }),
  finishOrder: (id: string, cancelReason?: string | null) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}/finish`, { method: "POST", body: JSON.stringify({ cancel_reason: cancelReason ?? null }) }),
  issueMaterials: (id: string, lines: { item_id: string; quantity: number }[], note?: string | null) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}/issues`, { method: "POST", body: JSON.stringify({ lines, note: note ?? null }) }),
  returnMaterials: (id: string, lines: { item_id: string; quantity: number; condition: "good" | "damaged"; reason?: string | null }[]) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}/returns`, { method: "POST", body: JSON.stringify({ lines }) }),
  listReservations: (page = 1, pageSize = 50) =>
    request<PaginatedResponse<ApiReservationMaterial>>(`${BASE}/reservations${qs({ page, page_size: pageSize })}`),
  releaseReservations: (orderId: string, reason: string) =>
    request<SingleResponse<{ released: number }>>(`${BASE}/orders/${orderId}/reservations/release`, { method: "POST", body: JSON.stringify({ reason }) }),
  listCostRates: () => request<SingleResponse<ApiCostRate[]>>(`${BASE}/cost-rates`),
  saveCostRate: (data: Omit<Partial<ApiCostRate>, "rate" | "id"> & { rate?: number }, id?: string) =>
    request<SingleResponse<ApiCostRate>>(id ? `${BASE}/cost-rates/${id}` : `${BASE}/cost-rates`, { method: id ? "PATCH" : "POST", body: JSON.stringify(data) }),
  getMrp: (horizonDays = 30) => request<SingleResponse<ApiMrp>>(`${BASE}/mrp${qs({ horizon_days: horizonDays })}`),
  raiseRequisitions: (lines: { product_id: string; quantity: number }[]) =>
    request<SingleResponse<{ id: string; reference: string; item_name: string; quantity: string }[]>>(`${BASE}/mrp/requisitions`,
      { method: "POST", body: JSON.stringify({ lines }) }),
  listWorkCentres: (activeOnly = false) => request<SingleResponse<ApiWorkCentre[]>>(`${BASE}/work-centres${qs({ active_only: activeOnly })}`),
  saveWorkCentre: (data: object, id?: string) =>
    request<SingleResponse<ApiWorkCentre>>(id ? `${BASE}/work-centres/${id}` : `${BASE}/work-centres`, { method: id ? "PATCH" : "POST", body: JSON.stringify(data) }),
  addDowntime: (centreId: string, data: { starts_at: string; ends_at: string; kind: string; reason?: string | null }) =>
    request<SingleResponse<{ id: string }>>(`${BASE}/work-centres/${centreId}/downtimes`, { method: "POST", body: JSON.stringify(data) }),
  removeDowntime: (id: string) => request<SingleResponse<null>>(`${BASE}/downtimes/${id}`, { method: "DELETE" }),
  getSchedule: (start: string, end: string) => request<SingleResponse<ApiSchedule>>(`${BASE}/schedule${qs({ start, end })}`),
  scheduleOrder: (id: string, data: { work_centre_id: string; planned_start_at: string; planned_end_at?: string | null; crew_size?: number | null }) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/orders/${id}/schedule`, { method: "PUT", body: JSON.stringify(data) }),
  unscheduleOrder: (id: string) => request<SingleResponse<null>>(`${BASE}/orders/${id}/schedule`, { method: "DELETE" }),
  getStages: (orderId: string) => request<SingleResponse<ApiStage[]>>(`${BASE}/orders/${orderId}/stages`),
  stageAction: (stageId: string, action: "start" | "finish" | "skip", data: object = {}) =>
    request<SingleResponse<ApiStage>>(`${BASE}/stages/${stageId}/${action}`, { method: "POST", body: JSON.stringify(data) }),
  createReworkOrder: (batchId: string, data: { reason: string; items: { product_id: string; quantity_required: number }[] }) =>
    request<SingleResponse<ApiProductionOrder>>(`${BASE}/quality/batches/${batchId}/rework-order`, { method: "POST", body: JSON.stringify(data) }),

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
