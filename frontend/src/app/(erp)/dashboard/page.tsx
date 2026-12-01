"use client";
import { FeatureLink } from "@/components/dashboard/FeatureLink";
import { TableScroll } from "@/components/ui/TableScroll";


import { useState } from "react";
import {
  DollarSign,
  Users,
  ShoppingCart,
  Package,
  BarChart3,
  Target,
  Zap,
  Clock,
  ChevronRight,
  AlertTriangle,
  Landmark,
} from "lucide-react";
import { LoadError, SectionState, Skeleton } from "@/components/ui/LoadState";
import { combinedState, loadState } from "@/lib/loadState";
import { useAuth } from "@/lib/auth";
import { BranchDashboard } from "@/components/dashboard/BranchDashboard";
import { BusinessHighlights } from "@/components/reports/BusinessHighlights";
import { useAppConfig } from "@/lib/appConfig";
import { chartPalette, type ChartPalette } from "@/lib/chartColors";
import { fmtMoney } from "@/lib/config";
import { fmtDateTime } from "@/lib/date";
import {
  useProducts,
  useLowStockReport,
  useOrders,
  useTargets,
  useRevenueSummary,
  useFinancialOverview,
  useDebtOverview,
  type ApiProduct,
} from "@/lib/api/hooks";
import {
  resolveSelection,
  METHOD_COLOR,
  nextTaxDeadline,
  type DateSelection,
} from "./data";
import { DateRangeFilter } from "./DateRangeFilter";

// ── helpers ──────────────────────────────────────────────────────────────────

function variantStock(p: ApiProduct) {
  return p.has_variants && p.variants?.length
    ? p.variants.reduce((s, v) => s + v.stock, 0)
    : p.stock;
}
function variantMinStock(p: ApiProduct) {
  return p.has_variants && p.variants?.length
    ? p.variants.reduce((s, v) => s + v.min_stock, 0)
    : p.min_stock;
}

