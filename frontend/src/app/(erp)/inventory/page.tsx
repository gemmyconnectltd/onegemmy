"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { Suspense, useMemo, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  AlertTriangle, ArrowDownToLine, PackageCheck, ArrowLeftRight, ArrowUpFromLine, Boxes, ClipboardCheck, ClipboardList, Package, PackageX, ReceiptText,
  BarChart2, SlidersHorizontal, Truck, Wallet, Warehouse as WarehouseIcon,
} from "lucide-react";
import { DonutChart, PeriodTrendChart } from "@/components/charts/lazy";
import { BranchesTable, ReceiveStock } from "@/components/inventory/BranchStock";
import { ExpiringSoon } from "@/components/inventory/ExpiringSoon";
import { DetailsLink } from "@/components/reports/parts";
import { Button, buttonVariants } from "@/components/ui/Button";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Select } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { PageLoader } from "@/components/ui/PageLoader";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { MOVEMENT_LABEL } from "@/lib/api";
import type { BranchStockRow } from "@/lib/api/branchStock";
import { useBranchStockSummary, useInventoryOverview, useMyBranches, useSetupWarehouses, useWarehouses, useWorkspaceBranches } from "@/lib/api/hooks";
import type { InventoryOverview } from "@/lib/api/inventory";
import { useAppConfig } from "@/lib/appConfig";
import { useAuth } from "@/lib/auth";
import { useCan } from "@/lib/can";
import { chartPalette, type ChartPalette } from "@/lib/chartColors";
import { fmtDateTime } from "@/lib/date";
import { formatMoney } from "@/lib/money";
import { useValueByCategory } from "@/lib/api/inventoryManagement";
import { axisAmount } from "@/lib/overview";
import { periodFromQuery, periodRange, toISODate, type PeriodValue } from "@/lib/period";
import { confirmWorkspaceChange } from "@/lib/unsavedChanges";
import { cn } from "@/lib/utils";
import { useCanSeeCost } from "@/lib/costVisibility";

/**
 * Inventory Overview: how much stock there is and what it is worth, which branches hold it, what is running low, what is moving,
 * which products hold the most value and what needs doing, for the branch in the top bar (or every branch this person may see).
 * One request for the page (`/inventory/reports/overview`, the same valuation as Products and Valuation) plus the existing
 * Stock by branch summary. Sections without data say so ("not tracked"), never zero.
 */

const CARD = "min-w-0 rounded-xl border border-border bg-card";
const SHORT = (iso: string, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" }) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", opts);

