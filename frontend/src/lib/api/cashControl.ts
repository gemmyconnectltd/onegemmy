"use client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { downloadFile, qs, request } from "./client";
import type { SingleResponse } from "./types";

/** Undeposited funds: till cash from the moment it is collected until it is banked or explained (backend service/cash_control.py).
 *  Money comes back as decimal strings. */
export type Money = string;
export type Reason = "bank_closed" | "security" | "operating_cash" | "banking_challenge" | "other";
/** A case's lifecycle; its review and its deposit progress are separate (Overdue is worked out from the date and balance). */
export type CaseStatus = "open" | "closed" | "reversed";
export type ReviewStatus = "draft" | "pending_review" | "approved" | "rejected" | "clarification";
export type DepositProgress = "held" | "partial" | "deposited";
export type DepositStatus = "pending" | "confirmed" | "rejected" | "reversed";
export type CollectionStatus = "held" | "partly_banked" | "reserved" | "banked" | "reversed";

export interface Can { sees_all: boolean; deposit: boolean; confirm: boolean; review: boolean; configure: boolean; reconcile: boolean }
export interface Policy {
  tracking_from: string; approval_threshold: Money; manager_limit: Money | null; max_retention_days: number; escalate_after_days: number;
  explanation_min: number; evidence_reasons: Reason[]; independent_approval: boolean; confirm_deposits: boolean; aging_bands: number[];
  approve_comment_above: Money | null; till_variance_threshold: Money;
}
export interface Options {
  deposit_accounts: { id: string; name: string; kind: string }[]; cash_accounts: { id: string; name: string }[];
  branches: { id: string; name: string }[]; cashiers: { id: string; name: string }[]; reasons: { value: Reason; label: string }[];
  policy: Policy; can: Can; me: string;
}
export interface Collection {
  id: string; receipt: string; order_id: string; sale: string; paid_at: string; business_date: string; branch_id: string | null; branch: string | null;
  cashier_id: string | null; cashier: string | null; collected: Money; banked: Money; pending: Money; outstanding: Money; available: Money;
  status: CollectionStatus; batch: string;
}
export interface CaseBrief {
  id: string; reference: string; status: CaseStatus; review_status: ReviewStatus; deposit_progress: DepositProgress; overdue: boolean; escalated: boolean;
  reason: Reason; reason_label: string; explanation: string; expected_date: string; retained: Money; outstanding: Money; deposited: Money; needs_review: boolean;
}
export interface Batch {
  key: string; business_date: string; branch_id: string | null; branch: string | null; cashier_id: string | null; cashier: string | null;
  collections: number; collected: Money; banked: Money; pending: Money; outstanding: Money; available: Money; first_at: string; last_at: string;
  age_days: number; case: CaseBrief | null; cases: number; needs_explanation: boolean;
  /** Held cash no case explains yet (collected after the batch's last case was opened). */
  unexplained: Money;
}
export interface CollectionDetail extends Collection {
  deposits: { id: string; reference: string; deposit_date: string; status: DepositStatus; amount: Money; bank_reference: string | null }[];
  case: CaseBrief | null;
}
export interface Activity { kind: "collection" | "deposit" | "decision" | "reconciliation" | "reversal"; detail?: string | null; at: string; title: string; who: string | null; branch: string | null; amount: Money; status?: string; ref: string | null }
export interface CaseRow extends CaseBrief {
  next_action: string | null; review_blocked: string | null;
  branch: string | null; cashier: string | null; cashier_id: string | null; reviewer: string | null; reviewer_id: string | null;
  prepared_by: string | null; prepared_by_id: string | null; business_date: string; collected: Money; banked: Money; age_days: number; created_at: string;
}
export interface CaseEvent { id: string; kind: string; actor: string | null; comment: string | null; data: Record<string, unknown> | null; at: string }
export interface CaseDetail extends CaseBrief {
  branch_id: string | null; branch: string | null; cashier_id: string | null; cashier: string | null; business_date: string; collected: Money; banked: Money;
  pending: Money; prepared_by: string | null; reviewer_id: string | null; reviewer: string | null; decided_by: string | null; decided_at: string | null;
  created_at: string; closed_at: string | null; age_days: number; evidence: { name: string; type: string } | null; evidence_required: boolean;
  events: CaseEvent[]; collections: Collection[]; covers_from: string | null; covers_until: string;
  reviews: { id: string; reviewer: string | null; decision: "approved" | "rejected" | "clarification"; comments: string | null; reviewed_at: string }[];
  review_blocked: string | null; comment_required_from: Money | null;
  deposits: { id: string; reference: string; deposit_date: string; status: DepositStatus; amount: Money; for_batch: Money; bank_reference: string | null }[];
  can: { review: boolean; respond: boolean; submit: boolean };
}
export interface DepositRow {
  id: string; reference: string; status: DepositStatus; deposit_date: string; amount: Money; branch: string | null; bank_account: string | null;
  bank_reference: string | null; created_by: string | null; created_at: string; slip: boolean;
}
export interface DepositDetail {
  id: string; reference: string; status: DepositStatus; branch_id: string | null; branch: string | null; deposit_date: string; amount: Money;
  bank_account_id: string; bank_account: string | null; cash_account: string | null; bank_reference: string | null; notes: string | null;
  created_by: string | null; created_at: string; confirmed_by: string | null; confirmed_at: string | null; reversed_by: string | null;
  reversed_at: string | null; reason: string | null; journal: string | null; reversal_journal: string | null; slip: { name: string; type: string } | null;
  cases: { id: string; reference: string; status: CaseStatus; review_status: ReviewStatus }[];
  allocations: { payment_id: string; receipt: string; sale: string; paid_at: string; cashier: string | null; amount: Money }[];
  can: { confirm: boolean; reject: boolean; reverse: boolean; attach: boolean };
}
export interface Reconciliation {
  id: string; reference: string; branch_id: string | null; branch: string | null; as_of: string; system_balance: Money; undeposited: Money;
  deposits_confirmed: Money; counted: Money; variance: Money; deposit_reference: string | null; explanation: string | null;
  status: "submitted" | "signed_off" | "returned"; prepared_by: string | null; reviewed_by: string | null; reviewed_at: string | null;
  review_comment: string | null; created_at: string; can_review: boolean;
}
export interface Dashboard {
  period: { start: string; end: string }; today: string; tracking_from: string; can: Can;
  kpis: { collected: Money; banked: Money; collections: number; undeposited: Money; batches_held: number; pending_approval: Money; pending_count: number;
          overdue: Money; overdue_count: number; deposits_today: Money; deposits_today_count: number; unexplained: Money; unexplained_count: number };
  by_branch: { id: string | null; name: string; collected: Money; banked: Money; outstanding: Money }[];
  by_cashier: { id: string | null; name: string; collected: Money; banked: Money; outstanding: Money }[];
  pending: CaseRow[]; overdue: CaseRow[]; upcoming: CaseRow[]; unexplained: Batch[]; recent_deposits: DepositRow[]; recent_batches: Batch[];
  activity: Activity[];
}
export interface Inbox { review: CaseRow[]; mine: CaseRow[]; deposits: DepositRow[]; reconciliations: Reconciliation[]; can: Can;
  /** Till closings with a difference to review, the cashier's own closings sent back, and cash waiting for this person's acknowledgement. */
  tills: TillSession[]; my_tills: TillSession[]; acknowledgements: CashMove[];
  /** The one "pending approval" figure: open cases waiting on a review step. */
  pending: { count: number; amount: Money };
  /** Everything waiting on this person (the Approvals badge). */
  waiting: number }
