"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, DonutChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "@/components/charts/lazy";
import { Bars, DetailsLink, Kpi, Row } from "@/components/reports/parts";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { useFinancialBreakdown, usePerformance, useSalesBreakdown } from "@/lib/api/hooks";
import type { PerformanceReport } from "@/lib/api/reports";
import { useAppConfig } from "@/lib/appConfig";
import { chartPalette } from "@/lib/chartColors";
import { cn } from "@/lib/utils";

type Money = (n: number | string | null | undefined) => string;
type Receivable = { outstanding: number | string; overdue: number | string } | null;

const compact = (v: number) => (Math.abs(v) >= 1e6 ? `${Math.round(v / 1e5) / 10}M` : Math.abs(v) >= 1e3 ? `${Math.round(v / 100) / 10}k` : String(v));
const METHOD_NAMES: Record<string, string> = { cash: "Cash", bank: "Bank", bank_transfer: "Bank transfer", card: "Card", momo: "Mobile money", mobile_money: "Mobile money", credit: "On credit", cheque: "Cheque" };
const methodName = (m: string) => METHOD_NAMES[m.toLowerCase()] ?? m.replace(/_/g, " ").replace(/^\w/, (s) => s.toUpperCase());

function Panel({ title, sub, href, children, className }: { title: string; sub?: string; href?: string; children: ReactNode; className?: string }) {
  return (
    <section className={cn("flex min-w-0 flex-col rounded-xl border border-border bg-card", className)} aria-label={title}>
      <header className="flex items-start justify-between gap-2 px-4 pt-4">
        <div className="min-w-0"><h3 className="pesaa-card-title truncate text-foreground">{title}</h3>{sub && <p className="text-[12px] text-muted">{sub}</p>}</div>
        {href && <DetailsLink href={href} />}
      </header>
      <div className="flex-1 px-4 pb-4 pt-3">{children}</div>
    </section>
  );
}
const Empty = ({ children }: { children: ReactNode }) => <p className="py-8 text-center text-[13px] text-muted">{children}</p>;

/**
 * The numbers an owner looks at first, the same ones as Business reports and from the same service (one branch, or every
 * branch when `branchId` is left out), what needs attention, and charts of the period. Amounts only: no percentages.
 * Used by the dashboard and the branch report.
 */
export function BusinessHighlights({ branchId, from, to, money, cash, receivable, positionLoading }: {
  branchId?: string; from: string; to: string; money: Money; cash: number | string | null; receivable: Receivable; positionLoading: boolean;
}) {
  const q = usePerformance({ from, to, branch: branchId, compare: "none" });
  if (q.isLoading) return <div className="space-y-4" aria-busy="true"><div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-[96px]" label="Loading figure" />)}</div><Skeleton className="h-72" label="Loading chart" /></div>;
  if (q.isError || !q.data) {
    if ((q.error as { status?: number } | null)?.status === 403) return null;
    return <LoadError title="Could not load the key numbers" error={q.error} onRetry={() => void q.refetch()} />;
  }
  return <Body r={q.data} branchId={branchId} money={money} cash={cash} receivable={receivable} positionLoading={positionLoading} />;
}

