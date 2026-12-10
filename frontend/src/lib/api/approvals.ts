import { request, qs } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

export type ApprovalKind = "price_change" | "stock_adjustment" | "stock_transfer" | "debt_over_limit" | "sale_void";
export type ApprovalStatus = "pending" | "approved" | "rejected" | "cancelled";
export interface ApprovalRequest {
  id: string; kind: ApprovalKind; status: ApprovalStatus; title: string; reason: string | null; payload: Record<string, unknown>;
  branch_id: string | null; subject_id: string | null; requested_by: string | null; requested_by_id: string | null; requested_at: string | null;
  decided_by: string | null; decided_at: string | null; decision_note: string | null; self_approved?: boolean;
  reference?: string | null; execution_status?: "waiting" | "executed" | "failed" | null; executed_at?: string | null; execution_error?: string | null; result_ref?: string | null;
}
export type RequestSource = "approval" | "expense" | "requisition" | "leave";
export type RequestTab = "mine" | "submitted" | "pending" | "approved" | "rejected" | "completed" | "all";
export type RequestStatusFilter = "" | "pending" | "approved" | "completed" | "failed" | "rejected" | "cancelled";
/** One request from any module, as Approval Management lists it. */
export interface RequestRow {
  source: RequestSource; id: string; reference: string | null; type: string; kind: string; title: string;
  status: "pending" | "approved" | "rejected" | "cancelled"; execution: "waiting" | "executed" | "failed" | null;
  requested_by: string | null; requested_by_id: string | null; requested_at: string | null; decided_by: string | null; decided_at: string | null;
  branch_id: string | null; amount: number | null; impact: string | null; can_decide: boolean; link: string; self_approved?: boolean;
}
export interface RequestDetail {
  request: RequestRow & Partial<ApprovalRequest> & { can_retry?: boolean; execution_status?: string | null; execution_error?: string | null; executed_at?: string | null; result_ref?: string | null };
  timeline: { at: string; by: string | null; action: string; summary: string }[];
}
export interface RequestHistoryRow { at: string; by: string | null; action: string; summary: string; entity: string; entity_id: string | null }
export interface ApprovalSummary { can_decide: boolean; pending: number; mine_pending: number; credit_awaiting: number }
export interface NewApproval { kind: "price_change" | "stock_adjustment"; subject_id: string; variant_id?: string | null; branch_id?: string | null; new_price?: number; new_stock?: number; reason: string }

export const KIND_LABEL: Record<ApprovalKind, string> = { price_change: "Price change", stock_adjustment: "Stock adjustment", stock_transfer: "Stock transfer", debt_over_limit: "Debt over the limit", sale_void: "Void a sale" };

export const approvalsApi = {
  list: (page = 1, filters: { status?: ApprovalStatus; kind?: string; mine?: boolean } = {}) =>
    request<PaginatedResponse<ApprovalRequest>>(`/tenants/approvals${qs({ page, page_size: 25, status: filters.status, kind: filters.kind, mine: filters.mine ? "true" : undefined })}`),
  summary: () => request<SingleResponse<ApprovalSummary>>("/tenants/approvals/summary"),
  create: (data: NewApproval) => request<SingleResponse<ApprovalRequest>>("/tenants/approvals", { method: "POST", body: JSON.stringify(data) }),
  approve: (id: string, note?: string) => request<SingleResponse<ApprovalRequest>>(`/tenants/approvals/${id}/approve`, { method: "POST", body: JSON.stringify({ note: note || null }) }),
  reject: (id: string, note: string) => request<SingleResponse<ApprovalRequest>>(`/tenants/approvals/${id}/reject`, { method: "POST", body: JSON.stringify({ note }) }),
  workspace: (page: number, f: { tab: RequestTab; search?: string; source?: string; status?: string; branch_id?: string; from_date?: string; to_date?: string }) =>
    request<PaginatedResponse<RequestRow>>(`/tenants/approvals/workspace${qs({ page, page_size: 25, ...f })}`),
  detail: (source: RequestSource, id: string) => request<SingleResponse<RequestDetail>>(`/tenants/approvals/workspace/${source}/${id}`),
  workspaceSummary: () => request<SingleResponse<{ pending: number; approved: number; rejected: number; overdue: number; mine: number }>>("/tenants/approvals/workspace/summary"),
  history: (page: number) => request<PaginatedResponse<RequestHistoryRow>>(`/tenants/approvals/workspace/history${qs({ page, page_size: 25 })}`),
  retry: (id: string) => request<SingleResponse<ApprovalRequest>>(`/tenants/approvals/${id}/retry`, { method: "POST" }),
  cancel: (id: string) => request<SingleResponse<ApprovalRequest>>(`/tenants/approvals/${id}/cancel`, { method: "POST" }),
};
