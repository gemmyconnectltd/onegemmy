"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { CheckCircle2, ClipboardCheck, Clock, Coins, Factory, Hammer, PackageSearch, Percent, PlusCircle, RefreshCw, Truck } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "@/components/charts/lazy";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useAppConfig } from "@/lib/appConfig";
import { useAuth } from "@/lib/auth";
import { chartPalette } from "@/lib/chartColors";
import { useMfgOverview, useWarehouses } from "@/lib/api/hooks";
import type { ApiMfgOverview, MfgFilters } from "@/lib/api/manufacturing";
import { qty, useMoney } from "@/components/manufacturing/workflow";

const STATUS_LABEL: Record<string, string> = {
  draft: "Draft", submitted: "Submitted", approved: "Approved", in_progress: "In progress", completed: "Completed",
  reconciled: "Reconciled", closed: "Closed", cancelled: "Cancelled",
};
const BATCH_LABEL: Record<string, string> = { pending_inspection: "Pending", released: "Accepted", quarantined: "On hold", rework: "Rework", rejected: "Rejected" };
const badge = (tone: "success" | "warning" | "error" | "neutral") => `pesaa-badge pesaa-badge-${tone}`;
const orderTone = (status: string, delayed: boolean) => (delayed ? "error" : ["completed", "reconciled", "closed"].includes(status) ? "success"
  : status === "cancelled" ? "neutral" : "warning");
const batchTone = (s: string) => (s === "released" ? "success" : s === "pending_inspection" || s === "rework" ? "warning" : "error");
const ALERT_TONE: Record<string, "warning" | "error" | "neutral"> = { warning: "warning", error: "error", info: "neutral" };
type Range = "today" | "week" | "month" | "quarter" | "custom";
const TABS = ["orders", "materials", "quality", "costing", "alerts"] as const;
const TAB_LABEL: Record<(typeof TABS)[number], string> = { orders: "Production orders", materials: "Material requirements", quality: "Quality inspections",
  costing: "Costing summary", alerts: "Alerts" };

function iso(d: Date) { return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10); }
function rangeOf(r: Range): { from?: string; to?: string } {
  const now = new Date(), to = iso(now);
  if (r === "today") return { from: to, to };
  if (r === "week") { const d = new Date(now); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return { from: iso(d), to }; }
  if (r === "month") return { from: iso(new Date(now.getFullYear(), now.getMonth(), 1)), to };
  if (r === "quarter") return { from: iso(new Date(now.getFullYear(), Math.floor(now.getMonth() / 3) * 3, 1)), to };
  return {};
}

/** Change against the previous period of the same length, only when that period had production to compare with. */
function delta(now: number | string | null | undefined, before: number | string | null | undefined): string | undefined {
  if (before == null || now == null) return undefined;
  const a = Number(now), b = Number(before);
  if (!b) return undefined;
  const pct = Math.round(((a - b) * 100) / Math.abs(b));
  return `${pct > 0 ? "+" : ""}${pct}% vs previous period`;
}

