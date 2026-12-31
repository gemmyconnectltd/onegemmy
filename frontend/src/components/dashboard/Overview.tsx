"use client";

import Link from "next/link";
import { useMemo, type ReactNode } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  Activity, AlertTriangle, Banknote, BarChart3, Boxes, ChevronRight, Coins, HandCoins, Landmark, LineChart, Package, PackageX, ReceiptText, ShoppingCart, Smartphone,
  Target, Trophy, Truck, Users, Wallet,
} from "lucide-react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Sparkline, Tooltip, XAxis, YAxis } from "@/components/charts/lazy";
import { ExpiringSoon } from "@/components/inventory/ExpiringSoon";
import { DetailsLink } from "@/components/reports/parts";
import { buttonVariants } from "@/components/ui/Button";
import { Select } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { TableScroll } from "@/components/ui/TableScroll";
import { useMoneyPosition, useMyEntitlements, useOverview, useWorkspaceBranches } from "@/lib/api/hooks";
import { useTaxOverview } from "@/lib/api/taxManagement";
import type { CashKindTotal, MoneyPosition, OverviewData } from "@/lib/api/reports";
import { useAppConfig } from "@/lib/appConfig";
import { useAuth } from "@/lib/auth";
import { chartPalette, type ChartPalette } from "@/lib/chartColors";
import { currencyDecimals, formatMoney } from "@/lib/money";
import { axisAmount, compactMoney, periodFromSearch, periodName, previousName, saleTime, type OverviewPeriod } from "@/lib/overview";
import type { PeriodValue } from "@/lib/period";
import { confirmWorkspaceChange } from "@/lib/unsavedChanges";
import { cn } from "@/lib/utils";

/**
 * Overview (/dashboard), laid out like the approved reference: inventory beside six headline figures, revenue against expenses,
 * the net profit trend and the profit & loss, the top customers, products and team, then quick actions and business health.
 * Two requests (the period, and today's money position). Each part loads and fails on its own; a part the person may not see,
 * or whose module is off, is left out (the server sends null), never shown as zeros. One branch picked = that branch only.
 */

type Money = (n: number | string | null | undefined) => string;
const PRESETS: { key: OverviewPeriod["key"]; label: string }[] = [
  { key: "today", label: "Today" }, { key: "week", label: "This week" }, { key: "month", label: "This month" },
  { key: "quarter", label: "This quarter" }, { key: "year", label: "This year" },
];
const SHORT = (iso: string, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" }) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", opts);
const axisLabel = (iso: string, grain: string) => (grain === "month" || grain === "year" ? SHORT(iso, { month: "short" }) : SHORT(iso));

/** "30 Nov 2026", "1–30 Nov 2026", "28 Nov – 3 Dec 2026" or "15 Dec 2025 – 3 Jan 2026": a period's dates, said once. */
function rangeText(from: string, to: string) {
  const [fy, fm] = from.split("-").map(Number), [ty, tm] = to.split("-").map(Number);
  const full = (iso: string) => SHORT(iso, { day: "numeric", month: "short", year: "numeric" });
  if (from === to) return full(to);
  if (fy === ty && fm === tm) return `${Number(from.slice(8))}–${full(to)}`;
  if (fy === ty) return `${SHORT(from)} – ${full(to)}`;
  return `${full(from)} – ${full(to)}`;
}

