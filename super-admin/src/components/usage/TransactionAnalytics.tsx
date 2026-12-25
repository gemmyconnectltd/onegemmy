"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState, type ElementType, type ReactNode } from "react";
import { Activity, Building2, ChevronRight, Download, Receipt, RotateCcw, ShoppingCart, Users, X } from "lucide-react";
import {
  txApi, useTxBusinesses, useTxOptions, useTxOverview,
  type TxActivity, type TxBusinessRow, type TxCompared, type TxFilters, type TxGranularity, type TxPeriod, type TxPoint, type TxTableQuery, type TxWindow,
} from "@/lib/api/usageTransactions";
import { useAppConfig } from "@/lib/appConfig";
import { chartPalette } from "@/lib/chartColors";
import { formatMoney } from "@/lib/money";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Form";
import { ErrorState, EmptyState } from "@/components/ui/EmptyState";
import { PageLoader } from "@/components/ui/PageLoader";
import { DataCard, Pagination, SearchBox, SortHeader, thClass } from "@/components/ui/DataTable";
import { ActivityChart, type ChartTheme } from "@/components/charts/lazyTraffic";
import { downloadCsv } from "@/components/traffic/shared";
import { StatusPill } from "./UsageShared";
import { cn } from "@/lib/utils";

export const PERIODS: { value: TxPeriod; label: string }[] = [
  { value: "today", label: "Today" }, { value: "yesterday", label: "Yesterday" }, { value: "7d", label: "7 days" },
  { value: "30d", label: "30 days" }, { value: "90d", label: "90 days" }, { value: "custom", label: "Custom" },
];
export const GROUPINGS: { value: TxGranularity; label: string }[] = [
  { value: "auto", label: "Automatic" }, { value: "hour", label: "Hourly" }, { value: "day", label: "Daily" }, { value: "week", label: "Weekly" },
];
const PAGE_SIZE = 25;
const browserTz = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch { return "UTC"; } };

/** The filters live in the URL, so a view can be shared and the business page opens on the same period. */
export function useTxFilters() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const tz = useMemo(() => browserTz(), []);
  const period = (PERIODS.some((p) => p.value === params.get("period")) ? params.get("period") : "7d") as TxPeriod;
  const granularity = (GROUPINGS.some((g) => g.value === params.get("group")) ? params.get("group") : "auto") as TxGranularity;
  const activity = (["all", "sales", "purchases"].includes(params.get("activity") ?? "") ? params.get("activity") : "all") as TxActivity;
  const filters: TxFilters = {
    period, granularity, activity, tz, from: params.get("from") || undefined, to: params.get("to") || undefined,
    industry: params.get("industry") || undefined, tenant_id: params.get("business") || undefined, module: params.get("module") || undefined,
  };
  const set = (next: Record<string, string | undefined>) => {
    const sp = new URLSearchParams(params.toString());
    Object.entries(next).forEach(([k, v]) => (v ? sp.set(k, v) : sp.delete(k)));
    router.replace(`${pathname}${sp.size ? `?${sp}` : ""}`, { scroll: false });
  };
  const reset = () => router.replace(pathname, { scroll: false });
  const query = new URLSearchParams(Object.entries({ period, from: filters.from, to: filters.to, group: granularity === "auto" ? undefined : granularity,
    activity: activity === "all" ? undefined : activity }).filter(([, v]) => v) as [string, string][]).toString();
  const active = [...params.keys()].some((k) => ["period", "from", "to", "group", "industry", "business", "module", "activity"].includes(k));
  return { filters, set, reset, query, active };
}

// ── Formatting ───────────────────────────────────────────────────────────────

/** Buckets are wall-clock times in the administrator's zone ("2026-03-10T09:00:00"): read the parts, never shift them. */
function parts(bucket: string) {
  const [d, t = "00:00"] = bucket.split("T");
  const [y, m, day] = d.split("-").map(Number);
  const [h] = t.split(":").map(Number);
  return new Date(y, m - 1, day, h);
}
export function bucketLabel(bucket: string, unit: TxWindow["granularity"], long = false): string {
  const d = parts(bucket);
  const date = d.toLocaleDateString("en", long ? { weekday: "short", day: "numeric", month: "short", year: "numeric" } : { day: "numeric", month: "short" });
  if (unit === "hour") {
    const hh = (n: number) => `${String(n % 24).padStart(2, "0")}:00`;
    return long ? `${date}, ${hh(d.getHours())}–${hh(d.getHours() + 1)}` : hh(d.getHours());
  }
  return unit === "week" ? `Week of ${date}` : date;
}
export const fmtAt = (iso: string | null | undefined, tz: string) => iso
  ? new Date(iso).toLocaleString("en", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: tz }) : "—";