/** Manufacturing Overview: one call to the server for the whole page (KPIs, charts, tables and activity), for the branch in use. */
export default function ManufacturingOverviewPage() {
  const [range, setRange] = useState<Range>("month");
  const [custom, setCustom] = useState<{ from?: string; to?: string }>({});
  const [warehouse, setWarehouse] = useState("");
  const filters: MfgFilters = { ...(range === "custom" ? custom : rangeOf(range)), warehouse_id: warehouse || undefined };
  const q = useMfgOverview(filters);
  const warehousesQ = useWarehouses();
  const { hasPermission } = useAuth();
  const money = useMoney();
  const { theme } = useAppConfig();
  const c = chartPalette(theme === "dark");
  const d = q.data;
  const p = d?.previous;
  const loading = q.isLoading;
  const statusData = Object.entries(d?.by_status ?? {}).map(([k, v]) => ({ status: STATUS_LABEL[k] ?? k, count: v }));
  const warehouses = warehousesQ.data?.enabled ? warehousesQ.data.items.filter((w) => w.is_active) : [];

  return (
    <div className="space-y-6">
      <div className="pesaa-responsive-toolbar flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="pesaa-page-title text-foreground">Manufacturing Overview</h1>
          <p className="mt-0.5 text-sm text-muted">Production, materials, quality and cost for the branch selected at the top of the page.</p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Period">
            <Select value={range} onChange={(e) => setRange(e.target.value as Range)}>
              <option value="today">Today</option><option value="week">This week</option><option value="month">This month</option>
              <option value="quarter">This quarter</option><option value="custom">Custom</option>
            </Select>
          </Field>
          {range === "custom" && (
            <>
              <Field label="From"><Input type="date" value={custom.from ?? ""} onChange={(e) => setCustom((x) => ({ ...x, from: e.target.value || undefined }))} /></Field>
              <Field label="To"><Input type="date" value={custom.to ?? ""} onChange={(e) => setCustom((x) => ({ ...x, to: e.target.value || undefined }))} /></Field>
            </>
          )}
          {warehouses.length > 1 && (
            <Field label="Warehouse">
              <Select value={warehouse} onChange={(e) => setWarehouse(e.target.value)}>
                <option value="">All warehouses</option>
                {warehouses.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
              </Select>
            </Field>
          )}
          <Button variant="secondary" onClick={() => void q.refetch()} loading={q.isFetching} loadingLabel="Refreshing…">
            <RefreshCw size={15} aria-hidden /> Refresh
          </Button>
        </div>
      </div>

      {q.isError && !d ? <TableState loading={false} error={q.error} onRetry={() => void q.refetch()} /> : (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
            <StatCard label="Production orders" value={d?.total_orders ?? 0} icon={Factory} loading={loading} hint={delta(d?.total_orders, p?.total_orders)} />
            <StatCard label="In progress" value={d?.in_progress_orders ?? 0} icon={Clock} loading={loading}
              hint={d?.delayed_orders ? `${d.delayed_orders} delayed` : delta(d?.in_progress_orders, p?.in_progress_orders)} tone={d?.delayed_orders ? "warning" : "default"} />
            <StatCard label="Completed" value={d?.completed_orders ?? 0} icon={CheckCircle2} loading={loading} hint={delta(d?.completed_orders, p?.completed_orders)} />
            <StatCard label="Production yield" value={d?.yield_pct == null ? "—" : `${d.yield_pct}%`} icon={Percent} loading={loading} hint={delta(d?.yield_pct, p?.yield_pct)} />
            <StatCard label="Production cost" value={money(d?.total_cost)} icon={Coins} loading={loading} hint={delta(d?.total_cost, p?.total_cost)} />
            <StatCard label="Cost per good unit" value={money(d?.cost_per_good_unit)} icon={Coins} loading={loading} hint={delta(d?.cost_per_good_unit, p?.cost_per_good_unit)} />
          </div>

          <section aria-label="Quick actions" className="flex flex-wrap gap-2">
            {hasPermission("work_orders:create") && <QuickAction href="/manufacturing/work-orders" icon={PlusCircle} label="Create production order" />}
            <QuickAction href="/manufacturing/materials" icon={PackageSearch} label="Material requirements" />
            {hasPermission("work_orders:update") && <QuickAction href="/manufacturing/execution" icon={Truck} label="Issue materials" />}
            {hasPermission("work_orders:update") && <QuickAction href="/manufacturing/execution" icon={Hammer} label="Record production" />}
            {hasPermission("quality:read") && <QuickAction href="/manufacturing/quality" icon={ClipboardCheck} label="Quality inspection" />}
          </section>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <ChartCard title="Planned vs actual output" empty={!d?.planned_vs_actual.length} loading={loading}>
              <BarChart data={d?.planned_vs_actual ?? []}>
                <CartesianGrid strokeDasharray="3 3" stroke={c.grid} vertical={false} />
                <XAxis dataKey="month" tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} width={40} />
                <Tooltip contentStyle={c.tooltip} />
                <Bar dataKey="planned" name="Planned" fill="var(--border)" radius={[4, 4, 0, 0]} />
                <Bar dataKey="actual" name="Actual" fill="var(--primary)" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ChartCard>
            <ChartCard title="Yield by month" empty={!d?.planned_vs_actual.some((m) => m.yield_pct != null)} loading={loading}>
              <LineChart data={(d?.planned_vs_actual ?? []).filter((m) => m.yield_pct != null)}>
                <CartesianGrid strokeDasharray="3 3" stroke={c.grid} vertical={false} />
                <XAxis dataKey="month" tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} width={40} unit="%" />
                <Tooltip contentStyle={c.tooltip} formatter={(v) => `${v}%`} />
                <Line type="monotone" dataKey="yield_pct" name="Yield" stroke="var(--primary)" strokeWidth={2} dot={{ r: 3 }} />
              </LineChart>
            </ChartCard>
            <ChartCard title="Orders by status" empty={!statusData.length} loading={loading}>
              <BarChart data={statusData} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke={c.grid} horizontal={false} />
                <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} />
                <YAxis type="category" dataKey="status" tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} width={90} />
                <Tooltip contentStyle={c.tooltip} />
                <Bar dataKey="count" name="Orders" fill="var(--primary)" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ChartCard>
            <ChartCard title="Output by product" empty={!d?.by_product.length} loading={loading}>
              <BarChart data={d?.by_product ?? []} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke={c.grid} horizontal={false} />
                <XAxis type="number" tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} />
                <YAxis type="category" dataKey="product" tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} width={110} />
                <Tooltip contentStyle={c.tooltip} />
                <Bar dataKey="good" name="Good" stackId="p" fill="var(--primary)" />
                <Bar dataKey="rejected" name="Rejected" stackId="p" fill="#dc2626" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ChartCard>
          </div>

          <OperationalTabs d={d} loading={loading} money={money} />

          <section className="rounded-xl border border-border bg-card">
            <h2 className="pesaa-card-title border-b border-border px-4 py-3 text-foreground">Recent activity</h2>
            {loading ? <TableState loading rows={4} /> : !d?.activity.length ? <p className="px-4 py-8 text-center text-sm text-muted">No manufacturing activity yet.</p> : (
              <ul className="divide-y divide-border">
                {d.activity.map((a, i) => (
                  <li key={`${a.at}-${i}`} className="flex flex-wrap items-start justify-between gap-2 px-4 py-3 text-sm">
                    <span className="min-w-0 flex-1 text-foreground">{a.summary}</span>
                    <span className="text-xs text-muted">{a.by ? `${a.by} · ` : ""}{new Date(a.at).toLocaleString()}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}

function QuickAction({ href, icon: Icon, label }: { href: string; icon: typeof Factory; label: string }) {
  return (
    <Link href={href} className="inline-flex h-10 items-center gap-2 rounded-lg border border-border bg-card px-3 text-sm font-medium text-foreground hover:border-accent hover:text-accent">
      <Icon size={16} aria-hidden /> {label}
    </Link>
  );
}

function ChartCard({ title, empty, loading, children }: { title: string; empty: boolean; loading: boolean; children: React.ReactElement }) {
  return (
    <section className="rounded-xl border border-border bg-card p-4">
      <h2 className="pesaa-card-title text-foreground">{title}</h2>
      {loading ? <div className="mt-3 h-56 animate-pulse rounded-lg bg-surface" /> : empty ? <p className="py-16 text-center text-sm text-muted">Nothing recorded for this period.</p> : (
        <div className="mt-3 h-56"><ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer></div>
      )}
    </section>
  );
}

function OperationalTabs({ d, loading, money }: { d?: ApiMfgOverview; loading: boolean; money: (v: number | string | null | undefined) => string }) {
  const [tab, setTab] = useState<(typeof TABS)[number]>("orders");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const term = search.trim().toLowerCase();
  const rows = useMemo(() => {
    if (!d) return [] as Record<string, unknown>[];
    const list = (tab === "orders" ? d.orders_table : tab === "materials" ? d.materials_table : tab === "quality" ? d.quality_table : []) as unknown as Record<string, unknown>[];
    return term ? list.filter((r) => Object.values(r).some((v) => typeof v === "string" && v.toLowerCase().includes(term))) : list;
  }, [d, tab, term]);
  const shown = rows.slice((page - 1) * pageSize, page * pageSize);
  const pick = (t: (typeof TABS)[number]) => { setTab(t); setPage(1); setSearch(""); };
  const tableTab = tab === "orders" || tab === "materials" || tab === "quality";

  return (
    <section className="overflow-hidden rounded-xl border border-border bg-card">
      <div role="tablist" aria-label="Operational data" className="flex flex-wrap gap-1 border-b border-border px-2">
        {TABS.map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => pick(t)}
            className={`-mb-px border-b-2 px-3 py-2.5 text-sm font-medium ${tab === t ? "border-accent text-accent" : "border-transparent text-muted hover:text-foreground"}`}>
            {TAB_LABEL[t]}{t === "alerts" && d?.alerts?.length ? ` (${d.alerts.length})` : ""}
          </button>
        ))}
      </div>
      {tableTab && (
        <div className="border-b border-border p-3">
          <Input aria-label="Search" placeholder="Search…" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} className="max-w-xs" />
        </div>
      )}
      {loading ? <TableState loading /> : tab === "costing" ? (
        <dl className="grid grid-cols-2 gap-3 p-4 text-sm sm:grid-cols-4">
          {([["Total production cost", d?.costing.total_cost], ["Cost per good unit", d?.costing.cost_per_good_unit], ["Raw materials", d?.costing.material_cost],
            ["Labour", d?.costing.labour_cost], ["Machines", d?.costing.machine_cost], ["Overheads", d?.costing.overhead_cost],
            ["Estimated", d?.costing.estimated_cost], ["Variance", d?.costing.variance]] as const).map(([label, v]) => (
            <div key={label} className="rounded-lg border border-border bg-surface px-3 py-2">
              <dt className="text-xs text-muted">{label}</dt>
              <dd className={`font-semibold tabular-nums ${label === "Variance" && Number(v) > 0 ? "text-red-600" : "text-foreground"}`}>{money(v)}</dd>
            </div>
          ))}
        </dl>
      ) : tab === "alerts" ? (
        !d?.alerts?.length ? <p className="px-4 py-10 text-center text-sm text-muted">No alerts: production is on track.</p> : (
          <ul className="divide-y divide-border">
            {d.alerts.map((a) => (
              <li key={a.kind} className="flex items-start gap-3 px-4 py-3 text-sm">
                <span className={badge(ALERT_TONE[a.tone] ?? "neutral")}>{a.kind.replace(/_/g, " ")}</span><span className="text-foreground">{a.text}</span>
              </li>
            ))}
          </ul>
        )
      ) : rows.length === 0 ? (
        <TableState empty filtered={!!term} onClearFilters={() => setSearch("")} title={term ? "No matches" : "Nothing here for this period"} />
      ) : (
        <>
          <TableScroll mobileLayout="cards" label={TAB_LABEL[tab]}><table className="w-full min-w-[720px]">
            {tab === "orders" && (
              <>
                <thead><tr className="text-left"><th className="px-4 py-3">Order</th><th className="px-4 py-3">Product</th><th className="px-4 py-3 text-right">Planned</th>
                  <th className="px-4 py-3 text-right">Actual</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Progress</th><th className="px-4 py-3">Expected</th></tr></thead>
                <tbody className="divide-y divide-border">
                  {(shown as unknown as ApiMfgOverview["orders_table"]).map((o) => (
                    <tr key={o.id}>
                      <td className="px-4 py-3 font-mono text-sm">{o.order_number}</td>
                      <td className="px-4 py-3 text-sm">{o.product_name ?? "—"}</td>
                      <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(o.planned)}</td>
                      <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(o.actual)}</td>
                      <td className="px-4 py-3 text-sm"><span className={badge(orderTone(o.status, o.delayed))}>{o.delayed ? "Delayed" : o.paused ? "Paused" : STATUS_LABEL[o.status] ?? o.status}</span></td>
                      <td className="px-4 py-3 text-sm">
                        <div className="h-2 w-28 overflow-hidden rounded-full bg-surface" role="progressbar" aria-valuenow={o.progress_pct} aria-valuemin={0} aria-valuemax={100} aria-label={`${o.order_number} progress`}>
                          <div className="h-full bg-accent" style={{ width: `${o.progress_pct}%` }} />
                        </div>
                        <span className="text-xs text-muted">{o.progress_pct}%</span>
                      </td>
                      <td className="px-4 py-3 text-sm">{o.expected ? new Date(o.expected).toLocaleDateString() : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </>
            )}
            {tab === "materials" && (
              <>
                <thead><tr className="text-left"><th className="px-4 py-3">Material</th><th className="px-4 py-3 text-right">Required</th><th className="px-4 py-3 text-right">Available</th>
                  <th className="px-4 py-3 text-right">Reserved</th><th className="px-4 py-3 text-right">Shortage</th><th className="px-4 py-3">For</th></tr></thead>
                <tbody className="divide-y divide-border">
                  {(shown as unknown as ApiMfgOverview["materials_table"]).map((m) => (
                    <tr key={m.product_id}>
                      <td className="px-4 py-3 text-sm">{m.material}{m.unit ? ` (${m.unit})` : ""}</td>
                      <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(m.required)}</td>
                      <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(m.available)}</td>
                      <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(m.reserved)}</td>
                      <td className="px-4 py-3 text-right text-sm tabular-nums">{Number(m.shortage) > 0 ? <span className={badge("error")}>{qty(m.shortage)} short</span> : "—"}</td>
                      <td className="px-4 py-3 text-sm text-muted">{m.orders.slice(0, 3).join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </>
            )}
            {tab === "quality" && (
              <>
                <thead><tr className="text-left"><th className="px-4 py-3">Batch</th><th className="px-4 py-3">Product</th><th className="px-4 py-3 text-right">Inspected</th>
                  <th className="px-4 py-3 text-right">Accepted</th><th className="px-4 py-3 text-right">Rejected</th><th className="px-4 py-3">Result</th></tr></thead>
                <tbody className="divide-y divide-border">
                  {(shown as unknown as ApiMfgOverview["quality_table"]).map((b) => (
                    <tr key={b.id}>
                      <td className="px-4 py-3 font-mono text-sm">{b.batch_number}</td>
                      <td className="px-4 py-3 text-sm">{b.product_name ?? "—"}</td>
                      <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(b.inspected)}</td>
                      <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(b.accepted)}</td>
                      <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(b.rejected)}</td>
                      <td className="px-4 py-3 text-sm"><span className={badge(batchTone(b.result))}>{BATCH_LABEL[b.result] ?? b.result}</span></td>
                    </tr>
                  ))}
                </tbody>
              </>
            )}
          </table></TableScroll>
          <Pagination page={page} pageSize={pageSize} total={rows.length} onPageChange={setPage} onPageSizeChange={(n) => { setPageSize(n); setPage(1); }}
            pageSizeOptions={[10, 25, 50]} itemLabel="rows" className="border-t border-border" />
        </>
      )}
    </section>
  );
}
