"use client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { downloadFile, qs, request } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

/** Insurance (backend modules/insurance): insurers, their plans and coverage rules, patients' cards, the claims opened at the till and what insurers pay.
 *  At checkout the insurer's share is an "insurance" payment on the sale, so the patient pays only the co-pay. */

export type ClaimStatus = "Pending" | "Submitted" | "Approved" | "PartlyPaid" | "Paid" | "Rejected" | "Cancelled";
export type Relationship = "self" | "spouse" | "child" | "parent" | "other";

/** One of Rwanda's common health insurers, offered to add in one go; `added` when the business already has it. */
export interface CommonInsurer { code: string; name: string; coverage_percent: number; kind: string; description: string; added: boolean }

export interface Insurer {
  id: string; name: string; code: string | null; coverage_percent: number; payment_terms_days: number; maximum_amount: number | null; contact_name: string | null;
  phone: string | null; email: string | null; notes: string | null; is_active: boolean;
  open_claims: number; outstanding: number; overdue: number; cards: number; plans: number;
}
export interface InsurerInput {
  name: string; code?: string | null; coverage_percent: number; payment_terms_days: number; maximum_amount?: number | null; contact_name?: string | null;
  phone?: string | null; email?: string | null; notes?: string | null; is_active?: boolean;
}

export interface InsuranceCard {
  id: string; customer_id: string; customer_name: string | null; provider_id: string; provider_name: string;
  plan_id: string | null; plan_name: string | null; member_number: string; insurance_type: string | null;
  holder_name: string | null; relationship_to_holder: Relationship; coverage_percent: number | null; effective_coverage_percent: number;
  valid_from: string | null; expires_on: string | null; notes: string | null; is_active: boolean; is_primary: boolean; expired: boolean;
  /** Why it can't be used for a sale today; null when it can. */
  unusable_reason: string | null;
  /** When the customer's new card with this insurer took its place; it is kept for its past sales. */
  replaced_at: string | null;
}
export interface CardInput {
  customer_id?: string; provider_id: string; plan_id?: string | null; member_number: string; insurance_type?: string | null; holder_name?: string | null;
  relationship_to_holder: Relationship; coverage_percent?: number | null; valid_from?: string | null; expires_on?: string | null; notes?: string | null;
  is_active?: boolean; is_primary?: boolean;
}

interface Terms { coverage_percent: number; maximum_amount: number | null; valid_from: string | null; valid_until: string | null; notes: string | null; is_active: boolean }
/** One product of an insurer. Optional: an insurer without plans covers its own default share. */
export interface Plan extends Terms { id: string; provider_id: string; provider_name: string; name: string; code: string | null; cards: number; rules: number }
export type PlanInput = Terms & { provider_id?: string; name: string; code: string | null };
/** Another share for one product, one category or everything, for one plan or for every card of the insurer. */
export interface Rule extends Terms {
  id: string; provider_id: string; provider_name: string; plan_id: string | null; plan_name: string | null;
  product_id: string | null; product_name: string | null; category_id: string | null; category_name: string | null;
}
export type RuleInput = Terms & { provider_id: string; plan_id: string | null; product_id: string | null; category_id: string | null };
export interface SetupFilters { q?: string; active?: boolean; provider_id?: string }

export interface PreviewInput {
  card_id: string; customer_id: string; discount?: number; sold_at?: string;
  items: { product_id: string | null; variant_id: string | null; product_name: string; line_total: number }[];
}
/** What the insurer and the patient would each pay for a cart. */
export interface Preview {
  total: number; insurer_amount: number; patient_amount: number; sale_capped: boolean;
  lines: { product_name: string; total: number; percent: number; insurer_amount: number; patient_amount: number; basis: "product" | "category" | "all_products" | "cover"; capped: boolean }[];
}

