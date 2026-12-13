"use client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { qs, request } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

/** Tax Management (backend app/modules/tax). Money and rates come back as decimal strings. */
export type Money = string;
export type TaxType = "vat" | "withholding" | "paye" | "rssb_employee" | "rssb_employer" | "excise" | "corporate_income" | "other";
export const TAX_TYPES: { value: TaxType; label: string }[] = [
  { value: "vat", label: "VAT" }, { value: "withholding", label: "Withholding tax" }, { value: "paye", label: "PAYE" },
  { value: "rssb_employee", label: "RSSB (employee)" }, { value: "rssb_employer", label: "RSSB (employer)" }, { value: "excise", label: "Excise duty" },
  { value: "corporate_income", label: "Corporate income tax" }, { value: "other", label: "Other" },
];
export const taxTypeLabel = (t: string) => TAX_TYPES.find((x) => x.value === t)?.label ?? t;

export interface LedgerEntry {
  id: string; entry_no: number; branch_id: string | null; event_type: string; source_module: string; source_type: string | null; source_id: string | null;
  source_reference: string | null; tax_type: TaxType; tax_type_label: string; direction: "output" | "input"; treatment: string | null; tax_code: string | null;
  tax_rate: Money | null; taxable_amount: Money; tax_amount: Money; recoverable: boolean | null; journal_reference: string | null; transaction_date: string;
  period: string; description: string | null; status: string;
}
export interface HealthCheck { key: string; ok: boolean; level: "ok" | "info" | "warning" | "critical"; title: string; detail: string; link: string }
export interface Period {
  id: string; tax_type: TaxType; tax_type_label: string; frequency: string; start_date: string; end_date: string; label: string; filing_due: string | null;
  payment_due: string | null; status: "open" | "under_review" | "filed" | "partially_paid" | "paid" | "closed"; notes: string | null; overdue: boolean;
  filing_overdue: boolean; output: Money; input: Money; non_recoverable: Money; taxable: Money; opening_balance: Money; amount_due: Money; paid: Money;
  outstanding: Money; return: { id: string; reference: string; status: string; net_tax: Money } | null;
}
export interface Overview {
  start: string; end: string;
  kpis: { output_tax: Money; input_tax: Money; net_tax: Money; vat_output: Money; vat_input: Money; vat_net: Money; non_recoverable: Money; taxable_sales: Money;
    outstanding?: Money; overdue?: number; paid_ytd?: Money; next_due?: { label: string; date: string; amount: Money } | null };
  by_type: { tax_type: TaxType; label: string; output: Money; input: Money; net: Money; taxable: Money; non_recoverable: Money }[];
  trend: { period: string; label: string; output: Money; input: Money; net: Money }[];
  branches: { branch_id: string | null; name: string; output: Money; input: Money; net: Money }[];
  recent: LedgerEntry[]; obligations: Period[]; health: HealthCheck[]; pending: { rules?: number; adjustments?: number; payments?: number; returns?: number };
}
export interface RuleVersion {
  id: string; version: number; method: "percentage" | "brackets" | "fixed"; rate: Money | null; brackets: { upto: string | null; rate: string }[] | null;
  pricing: string | null; compound: boolean; effective_from: string; effective_to: string | null; status: "draft" | "pending_review" | "approved" | "retired";
  review_reference: string | null; notes: string | null; approved_at: string | null;
}
export interface TaxCode {
  id: string; tax_type: TaxType; code: string; name: string; treatment: string | null; recoverable: boolean | null; applies_to: string[];
  is_active: boolean; description: string | null; statutory: boolean; current: RuleVersion | null; pending: number; versions: RuleVersion[];
}
export interface Registration {
  id: string; tax_type: TaxType; tax_type_label: string; registration_number: string | null; status: string; effective_from: string; effective_to: string | null;
  filing_frequency: "monthly" | "quarterly" | "annual" | null; filing_due_days: number | null; payment_due_days: number | null; authority: string | null; notes: string | null;
}
export interface Profile {
  id: string; legal_name: string | null; tin: string | null; jurisdiction_code: string; jurisdiction: { name: string; currency: string; authority: string | null } | null;
  contact_name: string | null; contact_email: string | null; contact_phone: string | null;
  settings: { approvals: { payments: boolean; adjustments: boolean }; notify_days_before: number };
  vat: { registered: boolean; number: string | null; registered_from: string | null; pricing_mode: string }; registrations: Registration[];
}
export interface AccountRow { purpose: string; label: string; default_code: string; account_type: string; tax_type: string; mapped: boolean; account_id: string | null; account_code: string; account_name: string; problem: string | null }
export interface Payment {
  id: string; reference: string; tax_type: TaxType; tax_type_label: string; authority: string | null; amount: Money; payment_date: string; payment_method: string;
  account: { id: string; code: string; name: string } | null; payment_reference: string | null; document_url: string | null;
  status: "pending" | "posted" | "reversed" | "rejected" | "legacy"; journal_reference: string | null; reversal_reason: string | null; notes: string | null;
  allocated: Money; unallocated: Money; allocations: { period_id: string; label: string; amount: Money }[]; created_at: string;
}
export interface Adjustment {
  id: string; reference: string; adjustment_type: string; tax_type: TaxType; tax_type_label: string; direction: "output" | "input"; adjustment_date: string;
  taxable_amount: Money; amount: Money; reason: string; status: "pending" | "approved" | "rejected"; decision_note: string | null; original_reference: string | null; created_at: string;
}
export interface TaxReturn {
  id: string; reference: string; period_id: string; period_label: string | null; tax_type: TaxType | null; return_type: string;
  status: "draft" | "under_review" | "approved" | "filed" | "paid" | "closed"; taxable_sales: Money; output_tax: Money; input_tax: Money; adjustments: Money;
  net_tax: Money; ledger_net_now: Money | null; variance: Money | null; submission_reference: string | null; filed_at: string | null; document_url: string | null;
  filing_due: string | null; history: { from: string; to: string; by_name: string; at: string; note: string | null }[]; lines: { box: string; label: string; amount: Money }[];
}
export interface Finding { key: string; kind: string; severity: "critical" | "warning" | "info"; title: string; detail: string; amount: Money | null; link: string | null;
  resolution: { note: string; by_name: string; at: string } | null }