function relativeTime(dateStr: string | null): string {
  if (!dateStr) return "—";
  const diff = Date.now() - new Date(dateStr).getTime();
  const m = Math.floor(diff / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} hr ago`;
  return `${Math.floor(h / 24)} days ago`;
}

// ── sub-components ────────────────────────────────────────────────────────────

function TargetAndActions({ sales, target, label, c }: { sales: number; target: number; label: string; c: ChartPalette }) {
  const { currencySymbol } = useAppConfig();
  const reached = target > 0 ? Math.min(1, sales / target) : 0;
  const actions = [
    {
      label: "Record Sale",
      href: "/sales",
      icon: ShoppingCart,
      color: c.income,
    },
    { label: "Add Stock", href: "/inventory", icon: Package, color: c.blue },
    {
      label: "Record Expense",
      href: "/expenses/list",
      icon: DollarSign,
      color: c.expenses,
    },
    {
      label: "View Reports",
      href: "/accounting",
      icon: BarChart3,
      color: c.profit,
    },
    {
      label: "Customers",
      href: "/customers",
      icon: Users,
      color: c.gold,
    },
    {
      label: "Set Target",
      href: "/sales/targets",
      icon: Target,
      color: c.gray,
    },
  ];
  return (
    <div className="space-y-4">
      <div className="bg-card border border-border rounded-xl p-4">
        <h2 className="mb-1 text-sm font-bold text-foreground">{label} Target</h2>
        <p className="text-[11px] text-muted mb-3">
          {fmtMoney(sales, currencySymbol)} of {target > 0 ? fmtMoney(target, currencySymbol) : "No target set"}
        </p>
        <div className="h-1.5 bg-border rounded-full overflow-hidden mb-2">
          <div
            className="h-full rounded-full transition-all duration-700"
            style={{ width: `${reached * 100}%`, backgroundColor: c.income }}
          />
        </div>
        {target > 0 && (
          <p className="text-[11px] text-muted">
            <span className="font-semibold text-foreground">
              {fmtMoney(Math.max(0, target - sales), currencySymbol)}
            </span>{" "}
            left to target
          </p>
        )}
      </div>
      <div className="bg-card border border-border rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-border flex items-center gap-2">
          <Zap size={13} style={{ color: c.gold }} />
          <h2 className="text-sm font-bold text-foreground">Quick Actions</h2>
        </div>
        <div className="p-3 grid grid-cols-2 gap-2">
          {actions.map((a) => (
            <FeatureLink
              key={a.label}
              href={a.href}
              className="flex items-center gap-2 px-3 py-2.5 rounded-lg hover:bg-surface transition-colors group"
              style={{ backgroundColor: `${a.color}0d` }}
            >
              <div
                className="w-6 h-6 rounded-md flex items-center justify-center flex-shrink-0"
                style={{ backgroundColor: `${a.color}20` }}
              >
                <a.icon size={13} style={{ color: a.color }} />
              </div>
              <span className="text-[12px] font-semibold text-foreground/80 group-hover:text-foreground leading-tight">
                {a.label}
              </span>
            </FeatureLink>
          ))}
        </div>
      </div>
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

/** A branch selected in the workspace (or a person who works in one branch) gets that branch's own dashboard; "All authorized
 *  branches" gets the business-wide one below. */
export default function DashboardPage() {
  const { user, activeBranchId } = useAuth();
  const branchId = activeBranchId || user?.branchId || null;
  return branchId ? <BranchDashboard branchId={branchId} /> : <MainDashboard />;
}

function MainDashboard() {
  const { user } = useAuth();
  const { theme, currencySymbol } = useAppConfig();
  const c = chartPalette(theme === "dark");

  const [selection, setSelection] = useState<DateSelection>({ key: "month" });
  const range = resolveSelection(selection);
  const { from, to } = range;
  const revenue = useRevenueSummary(from, to);
  const overview = useFinancialOverview(null);
  const debts = useDebtOverview(null);
  const targets = useTargets(1, 100);
  const orders = useOrders(1, 10, "Completed");
  const products = useProducts(1, 200);
  const lowStockReport = useLowStockReport();

  // Each section loads and fails on its own: a slow or failed request never blanks the whole dashboard, and a failed
  // money figure is shown as an error with a retry, never as zero.
  const salesState = loadState(products);
  const targetState = combinedState([loadState(revenue), loadState(targets)]);
  const recentState = loadState(orders);
  const retry = (...queries: { isError: boolean; refetch: () => unknown }[]) => () => queries.filter((q) => q.isError).forEach((q) => void q.refetch());

  // The sales target is measured against posted sales revenue (net of VAT), as on Sales → Targets.
  const sales = Number(revenue.data?.sales_revenue ?? 0);
  const periodLabel = range.label;
  const targetMatch = (targets.data?.items ?? []).find((t) =>
    t.period.toLowerCase().includes(periodLabel.toLowerCase()),
  );
  const target = targetMatch?.target_value ?? 0;
  const orderItems = orders.data?.items ?? [];
  const inventory = products.data?.items ?? [];

  const label = range.label;

  const lowStock = inventory
    .map((p) => ({
      id: p.id,
      name: p.name,
      stock: variantStock(p),
      min: variantMinStock(p),
    }))
    .filter((i) => i.stock <= i.min)
    .sort((a, b) => a.stock - b.stock)
    .slice(0, 6);

  const recentOrders = orderItems.slice(0, 5);
  const taxDeadline = nextTaxDeadline();

  return (
    <div className="space-y-5">
      {/* Header + period filter */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-foreground">
            Hello, {user?.name?.split(" ")[0] || "Owner"} 👋
          </h1>
          <p className="text-sm text-muted mt-0.5">
            Here&apos;s your business overview.
          </p>
        </div>
        <DateRangeFilter value={selection} onChange={setSelection} />
      </div>

      <>
          {/* The numbers owners look at first, the same as Business reports for every branch, with charts of the period */}
          <BusinessHighlights from={from} to={to} money={(v) => (v === null || v === undefined ? "—" : fmtMoney(Number(v), currencySymbol))}
            cash={overview.data ? overview.data.cash_balance : null} receivable={debts.data?.totals.receivable ?? null} positionLoading={overview.isLoading || debts.isLoading} />

          {salesState === "ready" && (lowStockReport.data?.total ?? lowStock.length) > 0 && (
            <div className="flex items-center gap-2 px-1">
              <AlertTriangle
                size={13}
                className="text-amber-500 flex-shrink-0"
              />
              <p className="text-[13px] text-muted">
                <span className="font-semibold text-foreground">
                  {lowStockReport.data?.total ?? lowStock.length} products
                </span>{" "}
                are at or below their reorder level.
              </p>
              <FeatureLink
                href="/inventory"
                className="ml-auto text-[12px] font-semibold text-accent hover:underline flex items-center gap-0.5 whitespace-nowrap"
              >
                View all <ChevronRight size={11} />
              </FeatureLink>
            </div>
          )}

          {taxDeadline.daysAway <= 21 && (
            <div className="flex items-center gap-2 px-1">
              <Landmark size={13} className="text-blue-500 flex-shrink-0" />
              <p className="text-[13px] text-muted">
                Quarterly VAT &amp; CIT instalment due{" "}
                <span className="font-semibold text-foreground">
                  {taxDeadline.date.toLocaleDateString(undefined, {
                    month: "long",
                    day: "numeric",
                  })}
                </span>{" "}
                (
                {taxDeadline.daysAway === 0
                  ? "today"
                  : `${taxDeadline.daysAway} day${taxDeadline.daysAway === 1 ? "" : "s"}`}
                ) — applies if you file VAT quarterly.
              </p>
              <FeatureLink
                href="/accounting"
                className="ml-auto text-[12px] font-semibold text-accent hover:underline flex items-center gap-0.5 whitespace-nowrap"
              >
                Accounting <ChevronRight size={11} />
              </FeatureLink>
            </div>
          )}

          <div className="grid lg:grid-cols-3 gap-4">
            {/* Recent Sales */}
            <div className="lg:col-span-2 bg-card border border-border rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-border flex items-center justify-between">
                <h2 className="text-sm font-bold text-foreground">
                  Recent Sales
                </h2>
                <FeatureLink
                  href="/sales/orders"
                  className="text-[11px] font-bold text-accent hover:underline flex items-center gap-0.5"
                >
                  View all <ChevronRight size={11} />
                </FeatureLink>
              </div>
              <div className="overflow-x-auto">
                {recentState === "loading" ? (
                  <div className="p-4"><Skeleton className="h-40" label="Loading recent sales" /></div>
                ) : recentState === "error" ? (
                  <div className="p-4"><LoadError compact title="Could not load recent sales" error={orders.error} onRetry={() => void orders.refetch()} /></div>
                ) : recentOrders.length === 0 ? (
                  <p className="px-5 py-6 text-[12px] text-muted text-center">
                    No completed orders yet
                  </p>
                ) : (
                  <TableScroll><table className="w-full min-w-[480px]">
                    <thead>
                      <tr className="border-b border-border bg-surface/50">
                        {["Customer", "Items", "Total", "Order #", "Time"].map(
                          (h, i) => (
                            <th
                              key={h}
                              className={`text-[10px] font-semibold text-muted uppercase tracking-wider px-4 py-2.5 ${i === 0 ? "text-left" : "text-right"}`}
                            >
                              {h}
                            </th>
                          ),
                        )}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {recentOrders.map((o) => (
                        <tr
                          key={o.id}
                          className="hover:bg-surface/40 transition-colors"
                        >
                          <td className="px-4 py-3 text-sm font-semibold text-foreground">
                            {o.customer?.name ?? "Walk-in"}
                          </td>
                          <td className="px-4 py-3 text-right text-sm text-muted">
                            {o.items?.length ?? 0}
                          </td>
                          <td className="px-4 py-3 text-right text-sm font-bold text-foreground">
                            {fmtMoney(o.total, currencySymbol)}
                          </td>
                          <td
                            className={`px-4 py-3 text-right text-[11px] font-bold ${METHOD_COLOR["cash"]}`}
                          >
                            {o.order_number}
                          </td>
                          <td className="px-4 py-3 text-right text-[11px] text-muted">
                            <span
                              className="flex items-center gap-1 justify-end cursor-default"
                              title={fmtDateTime(o.ordered_at ?? o.created_at)}
                            >
                              <Clock size={10} />
                              {relativeTime(o.ordered_at ?? o.created_at)}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table></TableScroll>
                )}
              </div>
            </div>
            <SectionState state={targetState} loading={<Skeleton className="h-72" label="Loading target" />} errorTitle="Could not load the target" error={revenue.error ?? targets.error} onRetry={retry(revenue, targets)}>
              <TargetAndActions sales={sales} target={target} label={label} c={c} />
            </SectionState>
          </div>
      </>
    </div>
  );
}