const money = (v: number, c: string) => formatMoney(v, c, { showCode: true });

export function ChangeNote({ value, previous, enabled = true }: TxCompared & { enabled?: boolean }) {
  if (!enabled) return <>No earlier data to compare</>;
  if (previous === 0) return <>{value === 0 ? "Same as the previous period (none)" : "None in the previous period"}</>;
  const pct = Math.round(((value - previous) / previous) * 100);
  const tone = pct > 0 ? "text-emerald-600 dark:text-emerald-400" : pct < 0 ? "text-red-600 dark:text-red-400" : "";
  return <><span className={cn("font-semibold", tone)}>{pct > 0 ? "▲" : pct < 0 ? "▼" : ""} {pct > 0 ? "+" : ""}{pct}%</span> <span className="text-muted">vs {previous.toLocaleString()} in the previous period</span></>;
}

export function useChartTheme() {
  const { theme } = useAppConfig();
  const c = chartPalette(theme === "dark");
  const chartTheme: ChartTheme = { grid: c.grid, tick: c.tick, tooltipBg: String(c.tooltip.backgroundColor), tooltipText: String(c.tooltip.color) };
  return { chartTheme, colors: { businesses: theme === "dark" ? "#34d399" : "#16a34a", transactions: theme === "dark" ? "#7aa2ff" : "#2563eb" } };
}

// ── The dashboard section ────────────────────────────────────────────────────


/** A row of toggle buttons (one choice). Used for the date presets and the chart grouping. */
export function Segmented<T extends string>({ label, value, options, onChange }: {
  label: string; value: T; options: { value: T; label: string; disabled?: boolean; title?: string }[]; onChange: (v: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex max-w-full flex-wrap rounded-lg border border-border bg-surface p-0.5">
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={value === o.value} disabled={o.disabled} title={o.title} onClick={() => onChange(o.value)}
          className={cn("rounded-md px-3 py-1.5 text-[13px] font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40",
            value === o.value ? "bg-card text-foreground shadow-sm" : "text-muted hover:text-foreground")}>{o.label}</button>
      ))}
    </div>
  );
}

const rangeText = (w: TxWindow) => {
  const d = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("en", { day: "numeric", month: "short", year: "numeric" });
  return w.from === w.to ? d(w.from) : `${d(w.from)} – ${d(w.to)}`;
};

// ── The dashboard section ────────────────────────────────────────────────────

export function TransactionAnalytics() {
  const { filters, set, reset, query, active } = useTxFilters();
  const options = useTxOptions();
  const overview = useTxOverview(filters);
  const [table, setTable] = useState<TxTableQuery & { key: string }>({ key: "", sort: "orders", dir: "desc", page: 1 });
  // Any change of filter starts the table again (no stale bucket, page or currency).
  const filterKey = JSON.stringify(filters);
  const t: TxTableQuery = table.key === filterKey ? table : { sort: table.sort, dir: table.dir, page: 1 };
  const setT = (next: Partial<TxTableQuery>) => setTable({ ...t, page: 1, ...next, key: filterKey });
  const data = overview.data;
  const customIncomplete = filters.period === "custom" && (!filters.from || !filters.to);

  return (
    <div className="space-y-4">
      <FiltersBar filters={filters} set={set} reset={reset} active={active} options={options.data} window={data?.window} fetching={overview.isFetching} />
      {customIncomplete ? <EmptyState title="Choose the dates" description="Pick a start and an end date for the custom range." /> :
        overview.isLoading ? <PageLoader variant="compact" /> :
          overview.isError || !data ? <ErrorState message={(overview.error as { message?: string })?.message ?? "Could not load business activity."} onRetry={() => void overview.refetch()} /> : <>
            <Kpis data={data} />
            <ActivityCard series={data.series} window={data.window} granularity={filters.granularity} onGranularity={(g) => set({ group: g === "auto" ? undefined : g })}
              selected={t.bucket ?? null} onSelect={(bucket) => setT({ bucket: bucket ?? undefined })} definitions={data.definitions} />
            <BusinessTable filters={filters} t={t} setT={setT} window={data.window} linkQuery={query} />
          </>}
    </div>
  );
}

