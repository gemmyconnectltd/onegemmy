"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle, ArrowDownRight, ArrowUpRight, Banknote, BarChart3, Boxes, Building2, ChevronRight, Coins, FileText, HandCoins, Landmark,
  MapPin, Package, PiggyBank, Receipt, RefreshCw, ShoppingCart, Smartphone, TrendingUp, Truck, Wallet,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "@/components/charts/lazy";
import { StatCard } from "@/components/ui/StatCard";
import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { DateRangeFilter } from "@/app/(erp)/dashboard/DateRangeFilter";
import { resolveSelection, type DateSelection } from "@/app/(erp)/dashboard/data";
import type { BranchDashboard as Data } from "@/lib/api/reports";
import { useBranchDashboard, useWorkspaceBranches } from "@/lib/api/hooks";
import { useAppConfig } from "@/lib/appConfig";
import { useAuth } from "@/lib/auth";
import { chartPalette } from "@/lib/chartColors";
import { fmtMoney } from "@/lib/config";
import { confirmWorkspaceChange } from "@/lib/unsavedChanges";

/** One branch's dashboard: the active branch only (the server checks the person may see it), every figure from the same
 *  service as its detailed report, and every card opens that report for this branch and period. The branch carries over to
 *  the report on its own (it's the workspace branch); the period goes in the link (?from=&to=). */

type Ok<K extends keyof Data> = Extract<Data[K], { status: "ok" }>;
const ok = <K extends keyof Data>(d: Data | undefined, k: K): Ok<K> | null => (d && (d[k] as { status: string }).status === "ok" ? d[k] as Ok<K> : null);
const n = (v: string | number | null | undefined) => Number(v ?? 0);

/** Why a section has no figure: never shown as a zero. */
function why(d: Data | undefined, k: keyof Data): string | undefined {
  const s = d ? (d[k] as { status: string }).status : undefined;
  return s === "no_access" ? "Not available for your account" : s === "off" ? "Module is turned off" : s === "error" ? "Couldn't load. Refresh to retry" : s === "unavailable" ? "Not available for this branch" : undefined;
}

function Change({ percent }: { percent: number | null | undefined }) {
  if (percent == null) return null;
  const up = percent >= 0;
  return <span className={`inline-flex items-center gap-0.5 font-semibold ${up ? "text-emerald-600 dark:text-emerald-400" : "text-red-600 dark:text-red-400"}`}>{up ? <ArrowUpRight size={11} /> : <ArrowDownRight size={11} />}{Math.abs(percent)}%</span>;
}