export interface Filters { variance?: boolean; batch?: string; branch_id?: string; cashier_id?: string; start?: string; end?: string; search?: string; status?: string; reason?: string; band?: string; open_only?: boolean }
export interface Paged<T, S = Record<string, Money>> { items: T[]; total: number; page: number; page_size: number; summary?: S }
export type ReportKind = "aging" | "deposits" | "approvals" | "branches" | "cashiers" | "reconciliations" | "till_sessions" | "till_variances" | "handovers";
export interface RetentionInput { reason: Reason; explanation: string; expected_date: string; reviewer_id?: string | null }
export interface DepositInput {
  client_key: string; payment_ids?: string[]; batch_keys?: string[]; amount: string; bank_account_id: string; cash_account_id?: string | null;
  deposit_date: string; bank_reference?: string; notes?: string; retention?: RetentionInput | null;
  /** The till handover this cash came from (keeps the chain from the till to the bank). */
  handover_id?: string | null;
}

const base = "/tenants/accounting/cash-control";
const params = (f: Filters = {}, extra: Record<string, string | number | undefined> = {}) =>
  qs({ ...Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v === true ? "true" : v === false || v === "" ? undefined : v])), ...extra });
const upload = (path: string, file: File) => { const body = new FormData(); body.append("file", file); return request<SingleResponse<unknown>>(path, { method: "PUT", body }); };
const post = <T,>(path: string, body: unknown) => request<SingleResponse<T>>(path, { method: "POST", body: JSON.stringify(body) });