function FiltersBar({ filters, set, reset, active, options, window: w, fetching }: {
  filters: TxFilters; set: (n: Record<string, string | undefined>) => void; reset: () => void; active: boolean;
  options?: ReturnType<typeof useTxOptions>["data"]; window?: TxWindow; fetching: boolean;
}) {
  const choose = (period: TxPeriod) => set({ period: period === "7d" ? undefined : period, ...(period === "custom" ? {} : { from: undefined, to: undefined }) });
  const select = "w-auto! min-w-0 max-w-full sm:max-w-52";
  return (
    <div className="space-y-3 rounded-xl border border-border bg-card p-3 sm:p-4">
      <div className="flex flex-wrap items-center gap-3">
        <Segmented label="Date" value={filters.period} options={PERIODS} onChange={choose} />
        {filters.period === "custom" && (
          <div className="flex flex-wrap items-center gap-2">
            <Input aria-label="From" type="date" className="w-auto!" value={filters.from ?? ""} max={filters.to} onChange={(e) => set({ from: e.target.value || undefined })} />
            <span className="text-xs text-muted">to</span>
            <Input aria-label="To" type="date" className="w-auto!" value={filters.to ?? ""} min={filters.from} onChange={(e) => set({ to: e.target.value || undefined })} />
          </div>
        )}
        {w && <p className="text-xs text-muted sm:ml-auto">{rangeText(w)} · {w.timezone}{fetching && " · updating…"}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Industry" className={select} value={filters.industry ?? ""} onChange={(e) => set({ industry: e.target.value || undefined })}>
          <option value="">All industries</option>
          {options?.industries.map((i) => <option key={i} value={i}>{i}</option>)}
        </Select>
        <Select aria-label="Business" className={select} value={filters.tenant_id ?? ""} onChange={(e) => set({ business: e.target.value || undefined })}>
          <option value="">All businesses</option>
          {options?.businesses.map((b) => <option key={b.id} value={b.id}>{b.name || "Unnamed business"}</option>)}
        </Select>
        <Select aria-label="Module" className={select} value={filters.module ?? ""} onChange={(e) => set({ module: e.target.value || undefined })}>
          <option value="">All modules</option>
          {options?.modules.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
        </Select>
        <Select aria-label="Activity type" className={select} value={filters.activity} onChange={(e) => set({ activity: e.target.value === "all" ? undefined : e.target.value })}>
          <option value="all">All activities</option><option value="sales">Sales</option><option value="purchases">Purchases</option>
        </Select>
        {active && <Button variant="ghost" size="sm" onClick={reset} className="gap-1.5"><RotateCcw size={13} aria-hidden />Reset filters</Button>}
      </div>
      {filters.module && <p className="text-xs text-muted">Only businesses that recorded something in {options?.modules.find((m) => m.key === filters.module)?.label ?? filters.module} during the period.</p>}
    </div>
  );
}

function Kpi({ label, value, icon: Icon, note, tone = "bg-accent/10 text-accent", children }: { label: string; value?: ReactNode; icon: ElementType; note?: ReactNode; tone?: string; children?: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col rounded-xl border border-border bg-card p-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-[12px] font-semibold text-muted">{label}</p>
        <span className={cn("flex h-7 w-7 items-center justify-center rounded-lg", tone)}><Icon size={14} aria-hidden /></span>
      </div>
      {value !== undefined && <p className="mt-1 text-lg font-extrabold tracking-tight tabular-nums sm:text-xl">{typeof value === "number" ? value.toLocaleString() : value}</p>}
      {children}
      {note && <p className="mt-1 text-[11.5px] leading-snug">{note}</p>}
    </div>
  );
}

function Kpis({ data }: { data: NonNullable<ReturnType<typeof useTxOverview>["data"]> }) {
  const k = data.kpis;
  const compare = data.has_previous;
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
      <Kpi label="Active businesses" value={k.active_businesses.value} icon={Activity} note={<ChangeNote {...k.active_businesses} enabled={compare} />} />
      <Kpi label="Orders / transactions" value={k.transactions.value} icon={ShoppingCart} tone="bg-blue-500/10 text-blue-600 dark:text-blue-400" note={<ChangeNote {...k.transactions} enabled={compare} />} />
      <Kpi label="Transaction value" icon={Receipt}>
        {k.value_by_currency.length === 0 ? <p className="mt-1 text-lg font-extrabold sm:text-xl">—</p> : k.value_by_currency.map((c) => (
          <div key={c.currency} className="mt-1">
            <p className="text-lg font-extrabold tracking-tight tabular-nums sm:text-xl">{money(c.value, c.currency)}</p>
            <p className="text-[11.5px] leading-snug"><ChangeNote value={c.value} previous={c.previous} enabled={compare} /></p>
          </div>
        ))}
      </Kpi>
      <Kpi label="Total businesses" value={k.total_businesses.value} icon={Building2} tone="bg-surface text-muted" note={<ChangeNote {...k.total_businesses} enabled={compare} />} />
      <Kpi label="Total users" value={k.total_users.value} icon={Users} tone="bg-surface text-muted" note={<ChangeNote {...k.total_users} enabled={compare} />} />
    </div>
  );
}

export function ChartLegend({ colors, items }: { colors: Record<string, string>; items: [string, string][] }) {
  return <ul className="flex flex-wrap gap-4 text-xs">{items.map(([key, text]) => <li key={key} className="flex items-center gap-1.5"><span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: colors[key] }} />{text}</li>)}</ul>;
}