export interface Claim {
  id: string; reference: string; status: ClaimStatus; provider_id: string; provider_name: string; card_id: string | null;
  customer_id: string | null; customer_name: string | null; order_id: string; order_number: string | null; member_number: string;
  coverage_percent: number; sale_total: number; claimed_amount: number; copay_amount: number; approved_amount: number | null;
  rejected_amount: number; paid_amount: number; outstanding: number; claim_date: string; due_date: string; overdue: boolean;
  insurer_reference: string | null; submitted_at: string | null; decided_at: string | null; rejection_reason: string | null; notes: string | null;
  plan_name: string | null; returned_amount: number;
}
export interface ClaimDetail extends Claim {
  items: { product_name: string; quantity: number; coverage_percent: number; insurer_amount: number; patient_amount: number }[];
  payments: {
    id: string; reference: string; paid_on: string; amount: number; payment_method: string; payment_reference: string | null;
    /** The whole payment, which may cover other claims too. */
    total: number; claims: number; reversed_at: string | null; reversal_reason: string | null;
  }[];
}
export interface InsuranceSummary {
  open_claims: number; outstanding: number; overdue: number; to_send: number; rejected_total: number; received_this_month: number;
  to_send_amount: number; awaiting: number; awaiting_amount: number; to_collect: number; to_collect_amount: number; paid: number; paid_amount: number;
  owed_by: { provider_id: string; provider_name: string; claims: number; amount: number }[];
  setup: Record<"insurers" | "plans" | "rules" | "cards", { total: number; active: number }>;
}
export interface ClaimFilters { status?: string; provider_id?: string; q?: string; overdue?: boolean; date_from?: string; date_to?: string }
export interface DecisionInput { approved_amount: number; reason?: string | null; insurer_reference?: string | null; patient_due_date?: string | null }
export interface RemittanceInput {
  provider_id: string; amount: number; payment_method: "bank" | "mobile" | "cash"; payment_reference?: string | null; paid_on?: string | null;
  notes?: string | null; lines: { claim_id: string; amount: number }[];
}

const base = "/tenants/insurance";
const send = <T,>(path: string, method: string, body: unknown) => request<SingleResponse<T>>(path, { method, body: JSON.stringify(body) });
const setupQuery = (f: SetupFilters) => ({ q: f.q, provider_id: f.provider_id, active: f.active == null ? undefined : String(f.active) });

export const insuranceApi = {
  summary: () => request<SingleResponse<InsuranceSummary>>(`${base}/summary`),
  insurers: (activeOnly = false) => request<SingleResponse<Insurer[]>>(`${base}/providers${qs({ active: activeOnly ? "true" : undefined })}`),
  addInsurer: (body: InsurerInput) => send<Insurer>(`${base}/providers`, "POST", body),
  commonInsurers: () => request<SingleResponse<CommonInsurer[]>>(`${base}/providers/common`),
  addCommonInsurers: (codes: string[]) => send<{ added: string[]; skipped: number }>(`${base}/providers/common`, "POST", { codes }),
  updateInsurer: (id: string, body: Partial<InsurerInput>) => send<Insurer>(`${base}/providers/${id}`, "PATCH", body),
  cards: (f: { customer_id?: string; provider_id?: string; q?: string } = {}) => request<SingleResponse<InsuranceCard[]>>(`${base}/cards${qs(f)}`),
  addCard: (body: CardInput) => send<InsuranceCard>(`${base}/cards`, "POST", body),
  claims: (f: ClaimFilters, page: number, pageSize: number) =>
    request<PaginatedResponse<Claim>>(`${base}/claims${qs({ status: f.status, provider_id: f.provider_id, q: f.q, overdue: f.overdue ? "true" : undefined, date_from: f.date_from, date_to: f.date_to, page, page_size: pageSize })}`),
  /** The report an insurer asks for: one row per medicine sold, with its batch number (Excel). */
  generalReport: (f: ClaimFilters) => downloadFile(`${base}/claims/general-report${qs({ status: f.status, provider_id: f.provider_id, q: f.q, overdue: f.overdue ? "true" : undefined, date_from: f.date_from, date_to: f.date_to })}`, "general-report.xlsx"),
  claim: (id: string) => request<SingleResponse<ClaimDetail>>(`${base}/claims/${id}`),
  submit: (claimIds: string[], insurerReference?: string | null) =>
    send<{ submitted: number }>(`${base}/claims/submit`, "POST", { claim_ids: claimIds, insurer_reference: insurerReference || null }),
  decide: (id: string, body: DecisionInput) =>
    send<ClaimDetail>(`${base}/claims/${id}/decision`, "POST", body),
  saveNotes: (id: string, notes: string | null) => send<ClaimDetail>(`${base}/claims/${id}`, "PATCH", { notes }),
  undoPayment: (id: string, reason: string) => send<{ id: string; reference: string; amount: number; claims: number }>(`${base}/remittances/${id}/reverse`, "POST", { reason }),
  preview: (body: PreviewInput) => send<Preview>(`${base}/preview`, "POST", body),
  plans: (f: SetupFilters, page = 1, pageSize = 25) => request<PaginatedResponse<Plan>>(`${base}/plans${qs({ ...setupQuery(f), page, page_size: pageSize })}`),
  addPlan: (body: PlanInput) => send<Plan>(`${base}/plans`, "POST", body),
  updatePlan: (id: string, body: Partial<PlanInput>) => send<Plan>(`${base}/plans/${id}`, "PATCH", body),
  rules: (f: SetupFilters, page = 1, pageSize = 25) => request<PaginatedResponse<Rule>>(`${base}/rules${qs({ ...setupQuery(f), page, page_size: pageSize })}`),
  addRule: (body: RuleInput) => send<Rule>(`${base}/rules`, "POST", body),
  updateRule: (id: string, body: Partial<RuleInput>) => send<Rule>(`${base}/rules/${id}`, "PATCH", body),
  recordPayment: (body: RemittanceInput) => send<{ id: string; reference: string; amount: number; claims: number }>(`${base}/remittances`, "POST", body),
};

