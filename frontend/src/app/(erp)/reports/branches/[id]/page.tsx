"use client";

import Link from "next/link";
import { use, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft, ArrowRightLeft, BarChart3, Boxes, Building2, ChevronRight, Coins, FileText, HandCoins, Info, Landmark, MapPin, Package, PiggyBank, Receipt,
  ShoppingCart, Smartphone, Truck, Users, Wallet,
} from "lucide-react";
import { Button } from "@/components/ui/Button";
import type { BranchDashboard } from "@/lib/api/reports";
import { confirmWorkspaceChange } from "@/lib/unsavedChanges";
import { BranchProfitability } from "@/components/reports/BranchProfitability";
import { BusinessHighlights } from "@/components/reports/BusinessHighlights";
import { ReportExport } from "@/components/reports/ReportExport";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { Pagination } from "@/components/ui/Pagination";
import { PageLoader } from "@/components/ui/PageLoader";
import { StatCard } from "@/components/ui/StatCard";
import { TableWrap } from "@/components/ui/Table";
import { Toggle } from "@/components/ui/Toggle";
import { dailyBalances, dailyMetrics, dailyReportsApi, type DailyMetric, type DailyReport } from "@/lib/api/dailyReports";
import { useBranchProfit, useDailyBranchReport, useMyBranch } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth";
import { formatMoney } from "@/lib/money";
import { dateRangeLabel, periodFromQuery, periodRange, toISODate, type PeriodValue } from "@/lib/period";

/** Plain names for the day-by-day columns, in the order a manager reads a day: what came in, what went out, where it is. */
const COLUMNS: { key: DailyMetric; label: string; hint: string }[] = [
  { key: "sales", label: "Sales revenue", hint: "Completed sales, VAT included" },
  { key: "other_income", label: "Other income", hint: "Income not from sales (rent, commissions, interest…)" },
  { key: "bank", label: "Bank & card receipts", hint: "Customer payments for sales by bank transfer or card" },
  { key: "momo", label: "Mobile money receipts", hint: "Customer payments for sales by mobile money" },
  { key: "customer_credit", label: "Credit sales", hint: "Sales not paid at the till (new accounts receivable)" },
  { key: "expenses", label: "Operating expenses", hint: "Approved expenses" },
  { key: "deposits", label: "Bank deposits", hint: "Cash banked: moved from cash to bank or mobile money" },
  { key: "undeposited", label: "Undeposited funds", hint: "Cash collected and not yet deposited, at the end of the day (as in Cash management)" },
  { key: "stock_value", label: "Closing inventory", hint: "Inventory at the end of the day, at cost" },
];
const PAGE_SIZE = 31;

/** Why a figure isn't shown: the person may not see it, or the module is off. Never a zero in its place. */
function position(section?: { status: string }): string {
  return section?.status === "no_access" ? "Not available for your account" : section?.status === "off" ? "Accounting is turned off" : section ? "Couldn't load" : "Loading…";
}

function Group({ title, children, wide }: { title: string; children: React.ReactNode; wide?: boolean }) {
  return (
    <div className="space-y-2">
      <p className="text-[11px] font-bold uppercase tracking-wider text-muted">{title}</p>
      <div className={`grid grid-cols-2 gap-3 ${wide ? "md:grid-cols-3 xl:grid-cols-6" : ""}`}>{children}</div>
    </div>
  );
}