function ActivityCard({ series, window: w, granularity, onGranularity, selected, onSelect, definitions }: {
  series: TxPoint[]; window: TxWindow; granularity: TxGranularity; onGranularity: (g: TxGranularity) => void; selected: string | null;
  onSelect: (bucket: string | null) => void; definitions: Record<string, string>;
}) {
  const { chartTheme, colors } = useChartTheme();
  const points = useMemo(() => series.map((p) => ({ label: bucketLabel(p.bucket, w.granularity), title: bucketLabel(p.bucket, w.granularity, true),
    businesses: p.active_businesses, transactions: p.transactions })), [series, w.granularity]);
  const empty = series.every((p) => p.transactions === 0);
  const index = selected ? series.findIndex((p) => p.bucket === selected) : -1;
  const days = (new Date(w.end).getTime() - new Date(w.start).getTime()) / 86_400_000;
  // The grouping the period uses now (automatic picks one); the buttons show it as chosen.
  const current = granularity === "auto" ? w.granularity : granularity;
  return (
    <section aria-labelledby="tx-chart-title" className="rounded-xl border border-border bg-card p-4 sm:p-5">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="tx-chart-title" className="text-sm font-bold">Business activity & transactions</h2>
          <div className="mt-1.5"><ChartLegend colors={colors} items={[["businesses", "Active businesses"], ["transactions", "Orders / transactions"]]} /></div>
        </div>
        <Segmented label="Group by" value={current} onChange={(g) => onGranularity(g)} options={[
          { value: "hour", label: "Hourly", disabled: days > 31, title: days > 31 ? "Hourly covers at most 31 days" : undefined },
          { value: "day", label: "Daily" }, { value: "week", label: "Weekly" },
        ]} />
      </div>
      {empty ? <EmptyState title="No transactions in this period" description="Try a longer period or clear the filters." /> : <>
        <div className="h-72"><ActivityChart points={points} theme={chartTheme} colors={colors} selected={index >= 0 ? index : null}
          onSelect={(i) => onSelect(series[i]?.transactions ? (series[i].bucket === selected ? null : series[i].bucket) : null)} /></div>
        <p className="mt-2 text-xs text-muted">{selected
          ? <>Table shows <span className="font-semibold text-foreground">{bucketLabel(selected, w.granularity, true)}</span>. <button type="button" className="font-semibold text-accent hover:underline" onClick={() => onSelect(null)}>Show the whole period</button></>
          : "Click a point to see which businesses transacted then."}</p>
      </>}
      <details className="mt-2 text-xs text-muted">
        <summary className="cursor-pointer font-semibold">What counts</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5">{Object.entries(definitions).map(([k, v]) => <li key={k}>{v}</li>)}</ul>
      </details>
    </section>
  );
}

