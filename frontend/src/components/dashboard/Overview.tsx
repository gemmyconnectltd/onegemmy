"use client";

import Link from "next/link";
import { useMemo, useState, type ReactNode } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Banknote, Building2, Landmark, Package, Smartphone, Truck, UserRound } from "lucide-react";
import { SalesComparisonChart, Sparkline } from "@/components/charts/lazy";
import { Bars, ChangePill, DetailsLink } from "@/components/reports/parts";
import { buttonVariants } from "@/components/ui/Button";
import { Select } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { TableWrap } from "@/components/ui/Table";
import { useMoneyPosition, useOverview, useWorkspaceBranches } from "@/lib/api/hooks";
import type { AttentionItem, CashKindTotal, MoneyPosition, OverviewData } from "@/lib/api/reports";
import { useAppConfig } from "@/lib/appConfig";
import { useAuth } from "@/lib/auth";
import { chartPalette, paymentColor, type ChartPalette } from "@/lib/chartColors";
import { currencyDecimals, formatMoney } from "@/lib/money";
import {
  axisAmount, busiestLabel, compactMoney, periodFromSearch, periodName, previousName, saleTime, shares, summarySentence, visibleSections,
  type OverviewPeriod, type SectionKey,
} from "@/lib/overview";
import type { PeriodValue } from "@/lib/period";
import { confirmWorkspaceChange } from "@/lib/unsavedChanges";
import { cn } from "@/lib/utils";

/**
 * Overview (/dashboard): how the period went, what needs the owner today and where their money is, in that order.
 * Two requests: the period (headline = Business Reports' own figures vs the previous period, chart, attention, cards, latest
 * sales) and today's money position. Each section loads and fails on its own; a section the person may not see, or whose module
 * is off, is left out (the server sends null), never shown as zeros. One branch picked = every number for that branch only.
 */

type Money = (n: number | string | null | undefined) => string;
const PRESETS: { key: OverviewPeriod["key"]; label: string }[] = [
  { key: "today", label: "Today" }, { key: "week", label: "This week" }, { key: "month", label: "This month" }, { key: "last_month", label: "Last month" },
];
const METHOD_NAMES: Record<string, string> = { cash: "Cash", momo: "MoMo", bank: "Bank", card: "Card", credit: "Credit", other: "Other" };
const MONTH = (iso: string, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" }) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", opts);

