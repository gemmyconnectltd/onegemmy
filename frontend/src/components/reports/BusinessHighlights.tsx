"use client";

import type { ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, DonutChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "@/components/charts/lazy";
import { Bars, DetailsLink, Kpi, Row } from "@/components/reports/parts";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { useFinancialBreakdown, useOperationsReport, usePerformance, useSalesBreakdown, useSalespeopleReport } from "@/lib/api/hooks";
import type { PerformanceReport } from "@/lib/api/reports";
import { useAppConfig } from "@/lib/appConfig";
import { chartPalette } from "@/lib/chartColors";
import { cn } from "@/lib/utils";
import { atCost } from "@/lib/costVisibility";

type Money = (n: number | string | null | undefined) => string;
type Receivable = { outstanding: number | string; overdue: number | string } | null;

const compact = (v: number) => (Math.abs(v) >= 1e6 ? `${Math.round(v / 1e5) / 10}M` : Math.abs(v) >= 1e3 ? `${Math.round(v / 100) / 10}k` : String(v));
const METHOD_NAMES: Record<string, string> = { cash: "Cash", bank: "Bank", bank_transfer: "Bank transfer", card: "Card", momo: "Mobile money", mobile_money: "Mobile money", credit: "On credit", cheque: "Cheque", insurance: "Insurance" };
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
export function BusinessHighlights({ branchId, from, to, money, cash, receivable, payable = null, positionLoading }: {
  branchId?: string; from: string; to: string; money: Money; cash: number | string | null; receivable: Receivable; payable?: Receivable; positionLoading: boolean;
}) {
  const q = usePerformance({ from, to, branch: branchId, compare: "none" });
  if (q.isLoading) return <div className="space-y-4" aria-busy="true"><div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-[96px]" label="Loading figure" />)}</div><Skeleton className="h-72" label="Loading chart" /></div>;
  if (q.isError || !q.data) {
    if ((q.error as { status?: number } | null)?.status === 403) return null;
    return <LoadError title="Could not load the key numbers" error={q.error} onRetry={() => void q.refetch()} />;
  }
  return <Body r={q.data} branchId={branchId} money={money} cash={cash} receivable={receivable} payable={payable} positionLoading={positionLoading} />;
}

function Body({ r, branchId, money, cash, receivable, payable, positionLoading }: { r: PerformanceReport; branchId?: string; money: Money; cash: number | string | null; receivable: Receivable; payable: Receivable; positionLoading: boolean }) {
  const { theme } = useAppConfig();
  const c = chartPalette(theme === "dark");
  const scope = { from: r.from_date, to: r.to_date, branch: branchId };
  const categories = useSalesBreakdown(scope, "category");
  const ops = useOperationsReport(scope);
  const deposits = ops.data?.deposits ?? null;
  const finance = useFinancialBreakdown(scope, { enabled: r.can_see_expenses });
  const cur = r.current;
  // With no sales there is no cost to wait for: gross profit is zero and net profit is other income less expenses.
  const noSales = cur.orders === 0;
  const grossProfit = cur.gross_profit ?? (noSales ? 0 : null);
  const netProfit = cur.net_profit ?? (noSales && cur.expenses !== null ? (cur.other_income ?? 0) - cur.expenses : null);
  const period = `from=${r.from_date}&to=${r.to_date}`;
  const overdue = receivable ? Number(receivable.overdue) : 0;


  const trend = r.series.map((p) => ({ ...p, label: new Date(`${p.date}T00:00:00`).toLocaleDateString(undefined, r.grain === "month" || r.grain === "year" ? { month: "short", year: "2-digit" } : { day: "numeric", month: "short" }) }));
  const hasTrend = trend.some((p) => p.sales || p.expenses);
  const payments = r.by_payment.filter((p) => p.sales > 0);
  const donutColors = [c.income, c.blue, c.gold, c.profit, c.gray, c.expenses];

  return (
    <div className="space-y-5">
      {/* Key numbers: the period's sales, profit and expenses against the previous period, and today's money and stock */}
      <section aria-label="Key numbers" className="space-y-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-bold text-foreground">Key numbers</h2>
        </div>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi label="Sales" value={money(cur.sales)} href={`/sales/orders?${period}`}
            note={`${cur.orders.toLocaleString()} sale${cur.orders === 1 ? "" : "s"}${cur.average_order !== null ? ` · avg ${money(cur.average_order)}` : ""}`} />
          <Kpi label="Other income" value={r.can_see_other_income ? money(cur.other_income ?? 0) : "—"} href={r.can_see_other_income ? `/accounting/income?${period}` : undefined}
            note={r.can_see_other_income ? "Not from sales: rent, commissions, interest…" : "No access"} />
          <Kpi label="Gross profit" value={money(grossProfit)}
            note={grossProfit !== null ? "Sales minus cost of goods" : "Needs cost prices"} />
          <Kpi label="Expenses" value={r.can_see_expenses ? money(cur.expenses) : "—"} href={r.can_see_expenses ? `/expenses/list?${period}` : undefined}
            note={r.can_see_expenses ? "Approved" : "No access"} />
          <Kpi label={netProfit !== null && netProfit < 0 ? "Net loss" : "Net profit"} value={money(netProfit)}
            note={netProfit === null ? "Needs costs and expenses" : "After costs and expenses"} />
          <Kpi label="Cash available" value={positionLoading ? "…" : cash !== null ? money(cash) : "—"} href={cash !== null ? "/accounting/cash-bank" : undefined}
            note={positionLoading || cash !== null ? "Today · cash, bank and mobile money" : "Not available"} />
          <Kpi label="Owed to you" value={positionLoading ? "…" : receivable ? money(receivable.outstanding) : "—"} href={receivable ? "/debts/receivables" : undefined}
            note={receivable ? (overdue > 0 ? `${money(overdue)} overdue` : "Today · nothing overdue") : positionLoading ? "Today" : "Not available"} />
          <Kpi label="Cash deposited" value={ops.isLoading ? "…" : deposits ? money(deposits.total) : "—"} href={deposits ? "/reports/daily" : undefined}
            note={deposits ? `${deposits.count} deposit${deposits.count === 1 ? "" : "s"} to bank or mobile money` : ops.isLoading ? undefined : "Not available"} />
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
        <Panel title="Sales by category" sub="Money from sales, VAT included">
          {categories.isLoading ? <Skeleton className="h-32" label="Loading categories" /> : categories.isError ? <Empty>Not available for your account.</Empty> :
            <Bars money={money} empty="No sales in this period." rows={(categories.data?.rows ?? []).slice(0, 5).map((x) => ({ key: x.name, label: x.name, value: x.sales, sub: x.gross_profit !== null ? `${x.quantity.toLocaleString()} sold · ${money(x.gross_profit)} gross profit` : `${x.quantity.toLocaleString()} sold` }))} />}
        </Panel>
        <Panel title="Where the money went" sub={finance.data?.pending_expenses ? `${finance.data.pending_expenses} expense${finance.data.pending_expenses === 1 ? "" : "s"} waiting for approval` : "Approved expenses by category"} href={r.can_see_expenses ? `/expenses/list?${period}` : undefined}>
          {!r.can_see_expenses ? <Empty>Not available for your account.</Empty> : finance.isLoading ? <Skeleton className="h-32" label="Loading expenses" /> : finance.isError ? <Empty>Couldn&apos;t load expenses.</Empty> :
            <Bars money={money} empty="No approved expenses in this period." rows={(finance.data?.by_category ?? []).slice(0, 5).map((x) => ({ key: x.name, label: x.name, value: x.amount, sub: `${x.count} expense${x.count === 1 ? "" : "s"}` }))} />}
        </Panel>
      </div>

      <StockMoneyPeople r={r} branchId={branchId} money={money} cash={cash} receivable={receivable} payable={payable} />
    </div>
  );
}

/** Stock, where the money is, and the people behind the sales: customers and the sales team. Same period and branches. */
function StockMoneyPeople({ r, branchId, money, cash, receivable, payable }: { r: PerformanceReport; branchId?: string; money: Money; cash: number | string | null; receivable: Receivable; payable: Receivable }) {
  const { theme } = useAppConfig();
  const c = chartPalette(theme === "dark");
  const scope = { from: r.from_date, to: r.to_date, branch: branchId };
  const ops = useOperationsReport(scope);
  const team = useSalespeopleReport(scope);
  const inv = ops.data?.inventory ?? null;
  const people = ops.data?.customers ?? null;
  const buying = ops.data?.purchases ?? null;
  const period = `from=${r.from_date}&to=${r.to_date}`;
  const stockValue = inv?.valuation ?? r.stock?.valuation ?? null;

  // Where the money is today: what the business holds and what is owed either way, side by side.
  const position = [
    { name: "Cash & bank", hint: "Cash, bank and mobile money", value: cash !== null ? Number(cash) : null, color: c.income },
    { name: "Stock", hint: "At cost", value: stockValue, color: c.blue },
    { name: "Owed to you", hint: "By customers", value: receivable ? Number(receivable.outstanding) : null, color: c.gold },
    { name: "You owe", hint: "To suppliers", value: payable ? Number(payable.outstanding) : null, color: c.expenses },
  ].filter((p): p is { name: string; hint: string; value: number; color: string } => p.value !== null);
  const sellers = (team.data?.people ?? []).filter((p) => p.sales > 0).sort((a, b) => b.sales - a.sales).slice(0, 5);

  return (
    <section aria-label="Stock, money and people" className="space-y-2">
      <h2 className="text-sm font-bold text-foreground">Stock, money and people</h2>
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Where the money is" sub="Today · what you hold and what is owed" href="/accounting/cash-bank" className="lg:col-span-2">
          {!position.length ? <Empty>Not available for your account.</Empty> : (() => {
            const max = Math.max(...position.map((p) => Math.abs(p.value)), 1);
            return (
              <ul className="space-y-4 pt-1">
                {position.map((p) => (
                  <li key={p.name}>
                    <div className="mb-1.5 flex items-baseline justify-between gap-3">
                      <span className="text-[13px] font-medium text-foreground">{p.name}<span className="ml-2 text-[11px] text-muted">{p.hint}</span></span>
                      <span className="shrink-0 text-[15px] font-bold tabular-nums text-foreground">{money(p.value)}</span>
                    </div>
                    <div className="h-3 overflow-hidden rounded-full bg-surface"><div className="h-full rounded-full" style={{ width: `${Math.max(1.5, (Math.abs(p.value) / max) * 100)}%`, backgroundColor: p.color }} /></div>
                  </li>
                ))}
              </ul>
            );
          })()}
        </Panel>

        <Panel title="Stock" sub="Today · at cost" href="/inventory/stock">
          {ops.isLoading ? <Skeleton className="h-40" label="Loading stock" /> : !inv ? <Empty>Not available for your account.</Empty> : (
            <div>
              <p className="text-[22px] font-bold tabular-nums text-foreground">{atCost(inv.valuation, money)}</p>
              <p className="mb-2 text-[12px] text-muted">{inv.products.toLocaleString()} active products</p>
              <Row label="Out of stock" value={inv.out_of_stock} tone={inv.out_of_stock ? "error" : undefined} href="/inventory/stock" />
              <Row label="Running low" value={inv.low_stock} tone={inv.low_stock ? "warning" : undefined} href="/inventory/stock" />
              <Row label="Not sold in the period" value={inv.slow_moving.length >= 10 ? "10+ products" : `${inv.slow_moving.length} products`} />
              {!!inv.largest?.length && <>
                <p className="mt-3 text-[11px] font-semibold uppercase tracking-wide text-muted">Most money held in</p>
                {inv.largest.slice(0, 3).map((line) => <Row key={line.name} label={line.name} value={atCost(line.value, money)} />)}
              </>}
            </div>
          )}
        </Panel>
      </div>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Panel title="Customers" sub="Who bought in the period" href="/customers">
          {ops.isLoading ? <Skeleton className="h-40" label="Loading customers" /> : !people ? <Empty>Not available for your account.</Empty> : (
            <div>
              <dl className="mb-3 grid grid-cols-3 gap-2">
                <div><dt className="text-[12px] text-muted">Bought</dt><dd className="text-xl font-bold tabular-nums">{people.buying_customers.toLocaleString()}</dd></div>
                <div><dt className="text-[12px] text-muted">New</dt><dd className="text-xl font-bold tabular-nums">{people.new_customers.toLocaleString()}</dd></div>
                <div><dt className="text-[12px] text-muted">Came back</dt><dd className="text-xl font-bold tabular-nums">{people.returning.toLocaleString()}</dd></div>
              </dl>
              <Bars money={money} empty="No named customers bought in this period." rows={people.top.slice(0, 4).map((t) => ({ key: t.name, label: t.name, value: t.sales, sub: `${t.orders} sale${t.orders === 1 ? "" : "s"}` }))} />
            </div>
          )}
        </Panel>

        <Panel title="Sales team" sub="Who sold the most" href="/reports/salespeople">
          {team.isLoading ? <Skeleton className="h-40" label="Loading sales team" /> : team.isError ? <Empty>Not available for your account.</Empty> :
            <Bars money={money} empty="No sales by staff in this period." rows={sellers.map((p) => ({ key: p.salesperson_id ?? p.salesperson, label: p.salesperson, value: p.sales, sub: `${p.orders} sale${p.orders === 1 ? "" : "s"}${p.outstanding > 0 ? ` · ${money(p.outstanding)} not yet paid` : ""}` }))} />}
        </Panel>

        <Panel title="Running low" sub="Today · reorder soon" href="/inventory/stock">
          {ops.isLoading ? <Skeleton className="h-40" label="Loading low stock" /> : !inv ? <Empty>Not available for your account.</Empty> : inv.low.length === 0 ? <Empty>Nothing is running low.</Empty> :
            inv.low.slice(0, 6).map((p) => <Row key={p.name} label={p.name} value={p.stock <= 0 ? "Out" : `${p.stock.toLocaleString()} left`} tone={p.stock <= 0 ? "error" : "warning"} />)}
        </Panel>

        <Panel title="Purchases" sub="Bought from suppliers in the period" href={`/reports/purchases?period=custom&${period}`}>
          {ops.isLoading ? <Skeleton className="h-40" label="Loading purchases" /> : !buying ? <Empty>Not available for your account.</Empty> : (
            <div>
              <p className="text-[22px] font-bold tabular-nums text-foreground">{money(buying.total)}</p>
              <p className="mb-2 text-[12px] text-muted">{buying.orders.toLocaleString()} purchase order{buying.orders === 1 ? "" : "s"}</p>
              <Bars money={money} empty="No purchases in this period." rows={buying.top_suppliers.slice(0, 3).map((x) => ({ key: x.name, label: x.name, value: x.amount, sub: `${x.orders} order${x.orders === 1 ? "" : "s"}` }))} />
            </div>
          )}
        </Panel>
      </div>
    </section>
  );
}
