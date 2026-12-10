import { downloadFile, request, qs } from "./client";
import type { SalespersonFilters, SalespersonReport } from "./sales";
import type { SingleResponse } from "./types";

/** A stock line by value at cost (the same lines as Inventory → Valuation). */
export interface StockLine { name: string; stock: number; cost: number; value: number }
export type CompareMode = "none" | "previous" | "year" | "custom";

export interface PerformanceMetrics {
  sales: number; net_sales: number; tax: number; discount: number; orders: number; average_order: number | null;
  cost_of_goods: number | null; items_missing_cost: number; gross_profit: number | null; gross_margin: number | null;
  expenses: number | null; returns: number; net_profit: number | null;
  /** Income recorded in Accounting that is not from sales; null without access to Accounting journals. Included in net_profit. */
  other_income: number | null;
}
export interface MetricChange { change: number; percent: number | null }
export interface SeriesPoint { date: string; sales: number; orders: number; expenses: number | null; other_income?: number | null; gross_profit?: number | null; profit: number | null }
export interface Insight { tone: "positive" | "negative" | "neutral"; text: string; href?: string }
export interface PerformanceReport {
  from_date: string; to_date: string; days: number; grain: "day" | "week" | "month" | "year"; currency: string; timezone: string; branch_id: string | null;
  definitions: Record<string, string>;
  current: PerformanceMetrics;
  comparison: { mode: CompareMode; from_date: string; to_date: string; label: string; has_data: boolean; metrics: PerformanceMetrics | null; changes: Record<string, MetricChange> } | null;
  series: SeriesPoint[]; insights: Insight[];
  top_products: { name: string; revenue: number; quantity: number }[];
  by_branch: { id: string | null; name: string; sales: number; orders: number; other_income?: number | null }[];
  by_payment: { method: string; sales: number; orders: number }[];
  receivables: number | null;
  stock: { low_stock: number; out_of_stock: number; valuation: number; products: number; largest?: StockLine[] } | null;
  /** Deals per CRM stage, business-wide; null without opportunity access. */
  pipeline?: { stage: string; deals: number; value: number }[] | null;
  can_see_expenses: boolean;
  can_see_other_income?: boolean;
}
export interface PerformanceQuery { from?: string; to?: string; branch?: string; compare: CompareMode; compareFrom?: string; compareTo?: string }

export interface BreakdownRow { name: string; sales: number; orders: number; quantity: number; cost: number | null; gross_profit: number | null; margin: number | null }
export type SalesDimension = "product" | "category" | "customer" | "branch" | "employee" | "payment" | "channel";
export interface SalesBreakdown { from_date: string; to_date: string; currency: string; dimension: SalesDimension; rows: BreakdownRow[]; totals: PerformanceMetrics; note: string }
export interface OperationsReport {
  from_date: string; to_date: string; currency: string;
  inventory: null | { low_stock: number; out_of_stock: number; valuation: number; products: number; in_stock?: number; largest?: StockLine[]; low: { name: string; stock: number; min_stock: number }[]; fast_moving: { name: string; sold: number; stock: number }[]; slow_moving: { name: string; stock: number; value: number }[]; note: string };
  purchases: null | { total: number; orders: number; by_status: { status: string; orders: number; amount: number }[]; top_suppliers: { name: string; amount: number; orders: number }[] };
  customers: null | { new_customers: number; buying_customers: number; returning: number; orders_per_customer: number | null; top: { name: string; orders: number; sales: number }[]; receivables: number | null };
  /** Cash banked in the period (cash moved into bank or mobile money), by the employee who recorded it; null without report access. */
  deposits?: null | DepositStats;
}
/** Cash banked in the period (the daily report's Deposit), by person, account and day, next to the cash taken at the till. */
export interface DepositStats {
  total: number; count: number; average: number | null; largest: number | null; last_date: string | null;
  cash_received: number; not_banked: number;
  by_employee: { name: string; amount: number; deposits: number; last_date: string }[];
  by_account: { name: string; amount: number; deposits: number }[];
  by_day: { date: string; amount: number; deposits: number }[];
}
export interface FinancialReport {
  from_date: string; to_date: string; currency: string; expenses_total: number; pending_expenses: number;
  by_category: { name: string; amount: number; count: number; share: number }[]; by_branch: { name: string; amount: number }[];
  largest: { title: string; category: string; date: string; amount: number }[]; receivables: number | null; metrics: PerformanceMetrics;
}
interface Scope { from?: string; to?: string; branch?: string }
// No branch chosen = "All branches": say so, or the server falls back to the workspace branch sent in X-Branch-Id.
const scope = (q: Scope) => ({ from_date: q.from, to_date: q.to, branch_id: q.branch, all_branches: q.branch ? undefined : "true" });