export const cashControlApi = {
  options: () => request<SingleResponse<Options>>(`${base}/options`),
  dashboard: (start?: string, end?: string) => request<SingleResponse<Dashboard>>(`${base}/dashboard${qs({ start, end })}`),
  collections: (f: Filters, page: number, pageSize: number, sort = "-paid_at") =>
    request<SingleResponse<Paged<Collection>>>(`${base}/collections${params(f, { page, page_size: pageSize, sort })}`),
  collection: (id: string) => request<SingleResponse<CollectionDetail>>(`${base}/collections/${id}`),
  batches: (f: Filters) => request<SingleResponse<Batch[]>>(`${base}/batches${params(f)}`),
  deposits: (f: Filters, page: number, pageSize: number) => request<SingleResponse<Paged<DepositRow>>>(`${base}/deposits${params(f, { page, page_size: pageSize })}`),
  deposit: (id: string) => request<SingleResponse<DepositDetail>>(`${base}/deposits/${id}`),
  createDeposit: (body: DepositInput) => post<DepositDetail>(`${base}/deposits`, body),
  decideDeposit: (id: string, action: "confirm" | "reject" | "reverse", reason?: string) => post<DepositDetail>(`${base}/deposits/${id}/decision`, { action, reason }),
  attachSlip: (id: string, file: File) => upload(`${base}/deposits/${id}/slip`, file),
  slip: (id: string, name: string) => downloadFile(`${base}/deposits/${id}/slip`, name),
  cases: (f: Filters, page: number, pageSize: number) => request<SingleResponse<Paged<CaseRow, { counts: Record<string, number> }>>>(`${base}/cases${params(f, { page, page_size: pageSize })}`),
  case: (id: string) => request<SingleResponse<CaseDetail>>(`${base}/cases/${id}`),
  openCase: (body: RetentionInput & { client_key: string; batch_key: string; submit?: boolean }) => post<CaseDetail>(`${base}/cases`, body),
  submitCase: (id: string) => post<CaseDetail>(`${base}/cases/${id}/submit`, {}),
  decideCase: (id: string, action: "approve" | "reject" | "clarify", comment?: string) => post<CaseDetail>(`${base}/cases/${id}/decision`, { action, comment }),
  respondCase: (id: string, body: { comment: string; expected_date?: string | null; resubmit?: boolean }) => post<CaseDetail>(`${base}/cases/${id}/notes`, body),
  attachEvidence: (id: string, file: File) => upload(`${base}/cases/${id}/evidence`, file),
  evidence: (id: string, name: string) => downloadFile(`${base}/cases/${id}/evidence`, name),
  reviewers: (branchId?: string | null, cashierId?: string | null) => request<SingleResponse<{ id: string; name: string; role: string | null; email: string }[]>>(`${base}/reviewers${qs({ branch_id: branchId ?? undefined, cashier_id: cashierId ?? undefined })}`),
  inbox: () => request<SingleResponse<Inbox>>(`${base}/inbox`),
  reconciliations: (f: Filters, page: number, pageSize: number) => request<SingleResponse<Paged<Reconciliation>>>(`${base}/reconciliations${params(f, { page, page_size: pageSize })}`),
  preview: (asOf: string, branchId?: string | null) => request<SingleResponse<{ cash_account_id: string; cash_account: string; system_balance: Money; undeposited: Money; deposits_confirmed: Money; deposits: DepositRow[] }>>(`${base}/reconciliations/preview${qs({ as_of: asOf, branch_id: branchId ?? undefined })}`),
  reconcile: (body: { client_key: string; branch_id?: string | null; as_of: string; counted: string; deposit_reference?: string; explanation?: string }) => post<Reconciliation>(`${base}/reconciliations`, body),
  reviewReconciliation: (id: string, action: "sign_off" | "return", comment?: string) => post<Reconciliation>(`${base}/reconciliations/${id}/review`, { action, comment }),
  report: <T = Record<string, unknown>>(kind: ReportKind, f: Filters) => request<SingleResponse<T>>(`${base}/reports/${kind}${params(f)}`),
  policy: () => request<SingleResponse<Policy & { reasons: { value: Reason; label: string }[]; can: Can }>>(`${base}/policy`),
  savePolicy: (body: Omit<Policy, "tracking_from"> & { tracking_from?: string }) => request<SingleResponse<Policy>>(`${base}/policy`, { method: "PUT", body: JSON.stringify(body) }),
};