export interface Reconciliation { id: string; start_date: string; end_date: string; status: "open" | "resolved"; open: number; created_at: string;
  summary: { critical: number; warnings: number; ledger_vs_gl: { purpose: string; label: string; general_ledger: Money; tax_ledger: Money; difference: Money }[] }; findings: Finding[] }
export interface Report { title: string; columns: { key: string; label: string; numeric: boolean }[]; rows: Record<string, string | number | null>[]; totals: Record<string, Money> | null }

const BASE = "/tenants/tax";
const KEY = ["tax-management"];
const get = <T,>(path: string) => request<SingleResponse<T>>(`${BASE}${path}`).then((r) => r.data);
const send = <T,>(method: string, path: string, body?: unknown) =>
  request<SingleResponse<T>>(`${BASE}${path}`, { method, body: body === undefined ? undefined : JSON.stringify(body) }).then((r) => r.data);

export const useTaxOverview = (from?: string, to?: string) =>
  useQuery({ queryKey: [...KEY, "overview", from, to], queryFn: () => get<Overview>(`/overview${qs({ from, to })}`), placeholderData: keepPreviousData });
export interface TaxCountry { code: string; name: string; currency: string; authority: string | null }
/** The countries Pesaa keeps tax templates for (to choose the business's own). */
export const useTaxJurisdictions = (enabled = true) => useQuery({ queryKey: [...KEY, "jurisdictions"], queryFn: () => get<TaxCountry[]>("/jurisdictions"), enabled, staleTime: 3_600_000 });
export const useTaxProfile = (enabled = true) => useQuery({ queryKey: [...KEY, "profile"], queryFn: () => get<Profile>("/profile"), enabled });
export const useTaxHealth = () => useQuery({ queryKey: [...KEY, "health"], queryFn: () => get<HealthCheck[]>("/health") });
export const useTaxAccounts = () => useQuery({ queryKey: [...KEY, "accounts"], queryFn: () => get<AccountRow[]>("/accounts") });
export const useTaxCodes = (enabled = true) => useQuery({ queryKey: [...KEY, "codes"], queryFn: () => get<TaxCode[]>("/codes"), enabled });
export const useTaxTemplates = () => useQuery({ queryKey: [...KEY, "templates"], queryFn: () => get<(Omit<RuleVersion, "version"> & { code: string; name: string; tax_type: TaxType; tax_type_label: string; source: string | null })[]>("/templates") });
export const useTaxLedger = (f: { from?: string; to?: string; tax_type?: string; direction?: string; source?: string; search?: string }, page: number, pageSize = 50) =>
  useQuery({ queryKey: [...KEY, "ledger", f, page], placeholderData: keepPreviousData,
    queryFn: () => get<{ items: LedgerEntry[]; total: number; page: number; page_size: number; totals: Record<string, Money> }>(`/ledger${qs({ ...f, page, page_size: pageSize })}`) });
export const useTaxPeriods = (f: { tax_type?: string; status?: string; year?: number } = {}) =>
  useQuery({ queryKey: [...KEY, "periods", f], queryFn: () => get<Period[]>(`/periods${qs(f)}`) });
export const useTaxPayments = (f: { tax_type?: string; status?: string; from?: string; to?: string }, page: number) =>
  useQuery({ queryKey: [...KEY, "payments", f, page], placeholderData: keepPreviousData,
    queryFn: () => request<PaginatedResponse<Payment>>(`${BASE}/payments${qs({ ...f, page, page_size: 50 })}`) });