function Section({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return <section className="space-y-2.5"><div className="flex items-baseline justify-between gap-2"><h2 className="text-sm font-bold text-foreground">{title}</h2>{sub && <p className="text-[11px] text-muted">{sub}</p>}</div>{children}</section>;
}

function Panel({ title, href, action = "View report", children }: { title: string; href?: string; action?: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0 rounded-xl border border-border bg-card">
      <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
        <h3 className="text-[13px] font-bold text-foreground">{title}</h3>
        {href && <Link href={href} className="flex items-center gap-0.5 text-[11px] font-bold text-accent hover:underline">{action}<ChevronRight size={11} /></Link>}
      </div>
      <div className="p-4">{children}</div>
    </div>
  );
}

/** The end of a trend bucket, so clicking a bar opens exactly the sales of that day / week / month. */
function bucketEnd(start: string, grain: "day" | "week" | "month", to: string): string {
  const d = new Date(`${start}T00:00:00`);
  if (grain === "week") d.setDate(d.getDate() + 6);
  if (grain === "month") { d.setMonth(d.getMonth() + 1); d.setDate(0); }
  const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  return grain === "day" ? start : iso > to ? to : iso;
}

/** Switch between the branches this person may see, or back to all of them (the main dashboard). */
function BranchPicker({ current }: { current: string }) {
  const { user, setActiveBranchId } = useAuth();
  const branches = useWorkspaceBranches(1);
  const fixed = !!user?.branchId;
  const items = branches.data?.items ?? [];
  if (fixed || items.length < 2) return null;
  return (
    <Select aria-label="Branch" value={current} className="w-auto! min-w-[11rem]"
      onChange={(e) => { if (confirmWorkspaceChange()) setActiveBranchId(e.target.value || null); }}>
      <option value="">All branches (main dashboard)</option>
      {items.map((b) => <option key={b.id} value={b.id}>{b.name}{b.is_main ? " (Main)" : ""}</option>)}
    </Select>
  );
}

export function BranchDashboard({ branchId }: { branchId: string }) {
  const { activeBranchId, hasPermission } = useAuth();
  const router = useRouter();
  const { currencySymbol, theme } = useAppConfig();
  const c = chartPalette(theme === "dark");
  const [selection, setSelection] = useState<DateSelection>({ key: "month" });
  const range = resolveSelection(selection);
  const q = useBranchDashboard(branchId, range.from, range.to);
  const d = q.data;
  const money = (v: string | number | null | undefined) => fmtMoney(n(v), currencySymbol);
  const period = `from=${range.from}&to=${range.to}`;

  const sales = ok(d, "sales"), stock = ok(d, "stock"), profit = ok(d, "profit"), cash = ok(d, "cash"), debts = ok(d, "debts"), expenses = ok(d, "expenses");
  const unallocated = ok(d, "unallocated");
  const loading = q.isLoading;
  const updated = q.dataUpdatedAt ? new Date(q.dataUpdatedAt).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : null;
  const net = profit ? n(profit.net_profit) : null;

  if (q.isError) return <LoadError title="Could not load this branch's dashboard" error={q.error} onRetry={() => void q.refetch()} />;

  const reports: { group: string; items: { label: string; href: string; icon: typeof FileText; show: boolean }[] }[] = [
    { group: "Financial", items: [
      { label: "Profit & Loss", href: `/accounting/reports?report=income-statement&${period}`, icon: BarChart3, show: hasPermission("journal_entries:read") },
      { label: "Balance Sheet", href: `/accounting/reports?report=balance-sheet&${period}`, icon: Landmark, show: hasPermission("journal_entries:read") },
      { label: "Cash Flow", href: `/accounting/reports?report=cash-flow&${period}`, icon: Wallet, show: hasPermission("journal_entries:read") },
      { label: "Trial Balance", href: `/accounting/reports?report=trial-balance&${period}`, icon: FileText, show: hasPermission("journal_entries:read") },
      { label: "General Ledger", href: `/accounting/reports?report=general-ledger&${period}`, icon: FileText, show: hasPermission("journal_entries:read") },
      { label: "Other income", href: `/accounting/income?${period}`, icon: Coins, show: hasPermission("journal_entries:read") },
      { label: "Expenses", href: `/expenses/list?${period}`, icon: Receipt, show: hasPermission("expenses:read") },
      { label: "Receivables aging", href: `/accounting/reports?report=receivables-aging&${period}`, icon: HandCoins, show: hasPermission("accounts_receivable:read") },
      { label: "Payables aging", href: `/accounting/reports?report=payables-aging&${period}`, icon: Truck, show: hasPermission("accounts_payable:read") },
    ] },
    { group: "Business", items: [
      { label: "Sales history", href: `/sales/orders?${period}`, icon: ShoppingCart, show: hasPermission("orders:read") },
      { label: "Daily branch report", href: `/reports/branches/${branchId}?${period}`, icon: FileText, show: hasPermission("reports:read") },
      { label: "Stock & valuation", href: "/inventory/stock", icon: Boxes, show: hasPermission("items:read") },
      { label: "Stock movements", href: "/inventory/movements", icon: Package, show: hasPermission("items:read") },
      { label: "Low stock", href: "/inventory/products?stock=low", icon: AlertTriangle, show: hasPermission("items:read") },
      { label: "Purchases", href: "/procurement/orders", icon: Truck, show: hasPermission("purchase_orders:read") },
    ] },
  ];

  return (
    <div className="space-y-6">
      {/* Header: which branch, where, the period and when the figures were read */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground"><Building2 size={20} className="shrink-0 text-accent" aria-hidden />
            <span className="truncate">{d?.branch.name ?? "Branch"}</span>{d?.branch.is_main && <span className="rounded-full bg-accent/10 px-2 py-0.5 text-[11px] font-semibold text-accent">Main branch</span>}</h1>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-sm text-muted">
            {d?.branch.location && <span className="flex items-center gap-1"><MapPin size={13} aria-hidden />{d.branch.location}</span>}
            <span>{range.label} · this branch only</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <BranchPicker current={activeBranchId ?? ""} />
          <DateRangeFilter value={selection} onChange={setSelection} />
          <Button variant="outline" onClick={() => void q.refetch()} disabled={q.isFetching} aria-label="Refresh figures" title={updated ? `Updated ${updated}` : undefined}>
            <RefreshCw size={14} className={q.isFetching ? "animate-spin" : ""} />{updated ? <span className="hidden sm:inline">Updated {updated}</span> : "Refresh"}
          </Button>
        </div>
      </div>

      {unallocated && unallocated.journals > 0 && (
        <p role="note" className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[12.5px] text-amber-800 dark:text-amber-300">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden />
          {unallocated.journals} journal {unallocated.journals === 1 ? "entry" : "entries"} in this period {unallocated.journals === 1 ? "isn't" : "aren't"} assigned to any branch. {unallocated.journals === 1 ? "It's" : "They're"} not in this branch&apos;s figures, only in the All branches totals.
        </p>
      )}

      {/* 1. Financial overview */}
      <Section title="Financial overview" sub={range.label}>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatCard label="Sales" icon={ShoppingCart} loading={loading} value={sales ? money(sales.total) : "—"} href={sales ? `/sales/orders?${period}` : undefined}
            hint={sales ? `${sales.count} sale${sales.count === 1 ? "" : "s"}${sales.average != null ? ` · avg ${money(sales.average)}` : ""}` : why(d, "sales")} />
          <StatCard label="Other income" icon={Coins} color="#0284c7" loading={loading} value={profit ? money(profit.other_income) : "—"} href={profit ? `/accounting/income?${period}` : undefined}
            hint={profit ? "Not from sales" : why(d, "profit")} />
          <StatCard label="Expenses" icon={Receipt} color="#d97706" loading={loading} value={expenses ? money(expenses.total) : "—"} href={expenses ? `/expenses/list?${period}` : undefined}
            hint={expenses ? (expenses.categories[0] ? `Most: ${expenses.categories[0].name}` : "None recorded") : why(d, "expenses")} />
          <StatCard label={net != null && net < 0 ? "Loss" : "Net profit"} icon={TrendingUp} loading={loading} tone={net != null && net < 0 ? "danger" : "default"}
            value={profit ? money(profit.net_profit) : "—"} href={profit ? `/accounting/reports?report=income-statement&${period}` : undefined}
            hint={profit ? (profit.net_margin_pct != null ? `${profit.net_margin_pct}% margin` : "From posted journals") : why(d, "profit")} />
        </div>
        {sales && Object.keys(sales.previous).length > 0 && (
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 px-1 text-[11.5px] text-muted">
            <span>Compared with the previous {range.label.toLowerCase().includes("month") ? "period" : "period of the same length"}:</span>
            <span>Sales <Change percent={sales.previous.sales?.percent} /></span>
            <span>Number of sales <Change percent={sales.previous.orders?.percent} /></span>
            <span>Average sale <Change percent={sales.previous.average_order?.percent} /></span>
          </p>
        )}
      </Section>

      {/* 2. Assets and cash position (today) */}
      <Section title="Assets & cash" sub="As of today">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatCard label="Stock value (at cost)" icon={Boxes} color="#7c3aed" loading={loading} value={stock ? money(stock.value) : "—"} href={stock ? "/inventory/stock" : undefined}
            hint={stock ? `${stock.units.toLocaleString()} units · ${stock.products} products` : why(d, "stock")} />
          <StatCard label="Bank" icon={Landmark} color="#0369a1" loading={loading} value={cash ? money(cash.bank) : "—"} href={cash ? "/accounting/cash-bank" : undefined}
            hint={cash ? `Cash in hand ${money(cash.cash)}` : why(d, "cash")} />
          <StatCard label="Mobile money" icon={Smartphone} color="#ca8a04" loading={loading} value={cash ? money(cash.mobile_money) : "—"} href={cash ? "/accounting/cash-bank" : undefined}
            hint={cash ? `Total cash, bank & MoMo ${money(cash.total)}` : why(d, "cash")} />
          <StatCard label="Customer deposits" icon={PiggyBank} color="#64748b" loading={loading} value="Not tracked" hint="Advance payments aren't recorded in PESAA yet" />
        </div>
        {stock && (stock.low > 0 || stock.out > 0) && (
          <div className="flex flex-wrap gap-2 px-1 text-[12px]">
            {stock.low > 0 && <Link href="/inventory/products?stock=low" className="rounded-full bg-amber-500/10 px-2.5 py-1 font-semibold text-amber-700 hover:underline dark:text-amber-300">{stock.low} low on stock</Link>}
            {stock.out > 0 && <Link href="/inventory/products?stock=out" className="rounded-full bg-red-500/10 px-2.5 py-1 font-semibold text-red-700 hover:underline dark:text-red-400">{stock.out} out of stock</Link>}
          </div>
        )}
      </Section>

      {/* 3. Outstanding obligations: owed to the branch and owed by it, never netted */}
      <Section title="Outstanding" sub="As of today · owed to you and owed by you are kept apart">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatCard label="Customers owe this branch" icon={HandCoins} color="#0f766e" loading={loading} value={debts?.receivable ? money(debts.receivable.outstanding) : "—"}
            href={debts?.receivable ? "/debts/receivables" : undefined}
            hint={debts?.receivable ? `${n(debts.receivable.overdue) > 0 ? `${money(debts.receivable.overdue)} overdue` : "Nothing overdue"}` : why(d, "debts") ?? "Not available for your account"} tone={debts?.receivable && n(debts.receivable.overdue) > 0 ? "warning" : "default"} />
          <StatCard label="This branch owes suppliers" icon={Truck} color="#b45309" loading={loading} value={debts?.payable ? money(debts.payable.outstanding) : "—"}
            href={debts?.payable ? "/debts/payables" : undefined}
            hint={debts?.payable ? `${n(debts.payable.overdue) > 0 ? `${money(debts.payable.overdue)} overdue` : "Nothing overdue"}` : why(d, "debts") ?? "Not available for your account"} />
        </div>
      </Section>

      {/* 4. Analytics */}
      <Section title="Analytics" sub={range.label}>
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <Panel title="Sales and expenses" href={sales ? `/sales/orders?${period}` : undefined} action="Sales history">
              {loading ? <Skeleton className="h-56" label="Loading trend" /> : !sales ? <p className="py-10 text-center text-[12px] text-muted">{why(d, "sales")}</p> : sales.trend.every((p) => !p.sales && !p.expenses) ? <p className="py-10 text-center text-[12px] text-muted">No sales or expenses in this period.</p> : (
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={sales.trend.map((p) => ({ ...p, label: new Date(`${p.date}T00:00:00`).toLocaleDateString(undefined, sales.grain === "month" ? { month: "short" } : { day: "numeric", month: "short" }) }))}>
                      <CartesianGrid strokeDasharray="3 3" stroke={c.grid} vertical={false} />
                      <XAxis dataKey="label" tick={{ fontSize: 10, fill: c.tick }} axisLine={false} tickLine={false} />
                      <YAxis tick={{ fontSize: 10, fill: c.tick }} axisLine={false} tickLine={false} width={56} tickFormatter={(v: number) => v >= 1e6 ? `${Math.round(v / 1e5) / 10}M` : v >= 1e3 ? `${Math.round(v / 100) / 10}k` : String(v)} />
                      <Tooltip contentStyle={c.tooltip} formatter={(v, name) => [money(Number(v)), name === "sales" ? "Sales" : "Expenses"]} />
                      {/* A bar opens the sales of that day, week or month for this branch */}
                      <Bar dataKey="sales" fill={c.income} radius={[4, 4, 0, 0]} cursor="pointer"
                        onClick={(p: { date?: string; payload?: { date: string } }) => { const day = p.payload?.date ?? p.date; if (day) router.push(`/sales/orders?from=${day}&to=${bucketEnd(day, sales.grain, range.to)}`); }} />
                      {expenses && <Bar dataKey="expenses" fill={c.expenses} radius={[4, 4, 0, 0]} />}
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Panel>
          </div>
          <Panel title="Profit & loss" href={profit ? `/accounting/reports?report=income-statement&${period}` : undefined}>
            {loading ? <Skeleton className="h-56" label="Loading profit and loss" /> : !profit ? <p className="py-10 text-center text-[12px] text-muted">{why(d, "profit")}</p> : (
              <dl className="space-y-1.5 text-[13px]">
                {([["Revenue", profit.revenue], ["Cost of goods sold", -n(profit.cogs)], ["Gross profit", profit.gross_profit, true], ["Operating expenses", -n(profit.operating_expenses)],
                   ["Other income", profit.other_income], ["Other expenses", -n(profit.other_expenses)]] as [string, string | number, boolean?][]).map(([label, v, bold]) => (
                  <div key={label} className={`flex justify-between gap-2 ${bold ? "border-t border-border pt-1.5 font-semibold" : ""}`}><dt className="text-muted">{label}</dt><dd className="tabular-nums">{money(v)}</dd></div>
                ))}
                <div className={`flex justify-between gap-2 border-t border-border pt-1.5 font-bold ${n(profit.net_profit) < 0 ? "text-red-600 dark:text-red-400" : "text-foreground"}`}><dt>{n(profit.net_profit) < 0 ? "Net loss" : "Net profit"}</dt><dd className="tabular-nums">{money(profit.net_profit)}</dd></div>
                <p className="pt-1 text-[11px] text-muted">From this branch&apos;s posted journals. Previous period: {money(profit.previous_net_profit)}.</p>
              </dl>
            )}
          </Panel>
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          <Panel title="Expenses by category" href={expenses ? `/expenses/list?${period}` : undefined}>
            {loading ? <Skeleton className="h-40" label="Loading expenses" /> : !expenses ? <p className="py-6 text-center text-[12px] text-muted">{why(d, "expenses")}</p> : expenses.categories.length === 0 ? <p className="py-6 text-center text-[12px] text-muted">No approved expenses in this period.</p> : (
              <ul className="space-y-2">{expenses.categories.slice(0, 6).map((cat) => (
                <li key={cat.name}><Link href={`/expenses/list?${period}`} className="block hover:opacity-80">
                  <div className="flex justify-between gap-2 text-[12.5px]"><span className="truncate font-medium">{cat.name}</span><span className="tabular-nums">{money(cat.amount)}</span></div>
                  <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface"><div className="h-full rounded-full" style={{ width: `${Math.max(3, (cat.amount / (expenses.total || 1)) * 100)}%`, backgroundColor: c.expenses }} /></div>
                </Link></li>))}</ul>
            )}
          </Panel>
          <Panel title="Best-selling products" href={sales ? `/sales/orders?${period}` : undefined} action="Sales history">
            {loading ? <Skeleton className="h-40" label="Loading products" /> : !sales ? <p className="py-6 text-center text-[12px] text-muted">{why(d, "sales")}</p> : sales.top_products.length === 0 ? <p className="py-6 text-center text-[12px] text-muted">No sales in this period.</p> : (
              <ol className="space-y-1.5 text-[12.5px]">{sales.top_products.map((p, i) => <li key={p.name} className="flex justify-between gap-2"><span className="min-w-0 truncate"><span className="text-muted">{i + 1}.</span> {p.name} <span className="text-muted">× {p.quantity.toLocaleString()}</span></span><span className="shrink-0 tabular-nums">{money(p.revenue)}</span></li>)}</ol>
            )}
          </Panel>
          <Panel title="Where the money is" href={cash ? "/accounting/cash-bank" : undefined} action="Cash & bank">
            {loading ? <Skeleton className="h-40" label="Loading accounts" /> : !cash ? <p className="py-6 text-center text-[12px] text-muted">{why(d, "cash")}</p> : cash.accounts.length === 0 ? <p className="py-6 text-center text-[12px] text-muted">No cash, bank or mobile money accounts.</p> : (
              <ul className="space-y-1.5 text-[12.5px]">{cash.accounts.map((a) => (
                <li key={a.code} className="flex items-center justify-between gap-2"><span className="flex min-w-0 items-center gap-1.5">{a.kind === "Bank" ? <Landmark size={12} className="shrink-0 text-muted" /> : a.kind === "Mobile Money" ? <Smartphone size={12} className="shrink-0 text-muted" /> : <Banknote size={12} className="shrink-0 text-muted" />}<span className="truncate">{a.name}</span></span>
                  <span className={`shrink-0 tabular-nums ${n(a.balance) < 0 ? "text-red-600 dark:text-red-400" : ""}`}>{money(a.balance)}</span></li>))}</ul>
            )}
          </Panel>
        </div>
      </Section>

      {/* 5. Quick reports: only ones that give this branch's own figures, opened on this period */}
      <Section title="Reports for this branch" sub="Open on this branch and period">
        <div className="grid gap-4 md:grid-cols-2">
          {reports.map((g) => {
            const shown = g.items.filter((i) => i.show);
            if (!shown.length) return null;
            return (
              <div key={g.group} className="rounded-xl border border-border bg-card p-3">
                <p className="mb-2 px-1 text-[11px] font-bold uppercase tracking-wider text-muted">{g.group}</p>
                <div className="grid grid-cols-1 gap-1 sm:grid-cols-2">{shown.map((r) => (
                  <Link key={r.label} href={r.href} className="flex items-center gap-2 rounded-lg px-2 py-2 text-[13px] font-medium text-foreground hover:bg-surface hover:text-accent"><r.icon size={14} className="shrink-0 text-muted" aria-hidden />{r.label}<ChevronRight size={12} className="ml-auto text-muted" /></Link>
                ))}</div>
              </div>
            );
          })}
        </div>
      </Section>
    </div>
  );
}