function Trend({ row }: { row: TxBusinessRow }) {
  if (row.previous_orders === 0) return <span className="rounded-full bg-accent/10 px-2 py-0.5 text-[11px] font-semibold text-accent">New</span>;
  const pct = Math.round(((row.orders - row.previous_orders) / row.previous_orders) * 100);
  return <span className={cn("text-xs font-semibold tabular-nums", pct > 0 ? "text-emerald-600 dark:text-emerald-400" : pct < 0 ? "text-red-600 dark:text-red-400" : "text-muted")}
    title={`${row.previous_orders.toLocaleString()} in the previous period`}>{pct > 0 ? "▲ +" : pct < 0 ? "▼ " : ""}{pct}%</span>;
}

function BusinessTable({ filters, t, setT, window: w, linkQuery }: {
  filters: TxFilters; t: TxTableQuery; setT: (n: Partial<TxTableQuery>) => void; window: TxWindow; linkQuery: string;
}) {
  const [search, setSearch] = useState(t.q ?? "");
  const list = useTxBusinesses(filters, t);
  const [exporting, setExporting] = useState(false);
  const rows = list.data?.items ?? [];
  const currencies = list.data?.summary.currencies ?? [];
  const keep = { bucket: t.bucket, q: t.q, currency: t.currency, sort: t.sort, dir: t.dir };
  const sortBy = (sort: TxTableQuery["sort"]) => setT({ ...keep, sort, dir: t.sort === sort && t.dir === "desc" ? "asc" : "desc" });
  // Search as you type (after a short pause).
  useEffect(() => {
    const id = setTimeout(() => { if ((search.trim() || undefined) !== t.q) setT({ ...keep, q: search.trim() || undefined }); }, 350);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only the typed text starts a search
  }, [search]);
  const href = (r: TxBusinessRow) => `/usage/businesses/${r.id}${linkQuery ? `?${linkQuery}` : ""}`;

  async function exportCsv() {
    setExporting(true);
    try {
      const all = (await txApi.businesses(filters, t, 100, true)).data.items;
      downloadCsv(`pesaa-business-transactions-${w.from}_${w.to}.csv`, [
        ["Business", "Industry", "Plan", "Status", "Orders", "Transaction value", "Currency", "Last transaction", "Active modules", "Previous period orders"],
        ...all.map((r) => [r.name, r.industry ?? "", r.plan_name, r.status, r.orders, r.value, r.currency, r.last_transaction ?? "", r.modules.map((m) => m.label).join("; "), r.previous_orders]),
      ]);
    } finally { setExporting(false); }
  }

  let body: ReactNode;
  if (list.isLoading) body = <PageLoader variant="compact" />;
  else if (list.isError) body = <ErrorState message="Could not load the businesses." onRetry={() => void list.refetch()} />;
  else if (!rows.length) body = <EmptyState title={t.q || t.currency ? "No businesses match" : "No businesses transacted"} description={t.q || t.currency ? "Try another search or currency." : "No qualifying transactions in this period."} />;
  else body = (
    <DataCard label="Business transactions" className={cn(list.isFetching && "opacity-70 transition-opacity")}>
      <table className="w-full min-w-[1000px] text-left text-sm">
        <thead><tr>
          <SortHeader label="Business" active={t.sort === "name"} dir={t.dir} onClick={() => sortBy("name")} />
          <th scope="col" className={thClass}>Industry</th><th scope="col" className={thClass}>Plan</th>
          <SortHeader label="Orders" active={t.sort === "orders"} dir={t.dir} onClick={() => sortBy("orders")} className="text-right" />
          <SortHeader label="Value" active={t.sort === "value"} dir={t.dir} onClick={() => sortBy("value")} className="text-right" />
          <th scope="col" className={thClass}>Currency</th>
          <SortHeader label="Last transaction" active={t.sort === "last"} dir={t.dir} onClick={() => sortBy("last")} />
          <th scope="col" className={thClass}>Active modules</th><th scope="col" className={thClass}>Trend</th>
          <th scope="col" className={thClass}><span className="sr-only">Actions</span></th>
        </tr></thead>
        <tbody className="divide-y divide-border">
          {rows.map((r) => (
            <tr key={`${r.id}-${r.currency}`} className="group hover:bg-surface/60">
              <td className="px-4 py-3">
                <Link href={href(r)} className="font-semibold text-foreground hover:text-accent hover:underline">{r.name || "Unnamed business"}</Link>
                <div className="mt-0.5 flex items-center gap-1.5"><StatusPill status={r.status} /></div>
              </td>
              <td className="px-4 py-3 text-muted">{r.industry ?? "—"}</td>
              <td className="px-4 py-3 capitalize">{r.plan_name}</td>
              <td className="px-4 py-3 text-right font-semibold tabular-nums">{r.orders.toLocaleString()}</td>
              <td className="px-4 py-3 text-right tabular-nums">{formatMoney(r.value, r.currency)}</td>
              <td className="px-4 py-3 font-mono text-xs text-muted">{r.currency}</td>
              <td className="px-4 py-3 whitespace-nowrap text-xs">{fmtAt(r.last_transaction, filters.tz)}</td>
              <td className="px-4 py-3">
                <div className="flex max-w-52 flex-wrap gap-1">
                  {r.modules.slice(0, 3).map((m) => <span key={m.key} className="rounded-full border border-border px-2 py-0.5 text-[11px]">{m.label}</span>)}
                  {r.modules.length > 3 && <span className="rounded-full px-1.5 py-0.5 text-[11px] text-muted" title={r.modules.slice(3).map((m) => m.label).join(", ")}>+{r.modules.length - 3}</span>}
                  {!r.modules.length && <span className="text-xs text-muted">—</span>}
                </div>
              </td>
              <td className="px-4 py-3"><Trend row={r} /></td>
              <td className="px-4 py-3 text-right">
                <Link href={href(r)} aria-label={`Open ${r.name} usage`} className="inline-flex h-7 w-7 items-center justify-center rounded-md text-muted hover:bg-surface hover:text-accent"><ChevronRight size={16} aria-hidden /></Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </DataCard>
  );

  return (
    <section aria-labelledby="tx-table-title" className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="tx-table-title" className="text-sm font-bold">Business Transactions</h2>
          <p className="text-xs text-muted">One row per business and currency{t.bucket ? ` · ${bucketLabel(t.bucket, w.granularity, true)}` : ""}. Trend compares orders with the {t.bucket ? `${w.granularity} before` : "previous period"}.</p>
        </div>
        <Button variant="outline" size="sm" className="gap-1.5" disabled={!rows.length || exporting} onClick={() => void exportCsv()}><Download size={14} aria-hidden />{exporting ? "Exporting…" : "Export CSV"}</Button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <SearchBox value={search} onChange={setSearch} placeholder="Search businesses" />
        {currencies.length > 1 && <Select aria-label="Currency" className="w-auto!" value={t.currency ?? ""} onChange={(e) => setT({ ...keep, currency: e.target.value || undefined })}>
          <option value="">All currencies</option>
          {currencies.map((c) => <option key={c} value={c}>{c}</option>)}
        </Select>}
        {t.bucket && <button type="button" onClick={() => setT({ ...keep, bucket: undefined })} className="inline-flex items-center gap-1 rounded-full border border-accent/40 bg-accent/10 px-2.5 py-1 text-xs font-semibold text-accent">
          {bucketLabel(t.bucket, w.granularity, true)} <X size={12} aria-label="Show the whole period" /></button>}
        {t.sort === "value" && !t.currency && currencies.length > 1 && <p className="text-xs text-muted">Values are ranked within each currency.</p>}
      </div>
      {body}
      {list.data && list.data.total > 0 && <Pagination page={t.page} pageSize={PAGE_SIZE} total={list.data.total} onPage={(page) => setT({ ...keep, page })} noun="row" />}
    </section>
  );
}