function Card({ title, icon: Icon, action, children, className }: { title: string; icon?: typeof Boxes; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section aria-label={title} className={cn(CARD, "flex flex-col", className)}>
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

const NotTracked = ({ children }: { children: ReactNode }) => <p className="flex h-full min-h-32 items-center justify-center px-4 text-center text-sm text-muted">{children}</p>;

/** The branch in view: the same choice as the top-bar switcher, so it stays while moving between pages. */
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

// ── Stock value trend ────────────────────────────────────────────────────────

function Trend({ t, money, c, seeCost }: { t: NonNullable<InventoryOverview["trend"]>; money: (n: number) => string; c: ChartPalette; seeCost: boolean }) {
  const [chosen, setMetric] = useState<"value" | "units">("value");
  const metric = seeCost ? chosen : "units";  // the value is at cost: units only without "See cost prices"
  const fmt = metric === "value" ? money : (n: number) => n.toLocaleString();
  const label = (iso: string) => (t.grain === "month" ? SHORT(iso, { month: "short", year: "2-digit" }) : SHORT(iso));
  const data = t.points.map((p) => ({ label: label(p.date), current: metric === "value" ? p.value : p.units, previous: metric === "value" ? p.previous_value : p.previous_units }));
  const end = metric === "value" ? t.end.value : t.end.units;
  return (
    <Card title={seeCost ? "Stock value trend" : "Stock trend"} icon={Wallet} className="h-full"
      action={seeCost && <div role="group" aria-label="Show" className="inline-flex rounded-lg border border-border bg-surface p-0.5">
        {(["value", "units"] as const).map((m) => <button key={m} type="button" aria-pressed={metric === m} onClick={() => setMetric(m)}
          className={cn("h-7 rounded-md px-2.5 text-xs font-medium", metric === m ? "bg-card text-accent shadow-sm ring-1 ring-border" : "text-muted hover:text-foreground")}>{m === "value" ? "Value" : "Units"}</button>)}
      </div>}>
      <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
        <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 rounded bg-(--primary)" aria-hidden />This period</span>
        <span className="flex items-center gap-1.5"><span className="h-0 w-4 border-t-2 border-dashed border-(--muted)" aria-hidden />{SHORT(t.previous_from)} – {SHORT(t.previous_to)}</span>
      </div>
      <div className="h-60" role="img" aria-label={`${metric === "value" ? "Stock value" : "Units on hand"} over the period, ending at ${fmt(end)}`}>
        <PeriodTrendChart data={data} color={c.primary} lineColor={c.muted} gridColor={c.grid} tickColor={c.tick} tooltipStyle={c.tooltip} formatValue={fmt} formatAxis={axisAmount} />
      </div>
      <p className="mt-2 text-xs text-muted">Units from the stock ledger, valued at today&apos;s cost (past costs are not kept).</p>
    </Card>
  );
}

// ── Inventory health ─────────────────────────────────────────────────────────

function Health({ h, c, branchQ }: { h: InventoryOverview["health"]; c: ChartPalette; branchQ: string }) {
  const total = h.in + h.low + h.out;
  const parts = [
    { key: "in", label: "In stock", value: h.in, color: c.primary, href: `/inventory/products?stock=in${branchQ}` },
    { key: "low", label: "Low stock", value: h.low, color: c.warning, href: `/inventory/products?stock=low${branchQ}` },
    { key: "out", label: "Out of stock", value: h.out, color: c.expenses, href: `/inventory/products?stock=out${branchQ}` },
  ];
  const share = (v: number) => (total ? Math.round((v / total) * 100) : 0);
  return (
    <Card title="Inventory health" icon={Boxes} className="h-full">
      {!total ? <NotTracked>No products to show yet.</NotTracked> : (
        <div className="flex flex-col items-center gap-4 sm:flex-row lg:flex-col xl:flex-row">
          <div className="relative size-36 shrink-0" role="img" aria-label={parts.map((p) => `${p.label} ${p.value}`).join(", ")}>
            <DonutChart data={parts.map((p) => ({ name: p.label, value: p.value }))} colors={parts.map((p) => p.color)} innerRadius={46} outerRadius={68} tooltipStyle={c.tooltip} />
            <span className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center"><span className="text-lg font-extrabold tabular-nums">{total.toLocaleString()}</span><span className="text-xs text-muted">items</span></span>
          </div>
          <ul className="w-full space-y-1">
            {parts.map((p) => (
              <li key={p.key}><Link href={p.href} className="flex min-h-11 items-center gap-2 rounded-lg px-2 text-sm hover:bg-surface md:min-h-9">
                <span className="size-2.5 shrink-0 rounded-full" style={{ backgroundColor: p.color }} aria-hidden />
                <span className="flex-1 text-foreground">{p.label}</span>
                <span className="font-semibold tabular-nums">{p.value.toLocaleString()}</span><span className="w-10 text-right text-xs text-muted tabular-nums">{share(p.value)}%</span>
              </Link></li>
            ))}
          </ul>
        </div>
      )}
      {h.negative > 0 && <Link href={`/inventory/products?stock=negative${branchQ}`} className="mt-3 block rounded-lg bg-(--error)/10 px-3 py-2 text-xs font-medium text-(--error)">{h.negative} item{h.negative === 1 ? " is" : "s are"} below zero: check the stock</Link>}
      <p className="mt-2 text-xs text-muted">Physical stock on hand. Stock is not reserved for orders, so all of it is available.</p>
    </Card>
  );
}

// ── Movements, alerts, top products, recent ──────────────────────────────────

function Movements({ m, from, to }: { m: NonNullable<InventoryOverview["movements"]>; from: string; to: string }) {
  const q = `from=${from}&to=${to}`;
  const tiles = [
    { key: "received", label: "Received", icon: ArrowDownToLine, units: m.received.units, hint: `${m.received.count} movement${m.received.count === 1 ? "" : "s"} in`, href: `/inventory/movements?type=receipt&${q}`, tone: "text-(--success)" },
    { key: "issued", label: "Issued", icon: ArrowUpFromLine, units: m.issued.units, hint: "Sold, returned to suppliers, damaged", href: `/inventory/movements?type=sale&${q}`, tone: "text-(--error)" },
    { key: "transferred", label: "Transferred", icon: ArrowLeftRight, units: m.transferred.units, hint: m.transferred.out ? `${m.transferred.in.toLocaleString()} in · ${m.transferred.out.toLocaleString()} out` : "Between branches, counted once", href: `/inventory/movements?type=transfer_in&${q}`, tone: "text-accent" },
    { key: "adjusted", label: "Adjusted", icon: SlidersHorizontal, units: m.adjusted.units, hint: "Corrections and stock counts", href: `/inventory/movements?type=adjustment&${q}`, tone: "text-(--warning)" },
  ];
  return (
    <Card title="Stock movements" icon={ArrowLeftRight} action={<DetailsLink href={`/inventory/movements?${q}`} label="View all" />}>
      <div className="grid grid-cols-2 gap-3">
        {tiles.map((t) => (
          <Link key={t.key} href={t.href} className="rounded-lg border border-border p-3 hover:border-accent focus-visible:outline-2 focus-visible:outline-accent">
            <span className="flex items-center gap-2 text-sm text-muted"><t.icon size={15} className={t.tone} aria-hidden />{t.label}</span>
            <span className="mt-1 block text-lg font-extrabold tracking-tight tabular-nums text-foreground">{t.units.toLocaleString()} <span className="text-xs font-medium text-muted">units</span></span>
            <span className="block truncate text-xs text-muted">{t.hint}</span>
          </Link>
        ))}
      </div>
    </Card>
  );
}

const ALERT_ICON: Record<string, typeof Boxes> = { negative: AlertTriangle, out: PackageX, low: AlertTriangle, vat: ReceiptText, transfers: Truck, counts: ClipboardList };
const ALERT_TONE: Record<string, string> = { error: "text-(--error) bg-(--error)/10", warning: "text-(--warning) bg-(--warning)/10", info: "text-accent bg-primary/10" };

function Attention({ items }: { items: InventoryOverview["alerts"] }) {
  return (
    <Card title="Needs your attention" icon={AlertTriangle} className="h-full">
      {!items.length ? <NotTracked>Nothing needs you right now.</NotTracked> : (
        <ul className="-mx-4 divide-y divide-border md:-mx-5">
          {items.map((a) => {
            const Icon = ALERT_ICON[a.kind] ?? AlertTriangle;
            return (
              <li key={a.kind} className="flex items-center gap-3 px-4 py-3 md:px-5">
                <span className={cn("flex size-8 shrink-0 items-center justify-center rounded-lg", ALERT_TONE[a.tone])}><Icon size={16} aria-hidden /></span>
                <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-foreground">{a.title}</span><span className="block truncate text-xs text-muted">{a.detail}</span></span>
                <Link href={a.href} className={cn(buttonVariants({ variant: "outline", size: "sm" }), "min-h-11 md:min-h-0")}>{a.action}</Link>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

const STATUS: Record<string, [string, string]> = { ok: ["In stock", "pesaa-badge-success"], low: ["Low stock", "pesaa-badge-warning"], out: ["Out of stock", "pesaa-badge-error"] };

function TopProducts({ rows, money, seeCost }: { rows: InventoryOverview["top"]; money: (n: number) => string; seeCost: boolean }) {
  return (
    <Card title="Top 10 products by stock value" icon={Package} action={<DetailsLink href="/inventory/stock" label="View all" />}>
      {!rows.length ? <NotTracked>No stock with a value yet. Add cost prices to products.</NotTracked> : (
        <div className="-mx-4 md:-mx-5"><TableScroll label="Top products by stock value"><table className="w-full min-w-[560px] text-left">
          <thead><tr><th scope="col" className="w-8">#</th><th scope="col">Product</th><th scope="col">SKU</th><th scope="col" className="text-right">Units</th>{seeCost && <th scope="col" className="text-right">Value at cost</th>}<th scope="col">Status</th></tr></thead>
          <tbody>{rows.map((p, i) => (
            <tr key={`${p.product_id}-${i}`}>
              <td className="text-muted">{i + 1}</td>
              <td><Link href={`/inventory/products/${p.product_id}`} className="font-medium text-foreground hover:text-accent hover:underline">{p.name}</Link></td>
              <td className="font-mono text-muted">{p.sku || "—"}</td>
              <td className="text-right tabular-nums">{p.units.toLocaleString()}</td>
              {seeCost && <td className="text-right font-semibold tabular-nums">{money(p.value)}</td>}
              <td><span className={cn("pesaa-badge", STATUS[p.status][1])}>{STATUS[p.status][0]}</span></td>
            </tr>
          ))}</tbody>
        </table></TableScroll></div>
      )}
    </Card>
  );
}

const MOVE_TONE = (type: string) => (type === "transfer_in" || type === "transfer_out" ? "pesaa-badge-neutral" : type === "adjustment" || type === "count" ? "pesaa-badge-warning"
  : ["receipt", "opening", "customer_return", "production"].includes(type) ? "pesaa-badge-success" : "pesaa-badge-error");

function Recent({ rows }: { rows: NonNullable<InventoryOverview["recent"]> }) {
  return (
    <Card title="Recent stock movements" icon={ArrowLeftRight} action={<DetailsLink href="/inventory/movements" label="View all" />}>
      {!rows.length ? <NotTracked>No stock has moved yet.</NotTracked> : (
        <div className="-mx-4 md:-mx-5"><TableScroll label="Recent stock movements"><table className="w-full min-w-[620px] text-left">
          <thead><tr><th scope="col">Reference</th><th scope="col">Type</th><th scope="col">Product</th><th scope="col" className="text-right">Qty</th><th scope="col">Branch</th><th scope="col" className="text-right">When</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.id}>
              <td className="font-mono text-muted">{r.reference ?? "—"}</td>
              <td><span className={cn("pesaa-badge", MOVE_TONE(r.type))}>{MOVEMENT_LABEL[r.type] ?? r.type}</span></td>
              <td><Link href={`/inventory/products/${r.product_id}`} className="font-medium text-foreground hover:text-accent hover:underline">{r.product ?? "—"}</Link></td>
              <td className={cn("text-right font-semibold tabular-nums", r.quantity < 0 ? "text-(--error)" : "text-(--success)")}>{r.quantity > 0 ? "+" : ""}{r.quantity.toLocaleString()}</td>
              <td className="text-muted">{r.branch ?? "—"}</td>
              <td className="text-right text-muted">{fmtDateTime(r.created_at)}</td>
            </tr>
          ))}</tbody>
        </table></TableScroll></div>
      )}
    </Card>
  );
}

/** The four everyday stock jobs, each opening its existing workflow (permissions and approvals apply there). */
/** Stock by category: units and value (at cost for people who may see costs, otherwise at selling prices). */
function ByCategory({ money, seeCost }: { money: (n: number) => string; seeCost: boolean }) {
  const q = useValueByCategory(seeCost);
  const rows = (q.data ?? []).slice(0, 8);
  if (!seeCost || q.isLoading || q.error || rows.length === 0) return null;
  const top = Math.max(...rows.map((r) => r.cost_value ?? 0), 1);
  return (
    <Card title="Stock by category" icon={Boxes} action={<DetailsLink href="/inventory/reports?tab=category" label="View all" />}>
      <ul className="space-y-2">{rows.map((r) => (
        <li key={r.category_id ?? "none"} className="text-sm">
          <div className="flex items-baseline justify-between gap-2"><span className="truncate font-medium">{r.category}</span><span className="shrink-0 tabular-nums">{money(r.cost_value ?? 0)} <span className="text-xs text-muted">· {r.units.toLocaleString()} units</span></span></div>
          <div className="mt-1 h-1.5 rounded-full bg-surface" aria-hidden><div className="h-1.5 rounded-full bg-accent" style={{ width: `${Math.max(2, ((r.cost_value ?? 0) / top) * 100)}%` }} /></div>
        </li>))}</ul>
    </Card>
  );
}

function QuickActions({ receive }: { receive: ReactNode }) {
  const can = useCan();
  if (!can("stock", "create")) return null;
  const links = [
    { label: "Transfer stock", href: "/inventory/transfers?create=1", icon: ArrowLeftRight },
    { label: "Adjust stock", href: "/inventory/adjustments?create=1", icon: SlidersHorizontal, hint: "Damaged, expired, lost or found stock, with a reason" },
    { label: "Start stock count", href: "/inventory/counts?create=1", icon: ClipboardCheck },
    { label: "Reorder list", href: "/inventory/reports?tab=alerts", icon: AlertTriangle, hint: "Low and out of stock, with suggested quantities" },
    { label: "Inventory reports", href: "/inventory/reports", icon: BarChart2 },
  ];
  return (
    <section aria-label="Quick actions" className={cn(CARD, "flex flex-wrap items-center gap-2 p-4 md:px-5")}>
      <h2 className="mr-2 pesaa-card-title text-foreground">Quick actions</h2>
      {receive}
      {links.map((l) => <Link key={l.label} href={l.href} title={l.hint} className={cn(buttonVariants({ variant: "outline" }), "min-h-11 md:min-h-0")}><l.icon size={15} className="text-accent" aria-hidden />{l.label}</Link>)}
    </section>
  );
}

/** A business with several branches but one stock figure: what switching on stock by branch does, and the switch. */
function SetupBranchStock({ branches }: { branches: number }) {
  const setup = useSetupWarehouses();
  const { confirm, dialog } = useConfirmDialog();
  const [problem, setProblem] = useState("");
  return <section aria-labelledby="setup-title" className={`${CARD} flex flex-col gap-4 p-4 sm:flex-row sm:items-center`}>
    {dialog}
    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent/10 text-accent"><WarehouseIcon size={20} aria-hidden /></span>
    <div className="min-w-0 flex-1">
      <h2 id="setup-title" className="pesaa-card-title">Keep stock per branch</h2>
      <p className="mt-0.5 text-sm text-muted">Your {branches} branches share one stock figure today. With stock by branch, each branch has its own stock, its movements are recorded and this page shows the value trend and movements.</p>
      {problem && <p role="alert" className="mt-1 text-sm text-(--error)">{problem}</p>}
    </div>
    <Button className="shrink-0" loading={setup.isPending} onClick={() => confirm({
      title: "Set up stock by branch?", confirmLabel: "Set up",
      message: "Everything in stock now goes into your main branch's warehouse, and every other branch gets an empty warehouse of its own. Until you move stock to a branch with a transfer, that branch has nothing to sell. You can't switch this back off.",
      onConfirm: async () => { setProblem(""); try { await setup.mutateAsync(undefined); } catch (e) { setProblem(apiErrorMessage(e, "Stock by branch could not be set up.")); } },
    })}>Set up stock by branch</Button>
  </section>;
}

// ── Page ─────────────────────────────────────────────────────────────────────

function Overview() {
  const router = useRouter();
  const pathname = usePathname();
  const query = useSearchParams().toString();
  const { theme } = useAppConfig();
  const c = chartPalette(theme === "dark");
  const { activeBranchId, hasPermission, user } = useAuth();
  const seeCost = useCanSeeCost();
  // Last 30 days unless the link says otherwise (?from=&to=), so a shared link opens the same dates.
  const range = useMemo(() => {
    const p = periodFromQuery(query);
    if (p?.from && p.to) return { from: p.from, to: p.to };
    const r = periodRange({ key: "last30" });
    return { from: r.from ?? toISODate(new Date()), to: r.to ?? toISODate(new Date()) };
  }, [query]);
  const setPeriod = (v: PeriodValue) => {
    const r = periodRange(v);
    if (r.from && r.to) router.replace(`${pathname}?from=${r.from}&to=${r.to}`, { scroll: false });
  };
  const q = useInventoryOverview(range.from, range.to);
  const warehouses = useWarehouses();
  const usesWarehouses = !!warehouses.data?.enabled;
  const summary = useBranchStockSummary(1, "name", false, { enabled: usesWarehouses }, 500);
  const myBranches = useMyBranches({ enabled: warehouses.isSuccess && !usesWarehouses });
  const rows = summary.data?.items ?? [];
  const o = q.data;
  const money = (n: number) => formatMoney(n, o?.currency ?? "RWF", { showCode: true });
  const branch = activeBranchId || user?.branchId || null;
  const branchQ = branch ? `&branch=${branch}` : "";
  const t = o?.trend;
  const change = (a?: number, b?: number, fmt: (n: number) => string = (n) => n.toLocaleString()) => (a == null || b == null || a === b ? null : `${b > a ? "+" : "−"}${fmt(Math.abs(b - a))} since ${SHORT(range.from)}`);

  return (
    <div className="min-w-0 space-y-4 md:space-y-5">
      <header className="flex flex-wrap items-start justify-between gap-3 pesaa-responsive-toolbar">
        <div className="min-w-0">
          <h1 className="pesaa-page-title text-foreground">Inventory Overview</h1>
          <p className="mt-0.5 text-sm text-muted">Real-time stock, valuation and movements across your branches.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <PeriodFilter value={{ key: "custom", from: range.from, to: range.to }} onChange={setPeriod} label="Dates" clearable={false} />
          <BranchPicker />
        </div>
      </header>

      {q.isError && !o && <LoadError title="Could not load the inventory overview" error={q.error} onRetry={() => void q.refetch()} />}

      {/* Figures */}
      {q.isLoading ? <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-28" label="Loading figure" />)}</div> : o && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          {seeCost ? <StatCard label="Stock value (at cost)" value={money(o.kpis.value)} icon={Wallet} href="/inventory/stock" hint={change(t?.start.value, t?.end.value, money) ?? `Retail ${money(o.kpis.retail)}`} />
            : <StatCard label="Stock value (retail)" value={money(o.kpis.retail)} icon={Wallet} href="/inventory/stock" hint="At selling prices" />}
          <StatCard label="Units on hand" value={o.kpis.units.toLocaleString()} icon={Package} href={`/inventory/products?stock=in${branchQ}`} hint={change(t?.start.units, t?.end.units) ?? "Physical stock"} />
          <StatCard label="All products" value={o.kpis.products.toLocaleString()} icon={Boxes} href="/inventory/products" hint={o.kpis.new_products ? `${o.kpis.new_products} added in the period` : "Active in the catalogue"} />
          <StatCard label="In stock" value={o.health.in.toLocaleString()} icon={PackageCheck} href={`/inventory/products?stock=in${branchQ}`} hint="Items above zero (each variant counts)" />
          <StatCard label="Low stock" value={o.kpis.low.toLocaleString()} icon={AlertTriangle} tone={o.kpis.low ? "warning" : "default"} href={`/inventory/products?stock=low${branchQ}`} hint="Below the reorder level" />
          <StatCard label="Out of stock" value={o.kpis.out.toLocaleString()} icon={PackageX} tone={o.kpis.out ? "danger" : "default"} href={`/inventory/products?stock=out${branchQ}`} hint="None left" />
        </div>
      )}

      <ExpiringSoon />

      {/* Trend and health */}
      {o && (
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">{o.trend ? <Trend t={o.trend} money={money} c={c} seeCost={seeCost} />
            : <Card title="Stock value trend" icon={Wallet} className="h-full"><NotTracked>Stock history is kept once stock is tracked per branch. Until then only today&apos;s value is known.</NotTracked></Card>}</div>
          <Health h={o.health} c={c} branchQ={branchQ} />
        </div>
      )}

      {/* Stock by branch (the existing branch summary: products, units, value, low, out) */}
      {rows.length > 1 && <BranchesTable rows={rows as BranchStockRow[]} fmt={money} activeId={branch} onOpen={(id) => router.push(`/inventory/products?branch=${id}`)} openLabel="View products" />}

      {/* Movements and attention */}
      {o && (
        <div className="grid gap-4 lg:grid-cols-2">
          {o.movements ? <Movements m={o.movements} from={range.from} to={range.to} /> : <Card title="Stock movements" icon={ArrowLeftRight}><NotTracked>Movements are recorded once stock is tracked per branch.</NotTracked></Card>}
          <Attention items={o.alerts} />
        </div>
      )}

      {/* Top products and recent movements */}
      {o && (
        <div className="grid gap-4 xl:grid-cols-2">
          <TopProducts rows={o.top} money={money} seeCost={seeCost} />
          {o.recent ? <Recent rows={o.recent} /> : <Card title="Recent stock movements" icon={ArrowLeftRight}><NotTracked>Movements are recorded once stock is tracked per branch.</NotTracked></Card>}
        </div>
      )}

      {o && <ByCategory money={money} seeCost={seeCost} />}

      <QuickActions receive={usesWarehouses ? <ReceiveStock warehouses={warehouses.data?.items ?? []} branchId={branch} /> : null} />

      {!usesWarehouses && warehouses.isSuccess && (myBranches.data?.items.length ?? 0) > 1 && hasPermission("warehouses:create") && <SetupBranchStock branches={myBranches.data!.items.length} />}
    </div>
  );
}

export default function InventoryOverviewPage() {
  return <Suspense fallback={<PageLoader variant="page" />}><Overview /></Suspense>;
}
