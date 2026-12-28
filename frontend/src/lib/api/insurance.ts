"use client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { qs, request } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

/** Insurance (backend modules/insurance): insurers, patients' cards, the claims opened at the till and what insurers pay.
 *  At checkout the insurer's share is an "insurance" payment on the sale, so the patient pays only the co-pay. */

export type ClaimStatus = "Pending" | "Submitted" | "Approved" | "PartlyPaid" | "Paid" | "Rejected" | "Cancelled";
export type Relationship = "self" | "spouse" | "child" | "parent" | "other";

export interface Insurer {
  id: string; name: string; code: string | null; coverage_percent: number; payment_terms_days: number;
  phone: string | null; email: string | null; notes: string | null; is_active: boolean;
  open_claims: number; outstanding: number; overdue: number; cards: number;
}
export interface InsurerInput {
  name: string; code?: string | null; coverage_percent: number; payment_terms_days: number;
  phone?: string | null; email?: string | null; notes?: string | null; is_active?: boolean;
}

export interface InsuranceCard {
  id: string; customer_id: string; customer_name: string | null; provider_id: string; provider_name: string; member_number: string;
  holder_name: string | null; relationship_to_holder: Relationship; coverage_percent: number | null; effective_coverage_percent: number;
  expires_on: string | null; is_active: boolean; expired: boolean;
}
export interface CardInput {
  customer_id?: string; provider_id: string; member_number: string; holder_name?: string | null; relationship_to_holder: Relationship;
  coverage_percent?: number | null; expires_on?: string | null; is_active?: boolean;
}

export interface Claim {
  id: string; reference: string; status: ClaimStatus; provider_id: string; provider_name: string; card_id: string | null;
  customer_id: string | null; customer_name: string | null; order_id: string; order_number: string | null; member_number: string;
  coverage_percent: number; sale_total: number; claimed_amount: number; copay_amount: number; approved_amount: number | null;
  rejected_amount: number; paid_amount: number; outstanding: number; claim_date: string; due_date: string; overdue: boolean;
  insurer_reference: string | null; submitted_at: string | null; decided_at: string | null; rejection_reason: string | null; notes: string | null;
}
export interface ClaimDetail extends Claim {
  payments: { reference: string; paid_on: string; amount: number; payment_method: string; payment_reference: string | null }[];
}
export interface InsuranceSummary {
  open_claims: number; outstanding: number; overdue: number; to_send: number; rejected_total: number; received_this_month: number;
}
export interface ClaimFilters { status?: string; provider_id?: string; q?: string; overdue?: boolean }
export interface RemittanceInput {
  provider_id: string; amount: number; payment_method: "bank" | "mobile" | "cash"; payment_reference?: string | null; paid_on?: string | null;
  notes?: string | null; lines: { claim_id: string; amount: number }[];
}

const base = "/tenants/insurance";
const send = <T,>(path: string, method: string, body: unknown) => request<SingleResponse<T>>(path, { method, body: JSON.stringify(body) });

export const insuranceApi = {
  summary: () => request<SingleResponse<InsuranceSummary>>(`${base}/summary`),
  insurers: (activeOnly = false) => request<SingleResponse<Insurer[]>>(`${base}/providers${qs({ active: activeOnly ? "true" : undefined })}`),
  addInsurer: (body: InsurerInput) => send<Insurer>(`${base}/providers`, "POST", body),
  updateInsurer: (id: string, body: Partial<InsurerInput>) => send<Insurer>(`${base}/providers/${id}`, "PATCH", body),
  cards: (f: { customer_id?: string; provider_id?: string; q?: string } = {}) => request<SingleResponse<InsuranceCard[]>>(`${base}/cards${qs(f)}`),
  addCard: (body: CardInput) => send<InsuranceCard>(`${base}/cards`, "POST", body),
  updateCard: (id: string, body: Partial<CardInput>) => send<InsuranceCard>(`${base}/cards/${id}`, "PATCH", body),
  claims: (f: ClaimFilters, page: number, pageSize: number) =>
    request<PaginatedResponse<Claim>>(`${base}/claims${qs({ status: f.status, provider_id: f.provider_id, q: f.q, overdue: f.overdue ? "true" : undefined, page, page_size: pageSize })}`),
  claim: (id: string) => request<SingleResponse<ClaimDetail>>(`${base}/claims/${id}`),
  submit: (claimIds: string[], insurerReference?: string | null) =>
    send<{ submitted: number }>(`${base}/claims/submit`, "POST", { claim_ids: claimIds, insurer_reference: insurerReference || null }),
  decide: (id: string, body: { approved_amount: number; reason?: string | null; insurer_reference?: string | null }) =>
    send<ClaimDetail>(`${base}/claims/${id}/decision`, "POST", body),
  recordPayment: (body: RemittanceInput) => send<{ id: string; reference: string; amount: number; claims: number }>(`${base}/remittances`, "POST", body),
};

const KEY = ["insurance"] as const;

export const useInsuranceSummary = () => useQuery({ queryKey: [...KEY, "summary"], queryFn: () => insuranceApi.summary().then((r) => r.data) });
export const useInsurers = (activeOnly = false) =>
  useQuery({ queryKey: [...KEY, "insurers", activeOnly], queryFn: () => insuranceApi.insurers(activeOnly).then((r) => r.data), staleTime: 30_000 });
export const useInsuranceCards = (f: { customer_id?: string; provider_id?: string; q?: string } = {}, enabled = true) =>
  useQuery({ queryKey: [...KEY, "cards", f], queryFn: () => insuranceApi.cards(f).then((r) => r.data), enabled, placeholderData: keepPreviousData });
export const useClaims = (f: ClaimFilters, page: number, pageSize = 25) =>
  useQuery({ queryKey: [...KEY, "claims", f, page, pageSize], queryFn: () => insuranceApi.claims(f, page, pageSize).then((r) => r.data), placeholderData: keepPreviousData });
export const useClaim = (id: string | null) =>
  useQuery({ queryKey: [...KEY, "claim", id], queryFn: () => insuranceApi.claim(id!).then((r) => r.data), enabled: !!id });

/** Every insurance write refreshes the whole module (claims, insurers' totals and the summary move together). */
export function useInsuranceRefresh() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: KEY });
}

export function useInsuranceMutation<A, R>(fn: (args: A) => Promise<R>) {
  const refresh = useInsuranceRefresh();
  return useMutation({ mutationFn: fn, onSuccess: () => refresh() });
}