const KEY = ["insurance"] as const;

export const useInsuranceSummary = () => useQuery({ queryKey: [...KEY, "summary"], queryFn: () => insuranceApi.summary().then((r) => r.data) });
export const useInsurers = (activeOnly = false) =>
  useQuery({ queryKey: [...KEY, "insurers", activeOnly], queryFn: () => insuranceApi.insurers(activeOnly).then((r) => r.data), staleTime: 30_000 });
export const useCommonInsurers = (enabled = true) =>
  useQuery({ queryKey: [...KEY, "insurers", "common"], queryFn: () => insuranceApi.commonInsurers().then((r) => r.data), enabled, staleTime: 30_000 });
export const useInsuranceCards = (f: { customer_id?: string; provider_id?: string; q?: string } = {}, enabled = true) =>
  useQuery({ queryKey: [...KEY, "cards", f], queryFn: () => insuranceApi.cards(f).then((r) => r.data), enabled, placeholderData: keepPreviousData });
export const useClaims = (f: ClaimFilters, page: number, pageSize = 25) =>
  useQuery({ queryKey: [...KEY, "claims", f, page, pageSize], queryFn: () => insuranceApi.claims(f, page, pageSize).then((r) => r.data), placeholderData: keepPreviousData });
export const useClaim = (id: string | null) =>
  useQuery({ queryKey: [...KEY, "claim", id], queryFn: () => insuranceApi.claim(id!).then((r) => r.data), enabled: !!id });

export const usePlans = (f: SetupFilters, page = 1, pageSize = 25, enabled = true) =>
  useQuery({ queryKey: [...KEY, "plans", f, page, pageSize], queryFn: () => insuranceApi.plans(f, page, pageSize).then((r) => r.data), enabled, placeholderData: keepPreviousData });
export const useRules = (f: SetupFilters, page = 1, pageSize = 25) =>
  useQuery({ queryKey: [...KEY, "rules", f, page, pageSize], queryFn: () => insuranceApi.rules(f, page, pageSize).then((r) => r.data), placeholderData: keepPreviousData });
/** One customer's cards. Never shows another customer's while a new one loads. */
export const useCustomerCards = (customerId: string | null, enabled = true) =>
  useQuery({ queryKey: [...KEY, "cards", { customer_id: customerId }], queryFn: () => insuranceApi.cards({ customer_id: customerId! }).then((r) => r.data), enabled: enabled && !!customerId });
/** Cards found by their number, or by the patient's name or phone. */
export const useCardSearch = (q: string, enabled = true) =>
  useQuery({ queryKey: [...KEY, "cards", { q }], queryFn: () => insuranceApi.cards({ q }).then((r) => r.data), enabled: enabled && q.length >= 3 });
/** The split of the current cart, never an earlier one's. */
export const useInsurancePreview = (input: PreviewInput | null) =>
  useQuery({ queryKey: [...KEY, "preview", input], queryFn: () => insuranceApi.preview(input!).then((r) => r.data), enabled: !!input, staleTime: 0, retry: false });

/** Every insurance write refreshes the whole module, and what a decision or payment moves: the sale, the customer's debt and the books. */
export function useInsuranceRefresh() {
  const client = useQueryClient();
  return () => Promise.all([KEY, ["sales", "orders"], ["sales", "customers"], ["debts"], ["accounting"]].map((queryKey) => client.invalidateQueries({ queryKey })));
}

export function useInsuranceMutation<A, R>(fn: (args: A) => Promise<R>) {
  const refresh = useInsuranceRefresh();
  return useMutation({ mutationFn: fn, onSuccess: () => refresh() });
}