const KEY = ["cash-control"] as const;
export const useCashOptions = () => useQuery({ queryKey: [...KEY, "options"], queryFn: () => cashControlApi.options().then(r => r.data), staleTime: 60_000 });
export const useCashDashboard = (start?: string, end?: string) =>
  useQuery({ queryKey: [...KEY, "dashboard", start, end], queryFn: () => cashControlApi.dashboard(start, end).then(r => r.data), placeholderData: keepPreviousData });
export const useCashCollections = (f: Filters, page: number, pageSize: number, sort: string) =>
  useQuery({ queryKey: [...KEY, "collections", f, page, pageSize, sort], queryFn: () => cashControlApi.collections(f, page, pageSize, sort).then(r => r.data), placeholderData: keepPreviousData });
export const useCashCollection = (id: string | null) => useQuery({ queryKey: [...KEY, "collection", id], queryFn: () => cashControlApi.collection(id!).then(r => r.data), enabled: !!id });
export const useCashBatches = (f: Filters, enabled = true) =>
  useQuery({ queryKey: [...KEY, "batches", f], queryFn: () => cashControlApi.batches(f).then(r => r.data), enabled, placeholderData: keepPreviousData });
export const useCashDeposits = (f: Filters, page: number, pageSize: number) =>
  useQuery({ queryKey: [...KEY, "deposits", f, page, pageSize], queryFn: () => cashControlApi.deposits(f, page, pageSize).then(r => r.data), placeholderData: keepPreviousData });
export const useCashDeposit = (id: string | null) => useQuery({ queryKey: [...KEY, "deposit", id], queryFn: () => cashControlApi.deposit(id!).then(r => r.data), enabled: !!id });
export const useCashCases = (f: Filters, page: number, pageSize: number) =>
  useQuery({ queryKey: [...KEY, "cases", f, page, pageSize], queryFn: () => cashControlApi.cases(f, page, pageSize).then(r => r.data), placeholderData: keepPreviousData });
export const useCashCase = (id: string | null) => useQuery({ queryKey: [...KEY, "case", id], queryFn: () => cashControlApi.case(id!).then(r => r.data), enabled: !!id });
export const useCashReviewers = (branchId: string | null | undefined, enabled = true, cashierId?: string | null) =>
  useQuery({ queryKey: [...KEY, "reviewers", branchId, cashierId], queryFn: () => cashControlApi.reviewers(branchId, cashierId).then(r => r.data), enabled });