export type ReportTab = "overview" | "sales" | "stock" | "customers" | "purchases" | "finance" | "team";
export type ExportFormat = "pdf" | "xlsx" | "csv";

export const reportsApi = {
  /** A report tab as a branded document (business logo, contacts, TIN/VAT, brand colour): PDF, Excel or CSV. */
  exportTab: (tab: ReportTab, q: Scope, format: ExportFormat, dimension?: SalesDimension) =>
    downloadFile(`/tenants/reports/export/${tab}${qs({ ...scope(q), format, dimension })}`, `report-${tab}.${format}`),
  salespeople: (q: Scope, f: SalespersonFilters = {}) => request<SingleResponse<SalespersonReport>>(`/tenants/reports/salespeople${qs({ ...scope(q), ...f })}`),
  /** The same figures from Sales → Team performance, for people who work in Sales without Business Reports access. */
  salesTeamPerformance: (q: Scope, f: SalespersonFilters = {}) => request<SingleResponse<SalespersonReport>>(`/tenants/sales/team-performance${qs({ ...scope(q), ...f })}`),
  salesBreakdown: (q: Scope, dimension: SalesDimension) => request<SingleResponse<SalesBreakdown>>(`/tenants/reports/sales-breakdown${qs({ ...scope(q), dimension })}`),
  operations: (q: Scope) => request<SingleResponse<OperationsReport>>(`/tenants/reports/operations${qs(scope(q))}`),
  financial: (q: Scope) => request<SingleResponse<FinancialReport>>(`/tenants/reports/financial${qs(scope(q))}`),
  /** Every figure of the active branch (the X-Branch-Id the server validates), each section on its own. */
  branchDashboard: (from: string, to: string, opts: { branch?: string; sections?: string } = {}) =>
    request<SingleResponse<BranchDashboard>>(`/tenants/reports/branch-dashboard${qs({ from_date: from, to_date: to, branch_id: opts.branch, sections: opts.sections })}`),
  /** The Overview (/dashboard) for a period: headline (Business Reports' figures vs the previous period), chart, attention, cards. */
  overview: (from: string, to: string, branch?: string | null) =>
    request<SingleResponse<OverviewData>>(`/tenants/reports/overview${qs({ from_date: from, to_date: to, branch_id: branch ?? undefined })}`),
  /** Today's balances: cash in hand, mobile money and bank (never mixed), receivables, payables, stock. */
  moneyPosition: (branch?: string | null) => request<SingleResponse<MoneyPosition>>(`/tenants/reports/money-position${qs({ branch_id: branch ?? undefined })}`),
  performance: (q: PerformanceQuery) =>
    request<SingleResponse<PerformanceReport>>(`/tenants/reports/performance${qs({ from_date: q.from, to_date: q.to, branch_id: q.branch, all_branches: q.branch ? undefined : "true", compare: q.compare, compare_from: q.compareFrom, compare_to: q.compareTo })}`),
};


// ── Branch dashboard ─────────────────────────────────────────────────────────
/** A section is "ok" with its figures, or says why it has none: the person may not see it, the module is off, it isn't tracked,
 *  or it failed. Never a zero in place of a figure that couldn't be computed. */
