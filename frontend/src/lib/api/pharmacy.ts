import { request, qs } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

export interface ApiInsuranceProvider {
  id: string;
  tenant_id: string;
  name: string;
  code: string;
  contact_name: string | null;
  phone: string | null;
  email: string | null;
  notes: string | null;
  is_active: boolean;
  plan_count: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface ApiInsurancePlan {
  id: string;
  tenant_id: string;
  provider_id: string;
  provider_name: string;
  name: string;
  code: string;
  default_insurer_percent: number;
  maximum_insurer_amount: number | null;
  valid_from: string | null;
  valid_until: string | null;
  notes: string | null;
  is_active: boolean;
  member_count: number;
  rule_count: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface ApiInsuranceRule {
  id: string;
  tenant_id: string;
  plan_id: string;
  plan_name: string;
  provider_name: string;
  product_id: string | null;
  product_name: string | null;
  category_id: string | null;
  category_name: string | null;
  scope: string;
  insurer_percent: number;
  maximum_insurer_amount: number | null;
  valid_from: string | null;
  valid_until: string | null;
  notes: string | null;
  is_active: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface ApiInsuranceClaimItem {
  id: string;
  product_name_snapshot: string;
  quantity: number;
  unit_price: number;
  eligible_amount: number;
  insurer_percent: number;
  insurer_amount: number;
  patient_amount: number;
  status: string;
  rejection_reason: string | null;
}

export type InsuranceClaimStatus = "draft" | "submitted" | "approved" | "partially_approved" | "rejected" | "paid" | "cancelled";
export type InsuranceClaimAction = "submit" | "approve" | "partially_approve" | "reject" | "cancel" | "pay" | "reverse_payment";

export interface ApiInsuranceClaim {
  id: string;
  tenant_id: string;
  order_id: string;
  order_number: string;
  patient_coverage_id: string;
  customer_id: string;
  patient_name: string;
  member_number: string;
  plan_name: string;
  provider_name: string;
  sold_at: string | null;
  claim_number: string;
  status: InsuranceClaimStatus;
  gross_amount: number;
  eligible_amount: number;
  insurer_amount: number;
  patient_amount: number;
  /** What the insurer covers now: the approved amount once it answered, 0 when rejected or cancelled. */
  share: number;
  approved_amount: number | null;
  returned_amount: number;
  paid_amount: number | null;
  paid_on: string | null;
  payment_method: string | null;
  payment_reference: string | null;
  /** What can be done with it next. */
  actions: InsuranceClaimAction[];
  rejection_reason: string | null;
  submitted_at: string | null;
  approved_at: string | null;
  notes: string | null;
  items: ApiInsuranceClaimItem[];
  created_at: string | null;
  updated_at: string | null;
}

/** A customer's insurance card. Customers without one pay 100% themselves. */
export interface ApiInsuranceCoverage {
  id: string;
  customer_id: string;
  customer_name: string;
  plan_id: string;
  plan_name: string;
  provider_name: string;
  member_number: string;
  insurance_type: string | null;
  policy_number: string | null;
  relationship_to_member: string;
  valid_from: string | null;
  valid_until: string | null;
  notes: string | null;
  is_primary: boolean;
  is_active: boolean;
  /** Why it can't be used for a sale today; null when it can. */
  unusable_reason: string | null;
  default_insurer_percent: number;
}

export interface InsurancePreview {
  total: number;
  insurer_amount: number;
  patient_amount: number;
  plan_capped: boolean;
  lines: { product_name: string; total: number; percent: number; insurer_amount: number; patient_amount: number; basis: "product" | "category" | "all_products" | "plan"; capped: boolean }[];
}

export interface ApiInsuranceOverview {
  provider_count: number;
  active_provider_count: number;
  plan_count: number;
  active_plan_count: number;
  patient_coverage_count: number;
  active_patient_coverage_count: number;
  rule_count: number;
  active_rule_count: number;
  claim_count: number;
  pending_claim_count: number;
  to_submit_count: number;
  to_submit_amount: number;
  awaiting_count: number;
  awaiting_amount: number;
  to_collect_count: number;
  to_collect_amount: number;
  paid_count: number;
  paid_amount: number;
  owed_by_provider: { provider_id: string; provider_name: string; claim_count: number; amount: number }[];
}

export interface InsuranceProviderInput { name: string; code: string; contact_name?: string | null; phone?: string | null; email?: string | null; notes?: string | null; is_active?: boolean }
export interface InsurancePlanInput { provider_id: string; name: string; code: string; default_insurer_percent: number; maximum_insurer_amount?: number | null; valid_from?: string | null; valid_until?: string | null; notes?: string | null; is_active?: boolean }
export interface InsuranceRuleInput { plan_id: string; product_id?: string | null; category_id?: string | null; insurer_percent: number; maximum_insurer_amount?: number | null; valid_from?: string | null; valid_until?: string | null; notes?: string | null; is_active?: boolean }
export interface InsuranceCoverageInput { customer_id: string; plan_id: string; member_number: string; insurance_type?: string | null; policy_number?: string | null; relationship_to_member?: string; valid_from?: string | null; valid_until?: string | null; notes?: string | null; is_primary?: boolean; is_active?: boolean }
export interface InsuranceClaimFilters { search?: string; status?: string; provider_id?: string; date_from?: string; date_to?: string }
export interface InsuranceClaimDecision { decision: "approved" | "partially_approved" | "rejected" | "cancelled"; approved_amount?: string; reason?: string; patient_due_date?: string }
export interface InsuranceClaimPayment { amount: string; paid_on: string; method: "bank" | "mobile" | "cash"; reference?: string }
export interface InsurancePreviewInput { coverage_id: string; customer_id: string; items: { product_id: string | null; variant_id: string | null; product_name: string; line_total: number }[]; discount?: number; sold_at?: string }

const base = "/tenants/pharmacy/insurance";

export const pharmacyApi = {
  overview: () => request<SingleResponse<ApiInsuranceOverview>>(`${base}/overview`),
  providers: (page = 1, search?: string, active?: boolean) => request<PaginatedResponse<ApiInsuranceProvider>>(`${base}/providers${qs({ page, page_size: 25, search: search || undefined, active: active == null ? undefined : String(active) })}`),
  createProvider: (body: InsuranceProviderInput) => request<SingleResponse<ApiInsuranceProvider>>(`${base}/providers`, { method: "POST", body: JSON.stringify(body) }),
  updateProvider: (id: string, body: Partial<InsuranceProviderInput>) => request<SingleResponse<ApiInsuranceProvider>>(`${base}/providers/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  plans: (page = 1, search?: string, active?: boolean) => request<PaginatedResponse<ApiInsurancePlan>>(`${base}/plans${qs({ page, page_size: 25, search: search || undefined, active: active == null ? undefined : String(active) })}`),
  createPlan: (body: InsurancePlanInput) => request<SingleResponse<ApiInsurancePlan>>(`${base}/plans`, { method: "POST", body: JSON.stringify(body) }),
  updatePlan: (id: string, body: Partial<InsurancePlanInput>) => request<SingleResponse<ApiInsurancePlan>>(`${base}/plans/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  rules: (page = 1, search?: string, active?: boolean) => request<PaginatedResponse<ApiInsuranceRule>>(`${base}/rules${qs({ page, page_size: 25, search: search || undefined, active: active == null ? undefined : String(active) })}`),
  createRule: (body: InsuranceRuleInput) => request<SingleResponse<ApiInsuranceRule>>(`${base}/rules`, { method: "POST", body: JSON.stringify(body) }),
  updateRule: (id: string, body: Partial<InsuranceRuleInput>) => request<SingleResponse<ApiInsuranceRule>>(`${base}/rules/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  coverages: (page = 1, filters: { customer_id?: string; search?: string; active?: boolean } = {}) => request<PaginatedResponse<ApiInsuranceCoverage>>(`${base}/patient-coverages${qs({ page, page_size: 25, customer_id: filters.customer_id, search: filters.search || undefined, active: filters.active == null ? undefined : String(filters.active) })}`),
  createCoverage: (body: InsuranceCoverageInput) => request<SingleResponse<ApiInsuranceCoverage>>(`${base}/patient-coverages`, { method: "POST", body: JSON.stringify(body) }),
  updateCoverage: (id: string, body: Partial<InsuranceCoverageInput>) => request<SingleResponse<ApiInsuranceCoverage>>(`${base}/patient-coverages/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  preview: (body: InsurancePreviewInput) => request<SingleResponse<InsurancePreview>>(`${base}/preview`, { method: "POST", body: JSON.stringify(body) }),
  claims: (page = 1, filters: InsuranceClaimFilters = {}, pageSize = 25) => request<PaginatedResponse<ApiInsuranceClaim>>(`${base}/claims${qs({ page, page_size: pageSize, search: filters.search || undefined, status: filters.status || undefined, provider_id: filters.provider_id || undefined, date_from: filters.date_from, date_to: filters.date_to })}`),
  claim: (id: string) => request<SingleResponse<ApiInsuranceClaim>>(`${base}/claims/${encodeURIComponent(id)}`),
  updateClaimNotes: (id: string, notes: string | null) => request<SingleResponse<ApiInsuranceClaim>>(`${base}/claims/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ notes }) }),
  submitClaim: (id: string) => request<SingleResponse<ApiInsuranceClaim>>(`${base}/claims/${encodeURIComponent(id)}/submit`, { method: "POST", body: "{}" }),
  decideClaim: (id: string, body: InsuranceClaimDecision) => request<SingleResponse<ApiInsuranceClaim>>(`${base}/claims/${encodeURIComponent(id)}/decision`, { method: "POST", body: JSON.stringify(body) }),
  payClaim: (id: string, body: InsuranceClaimPayment) => request<SingleResponse<ApiInsuranceClaim>>(`${base}/claims/${encodeURIComponent(id)}/payment`, { method: "POST", body: JSON.stringify(body) }),
  reverseClaimPayment: (id: string, reason: string) => request<SingleResponse<ApiInsuranceClaim>>(`${base}/claims/${encodeURIComponent(id)}/payment/reverse`, { method: "POST", body: JSON.stringify({ reason }) }),
};