export const useCashInbox = () => useQuery({ queryKey: [...KEY, "inbox"], queryFn: () => cashControlApi.inbox().then(r => r.data) });
/** The shared pending-approval selector (badge, overview KPI): one query, refreshed by every cash change. */
export const usePendingSummary = () => {
  const q = useCashInbox();
  return { pending: q.data?.pending, waiting: q.data?.waiting ?? 0, loading: q.isLoading };
};
export const useCashReconciliations = (f: Filters, page: number, pageSize: number) =>
  useQuery({ queryKey: [...KEY, "reconciliations", f, page, pageSize], queryFn: () => cashControlApi.reconciliations(f, page, pageSize).then(r => r.data), placeholderData: keepPreviousData });
export const useCashPreview = (asOf: string, branchId: string | null | undefined, enabled: boolean) =>
  useQuery({ queryKey: [...KEY, "preview", asOf, branchId], queryFn: () => cashControlApi.preview(asOf, branchId).then(r => r.data), enabled });
export const useCashReport = <T,>(kind: ReportKind, f: Filters) =>
  useQuery({ queryKey: [...KEY, "report", kind, f], queryFn: () => cashControlApi.report<T>(kind, f).then(r => r.data), placeholderData: keepPreviousData });
export const useCashPolicy = () => useQuery({ queryKey: [...KEY, "policy"], queryFn: () => cashControlApi.policy().then(r => r.data) });

/** Every change refreshes the whole section (and the ledger views that read the same cash accounts). */
export function useCashMutation<A, R>(fn: (args: A) => Promise<R>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: KEY });
      void client.invalidateQueries({ queryKey: ["accounting"] });
      void client.invalidateQueries({ queryKey: ["financial-workspace"] });
    },
  });
}