type Section<T> = ({ status: "ok" } & T) | { status: "no_access" | "off" | "not_tracked" | "error" | "skipped" } | { status: "unavailable"; reason?: string };
type Money = string | number;
export interface BranchDashboard {
  branch: { id: string; name: string; location: string | null; is_main: boolean };
  from_date: string; to_date: string; currency: string;
  sales: Section<{ total: number; net: number; count: number; average: number | null; returns: number; grain: "day" | "week" | "month";
    trend: { date: string; sales: number; orders: number; expenses: number | null; profit: number | null }[];
    previous: Partial<Record<"sales" | "orders" | "average_order", { change: number; percent: number | null }>>;
    previous_period: { from: string; to: string } | null; top_products: { name: string; revenue: number; quantity: number }[] }>;
  stock: Section<{ value: number; products: number; units: number; low: number; out: number; uses_warehouses: boolean; largest: { name: string; stock: number; value: number }[] }>;
  profit: Section<{ revenue: Money; sales_revenue: Money; service_revenue: Money; cogs: Money; gross_profit: Money; operating_expenses: Money;
    other_income: Money; other_expenses: Money; net_profit: Money; net_margin_pct: number | null; previous_net_profit: Money }>;
  cash: Section<{ cash: Money; bank: Money; mobile_money: Money; total: Money; negative_count: number; accounts: { name: string; code: string; kind: "Cash" | "Bank" | "Mobile Money"; balance: Money }[] }>;
  debts: Section<{ receivable: DebtTotals | null; payable: DebtTotals | null }>;
  expenses: Section<{ total: number; count: number; categories: { name: string; amount: number; count: number }[] }>;
  unallocated: Section<{ journals: number }>;
  deposits: Section<Record<string, never>>;
}
export interface DebtTotals { outstanding: Money; overdue: Money; count: number; aging: Record<"0-30" | "31-60" | "61-90" | "90+", Money> }


// ── Overview (/dashboard) ────────────────────────────────────────────────────
/** A section is null when the person may not see it or its module is off: the page leaves it out, never shows zeros. */
export interface CashKindTotal { total: number; accounts: { id: string; code: string; name: string; balance: number }[] }
export interface MoneyPosition {
  as_of: string; currency: string; branch_id: string | null; branches: number;
  cash: null | { cash_in_hand: CashKindTotal; mobile_money: CashKindTotal; bank: CashKindTotal; total: number; obligations: CashKindTotal | null };
  receivables: null | { total: number; overdue: number; overdue_parties: number; oldest_overdue_days: number | null };
  payables: null | { total: number; overdue: number; overdue_parties: number; oldest_overdue_days: number | null; due_7_days: number; due_7_days_count: number };
  stock: null | { value: number; products: number; out: number; low: number; out_names: string[] };
}
export interface AttentionItem {
  kind: "overdue" | "out_of_stock" | "low_stock" | "unbanked" | "bills_due" | "no_target" | "approvals";
  tone: "error" | "warning" | "info"; amount: number | null; count?: number; title: string; detail: string | null; action: string; href: string;
}
export interface OverviewData {
  from_date: string; to_date: string; currency: string; timezone: string; branch_id: string | null; last_sale_at: string | null;
  headline: { current: PerformanceMetrics; comparison: PerformanceReport["comparison"]; series: SeriesPoint[]; grain: string; can_see_expenses: boolean; can_see_other_income: boolean };
  chart: { grain: "hour" | "day" | "week" | "month"; points: { key: string; sales: number; orders: number; previous: number | null }[];
    previous_from: string; previous_to: string; best: { key: string; sales: number } | null; daily_average: number | null;
    busiest: { weekday: number; from_hour: number; to_hour: number } | null };
  attention: AttentionItem[];
  top_products: { name: string; revenue: number; quantity: number }[];
  categories: null | { total: number; rows: { name: string; sales: number; quantity: number }[] };
  team: null | { name: string; sales: number; orders: number }[];
  payments: { sales: number; methods: { method: "cash" | "momo" | "bank" | "card" | "credit" | "other"; amount: number }[] };
  customers: null | { bought: number; new: number; came_back: number; walk_ins: number; biggest: { name: string; orders: number; sales: number } | null };
  expenses: null | { total: number; count: number; rows: { name: string; amount: number }[] };
  latest: { id: string; order_number: string; paid_by: string | null; ordered_at: string | null; total: number; customer: string | null; items: number; branch: string | null }[];
  customer_relations: null | { total: number; new: number; bought: number; returning: number; with_balance: number | null; receivables: number | null;
    top: { id: string; name: string; purchases: number; orders: number; owed: number | null; overdue: number | null; last_purchase: string | null }[] };
  suppliers: null | { total: number; purchases: number; payables: number | null; overdue: number | null;
    top: { id: string; name: string; purchases: number; orders: number; owed: number | null; paid: number | null; overdue: number | null; last_purchase: string | null }[] };
  profit: null | { revenue: number; cogs: number; gross_profit: number; inventory_adjustments?: number; operating_expenses: number; other_income: number; other_expenses: number; net_profit: number; net_margin: number | null };
}