export const useTaxAdjustments = (status?: string) => useQuery({ queryKey: [...KEY, "adjustments", status], queryFn: () => get<Adjustment[]>(`/adjustments${qs({ status })}`) });
export const useTaxReturns = (status?: string) => useQuery({ queryKey: [...KEY, "returns", status], queryFn: () => get<TaxReturn[]>(`/returns${qs({ status })}`) });
export const useTaxReturn = (id: string | null) => useQuery({ queryKey: [...KEY, "return", id], queryFn: () => get<TaxReturn>(`/returns/${id}`), enabled: !!id });
export const useTaxReconciliations = () => useQuery({ queryKey: [...KEY, "reconciliations"], queryFn: () => get<Reconciliation[]>("/reconciliations") });
export const useTaxReportList = () => useQuery({ queryKey: [...KEY, "reports"], queryFn: () => get<{ key: string; title: string }[]>("/reports") });
export const useTaxReport = (kind: string, from?: string, to?: string) =>
  useQuery({ queryKey: [...KEY, "report", kind, from, to], queryFn: () => get<Report>(`/reports/${kind}${qs({ from, to })}`), enabled: !!kind });
export const fetchTaxLedgerPage = (f: Record<string, string | undefined>, page: number, pageSize: number) =>
  get<{ items: LedgerEntry[]; total: number }>(`/ledger${qs({ ...f, page, page_size: pageSize })}`);

/** Every write refreshes the whole module (figures on one page depend on actions on another). */
export function useTaxAction<A, R = unknown>(fn: (args: A) => Promise<R>) {
  const client = useQueryClient();
  return useMutation({ mutationFn: fn, onSettled: () => {
    void client.invalidateQueries({ queryKey: KEY });
    void client.invalidateQueries({ queryKey: ["accounting"] });
  } });
}

export const taxApi = {
  updateProfile: (body: Partial<Profile>) => send<Profile>("PATCH", "/profile", body),
  updateSettings: (body: { approvals?: { payments: boolean; adjustments: boolean }; notify_days_before?: number }) => send<Profile>("PATCH", "/settings", body),
  addRegistration: (body: Partial<Registration>) => send<Profile>("POST", "/registrations", body),
  updateRegistration: ({ id, ...body }: Partial<Registration> & { id: string }) => send<Profile>("PATCH", `/registrations/${id}`, body),
  mapAccount: (body: { purpose: string; account_id: string | null }) => send<AccountRow[]>("PUT", "/accounts", body),
  createCode: (body: Record<string, unknown>) => send<{ id: string }>("POST", "/codes", body),
  updateCode: ({ id, ...body }: { id: string } & Record<string, unknown>) => send<{ id: string }>("PATCH", `/codes/${id}`, body),
  addVersion: ({ codeId, ...body }: { codeId: string } & Record<string, unknown>) => send<RuleVersion>("POST", `/codes/${codeId}/versions`, body),
  submitVersion: (id: string) => send<RuleVersion>("POST", `/versions/${id}/submit`),
  approveVersion: ({ id, review_reference }: { id: string; review_reference?: string }) => send<RuleVersion>("POST", `/versions/${id}/approve`, { review_reference }),
  retireVersion: ({ id, effective_to }: { id: string; effective_to?: string }) => send<RuleVersion>("POST", `/versions/${id}/retire`, { effective_to }),
  applyTemplate: (id: string) => send<{ id: string }>("POST", `/templates/${id}/apply`),
  preview: (body: { amount: string; codes: string[]; on?: string; mode: "inclusive" | "exclusive" }) =>
    send<{ mode: string; base: Money; tax: Money; gross: Money; taxes: { code: string; base: Money; rate: Money; tax: Money }[]; date: string; not_in_force: string[] }>("POST", "/preview", body),
  createPeriod: (body: Record<string, unknown>) => send<Period>("POST", "/periods", body),
  createCommonPeriods: (body: { tax_types: TaxType[]; frequency: string; year: number; filing_due_days: number | null; payment_due_days: number | null }) =>
    send<{ created: number; skipped: number }>("POST", "/periods/common", body),
  closePeriod: (id: string) => send<Period>("POST", `/periods/${id}/close`),
  prepareReturn: (periodId: string) => send<TaxReturn>("POST", `/periods/${periodId}/return`),
  moveReturn: ({ id, ...body }: { id: string; to: string; note?: string; submission_reference?: string; filed_at?: string; document_url?: string }) =>
    send<TaxReturn>("POST", `/returns/${id}/move`, body),
  createPayment: (body: Record<string, unknown>) => send<Payment>("POST", "/payments", body),
  decidePayment: ({ id, approve, note }: { id: string; approve: boolean; note?: string }) => send<Payment>("POST", `/payments/${id}/decision`, { approve, note }),
  reversePayment: ({ id, reason }: { id: string; reason: string }) => send<Payment>("POST", `/payments/${id}/reverse`, { reason }),
  createAdjustment: (body: Record<string, unknown>) => send<Adjustment>("POST", "/adjustments", body),
  decideAdjustment: ({ id, approve, note }: { id: string; approve: boolean; note?: string }) => send<Adjustment>("POST", `/adjustments/${id}/decision`, { approve, note }),
  reconcile: (body: { start: string; end: string }) => send<Reconciliation>("POST", "/reconciliations", body),
  resolve: ({ id, key, note }: { id: string; key: string; note: string }) => send<Reconciliation>("POST", `/reconciliations/${id}/resolve`, { key, note }),
};