/** One key per submit: a double click or a retried request is recognised by the server and never records twice. */
export const newClientKey = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`);

// ── Till Management ──────────────────────────────────────────────────────────
export interface TillFigures {
  opening_float: Money; cash_sales: Money; cash_sales_count: number; cash_refunds: Money; cash_refunds_count: number; cash_expenses: Money;
  cash_expenses_count: number; deposits: Money; deposits_count: number; cash_in: Money; cash_in_pending: Money; drops: Money; expected: Money;
}
export type TillReview = "none" | "pending_review" | "approved" | "rejected" | "clarification";
export interface TillSession {
  id: string; reference: string; till: string; branch_id: string | null; branch: string | null; cashier_id: string; cashier: string | null;
  opened_at: string; opened_by: string | null; opening_float: Money; status: "open" | "closed"; closed_at: string | null; closed_by: string | null;
  expected: Money; counted: Money | null; variance: Money | null; variance_reason: string | null; review_status: TillReview;
  reviewed_by: string | null; reviewed_at: string | null; review_comment: string | null; figures: Partial<TillFigures>;
}
export type MovementKind = "float_in" | "drop" | "handover";
export interface CashMove {
  id: string; reference: string; kind: MovementKind; kind_label: string; amount: Money; session_id: string | null; from: string | null; to: string | null;
  to_location: string | null; reason: string | null; created_by: string | null; created_at: string; ack_status: "pending" | "acknowledged" | "disputed";
  acknowledged_by: string | null; acknowledged_at: string | null; acknowledged_amount: Money | null; ack_note: string | null; difference: Money | null;
  waiting_for: string | null; can_acknowledge: boolean; branch?: string | null; till?: string | null; session_reference?: string | null;
}
export interface TillDetail extends TillSession {
  live: TillFigures; movements: CashMove[]; sales: { id: string; receipt: string; sale: string; at: string; amount: Money }[]; payment_ids: string[];
  deposits_from_handover: { id: string; reference: string; amount: Money; status: DepositStatus; handover_id: string }[];
  review_blocked: string | null; can: { move: boolean; close: boolean; review: boolean; respond: boolean };
}
export interface TillOverview {
  can: Can; open: TillSession[]; review: TillSession[]; variances: TillSession[]; handovers_pending: CashMove[];
  kpis: { open_tills: number; cash_in_tills: Money; cash_sales_open: Money; pending_closures: number; variance_total: Money; variances: number;
          pending_handovers: number; pending_handover_amount: Money };
}
export interface TillOptions { people: { id: string; name: string; email: string; branch_ids: string[] | null }[]; till_labels: string[]; me: string; can_open_for_others: boolean }
export interface TillFilters { status?: "open" | "closed"; branch_id?: string; cashier_id?: string; review?: TillReview; variance?: boolean; start?: string; end?: string }

export const tillApi = {
  overview: () => request<SingleResponse<TillOverview>>(`${base}/tills/overview`),
  options: () => request<SingleResponse<TillOptions>>(`${base}/tills/options`),
  list: (f: TillFilters, page: number, pageSize: number) => request<SingleResponse<Paged<TillSession>>>(`${base}/tills${params(f as Filters, { page, page_size: pageSize })}`),
  get: (id: string) => request<SingleResponse<TillDetail>>(`${base}/tills/${id}`),
  open: (body: { client_key: string; till_label: string; branch_id?: string | null; cashier_id?: string | null; opening_float: string }) => post<TillDetail>(`${base}/tills`, body),
  move: (id: string, body: { client_key: string; kind: "float_in" | "drop"; amount: string; from_user_id?: string | null; to_user_id?: string | null; to_location?: string | null; reason: string }) =>
    post<TillDetail>(`${base}/tills/${id}/movements`, body),
  close: (id: string, body: { counted: string; variance_reason?: string | null; handover?: { amount: string; to_user_id?: string | null; to_location?: string | null; note?: string | null } | null }) =>
    post<TillDetail>(`${base}/tills/${id}/close`, body),
  review: (id: string, action: "approve" | "reject" | "clarify", comment?: string) => post<TillDetail>(`${base}/tills/${id}/review`, { action, comment }),
  respond: (id: string, comment: string) => post<TillDetail>(`${base}/tills/${id}/respond`, { comment }),
  movements: (f: { kind?: MovementKind; ack_status?: string; branch_id?: string; start?: string; end?: string; waiting_for_me?: boolean }, page: number, pageSize: number) =>
    request<SingleResponse<Paged<CashMove>>>(`${base}/movements${params(f as Filters, { page, page_size: pageSize })}`),
  acknowledge: (id: string, amount: string, note?: string) => post<CashMove>(`${base}/movements/${id}/acknowledge`, { amount, note }),
  handoverPayments: (id: string) => request<SingleResponse<{ handover_id: string; reference: string; amount: Money; available: Money; payment_ids: string[]; session: string; till: string; cashier: string | null; branch_id: string | null }>>(`${base}/movements/${id}/payments`),
};
export const useTillOverview = (enabled = true) => useQuery({ queryKey: [...KEY, "tills", "overview"], queryFn: () => tillApi.overview().then(r => r.data), enabled });
export const useTillOptions = () => useQuery({ queryKey: [...KEY, "tills", "options"], queryFn: () => tillApi.options().then(r => r.data), staleTime: 60_000 });
export const useTills = (f: TillFilters, page: number, pageSize: number) =>
  useQuery({ queryKey: [...KEY, "tills", "list", f, page, pageSize], queryFn: () => tillApi.list(f, page, pageSize).then(r => r.data), placeholderData: keepPreviousData });
export const useTill = (id: string | null) => useQuery({ queryKey: [...KEY, "tills", "one", id], queryFn: () => tillApi.get(id!).then(r => r.data), enabled: !!id });
export const useMovements = (f: Parameters<typeof tillApi.movements>[0], page: number, pageSize: number, enabled = true) =>
  useQuery({ queryKey: [...KEY, "movements", f, page, pageSize], queryFn: () => tillApi.movements(f, page, pageSize).then(r => r.data), enabled, placeholderData: keepPreviousData });
