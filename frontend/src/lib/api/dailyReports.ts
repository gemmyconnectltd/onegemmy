import { downloadFile, qs, request } from "./client";
import type { SingleResponse } from "./types";
/** The owner's daily sheet, in the order the business reads it. */
// Other income is income recorded in Accounting that is not from sales; Bank and MoMo stay customer payments for sales only,
// so the same money is never counted twice on one line (definitions come from the server with each report).
export const dailyMetrics = ["stock_value", "sales", "other_income", "customer_credit", "expenses", "deposits", "undeposited", "bank", "momo"] as const;
export const dailyLabels: Record<DailyMetric, string> = { stock_value: "Stock value", sales: "Sales", other_income: "Other income", customer_credit: "Debt", expenses: "Expense", deposits: "Deposit", undeposited: "Undeposited funds", bank: "Bank", momo: "MoMo" };
export type DailyMetric = typeof dailyMetrics[number];
/** Closing balances (end of the day), not the day's activity: their total is the last day's figure. */
export const dailyBalances: readonly DailyMetric[] = ["stock_value", "undeposited"];
export interface DailyReport {
  outstanding_debt_now: string;
  /** Products the branches in view held at the close of the last day. */
  products?: { products: number; in_stock: number; low: number; out: number };
  metrics: DailyMetric[];
  currency: string; timezone: string; from_date: string; to_date: string;
  items: ({ day: string; branch: string; branch_id: string | null } & Record<DailyMetric, string>)[];
  totals: Record<DailyMetric, string>; definitions: Record<string, string>; total: number;
}
/** by: "branch" gives one line per branch for the whole period instead of one per branch and day. */
export interface DailyFilters { from_date?: string; to_date?: string; branch_id?: string; by?: "day" | "branch" }

export const dailyReportsApi = {
  get: (filters: DailyFilters, page: number, pageSize = 25) => request<SingleResponse<DailyReport>>(`/tenants/reports/daily-branches${qs({ ...filters, all_branches: filters.branch_id ? undefined : "true", page, page_size: pageSize })}`),
  export: (filters: DailyFilters, format: "csv" | "pdf" | "xlsx") => downloadFile(`/tenants/reports/daily-branches/export${qs({ ...filters, all_branches: filters.branch_id ? undefined : "true", format })}`, `daily-report.${format}`),
};