function DayTable({ data, money, quietHidden }: { data: DailyReport; money: (v: string | number) => string; quietHidden: boolean }) {
  const quiet = (row: DailyReport["items"][number]) => dailyMetrics.filter((m) => !dailyBalances.includes(m)).every((m) => !Number(row[m]));
  const rows = quietHidden ? data.items.filter((r) => !quiet(r)) : data.items;
  return (
    <TableWrap>
      <table className="w-full min-w-[920px] whitespace-nowrap text-left text-[13px]">
        <thead>
          <tr className="border-b border-border bg-surface/50 text-[11px] uppercase tracking-wide text-muted">
            <th scope="col" className="px-3 py-2.5 font-semibold">Day</th>
            {COLUMNS.map((c) => <th key={c.key} scope="col" title={c.hint} className="px-3 py-2.5 text-right font-semibold">{c.label}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {rows.map((row) => {
            const d = new Date(`${row.day}T00:00:00`);
            return (
              <tr key={row.day} className={`hover:bg-surface/40 ${quiet(row) ? "text-muted" : ""}`}>
                <td className="px-3 py-2.5"><span className="font-semibold text-foreground">{d.toLocaleDateString(undefined, { day: "numeric", month: "short" })}</span> <span className="text-[11px] text-muted">{d.toLocaleDateString(undefined, { weekday: "short" })}</span></td>
                {COLUMNS.map((c) => {
                  const v = Number(row[c.key]);
                  const tone = c.key === "sales" ? "font-semibold text-foreground" : c.key === "customer_credit" && v > 0 ? "text-amber-700 dark:text-amber-400" : c.key === "expenses" && v > 0 ? "text-red-600 dark:text-red-400" : c.key === "undeposited" && v > 0 ? "text-amber-700 dark:text-amber-400" : c.key === "stock_value" ? "text-muted" : "";
                  return <td key={c.key} className={`px-3 py-2.5 text-right tabular-nums ${tone}`}>{v || c.key === "stock_value" ? money(v) : <span className="text-muted/60">—</span>}</td>;
                })}
              </tr>
            );
          })}
          {!rows.length && <tr><td colSpan={COLUMNS.length + 1} className="py-10 text-center text-muted">{data.items.length ? "No activity on these days. Turn off “Hide quiet days” to see them." : "Nothing was recorded for this period."}</td></tr>}
        </tbody>
        {data.items.length > 0 && (
          <tfoot>
            <tr className="border-t-2 border-border bg-surface/60 font-semibold">
              <th scope="row" className="px-3 py-2.5 text-left">Whole period</th>
              {COLUMNS.map((c) => <td key={c.key} className="px-3 py-2.5 text-right tabular-nums">{money(data.totals[c.key])}</td>)}
            </tr>
          </tfoot>
        )}
      </table>
    </TableWrap>
  );
}

export default function ReportBranchPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const search = useSearchParams();
  const query = search.toString();
  const { activeBranchId } = useAuth();
  const branch = useMyBranch(id);
  const [page, setPage] = useState(1);
  const [quietHidden, setQuietHidden] = useState(true);
  const range = useMemo(() => {
    const parsed = periodFromQuery(query);
    if (parsed?.from && parsed.to) return { from: parsed.from, to: parsed.to };
    const fallback = periodRange({ key: "month" });
    return { from: fallback.from ?? toISODate(new Date()), to: fallback.to ?? toISODate(new Date()) };
  }, [query]);
  const filters = { from_date: range.from, to_date: range.to, branch_id: id };
  // The period totals (cards and the footer) come from the server for the whole period; the day lines are paged.
  const report = useDailyBranchReport(filters, page, undefined, PAGE_SIZE);
  // Profit and loss for the period, and today's cash, bank, mobile money, receivables and payables: the branch dashboard's services.
  const profit = useBranchProfit(id, range.from, range.to, undefined, "profit,cash,debts");
  const { setActiveBranchId } = useAuth();
  const back = `/reports?period=custom&from=${range.from}&to=${range.to}&compare=none`;
  const { user } = useAuth();
  const sameBranch = (activeBranchId || user?.branchId) === id;  // a person fixed to one branch always works in it

  // The period lives in the link, so a refresh or a shared link opens the same dates.
  const setPeriod = (value: PeriodValue) => {
    const r = periodRange(value);
    if (!r.from || !r.to) return; // "All time" isn't offered here: a branch report is always for dates
    const next = new URLSearchParams(query);
    next.set("from", r.from);
    next.set("to", r.to);
    setPage(1);
    router.replace(`/reports/branches/${encodeURIComponent(id)}?${next.toString()}`, { scroll: false });
  };

  if (branch.isLoading) return <PageLoader variant="compact" />;
  if (branch.isError || !branch.data) {
    const denied = (branch.error as { status?: number } | null)?.status === 403;
    return (
      <div className="py-16 text-center">
        <Building2 className="mx-auto mb-3 text-muted" size={28} aria-hidden />
        <h1 className="pesaa-page-title text-foreground">{denied ? "You don't have access to this branch" : "Branch not found"}</h1>
        <p className="mt-1 text-sm text-muted">{denied ? "Ask an administrator to add it to your branches." : "It may have been deleted, or it belongs to another business."}</p>
        <Link href="/reports" className="mt-4 inline-block text-sm font-semibold text-accent hover:underline">← Business reports</Link>
      </div>
    );
  }

  const data = report.data;
  const money = (v: string | number | null | undefined) => (v === null || v === undefined ? "—" : formatMoney(Number(v), data?.currency ?? "RWF"));
  const t = data?.totals;
  const loading = report.isLoading;
  type Ok<K extends "cash" | "debts"> = Extract<BranchDashboard[K], { status: "ok" }>;
  const cash = profit.data?.cash.status === "ok" ? profit.data.cash as Ok<"cash"> : null;
  const debts = profit.data?.debts.status === "ok" ? profit.data.debts as Ok<"debts"> : null;
  const period = `from=${range.from}&to=${range.to}`;
  // Reports open on the workspace branch, so they are offered for this branch once it is the one being worked in.
  const reports = [
    { label: "Profit & Loss", href: `/accounting/reports?report=income-statement&${period}`, icon: BarChart3 },
    { label: "Balance Sheet", href: `/accounting/reports?report=balance-sheet&${period}`, icon: Landmark },
    { label: "Cash Flow", href: `/accounting/reports?report=cash-flow&${period}`, icon: Wallet },
    { label: "General Ledger", href: `/accounting/reports?report=general-ledger&${period}`, icon: FileText },
    { label: "Receivables aging", href: `/accounting/reports?report=receivables-aging&${period}`, icon: HandCoins },
    { label: "Payables aging", href: `/accounting/reports?report=payables-aging&${period}`, icon: Truck },
    { label: "Sales history", href: `/sales/orders?${period}`, icon: ShoppingCart },
    { label: "Expenses", href: `/expenses/list?${period}`, icon: Receipt },
    { label: "Inventory valuation", href: "/inventory/stock", icon: Boxes },
    { label: "Stock movements", href: "/inventory/movements", icon: Package },
  ];

  return (
    <div className="min-w-0 space-y-6">
      {/* Header: which branch, which dates, and the export */}
      <div className="space-y-3">
        <Link href={back} className="inline-flex items-center gap-1 text-[12px] font-semibold text-muted hover:text-foreground"><ArrowLeft size={13} aria-hidden /> Business reports</Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="pesaa-page-title flex items-center gap-2 text-foreground"><Building2 size={20} className="shrink-0 text-accent" aria-hidden /><span className="truncate">{branch.data.name}</span></h1>
            <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-sm text-muted">
              {branch.data.location && <span className="flex items-center gap-1"><MapPin size={13} aria-hidden />{branch.data.location}</span>}
              <span>{dateRangeLabel(range.from, range.to)}{data ? ` · amounts in ${data.currency}` : ""}</span>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <PeriodFilter value={{ key: "custom", from: range.from, to: range.to }} onChange={setPeriod} label="Period" clearable={false} />
            <ReportExport onExport={(format) => dailyReportsApi.export(filters, format)} />
          </div>
        </div>
      </div>

      {report.error && <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-400">{(report.error as Error).message || "Report unavailable. Check your permissions and branch access."}</p>}

      {/* The numbers an owner looks at first, the same as Business reports for this branch, with charts of the period */}
      <BusinessHighlights branchId={id} from={range.from} to={range.to} money={money} cash={cash ? cash.total : null} receivable={debts?.receivable ?? null} payable={debts?.payable ?? null} positionLoading={profit.isLoading} />

      {/* Summary in business terms: the period's revenue and receipts, its expenses and credit, and the branch's position today */}
      {(loading || t) && (
        <section className="space-y-5">
          <h2 className="text-sm font-bold text-foreground">Money in and out</h2>
          <div className="grid gap-5 lg:grid-cols-2">
            <Group title="Revenue & receipts · this period">
              <StatCard label="Sales revenue" icon={ShoppingCart} loading={loading} value={t ? money(t.sales) : "—"} hint="VAT included" />
              <StatCard label="Other income" icon={Coins} color="#0284c7" loading={loading} value={t ? money(t.other_income) : "—"} hint="Not from sales" />
              <StatCard label="Bank & card receipts" icon={Landmark} color="#0369a1" loading={loading} value={t ? money(t.bank) : "—"} hint="Customer payments" />
              <StatCard label="Mobile money receipts" icon={Smartphone} color="#ca8a04" loading={loading} value={t ? money(t.momo) : "—"} hint="Customer payments" />
            </Group>
            <Group title="Expenses & credit · this period">
              <StatCard label="Operating expenses" icon={Receipt} color="#dc2626" loading={loading} value={t ? money(t.expenses) : "—"} hint="Approved" />
              <StatCard label="Credit sales" icon={HandCoins} color="#d97706" loading={loading} value={t ? money(t.customer_credit) : "—"} hint="New accounts receivable" />
              <StatCard label="Bank deposits" icon={ArrowRightLeft} color="#0f766e" loading={loading} value={t ? money(t.deposits) : "—"} hint="Cash banked" />
              <StatCard label="Undeposited funds" icon={Wallet} color="#b45309" loading={loading} value={t ? money(t.undeposited) : "—"} hint={range.from === range.to ? "Not yet deposited, end of day" : "Not yet deposited, end of period"}
                tone={t && Number(t.undeposited) > 0 ? "warning" : "default"} />
              <StatCard label="Closing inventory" icon={Boxes} color="#7c3aed" loading={loading} value={t ? money(t.stock_value) : "—"} hint={range.from === range.to ? "End of day, at cost" : "End of period, at cost"} />
            </Group>
          </div>
          <Group title="Financial position · today" wide>
            <StatCard label="Cash at bank" icon={Landmark} color="#0369a1" loading={profit.isLoading} value={cash ? money(cash.bank) : "—"} hint={cash ? "Bank account balances" : position(profit.data?.cash)} />
            <StatCard label="Mobile money balance" icon={Smartphone} color="#ca8a04" loading={profit.isLoading} value={cash ? money(cash.mobile_money) : "—"} hint={cash ? "Mobile money accounts" : position(profit.data?.cash)} />
            <StatCard label="Cash on hand" icon={Wallet} color="#15803d" loading={profit.isLoading} value={cash ? money(cash.cash) : "—"} hint={cash ? "Tills and cash accounts" : position(profit.data?.cash)} />
            <StatCard label="Accounts receivable" icon={Users} color="#b45309" loading={profit.isLoading} value={debts?.receivable ? money(debts.receivable.outstanding) : "—"}
              hint={debts?.receivable ? (Number(debts.receivable.overdue) > 0 ? `${money(debts.receivable.overdue)} overdue` : "Owed by customers") : position(profit.data?.debts)}
              tone={debts?.receivable && Number(debts.receivable.overdue) > 0 ? "warning" : "default"} />
            <StatCard label="Accounts payable" icon={Truck} color="#b45309" loading={profit.isLoading} value={debts?.payable ? money(debts.payable.outstanding) : "—"}
              hint={debts?.payable ? (Number(debts.payable.overdue) > 0 ? `${money(debts.payable.overdue)} overdue` : "Owed to suppliers") : position(profit.data?.debts)} />
            <StatCard label="Customer deposits" icon={PiggyBank} color="#64748b" value="Not tracked" hint="Advance payments aren't recorded yet" />
          </Group>
        </section>
      )}

      {/* Profitability: the branch's own revenue, costs and profit or loss for the same dates */}
      <section className="space-y-2.5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-bold text-foreground">Profitability</h2>
          <p className="text-[11px] text-muted">From this branch&apos;s posted journals, net of VAT</p>
        </div>
        <BranchProfitability section={profit.data?.profit ?? ((profit.error as { status?: number } | null)?.status === 403 ? { status: "no_access" } : undefined)} loading={profit.isLoading}
          money={money} pnlHref={sameBranch ? `/accounting/reports?report=income-statement&from=${range.from}&to=${range.to}` : undefined}
          note={sameBranch ? undefined : "To open the full Profit & Loss for this branch, switch to it in the top bar."} />
      </section>

      {/* Day by day */}
      <section className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-foreground">Day by day</h2>
          <label className="flex items-center gap-2 text-[12.5px] text-muted"><Toggle checked={quietHidden} onChange={setQuietHidden} label="Hide quiet days" />Hide days with no activity</label>
        </div>
        {loading ? <PageLoader variant="compact" /> : data && (
          <div className="overflow-hidden rounded-xl border border-border bg-card">
            <DayTable data={data} money={money} quietHidden={quietHidden} />
            {data.total > PAGE_SIZE && <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onPageChange={setPage} itemLabel="days" />}
          </div>
        )}
      </section>

      {/* Detailed reports for this branch */}
      <section className="space-y-2.5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-bold text-foreground">Detailed reports</h2>
          <p className="text-[11px] text-muted">Financial, sales and inventory reports for {branch.data.name}</p>
        </div>
        {sameBranch ? (
          <div className="grid grid-cols-1 gap-1 rounded-xl border border-border bg-card p-2 sm:grid-cols-2 lg:grid-cols-5">
            {reports.map((r) => <Link key={r.label} href={r.href} className="flex items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] font-medium text-foreground hover:bg-surface hover:text-accent"><r.icon size={14} className="shrink-0 text-muted" aria-hidden />{r.label}<ChevronRight size={12} className="ml-auto text-muted" /></Link>)}
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-3 text-[13px]">
            <p className="text-muted">The detailed reports open on the branch you work in. Switch to {branch.data.name} to open its Profit &amp; Loss, ledger, aging, sales and inventory reports.</p>
            <Button variant="outline" onClick={() => { void confirmWorkspaceChange().then((ok) => { if (ok) setActiveBranchId(id); }); }}>Work in {branch.data.name}</Button>
          </div>
        )}
      </section>

      {data && (
        <details className="rounded-xl border border-border bg-card px-4 py-3 text-[13px]">
          <summary className="flex cursor-pointer items-center gap-1.5 font-semibold text-foreground"><Info size={14} className="text-muted" aria-hidden />How these numbers are calculated</summary>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-muted">{Object.values(data.definitions).map((text) => <li key={text}>{text}</li>)}</ul>
        </details>
      )}
    </div>
  );
}