function Body({ r, branchId, money, cash, receivable, positionLoading }: { r: PerformanceReport; branchId?: string; money: Money; cash: number | string | null; receivable: Receivable; positionLoading: boolean }) {
  const { theme } = useAppConfig();
  const c = chartPalette(theme === "dark");
  const scope = { from: r.from_date, to: r.to_date, branch: branchId };
  const categories = useSalesBreakdown(scope, "category");
  const finance = useFinancialBreakdown(scope, { enabled: r.can_see_expenses });
  const cur = r.current;
  const period = `from=${r.from_date}&to=${r.to_date}`;
  const overdue = receivable ? Number(receivable.overdue) : 0;

  const attention = [
    overdue > 0 ? { tone: "error", tag: "Owed", text: `${money(overdue)} overdue from customers`, href: "/debts/receivables" } : null,
    r.stock?.out_of_stock ? { tone: "error", tag: "Stock", text: `${r.stock.out_of_stock} product${r.stock.out_of_stock === 1 ? "" : "s"} out of stock`, href: "/inventory/stock" } : null,
    r.stock?.low_stock ? { tone: "warning", tag: "Reorder", text: `${r.stock.low_stock} product${r.stock.low_stock === 1 ? "" : "s"} running low`, href: "/inventory/stock" } : null,
    cur.items_missing_cost ? { tone: "warning", tag: "Cost", text: `${cur.items_missing_cost} sold item${cur.items_missing_cost === 1 ? "" : "s"} without a cost price`, href: "/inventory/products" } : null,
    cur.net_profit !== null && cur.net_profit < 0 ? { tone: "error", tag: "Loss", text: `Running at a loss of ${money(Math.abs(cur.net_profit))}`, href: `/accounting/reports?report=income-statement&${period}` } : null,
  ].filter(Boolean).slice(0, 4) as { tone: "error" | "warning"; tag: string; text: string; href: string }[];

  const trend = r.series.map((p) => ({ ...p, label: new Date(`${p.date}T00:00:00`).toLocaleDateString(undefined, r.grain === "month" || r.grain === "year" ? { month: "short", year: "2-digit" } : { day: "numeric", month: "short" }) }));
  const hasTrend = trend.some((p) => p.sales || p.expenses);
  const payments = r.by_payment.filter((p) => p.sales > 0);
  const donutColors = [c.income, c.blue, c.gold, c.profit, c.gray, c.expenses];

  return (
    <div className="space-y-5">
      {attention.length > 0 && (
        <section aria-label="Needs attention" className="flex flex-wrap overflow-hidden rounded-xl border border-border bg-card">
          {attention.map((a) => (
            <Link key={a.tag + a.text} href={a.href} className="flex min-w-[220px] flex-1 items-center gap-2.5 border-b border-r border-border px-4 py-3 text-[13px] text-foreground hover:bg-surface focus-visible:outline-2 focus-visible:outline-accent">
              <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-[12px] font-medium", a.tone === "error" ? "bg-red-50 text-red-700 dark:bg-red-500/10 dark:text-red-400" : "bg-amber-50 text-amber-800 dark:bg-amber-500/10 dark:text-amber-400")}>{a.tag}</span>
              <span className="min-w-0 truncate">{a.text}</span>
            </Link>
          ))}
        </section>
      )}

      {/* Key numbers: the period's sales, profit and expenses against the previous period, and today's money and stock */}
      <section aria-label="Key numbers" className="space-y-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-bold text-foreground">Key numbers</h2>
        </div>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
          <Kpi label="Sales" value={money(cur.sales)} href={`/sales/orders?${period}`}
            note={`${cur.orders.toLocaleString()} sale${cur.orders === 1 ? "" : "s"}${cur.average_order !== null ? ` · avg ${money(cur.average_order)}` : ""}`} />
          <Kpi label="Gross profit" value={money(cur.gross_profit)}
            note={cur.gross_margin !== null ? "Sales minus cost of goods" : "Needs cost prices"} />
          <Kpi label="Expenses" value={r.can_see_expenses ? money(cur.expenses) : "—"} href={r.can_see_expenses ? `/expenses/list?${period}` : undefined}
            note={r.can_see_expenses ? "Approved" : "No access"} />
          <Kpi label={cur.net_profit !== null && cur.net_profit < 0 ? "Net loss" : "Net profit"} value={money(cur.net_profit)}
            note={cur.net_profit === null ? "Needs costs and expenses" : "After costs and expenses"} />
          <Kpi label="Cash available" value={positionLoading ? "…" : cash !== null ? money(cash) : "—"} href={cash !== null ? "/accounting/cash-bank" : undefined}
            note={positionLoading || cash !== null ? "Today · cash, bank and mobile money" : "Not available"} />
          <Kpi label="Owed to you" value={positionLoading ? "…" : receivable ? money(receivable.outstanding) : "—"} href={receivable ? "/debts/receivables" : undefined}
            note={receivable ? (overdue > 0 ? `${money(overdue)} overdue` : "Today · nothing overdue") : positionLoading ? "Today" : "Not available"} />
        </div>
      </section>

      {/* Charts */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Sales and expenses" sub={`By ${r.grain} · ${hasTrend ? "hover a bar for the figures" : "no activity yet"}`} href={`/sales/orders?${period}`} className="lg:col-span-2">
          {!hasTrend ? <Empty>No sales or expenses in this period.</Empty> : (
            <>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={trend} barGap={2}>
                    <CartesianGrid strokeDasharray="3 3" stroke={c.grid} vertical={false} />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} interval="preserveStartEnd" minTickGap={12} />
                    <YAxis tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} width={48} tickFormatter={compact} />
                    <Tooltip contentStyle={c.tooltip} formatter={(v, name) => [money(Number(v)), name === "sales" ? "Sales" : name === "expenses" ? "Expenses" : "Profit"]} />
                    <Bar dataKey="sales" fill={c.income} radius={[4, 4, 0, 0]} maxBarSize={28} />
                    {r.can_see_expenses && <Bar dataKey="expenses" fill={c.expenses} radius={[4, 4, 0, 0]} maxBarSize={28} />}
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="mt-2 flex flex-wrap gap-4 text-[12px] text-muted">
                <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ backgroundColor: c.income }} />Sales</span>
                {r.can_see_expenses && <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ backgroundColor: c.expenses }} />Expenses</span>}
              </div>
            </>
          )}
        </Panel>

        <Panel title="How customers paid" sub="Sales by payment method">
          {!payments.length ? <Empty>No payments in this period.</Empty> : (
            <div>
              <div className="mx-auto h-40 w-40"><DonutChart data={payments.map((p) => ({ name: methodName(p.method), value: p.sales }))} colors={donutColors} innerRadius={46} outerRadius={72} tooltipStyle={c.tooltip} tooltipFormatter={(v) => money(Number(v))} /></div>
              <ul className="mt-3 space-y-0.5">{payments.map((p, i) => (
                <li key={p.method}><Row label={<span className="flex items-center gap-1.5"><span className="size-2.5 shrink-0 rounded-sm" style={{ backgroundColor: donutColors[i % donutColors.length] }} />{methodName(p.method)}</span>} value={money(p.sales)} /></li>
              ))}</ul>
            </div>
          )}
        </Panel>
      </div>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {!branchId && r.by_branch.length > 1 && (
          <Panel title="Sales by branch" sub="Revenue in the period" href={`/reports?period=custom&${period}&compare=none`}>
            <Bars money={money} empty="No sales in this period." rows={r.by_branch.slice(0, 6).map((x) => ({ key: x.id ?? x.name, label: x.name, value: x.sales, sub: `${x.orders.toLocaleString()} sale${x.orders === 1 ? "" : "s"}` }))} />
          </Panel>
        )}
        <Panel title="Top products" sub="By revenue" href={`/sales/orders?${period}`}>
          <Bars money={money} empty="No products sold in this period." rows={r.top_products.slice(0, 5).map((p) => ({ key: p.name, label: p.name, value: p.revenue, sub: `${p.quantity.toLocaleString()} sold` }))} />
        </Panel>
        <Panel title="Sales by category" sub="Revenue">
          {categories.isLoading ? <Skeleton className="h-32" label="Loading categories" /> : categories.isError ? <Empty>Not available for your account.</Empty> :
            <Bars money={money} empty="No sales in this period." rows={(categories.data?.rows ?? []).slice(0, 5).map((x) => ({ key: x.name, label: x.name, value: x.sales, sub: x.gross_profit !== null ? `${money(x.gross_profit)} gross profit` : undefined }))} />}
        </Panel>
        <Panel title="Where the money went" sub={finance.data?.pending_expenses ? `${finance.data.pending_expenses} expense${finance.data.pending_expenses === 1 ? "" : "s"} waiting for approval` : "Approved expenses by category"} href={r.can_see_expenses ? `/expenses/list?${period}` : undefined}>
          {!r.can_see_expenses ? <Empty>Not available for your account.</Empty> : finance.isLoading ? <Skeleton className="h-32" label="Loading expenses" /> : finance.isError ? <Empty>Couldn&apos;t load expenses.</Empty> :
            <Bars money={money} empty="No approved expenses in this period." rows={(finance.data?.by_category ?? []).slice(0, 5).map((x) => ({ key: x.name, label: x.name, value: x.amount, sub: `${x.count} expense${x.count === 1 ? "" : "s"}` }))} />}
        </Panel>
      </div>
    </div>
  );
}