function greeting(now = new Date()) {
  const h = now.getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function Card({ title, sub, action, children, className, label }: { title?: string; sub?: string; action?: ReactNode; children: ReactNode; className?: string; label?: string }) {
  return (
    <section aria-label={label ?? title} className={cn("min-w-0 rounded-xl border border-border bg-card", className)}>
      {title && (
        <header className="flex items-start justify-between gap-3 px-4 pt-4 md:px-6 md:pt-6">
          <div className="min-w-0"><h3 className="pesaa-card-title text-foreground">{title}</h3>{sub && <p className="text-xs text-muted">{sub}</p>}</div>
          {action}
        </header>
      )}
      <div className={cn(title ? "px-4 pb-4 pt-3 md:px-6 md:pb-6" : "")}>{children}</div>
    </section>
  );
}

const Eyebrow = ({ children }: { children: ReactNode }) => <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">{children}</h2>;

/** Switch between the branches this person may see, or all of them; the same choice as the top-bar switcher. */
function BranchPicker() {
  const { user, activeBranchId, setActiveBranchId } = useAuth();
  const branches = useWorkspaceBranches(1);
  const items = branches.data?.items ?? [];
  if (user?.branchId || items.length < 2) return null;
  return (
    <Select aria-label="Branch" value={activeBranchId ?? ""} className="w-auto! min-w-40"
      onChange={(e) => { if (confirmWorkspaceChange()) setActiveBranchId(e.target.value || null); }}>
      <option value="">All branches</option>
      {items.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
    </Select>
  );
}

// ── 2. How the business did ──────────────────────────────────────────────────

function Headline({ o, money, name, prevName, c }: { o: OverviewData; money: Money; name: string; prevName: string | null; c: ChartPalette }) {
  const h = o.headline, cur = h.current, cmp = h.comparison?.has_data ? h.comparison : null, ch = cmp?.changes ?? {};
  const label = prevName ?? "the previous period";
  const spark = (key: "sales" | "gross_profit" | "expenses" | "profit", color: string) => {
    const data = h.series.map((p) => ({ v: Number(p[key] ?? 0) }));
    return data.length > 1 ? <Sparkline data={data} color={color} /> : null;
  };
  const prevMargin = cmp?.metrics?.gross_margin;
  const tiles = [
    { key: "sales", label: "Sales", value: money(cur.sales), percent: ch.sales?.percent, spark: spark("sales", c.primary),
      note: `${cur.orders.toLocaleString()} sale${cur.orders === 1 ? "" : "s"}${cur.average_order != null ? ` · avg ${money(cur.average_order)}` : ""}` },
    { key: "gross", label: "Gross profit", value: cur.gross_profit != null ? money(cur.gross_profit) : "—", percent: ch.gross_profit?.percent, spark: spark("gross_profit", c.primary),
      note: cur.gross_margin != null ? `Margin ${cur.gross_margin}%${prevMargin != null ? ` (${prevName ? prevName.slice(0, 3) : "before"} ${prevMargin}%)` : ""}` : cur.orders ? "Needs cost prices" : "No sales" },
    ...(h.can_see_expenses ? [{ key: "expenses", label: "Expenses", value: money(cur.expenses), percent: ch.expenses?.percent, inverse: true, spark: spark("expenses", c.expenses),
      note: o.expenses ? `${o.expenses.count} approved` : "Approved" }] : []),
    { key: "net", label: cur.net_profit != null && cur.net_profit < 0 ? "Net loss" : "Net profit", value: cur.net_profit != null ? money(cur.net_profit) : "—", percent: ch.net_profit?.percent,
      spark: spark("profit", c.primary), note: cur.net_profit == null ? "Needs costs and expenses" : h.can_see_other_income ? `+ other income ${money(cur.other_income ?? 0)}` : "After costs and expenses" },
  ];
  return (
    <section aria-labelledby="how-h" className="space-y-3">
      <Eyebrow><span id="how-h">How the business did · {name === MONTH(o.from_date, { month: "long" }) ? `${MONTH(o.from_date)}–${MONTH(o.to_date, { day: "numeric", month: "short", year: "numeric" })}` : name}{cmp ? ` vs ${prevName ?? "previous period"}` : ""}</span></Eyebrow>
      <div className={cn("grid grid-cols-2 overflow-hidden rounded-xl border border-border bg-card", tiles.length === 4 ? "lg:grid-cols-4" : "lg:grid-cols-3")}>
        {tiles.map((t, i) => (
          <div key={t.key} className={cn("min-w-0 border-border p-4 md:p-6", i % 2 === 0 && "border-r", i < tiles.length - 2 && "border-b lg:border-b-0", "lg:border-r lg:last:border-r-0")}>
            <div className="flex items-start justify-between gap-2">
              <p className="pesaa-label text-muted">{t.label}</p>
              {cmp && <ChangePill percent={t.percent} inverse={"inverse" in t && t.inverse} label={label} />}
            </div>
            <p className="mt-1 truncate text-2xl font-semibold tabular-nums text-foreground" title={t.value}>{t.value}</p>
            <div className="mt-2 flex items-end justify-between gap-3">
              <p className="min-w-0 text-xs text-muted">{t.note}</p>
              {t.spark && <div className="hidden h-8 w-24 shrink-0 sm:block" aria-hidden>{t.spark}</div>}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

// ── 3. Sales by day + Needs your attention ───────────────────────────────────

function pointLabel(key: string, grain: OverviewData["chart"]["grain"]) {
  if (grain === "hour") return key;
  if (grain === "month") return MONTH(key, { month: "short" });
  return MONTH(key);
}

function SalesChart({ o, money, name, prevName, c, reportHref }: { o: OverviewData; money: Money; name: string; prevName: string | null; c: ChartPalette; reportHref: string }) {
  const ch = o.chart;
  const unit = { hour: "hour", day: "day", week: "week", month: "month" }[ch.grain];
  const data = ch.points.map((p) => ({ label: pointLabel(p.key, ch.grain), sales: p.sales, previous: p.previous }));
  const best = ch.best ? `${ch.grain === "hour" ? ch.best.key : pointLabel(ch.best.key, ch.grain)} · ${money(ch.best.sales)}` : "—";
  const busiest = busiestLabel(ch.busiest);
  return (
    <Card title={`Sales by ${unit}`} sub={`Bars: ${name} · dashed line: ${prevName ?? "previous period"}`} action={<DetailsLink href={reportHref} label="Sales report" />}>
      <dl className="mb-4 flex flex-wrap gap-x-8 gap-y-2">
        <div><dt className="text-xs text-muted">Best {unit}</dt><dd className="text-base font-semibold tabular-nums text-foreground">{best}</dd></div>
        {ch.daily_average != null && ch.grain !== "hour" && <div><dt className="text-xs text-muted">Daily average</dt><dd className="text-base font-semibold tabular-nums text-foreground">{money(ch.daily_average)}</dd></div>}
        {busiest && <div><dt className="text-xs text-muted">Busiest time</dt><dd className="text-base font-semibold text-foreground">{busiest}</dd></div>}
      </dl>
      <div className="h-64" role="img" aria-label={`Sales by ${unit} for ${name}. Best ${unit}: ${best}.${busiest ? ` Busiest time: ${busiest}.` : ""}`}>
        <SalesComparisonChart data={data} barColor={c.primary} lineColor={c.muted} gridColor={c.grid} tickColor={c.tick} tooltipStyle={c.tooltip}
          formatValue={(v) => money(v)} formatAxis={axisAmount} currentLabel={name} previousLabel={prevName ?? "Previous period"} />
      </div>
    </Card>
  );
}

const TONE: Record<AttentionItem["tone"], string> = { error: "var(--error)", warning: "var(--warning)", info: "#2563EB" };

function Attention({ items, money, loading }: { items: AttentionItem[] | undefined; money: Money; loading?: boolean }) {
  const [all, setAll] = useState(false);
  if (loading) return <Card title="Needs your attention"><Skeleton className="h-64" label="Loading what needs attention" /></Card>;
  const list = items ?? [];
  const title = (i: AttentionItem) => (i.amount != null ? `${money(i.amount)} ${i.title}` : i.title);
  return (
    <Card title="Needs your attention" sub={list.length ? "Sorted by money at stake" : undefined}
      action={list.length > 0 ? <span className="pesaa-badge pesaa-badge-neutral md:hidden">{list.length}</span> : undefined}>
      {!list.length ? <p className="py-8 text-center text-sm text-muted">Nothing needs you today.</p> : (
        <>
          <ul className="-mx-4 divide-y divide-border md:-mx-6">
            {list.slice(0, 5).map((i, n) => (
              <li key={i.kind} className={cn("flex items-center gap-3 px-4 py-3 md:px-6", n >= 4 && !all && "hidden md:flex")}>
                <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: TONE[i.tone] }} aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-foreground">{title(i)}</p>
                  {i.detail && <p className="text-xs text-muted">{i.detail}</p>}
                </div>
                <Link href={i.href} className={cn(buttonVariants({ variant: "outline", size: "sm" }), "min-h-11 md:min-h-0")}>{i.action}</Link>
              </li>
            ))}
          </ul>
          {list.length > 4 && !all && (
            <button type="button" onClick={() => setAll(true)} className="mt-2 min-h-11 text-sm font-medium text-accent md:hidden">See {Math.min(list.length, 5) - 4} more</button>
          )}
        </>
      )}
    </Card>
  );
}

// ── 4. Where the money is · today ────────────────────────────────────────────

function accountsLine(k: CashKindTotal, decimals: number) {
  return k.accounts.filter((a) => a.balance !== 0).slice(0, 3).map((a) => `${a.name} ${a.balance.toLocaleString("en-US", { maximumFractionDigits: decimals })}`).join(" · ");
}

function MoneyTiles({ m, money, currency }: { m: MoneyPosition; money: Money; currency: string }) {
  const decimals = currencyDecimals(currency);
  const tiles: { key: string; icon: typeof Banknote; label: string; value: string; full: string; detail: ReactNode; href: string }[] = [];
  if (m.cash) {
    tiles.push(
      { key: "cash", icon: Banknote, label: "Cash in hand", value: compactMoney(m.cash.cash_in_hand.total, currency, decimals), full: money(m.cash.cash_in_hand.total),
        detail: `In the tills and safe · ${m.branches} branch${m.branches === 1 ? "" : "es"}`, href: "/accounting/cash-bank" },
      { key: "momo", icon: Smartphone, label: "Mobile money (MoMo)", value: compactMoney(m.cash.mobile_money.total, currency, decimals), full: money(m.cash.mobile_money.total),
        detail: accountsLine(m.cash.mobile_money, decimals) || "No mobile money accounts", href: "/accounting/cash-bank" },
      { key: "bank", icon: Landmark, label: "Cash at bank", value: compactMoney(m.cash.bank.total, currency, decimals), full: money(m.cash.bank.total),
        detail: accountsLine(m.cash.bank, decimals) || "No bank accounts", href: "/accounting/cash-bank" },
    );
  }
  if (m.receivables) tiles.push({ key: "owed", icon: UserRound, label: "Customers owe you", value: compactMoney(m.receivables.total, currency, decimals), full: money(m.receivables.total),
    detail: m.receivables.overdue > 0 ? <span className="text-(--error)">{money(m.receivables.overdue)} overdue</span> : "Nothing overdue", href: "/debts/receivables" });
  if (m.payables) tiles.push({ key: "owe", icon: Truck, label: "You owe suppliers", value: compactMoney(m.payables.total, currency, decimals), full: money(m.payables.total),
    detail: m.payables.due_7_days > 0 ? `${money(m.payables.due_7_days)} due this week` : "Nothing due this week", href: "/debts/payables" });
  if (m.stock) tiles.push({ key: "stock", icon: Package, label: "Stock at cost", value: compactMoney(m.stock.value, currency, decimals), full: money(m.stock.value),
    detail: `${m.stock.products.toLocaleString()} products · ${m.stock.out} out of stock`, href: "/inventory/stock" });
  if (!tiles.length) return null;
  return (
    <section aria-labelledby="money-h" className="space-y-3">
      <Eyebrow><span id="money-h">Where the money is · today</span></Eyebrow>
      <div className="overflow-hidden rounded-xl border border-border bg-card">
        {m.cash && (
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border px-4 py-3 md:px-6">
            <p className="text-sm text-muted">Total cash available <span className="ml-2 text-base font-semibold tabular-nums text-foreground" title={money(m.cash.total)}>{compactMoney(m.cash.total, currency, decimals)}</span></p>
            <p className="text-xs text-muted">= cash in hand + MoMo + bank, never mixed</p>
          </div>
        )}
        <ul className="divide-y divide-border md:grid md:grid-cols-3 md:divide-y-0">
          {tiles.map((t, i) => (
            <li key={t.key} className={cn("md:border-border", i % 3 !== 2 && "md:border-r", i < tiles.length - (tiles.length % 3 || 3) && "md:border-b")}>
              <Link href={t.href} className="flex min-h-11 items-center gap-3 px-4 py-3 hover:bg-surface focus-visible:outline-2 focus-visible:outline-accent md:block md:p-6">
                <span className="flex items-center gap-2 md:mb-2">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-surface text-muted"><t.icon size={16} aria-hidden /></span>
                  <span className="text-sm text-foreground md:text-muted">{t.label}</span>
                </span>
                <span className="ml-auto text-right md:ml-0 md:block md:text-left">
                  <span className="block text-base font-semibold tabular-nums text-foreground md:text-2xl" title={t.full}>{t.value}</span>
                  <span className="block text-xs text-muted">{t.detail}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

// ── 5. What sold, who sold it, where money went ──────────────────────────────

function PaymentMix({ p, c }: { p: OverviewData["payments"]; c: ChartPalette }) {
  const pct = shares(p.methods.map((m) => m.amount));
  const summary = p.methods.map((m, i) => `${METHOD_NAMES[m.method]} ${pct[i]}%`).join(", ");
  return (
    <Card title="How customers paid" sub={`${p.sales.toLocaleString()} sale${p.sales === 1 ? "" : "s"}`}>
      <div className="flex h-3 overflow-hidden rounded-full bg-surface" role="img" aria-label={`How customers paid: ${summary}`}>
        {p.methods.map((m) => <span key={m.method} style={{ flex: m.amount, backgroundColor: paymentColor(c, m.method) }} />)}
      </div>
      <ul className="mt-4 grid grid-cols-2 gap-x-6 gap-y-2">
        {p.methods.map((m, i) => (
          <li key={m.method} className="flex items-center gap-2 text-sm">
            <span className="size-2.5 shrink-0 rounded-full" style={{ backgroundColor: paymentColor(c, m.method) }} aria-hidden />
            <span className="flex-1 text-foreground">{METHOD_NAMES[m.method]}</span><span className="font-semibold tabular-nums">{pct[i]}%</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Customers({ p, money, name }: { p: NonNullable<OverviewData["customers"]>; money: Money; name: string }) {
  const repeat = p.bought ? Math.round((p.came_back / p.bought) * 100) : null;
  return (
    <Card title="Customers" sub={`Who bought in ${name}`} action={<DetailsLink href="/customers" label="Customers" />}>
      <dl className="grid grid-cols-3 gap-2">
        {([["Bought", p.bought], ["New", p.new], ["Came back", p.came_back]] as const).map(([k, v]) => (
          <div key={k}><dt className="text-xs text-muted">{k}</dt><dd className="text-2xl font-semibold tabular-nums text-foreground">{v.toLocaleString()}</dd></div>
        ))}
      </dl>
      <div className="mt-4 space-y-2 border-t border-border pt-3 text-sm text-muted">
        {(repeat != null || p.biggest) && <p>{repeat != null && `${repeat}% came back`}{repeat != null && p.biggest && " · "}{p.biggest && `biggest buyer ${p.biggest.name} (${money(p.biggest.sales)})`}</p>}
        {p.walk_ins > 0 && <p>{p.walk_ins.toLocaleString()} sale{p.walk_ins === 1 ? " was a walk-in" : "s were walk-ins"} with no name</p>}
      </div>
    </Card>
  );
}

// ── Page ─────────────────────────────────────────────────────────────────────

export function Overview() {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const query = search.toString();
  const { user, activeBranchId } = useAuth();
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

  const go = (next: Record<string, string>) => router.replace(`${pathname}?${new URLSearchParams(next).toString()}`, { scroll: false });
  const pickPreset = (key: OverviewPeriod["key"]) => go({ period: key });
  const pickCustom = (v: PeriodValue) => {
    if (v.key === "custom" && v.from && v.to) go({ period: "custom", from: v.from, to: v.to });
    else if (PRESETS.some((p) => p.key === v.key)) go({ period: v.key });
  };

  const sections = o ? visibleSections({
    sales: o.headline.current.sales, hasMoney: !!mq.data && !!(mq.data.cash || mq.data.receivables || mq.data.payables || mq.data.stock),
    topProducts: o.top_products, categories: o.categories, team: o.team, payments: o.payments, customers: o.customers, expenses: o.expenses,
    attention: o.attention.length, latest: o.latest.length,
  }) : null;
  const show = (k: SectionKey) => !!sections?.show.includes(k);
  const cmp = o?.headline.comparison?.has_data ? o.headline.comparison : null;
  const sentence = o ? summarySentence({ name, previousName: prevName, hasPrevious: !!cmp, salesPercent: cmp?.changes.sales?.percent, profitPercent: cmp?.changes.net_profit?.percent ?? cmp?.changes.gross_profit?.percent, attention: o.attention.length }) : "";
  const reportQuery = `period=custom&from=${period.from}&to=${period.to}${branch ? `&branch=${branch}` : ""}`;

  const secondary = o && sections && (
    <>
      {show("categories") && o.categories && (
        <Card title="Sales by category" sub={`Share of ${money(o.categories.total)}`} action={<DetailsLink href={`/reports/sales?${reportQuery}`} />}>
          <Bars money={money} color={c.blue} empty="No sales in this period." rows={o.categories.rows.map((x, i, all) => ({ key: x.name, label: x.name, value: x.sales,
            aside: `${shares(all.map((r) => r.sales).concat(Math.max(0, o.categories!.total - all.reduce((a, r) => a + r.sales, 0))))[i]}%` }))} />
        </Card>
      )}
      {show("team") && o.team && (
        <Card title="Sales team" sub="Who sold the most" action={<DetailsLink href={`/reports/salespeople?${reportQuery}`} label="Team performance" />}>
          <Bars money={money} color={c.muted} empty="No sales by staff in this period." rows={o.team.map((p) => ({ key: p.name, label: p.name, value: p.sales, aside: `${p.orders} sale${p.orders === 1 ? "" : "s"}` }))} />
        </Card>
      )}
      {show("customers") && o.customers && <Customers p={o.customers} money={money} name={name} />}
      {show("expenses") && o.expenses && (
        <Card title="Where the money went" sub={`Expenses ${money(o.expenses.total)}`} action={<DetailsLink href={`/expenses/list?from=${period.from}&to=${period.to}`} label="Expenses" />}>
          <Bars money={money} color={c.expenses} empty="No approved expenses in this period." rows={o.expenses.rows.map((x, i, all) => ({ key: x.name, label: x.name, value: x.amount,
            aside: `${shares(all.map((r) => r.amount).concat(Math.max(0, o.expenses!.total - all.reduce((a, r) => a + r.amount, 0))))[i]}%` }))} />
        </Card>
      )}
    </>
  );

  return (
    <div className="min-w-0 space-y-6 md:space-y-8">
      {/* 1. Header */}
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="pesaa-page-title text-foreground">{greeting()}{user?.tenantName ? <span className="hidden sm:inline">, {user.tenantName}</span> : null}</h1>
          <p className="mt-1 text-sm text-muted" aria-live="polite">{q.isLoading ? " " : sentence}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Period" className="hidden rounded-lg border border-border bg-card p-1 md:inline-flex">
            {PRESETS.map((p) => (
              <button key={p.key} type="button" aria-pressed={period.key === p.key} onClick={() => pickPreset(p.key)}
                className={cn("h-8 rounded-md px-3 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-accent",
                  period.key === p.key ? "bg-primary text-primary-foreground" : "text-foreground hover:bg-surface")}>{p.label}</button>
            ))}
          </div>
          <PeriodFilter value={{ key: period.key === "custom" ? "custom" : period.key, from: period.from, to: period.to }} onChange={pickCustom}
            label="Period" clearable={false} className={cn(period.key !== "custom" && "md:[&>button]:text-muted")} />
          <BranchPicker />
        </div>
      </header>

      {q.isError && !o && <LoadError title="Could not load this period" error={q.error} onRetry={() => void q.refetch()} />}

      {/* 2. How the business did */}
      {q.isLoading ? <Skeleton className="h-36" label="Loading how the business did" /> : o && <Headline o={o} money={money} name={name} prevName={prevName} c={c} />}

      {/* One friendly empty state when nothing happened in the period */}
      {o && sections?.empty && (
        <Card label="Nothing in this period">
          <div className="flex flex-col items-center gap-3 px-4 py-10 text-center">
            <Building2 size={24} className="text-muted" aria-hidden />
            <p className="pesaa-card-title text-foreground">No sales or expenses in {name.toLowerCase().startsWith("this") || name === "Today" ? name.toLowerCase() : name} yet</p>
            <p className="text-sm text-muted">{o.last_sale_at ? `The last sale was on ${saleTime(o.last_sale_at, o.timezone)}.` : "Sales will show here as soon as you make the first one."}</p>
            {o.last_sale_at
              ? <button type="button" onClick={() => go({ period: "custom", from: o.chart.previous_from, to: o.chart.previous_to })} className={buttonVariants({ variant: "outline" })}>See {prevName ?? "the previous period"}</button>
              : <Link href="/pos" className={buttonVariants({ variant: "default" })}>Open POS</Link>}
          </div>
        </Card>
      )}

      {/* 3. Sales by day + Needs your attention */}
      <div className={cn("grid gap-4 md:gap-6", show("chart") && "lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]")}>
        {q.isLoading ? <Skeleton className="h-96" label="Loading sales chart" /> : o && show("chart") && (
          <div className="order-2 lg:order-1"><SalesChart o={o} money={money} name={name} prevName={prevName} c={c} reportHref={`/reports/sales?${reportQuery}`} /></div>
        )}
        <div className="order-1 lg:order-2"><Attention items={o?.attention} money={money} loading={q.isLoading} /></div>
      </div>

      {/* 4. Where the money is · today */}
      {mq.isLoading ? <Skeleton className="h-64" label="Loading where the money is" />
        : mq.isError ? <LoadError title="Could not load where the money is" error={mq.error} onRetry={() => void mq.refetch()} />
        : mq.data && <MoneyTiles m={mq.data} money={money} currency={currency} />}

      {/* 5. What sold, who sold it, where money went */}
      {o && sections && !sections.empty && (show("topProducts") || show("payments") || secondary) && (
        <section aria-labelledby="sold-h" className="space-y-3">
          <Eyebrow><span id="sold-h">What sold, who sold it, where money went</span></Eyebrow>
          <div className="grid gap-4 md:grid-cols-2 md:gap-6 xl:grid-cols-3">
            {show("topProducts") && (
              <Card title="Top products" sub="By revenue" action={<DetailsLink href={`/reports/sales?${reportQuery}`} label="All products" />}>
                <Bars money={money} empty="No products sold in this period." rows={o.top_products.map((p) => ({ key: p.name, label: p.name, value: p.revenue, aside: `${p.quantity.toLocaleString()} sold` }))} />
              </Card>
            )}
            {show("payments") && <PaymentMix p={o.payments} c={c} />}
            <div className="contents max-md:hidden">{secondary}</div>
          </div>
          {/* On a phone the other cards fold away below the two that matter most. */}
          <details className="group rounded-xl border border-border bg-card md:hidden">
            <summary className="flex min-h-11 cursor-pointer items-center justify-between px-4 text-sm font-medium text-foreground">More: categories, team, customers, expenses</summary>
            <div className="space-y-4 p-4 pt-0">{secondary}</div>
          </details>
        </section>
      )}
      {o && sections?.empty && show("expenses") && <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{secondary}</div>}

      {/* 6. Latest sales */}
      {o && show("latest") && (
        <Card title="Latest sales" sub={`Last ${o.latest.length} ${branch ? "in this branch" : "across all branches"}`} action={<DetailsLink href="/sales/orders" label="All sales" />}>
          <div className="-mx-4 md:-mx-6">
            <TableWrap>
              <table className="w-full min-w-[640px] text-left">
                <thead><tr>
                  <th scope="col">Customer</th><th scope="col">Order</th><th scope="col">Paid by</th>
                  <th scope="col" className="text-right">Items</th><th scope="col" className="text-right">Total</th><th scope="col" className="text-right">When</th>
                </tr></thead>
                <tbody>
                  {o.latest.map((s) => (
                    <tr key={s.id}>
                      <td className="font-medium text-foreground">{s.customer ?? "Walk-in"}</td>
                      <td><Link href={`/sales/orders/${s.id}`} className="font-mono text-accent hover:underline">{s.order_number}</Link></td>
                      <td className="text-muted">{s.paid_by ? s.paid_by.replace(/_/g, " ").replace(/^\w/, (x) => x.toUpperCase()) : "—"}</td>
                      <td className="text-right tabular-nums">{s.items}</td>
                      <td className="text-right font-semibold tabular-nums">{money(s.total)}</td>
                      <td className="text-right text-muted">{saleTime(s.ordered_at, o.timezone)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableWrap>
          </div>
        </Card>
      )}
    </div>
  );
}