/** The page's card: title with an icon chip, an optional "View …" link, and a body that fills the card's height. */
function Card({ title, icon: Icon, action, children, className }: { title: string; icon?: typeof Boxes; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section aria-label={title} className={cn("flex min-w-0 flex-col rounded-xl border border-border bg-card", className)}>
      <header className="flex items-center justify-between gap-3 px-4 pt-4 md:px-5">
        <h2 className="flex min-w-0 items-center gap-2 pesaa-card-title text-foreground">
          {Icon && <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-accent"><Icon size={17} aria-hidden /></span>}
          <span className="truncate">{title}</span>
        </h2>
        {action}
      </header>
      <div className="flex-1 px-4 pb-4 pt-3 md:px-5">{children}</div>
    </section>
  );
}

/** Switch between the branches this person may see, or all of them; the same choice as the top-bar switcher. */
function BranchPicker() {
  const { user, activeBranchId, setActiveBranchId } = useAuth();
  const branches = useWorkspaceBranches(1);
  const items = branches.data?.items ?? [];
  if (user?.branchId || items.length < 2) return null;
  return (
    <Select aria-label="Branch" value={activeBranchId ?? ""} className="w-auto! min-w-40"
      onChange={(e) => { const v = e.target.value || null; void confirmWorkspaceChange().then((ok) => { if (ok) setActiveBranchId(v); }); }}>
      <option value="">All branches</option>
      {items.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
    </Select>
  );
}

// ── Inventory card and the six headline figures ──────────────────────────────

function InventoryCard({ s, money, currency }: { s: NonNullable<MoneyPosition["stock"]>; money: Money; currency: string }) {
  return (
    <Card title="Inventory" icon={Boxes} action={<DetailsLink href="/inventory/stock" label="View inventory" />} className="h-full">
      <Link href="/inventory/stock" className="block rounded-lg focus-visible:outline-2 focus-visible:outline-accent">
        <p className="text-sm font-medium text-muted">Stock value</p>
        <p className="mt-1 text-lg font-extrabold tracking-tight tabular-nums text-foreground sm:text-xl" title={money(s.value)}>{compactMoney(s.value, currency, currencyDecimals(currency))}</p>
        <p className="text-sm text-muted">{s.products.toLocaleString()} products · at cost</p>
      </Link>
      <ul className="mt-4 divide-y divide-border border-t border-border">
        {[
          { key: "out", icon: PackageX, label: "Out of stock", value: s.out, href: "/inventory/stock?status=out", tone: s.out ? "text-(--error)" : "text-foreground", hint: s.out_names.length ? `Incl. ${s.out_names.join(", ")}` : "Everything is available" },
          { key: "low", icon: AlertTriangle, label: "Running low", value: s.low, href: "/inventory/stock?status=low", tone: s.low ? "text-(--warning)" : "text-foreground", hint: s.low ? "Reorder soon" : "Nothing to reorder" },
        ].map((r) => (
          <li key={r.key}>
            <Link href={r.href} className="flex min-h-11 items-center gap-3 py-3 hover:text-accent focus-visible:outline-2 focus-visible:outline-accent">
              <r.icon size={17} className={r.tone} aria-hidden />
              <span className="min-w-0 flex-1"><span className="block text-sm font-medium text-foreground">{r.label}</span><span className="block truncate text-xs text-muted">{r.hint}</span></span>
              <span className={cn("text-lg font-bold tabular-nums", r.tone)}>{r.value.toLocaleString()}</span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Where the money is today, in ONE card: cash in hand, mobile money and bank each with its accounts, and the total cash
 *  available. Never mixed with what customers owe or what is owed to suppliers. */
function MoneyCard({ cash, credit, money, currency, branches }: { cash: NonNullable<MoneyPosition["cash"]>; credit: MoneyPosition["receivables"]; money: Money; currency: string; branches: number }) {
  const decimals = currencyDecimals(currency);
  const rows = [
    { key: "cash", icon: Banknote, label: "Cash in hand", k: cash.cash_in_hand, empty: `Tills and safe · ${branches} branch${branches === 1 ? "" : "es"}` },
    { key: "momo", icon: Smartphone, label: "Mobile money", k: cash.mobile_money, empty: "No mobile money accounts" },
    { key: "bank", icon: Landmark, label: "Bank", k: cash.bank, empty: "No bank accounts" },
  ];
  const accounts = (k: CashKindTotal) => k.accounts.filter((a) => a.balance !== 0).slice(0, 3).map((a) => `${a.name} ${a.balance.toLocaleString("en-US", { maximumFractionDigits: decimals })}`).join(" · ");
  return (
    <Card title="Where the money is" icon={Wallet} action={<DetailsLink href="/accounting/cash-bank" label="Cash & bank" />} className="h-full">
      <Link href="/accounting/cash-bank" className="block rounded-lg focus-visible:outline-2 focus-visible:outline-accent">
        <p className="text-sm font-medium text-muted">Total cash available today</p>
        <p className="mt-1 text-lg font-extrabold tracking-tight tabular-nums text-foreground sm:text-xl" title={money(cash.total)}>{compactMoney(cash.total, currency, decimals)}</p>
        <p className="text-sm text-muted">Cash in hand + mobile money + bank</p>
      </Link>
      <ul className="mt-4 divide-y divide-border border-t border-border">
        {rows.map((r) => (
          <li key={r.key}>
            <Link href="/accounting/cash-bank" className="flex min-h-11 items-center gap-3 py-3 hover:text-accent focus-visible:outline-2 focus-visible:outline-accent">
              <r.icon size={17} className="text-muted" aria-hidden />
              <span className="min-w-0 flex-1"><span className="block text-sm font-medium text-foreground">{r.label}</span><span className="block truncate text-xs text-muted">{accounts(r.k) || r.empty}</span></span>
              <span className="text-base font-bold tabular-nums text-foreground" title={money(r.k.total)}>{compactMoney(r.k.total, currency, decimals)}</span>
            </Link>
          </li>
        ))}
      </ul>
      {/* Money on credit is owed to the business, not in hand: shown apart and never added to the cash total. */}
      {credit && (
        <Link href="/debts/receivables" className="mt-1 flex min-h-11 items-center gap-3 rounded-lg border border-dashed border-border px-3 py-3 hover:border-accent focus-visible:outline-2 focus-visible:outline-accent">
          <HandCoins size={17} className="text-(--warning)" aria-hidden />
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-medium text-foreground">Money on credit</span>
            <span className="block truncate text-xs text-muted">
              Customers owe you · not in the cash total{credit.overdue > 0 && <> · <span className="text-(--error)">{money(credit.overdue)} overdue</span></>}
            </span>
          </span>
          <span className="text-base font-bold tabular-nums text-foreground" title={money(credit.total)}>{compactMoney(credit.total, currency, currencyDecimals(currency))}</span>
        </Link>
      )}
    </Card>
  );
}

/** A headline figure: icon, label, value, one detail line, a small trend line when there is a series, and it opens its report. */
function Tile({ label, value, hint, icon: Icon, href, trend, color, tone, className }: {
  label: string; value: string; hint?: ReactNode; icon: typeof Boxes; href: string; trend?: number[]; color: string; tone?: "error"; className?: string;
}) {
  return (
    <Link href={href} className={cn(className, "group flex min-w-0 flex-col rounded-xl border border-border bg-card p-4 transition-colors hover:border-accent focus-visible:outline-2 focus-visible:outline-accent md:p-5")}>
      <div className="flex items-start justify-between gap-2">
        <span className="flex items-center gap-2">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-lg" style={{ backgroundColor: `color-mix(in srgb, ${color} 12%, transparent)`, color }}><Icon size={18} aria-hidden /></span>
          <span className="text-sm font-medium text-muted">{label}</span>
        </span>
        <ChevronRight size={16} className="text-muted transition-transform group-hover:translate-x-0.5" aria-hidden />
      </div>
      <p className={cn("mt-3 truncate text-lg font-extrabold tracking-tight tabular-nums sm:text-xl", tone === "error" ? "text-(--error)" : "text-foreground")} title={value}>{value}</p>
      <div className="mt-1 flex items-end justify-between gap-3">
        <p className="min-w-0 text-xs text-muted">{hint}</p>
        {trend && trend.length > 1 && <div className="hidden h-9 w-24 shrink-0 sm:block" aria-hidden><Sparkline data={trend.map((v) => ({ v }))} color={color} /></div>}
      </div>
    </Link>
  );
}

function Headline({ o, m, money, prevName, c, reportQuery, showTax }: { o: OverviewData; m?: MoneyPosition; money: Money; prevName: string | null; c: ChartPalette; reportQuery: string; showTax: boolean }) {
  const h = o.headline, cur = h.current, cmp = h.comparison?.has_data ? h.comparison : null, ch = cmp?.changes ?? {};
  const vs = (amount?: number | null) => (amount == null || amount === 0 ? null : `${amount > 0 ? "+" : "−"}${money(Math.abs(amount))} vs ${prevName ?? "previous period"}`);
  const series = (k: "sales" | "expenses" | "profit") => h.series.map((p) => Number(p[k] ?? 0));
  const net = o.profit ? o.profit.net_profit : cur.net_profit;
  // Net profit and its margin come from one source: the Income Statement when accounting is readable, else the sales figures.
  const margin = o.profit ? o.profit.net_margin : (cur.net_profit != null && cur.net_sales ? Math.round((cur.net_profit / cur.net_sales) * 1000) / 10 : null);
  const line = (...parts: (string | null | undefined | false)[]) => parts.filter(Boolean).join(" · ");
  // Stock corrections (5800: a gain is negative) are in net profit, as on the Income Statement; say so, so a count is never read as trading profit.
  const stockMove = Number(o.profit?.inventory_adjustments ?? 0);
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Tile label="Sales" value={money(cur.sales)} icon={ShoppingCart} color={c.primary} href={`/reports/sales?${reportQuery}`} trend={series("sales")}
        hint={line(`${cur.orders.toLocaleString()} sale${cur.orders === 1 ? "" : "s"}`, cur.average_order != null && `avg ${money(cur.average_order)}`, vs(ch.sales?.change))} />
      <Tile label="Revenue" value={money(cur.net_sales)} icon={Coins} color={c.primary} href={`/reports/finance?${reportQuery}`} trend={series("sales")}
        hint={line("Net of VAT", vs(ch.net_sales?.change))} />
      {h.can_see_other_income && (
        <Tile label="Other income" value={money(cur.other_income ?? 0)} icon={HandCoins} color={c.profit} href={`/accounting/income?from=${o.from_date}&to=${o.to_date}`}
          trend={h.series.map((p) => Number(p.other_income ?? 0))} hint={line("Not from sales: rent, commissions, interest…", vs(ch.other_income?.change))} />
      )}
      {h.can_see_expenses && (
        <Tile label="Expenses" value={money(cur.expenses)} icon={ReceiptText} color={c.expenses} href={`/expenses/list?from=${o.from_date}&to=${o.to_date}`} trend={series("expenses")}
          hint={line(o.expenses ? `${o.expenses.count} approved` : "Approved", vs(ch.expenses?.change))} />
      )}
      <Tile label={net != null && net < 0 ? "Net loss" : "Net profit"} value={net != null ? money(net) : "—"} icon={Wallet} color={c.primary} tone={net != null && net < 0 ? "error" : undefined}
        className={[h.can_see_expenses, h.can_see_other_income, !!m?.receivables, !!m?.payables, showTax].filter(Boolean).length === 4 ? "xl:col-span-2" : undefined}
        href={`/accounting/reports?report=income-statement&from=${o.from_date}&to=${o.to_date}`} trend={series("profit")}
        hint={net == null ? "Needs cost prices and expenses" : <>{line(margin != null && `Margin ${margin}%`)}{stockMove !== 0 && <><br /><span className="text-(--warning)">{stockMove < 0 ? `Includes ${money(-stockMove)} stock gain` : `After ${money(stockMove)} stock loss`} from count corrections</span></>}</>} />
      {showTax && <TaxTile from={o.from_date} to={o.to_date} money={money} c={c} />}
      {m?.receivables && (
        <Tile label="Customers" value={money(m.receivables.total)} icon={Users} color={c.gold} href="/debts/receivables"
          hint={m.receivables.overdue > 0 ? <span className="text-(--error)">{money(m.receivables.overdue)} overdue</span> : "Total receivables (owe us)"} />
      )}
      {m?.payables && (
        <Tile label="Suppliers" value={money(m.payables.total)} icon={Truck} color={c.blue} href="/debts/payables"
          hint={m.payables.due_7_days > 0 ? `${money(m.payables.due_7_days)} due this week` : "Total payables (we owe)"} />
      )}
    </div>
  );
}

// ── Charts and profit & loss ─────────────────────────────────────────────────

const Legend = ({ items }: { items: [string, string][] }) => (
  <span className="hidden items-center gap-3 text-xs text-muted sm:flex">{items.map(([label, color]) => <span key={label} className="flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ backgroundColor: color }} aria-hidden />{label}</span>)}</span>
);

function RevenueExpenses({ o, money, c }: { o: OverviewData; money: Money; c: ChartPalette }) {
  const h = o.headline;
  const data = h.series.map((p) => ({ label: axisLabel(p.date, h.grain), revenue: p.sales, expenses: p.expenses ?? 0 }));
  return (
    <Card title="Revenue vs expenses" icon={BarChart3} action={<Legend items={[["Revenue", c.primary], ...(h.can_see_expenses ? [["Expenses", c.warning] as [string, string]] : [])]} />} className="h-full">
      <div className="h-60" role="img" aria-label={`Revenue ${money(h.current.sales)}${h.can_see_expenses ? ` against expenses ${money(h.current.expenses)}` : ""} for the period`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} barGap={3}>
            <CartesianGrid strokeDasharray="3 3" stroke={c.grid} vertical={false} />
            <XAxis dataKey="label" tick={{ fontSize: 12, fill: c.tick }} axisLine={false} tickLine={false} interval="preserveStartEnd" minTickGap={16} />
            <YAxis tick={{ fontSize: 12, fill: c.tick }} axisLine={false} tickLine={false} width={44} tickFormatter={axisAmount} />
            <Tooltip contentStyle={c.tooltip} cursor={{ fill: "color-mix(in srgb, var(--primary) 6%, transparent)" }} formatter={(v, n) => [money(Number(v)), n === "revenue" ? "Revenue" : "Expenses"]} />
            <Bar dataKey="revenue" fill={c.primary} radius={[4, 4, 0, 0]} maxBarSize={20} />
            {h.can_see_expenses && <Bar dataKey="expenses" fill={c.warning} radius={[4, 4, 0, 0]} maxBarSize={20} />}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Card>
  );
}

function ProfitTrend({ o, money, c }: { o: OverviewData; money: Money; c: ChartPalette }) {
  const h = o.headline;
  const known = h.series.some((p) => p.profit != null);
  const data = h.series.map((p) => ({ label: axisLabel(p.date, h.grain), profit: p.profit ?? 0 }));
  return (
    <Card title="Net profit trend" icon={LineChart} action={known ? <span className="pesaa-badge pesaa-badge-success tabular-nums">{money(h.current.net_profit)}</span> : undefined} className="h-full">
      {!known ? <p className="flex h-60 items-center justify-center text-center text-sm text-muted">Add cost prices to products to see profit over time.</p> : (
        <div className="h-60" role="img" aria-label={`Net profit for the period: ${money(h.current.net_profit)}`}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={c.grid} vertical={false} />
              <XAxis dataKey="label" tick={{ fontSize: 12, fill: c.tick }} axisLine={false} tickLine={false} interval="preserveStartEnd" minTickGap={16} />
              <YAxis tick={{ fontSize: 12, fill: c.tick }} axisLine={false} tickLine={false} width={44} tickFormatter={axisAmount} />
              <Tooltip contentStyle={c.tooltip} formatter={(v) => [money(Number(v)), "Net profit"]} />
              <Area dataKey="profit" type="monotone" stroke={c.primary} fill={c.primary} fillOpacity={0.14} strokeWidth={2.5} dot={data.length <= 31 ? { r: 3, fill: c.primary } : false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}

/** Profit & loss from posted accounting entries (the Income Statement), so it matches Accounting → Reports. */
function ProfitLoss({ p, money, href, name }: { p: NonNullable<OverviewData["profit"]>; money: Money; href: string; name: string }) {
  const lines: [string, string, boolean?][] = [
    ["Revenue", money(p.revenue)], ["Cost of goods sold", p.cogs == null ? "—" : `− ${money(p.cogs)}`], ["Gross profit", money(p.gross_profit), true],
    ...(p.inventory_adjustments ? [["Stock adjustments", p.inventory_adjustments > 0 ? `− ${money(p.inventory_adjustments)}` : `+ ${money(-p.inventory_adjustments)}`] as [string, string]] : []),
    ["Operating expenses", `− ${money(p.operating_expenses)}`], ["Other income", money(p.other_income)], ["Other expenses", `− ${money(p.other_expenses)}`],
  ];
  const loss = p.net_profit < 0;
  return (
    <Card title={`Profit & loss (${name})`} icon={Activity} action={<DetailsLink href={href} label="View report" />} className="h-full">
      <dl className="space-y-1 text-sm">
        {lines.map(([k, v, bold]) => (
          <div key={k} className={cn("flex justify-between gap-3 rounded-lg px-2 py-1.5", bold && "bg-primary/10 font-semibold")}>
            <dt className={bold ? "text-foreground" : "text-muted"}>{k}</dt><dd className="tabular-nums text-foreground">{v}</dd>
          </div>
        ))}
        <div className={cn("mt-2 flex items-center justify-between gap-3 rounded-lg px-3 py-2.5 font-semibold", loss ? "bg-(--error)/10 text-(--error)" : "bg-primary text-primary-foreground")}>
          <dt>{loss ? "Net loss" : "Net profit"}{p.net_margin != null && <span className="ml-2 text-xs font-normal opacity-90">{p.net_margin}% margin</span>}</dt>
          <dd className="tabular-nums">{money(p.net_profit)}</dd>
        </div>
      </dl>
    </Card>
  );
}

// ── Top 10 tables ────────────────────────────────────────────────────────────

function Ranked({ head, rows, total, empty, label }: { head: { label: string; right?: boolean }[]; rows: ReactNode[][]; total?: ReactNode[]; empty: string; label: string }) {
  if (!rows.length) return <p className="flex h-full min-h-32 items-center justify-center text-center text-sm text-muted">{empty}</p>;
  return (
    <div className="-mx-4 md:-mx-5">
      <TableScroll label={label}>
        <table className="w-full min-w-[360px] text-left">
          <thead><tr>{head.map((h) => <th key={h.label} scope="col" className={h.right ? "text-right" : undefined}>{h.label}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>{r.map((cell, j) => <td key={j} className={cn(j === 0 && "w-8 text-muted", head[j].right && "text-right tabular-nums")}>{cell}</td>)}</tr>)}</tbody>
          {total && <tfoot><tr className="bg-primary/10 font-semibold">{total.map((cell, j) => <td key={j} className={cn("px-4 py-3", head[j].right && "text-right tabular-nums")}>{cell}</td>)}</tr></tfoot>}
        </table>
      </TableScroll>
    </div>
  );
}

function TopCustomers({ r, money }: { r: NonNullable<OverviewData["customer_relations"]>; money: Money }) {
  const top = r.top.slice(0, 5);
  const sum = top.reduce((a, t) => a + t.purchases, 0);
  return (
    <Card title="Top 5 customers" icon={Users} action={<DetailsLink href="/customers" label="View all" />} className="h-full">
      <Ranked label="Top customers" empty="No named customers bought in this period."
        head={[{ label: "#" }, { label: "Customer" }, { label: "Orders", right: true }, { label: "Sales", right: true }]}
        rows={top.map((t, i) => [i + 1,
          <Link key="n" href={`/customers/${t.id}`} className="flex max-w-44 items-center gap-1.5 whitespace-nowrap font-medium text-foreground hover:text-accent hover:underline sm:max-w-56"
            title={t.overdue ? `${t.name} · ${money(t.overdue)} overdue` : t.name}>
            <span className="truncate">{t.name}</span>
            {t.overdue ? <span className="size-2 shrink-0 rounded-full bg-(--error)" role="img" aria-label="Has an overdue balance" /> : null}
          </Link>, t.orders.toLocaleString(), money(t.purchases)])}
        total={["", "Total", top.reduce((a, t) => a + t.orders, 0).toLocaleString(), money(sum)]} />
    </Card>
  );
}

function TopProducts({ rows, money, reportQuery }: { rows: OverviewData["top_products"]; money: Money; reportQuery: string }) {
  return (
    <Card title="Top 5 products" icon={Package} action={<DetailsLink href={`/reports/sales?${reportQuery}`} label="View all" />} className="h-full">
      <Ranked label="Top products" empty="No products sold in this period." head={[{ label: "#" }, { label: "Product" }, { label: "Qty", right: true }, { label: "Revenue", right: true }]}
        rows={rows.slice(0, 5).map((p, i) => [i + 1, <span key="n" className="font-medium text-foreground">{p.name}</span>, p.quantity.toLocaleString(), money(p.revenue)])} />
    </Card>
  );
}

function Team({ rows, money, reportQuery }: { rows: NonNullable<OverviewData["team"]>; money: Money; reportQuery: string }) {
  return (
    <Card title="Team performance" icon={Trophy} action={<DetailsLink href={`/reports/salespeople?${reportQuery}`} label="View details" />} className="h-full">
      <Ranked label="Team performance" empty="No sales by staff in this period." head={[{ label: "#" }, { label: "Staff" }, { label: "Sales", right: true }, { label: "Orders", right: true }]}
        rows={rows.map((p, i) => [i + 1, <span key="n" className="font-medium text-foreground">{p.name}</span>, money(p.sales), p.orders.toLocaleString()])} />
    </Card>
  );
}

// ── Quick actions and business health ────────────────────────────────────────

const QUICK = [
  { label: "Record expense", href: "/expenses/list", icon: ReceiptText, need: "expenses:create" },
  { label: "Record deposit", href: "/accounting/cash-bank", icon: Landmark, need: "banking:create" },
  { label: "Record stock", href: "/inventory/stock", icon: Package, need: "items:update" },
  { label: "Set sales target", href: "/sales/targets", icon: Target, need: "orders:read" },
  { label: "Follow up debts", href: "/debts/receivables", icon: HandCoins, need: "accounts_receivable:read" },
];

/** Quick actions and the business health pill: "Healthy" when nothing needs attention, otherwise what does, with a link. */
function ActionsBar({ o, money }: { o?: OverviewData; money: Money }) {
  const { hasPermission } = useAuth();
  const items = QUICK.filter((q) => hasPermission(q.need));
  const first = o?.attention[0];
  const healthy = !!o && o.attention.filter((a) => a.tone !== "info").length === 0;
  return (
    <section aria-label="Quick actions and business health" className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card p-4 md:px-5">
      {items.length > 0 && <h2 className="pesaa-card-title text-foreground">Quick actions</h2>}
      <div className="flex flex-1 flex-wrap gap-2">
        {items.map((q) => <Link key={q.label} href={q.href} className={cn(buttonVariants({ variant: "outline" }), "min-h-11 md:min-h-0")}><q.icon size={15} className="text-accent" aria-hidden />{q.label}</Link>)}
      </div>
      {o && (
        <Link href={healthy || !first ? "/reports" : first.href} title={first ? (first.amount != null ? `${money(first.amount)} ${first.title}` : first.title) : undefined}
          className={cn(buttonVariants({ variant: "outline" }), "h-auto min-h-11 max-w-full shrink flex-wrap gap-x-2 gap-y-0.5 whitespace-normal py-2 md:min-h-0")}>
          <Activity size={15} className={healthy ? "text-(--success)" : "text-(--warning)"} aria-hidden />
          <span className="text-muted">Business health</span>
          <span className={cn("font-semibold", healthy ? "text-(--success)" : "text-(--warning)")}>
            {healthy ? "Healthy" : `${o.attention.length} thing${o.attention.length === 1 ? "" : "s"} to check`}
          </span>
          <ChevronRight size={14} aria-hidden />
        </Link>
      )}
    </section>
  );
}

// ── Page ─────────────────────────────────────────────────────────────────────

/** Tax for the period, from the tax ledger, as one headline tile: net VAT (or the credit), what was charged and can be claimed,
 *  and what is still owed with the next deadline. Shown to anyone who may read the tax ledger. */
function TaxTile({ from, to, money, c }: { from: string; to: string; money: Money; c: ChartPalette }) {
  const q = useTaxOverview(from, to);
  if (q.isLoading) return <Skeleton className="h-full min-h-36 rounded-xl" label="Loading tax" />;
  if (q.isError || !q.data) return <Tile label="Tax" value="—" icon={Landmark} color={c.blue} href="/tax" hint="Could not load tax. Open Tax Management." />;
  const k = q.data.kpis;
  const net = Number(k.vat_net ?? 0);
  const overdue = k.overdue ?? 0;
  const owed = k.outstanding === undefined ? null
    : overdue ? <span className="text-(--error)">{money(k.outstanding)} to pay · {overdue} overdue</span>
    : Number(k.outstanding) > 0 ? `${money(k.outstanding)} to pay${k.next_due ? ` by ${k.next_due.date}` : ""}`
    : "Nothing due";
  return (
    <Tile label={net < 0 ? "VAT credit" : "VAT payable"} value={money(Math.abs(net))} icon={Landmark} color={c.blue} href="/tax"
      trend={q.data.trend.map((t) => Number(t.net))}
      hint={<>{`${money(k.vat_output)} charged · ${money(k.vat_input)} claimable`}{owed && <><br />{owed}</>}</>} />
  );
}

export function Overview() {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const query = search.toString();
  const { user, activeBranchId, hasPermission, hasModuleAccess } = useAuth();
  const entitlements = useMyEntitlements();
  // Tax Management is a module of its own: the tile shows only where it is switched on and the person can read the tax ledger.
  const showTax = entitlements.data?.features?.tax === true && hasModuleAccess("tax") && hasPermission("tax_ledger:read");
  const { theme } = useAppConfig();
  const c = chartPalette(theme === "dark");
  const period = useMemo(() => periodFromSearch(query), [query]);
  const branch = activeBranchId || user?.branchId || null;
  const q = useOverview(period.from, period.to, branch);
  const mq = useMoneyPosition(branch);
  const o = q.data;
  const currency = o?.currency ?? mq.data?.currency ?? "RWF";
  const money: Money = (n) => (n === null || n === undefined ? "—" : formatMoney(Number(n), currency, { showCode: true }));
  const name = periodName(period);
  const prevName = previousName(period);
  const reportQuery = `period=custom&from=${period.from}&to=${period.to}${branch ? `&branch=${branch}` : ""}`;

  const go = (next: Record<string, string>) => router.replace(`${pathname}?${new URLSearchParams(next).toString()}`, { scroll: false });
  const pickCustom = (v: PeriodValue) => {
    if (v.key === "custom" && v.from && v.to) go({ period: "custom", from: v.from, to: v.to });
    else if (PRESETS.some((p) => p.key === v.key)) go({ period: v.key });
  };
  const range = rangeText(period.from, period.to);
  // "today" / "this month (1–30 Nov 2026)" / "on 30 Nov 2026" / "over 28 Nov – 3 Dec 2026": one clear phrase, never the date twice.
  const when = period.key === "today" ? "today"
    : period.key === "custom" ? (period.from === period.to ? `on ${range}` : `over ${range}`)
    : `${name.toLowerCase().startsWith("this") ? name.toLowerCase() : `in ${name}`}`;
  const empty = !!o && o.headline.current.sales === 0 && !(o.expenses?.rows.length);

  return (
    <div className="min-w-0 space-y-4 md:space-y-5">
      {/* Header: welcome, how the period reads, period and branch */}
      <header className="flex flex-wrap items-center justify-end gap-3 pesaa-responsive-toolbar">
        <h1 className="sr-only">Business Overview</h1>
        <div className="flex w-full flex-wrap items-center justify-end gap-2 xl:w-auto xl:flex-nowrap">
          <div role="group" aria-label="Period" className="hidden h-10 items-center gap-0.5 rounded-lg border border-border bg-surface p-1 md:inline-flex">
            {PRESETS.map((p) => {
              const on = period.key === p.key;
              return (
                <button key={p.key} type="button" aria-pressed={on} onClick={() => go({ period: p.key })}
                  className={cn("h-8 whitespace-nowrap rounded-md px-3 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-accent",
                    on ? "bg-card text-accent shadow-sm ring-1 ring-border" : "text-muted hover:bg-card/60 hover:text-foreground")}>{p.label}</button>
              );
            })}
          </div>
          {/* The calendar always shows the actual dates; it is highlighted only when the dates were picked by hand. */}
          <PeriodFilter value={{ key: "custom", from: period.from, to: period.to }} onChange={pickCustom} label="Dates" clearable={false}
            className={cn("max-md:flex-1", period.key !== "custom" && "[&>button]:border-border [&>button]:text-foreground")} />
          <BranchPicker />
        </div>
      </header>

      {q.isError && !o && <LoadError title="Could not load this period" error={q.error} onRetry={() => void q.refetch()} />}

      {/* The headline figures */}
      {q.isLoading ? <Skeleton className="h-72" label="Loading the business figures" /> : o && <Headline o={o} m={mq.data} money={money} prevName={prevName} c={c} reportQuery={reportQuery} showTax={showTax} />}

      {/* Inventory and where the money is, each one card */}
      {mq.isLoading ? <div className="grid gap-4 lg:grid-cols-2"><Skeleton className="h-64" label="Loading inventory" /><Skeleton className="h-64" label="Loading where the money is" /></div>
        : mq.isError ? <LoadError title="Could not load inventory and cash" error={mq.error} onRetry={() => void mq.refetch()} />
        : mq.data && (mq.data.stock || mq.data.cash) && (
          <div className={cn("grid gap-4", mq.data.stock && mq.data.cash && "lg:grid-cols-2")}>
            {mq.data.stock && <InventoryCard s={mq.data.stock} money={money} currency={currency} />}
            {mq.data.cash && <MoneyCard cash={mq.data.cash} credit={mq.data.receivables} money={money} currency={currency} branches={mq.data.branches} />}
          </div>
        )}

      <ExpiringSoon />

      {/* Nothing in the period: one friendly note instead of empty charts and tables */}
      {o && empty && (
        <section aria-label="Nothing in this period" className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-border bg-card px-4 py-10 text-center">
          <p className="pesaa-card-title text-foreground">No sales or expenses {when} yet</p>
          <p className="text-sm text-muted">{o.last_sale_at ? `The last sale was on ${saleTime(o.last_sale_at, o.timezone)}.` : "Sales will show here as soon as you make the first one."}</p>
          {o.last_sale_at
            ? <button type="button" onClick={() => go({ period: "custom", from: o.chart.previous_from, to: o.chart.previous_to })} className={buttonVariants({ variant: "outline" })}>See {prevName ?? "the previous period"}</button>
            : <Link href="/pos" className={buttonVariants({ variant: "default" })}>Open POS</Link>}
        </section>
      )}

      {/* Revenue vs expenses · net profit trend · profit & loss */}
      {q.isLoading ? <Skeleton className="h-80" label="Loading charts" /> : o && !empty && (
        <div className={cn("grid gap-4 lg:grid-cols-2", o.profit && "xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)]")}>
          <RevenueExpenses o={o} money={money} c={c} />
          <ProfitTrend o={o} money={money} c={c} />
          {o.profit && <ProfitLoss p={o.profit} money={money} name={name} href={`/accounting/reports?report=income-statement&from=${period.from}&to=${period.to}`} />}
        </div>
      )}

      {/* Top 10 customers · products · team */}
      {o && !empty && (
        <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
          {o.customer_relations && <TopCustomers r={o.customer_relations} money={money} />}
          <TopProducts rows={o.top_products} money={money} reportQuery={reportQuery} />
          {o.team && <Team rows={o.team} money={money} reportQuery={reportQuery} />}
        </div>
      )}

      <ActionsBar o={o} money={money} />
    </div>
  );
}
