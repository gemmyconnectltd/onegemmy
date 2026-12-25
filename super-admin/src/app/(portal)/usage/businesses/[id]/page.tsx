"use client";

import Link from "next/link";
import { Suspense, use, useMemo } from "react";
import { Activity, Clock, ExternalLink, Receipt, ShoppingCart, Users } from "lucide-react";
import { useTxBusiness, type TxGranularity } from "@/lib/api/usageTransactions";
import { formatMoney } from "@/lib/money";
import { Input, Select } from "@/components/ui/Form";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { Metric } from "@/components/ui/Metric";
import { ErrorState, EmptyState } from "@/components/ui/EmptyState";
import { DataCard, thClass } from "@/components/ui/DataTable";
import { TrendChart } from "@/components/charts/lazyTraffic";
import { Breadcrumbs, StatusPill, UsageCard } from "@/components/usage/UsageShared";
import { ChangeNote, PERIODS, Segmented, bucketLabel, fmtAt, useChartTheme, useTxFilters } from "@/components/usage/TransactionAnalytics";

export default function BusinessUsagePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <Suspense fallback={<PageLoader variant="page" />}><BusinessUsage id={id} /></Suspense>;
}

function BusinessUsage({ id }: { id: string }) {
  const { filters, set, query } = useTxFilters();
  const detail = useTxBusiness(id, filters);
  const { chartTheme, colors } = useChartTheme();
  const data = detail.data;
  const points = useMemo(() => (data?.series ?? []).map((p) => ({ label: bucketLabel(p.bucket, data!.window.granularity), value: p.transactions, previousLabel: null, previous: null })), [data]);
  const back = `/usage${query ? `?${query}` : ""}`;

  const days = data ? (new Date(data.window.end).getTime() - new Date(data.window.start).getTime()) / 86_400_000 : 0;
  const controls = (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card p-3 sm:p-4">
      <Segmented label="Date" value={filters.period} options={PERIODS}
        onChange={(p) => set({ period: p === "7d" ? undefined : p, ...(p === "custom" ? {} : { from: undefined, to: undefined }) })} />
      {filters.period === "custom" && <div className="flex flex-wrap items-center gap-2">
        <Input aria-label="From" type="date" className="w-auto!" value={filters.from ?? ""} max={filters.to} onChange={(e) => set({ from: e.target.value || undefined })} />
        <span className="text-xs text-muted">to</span>
        <Input aria-label="To" type="date" className="w-auto!" value={filters.to ?? ""} min={filters.from} onChange={(e) => set({ to: e.target.value || undefined })} />
      </div>}
      <Select aria-label="Activity type" className="w-auto!" value={filters.activity} onChange={(e) => set({ activity: e.target.value === "all" ? undefined : e.target.value })}>
        <option value="all">All activities</option><option value="sales">Sales</option><option value="purchases">Purchases</option>
      </Select>
    </div>
  );
  const grouping = data && <Segmented label="Group by" value={filters.granularity === "auto" ? data.window.granularity : filters.granularity}
    onChange={(g: TxGranularity) => set({ group: g })} options={[
      { value: "hour", label: "Hourly", disabled: days > 31, title: days > 31 ? "Hourly covers at most 31 days" : undefined },
      { value: "day", label: "Daily" }, { value: "week", label: "Weekly" }]} />;

  if (detail.isLoading) return <PageLoader variant="page" />;
  if (detail.isError || !data) {
    return <div className="space-y-4"><Breadcrumbs items={[{ label: "Platform Usage", href: back }, { label: "Business" }]} />{controls}
      <ErrorState message={(detail.error as { message?: string })?.message ?? "Could not load this business's activity."} onRetry={() => void detail.refetch()} /></div>;
  }
  const b = data.business;
  const k = data.kpis;
  const range = data.window.from === data.window.to ? data.window.from : `${data.window.from} to ${data.window.to}`;

  return (
    <div className="space-y-5">
      <div>
        <Breadcrumbs items={[{ label: "Platform Usage", href: back }, { label: b.name || "Business" }]} />
        <PageHeader title={b.name || "Unnamed business"} subtitle={`Transactions ${range} · times in ${data.window.timezone}. Only this business's own figures.`}
          actions={<Link href={`/tenants/${b.id}`} className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-2 text-[13px] font-semibold hover:border-accent hover:text-accent">Business details <ExternalLink size={14} aria-hidden /></Link>} />
      </div>
      {controls}

      <UsageCard title="Overview">
        <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-3 lg:grid-cols-6">
          <div><dt className="text-xs text-muted">Status</dt><dd className="mt-0.5"><StatusPill status={b.status} /></dd></div>
          <div><dt className="text-xs text-muted">Industry</dt><dd className="mt-0.5">{b.industry ?? "Not specified"}</dd></div>
          <div><dt className="text-xs text-muted">Plan</dt><dd className="mt-0.5 capitalize">{b.plan_name}</dd></div>
          <div><dt className="text-xs text-muted">Currency</dt><dd className="mt-0.5 font-mono">{b.currency}</dd></div>
          <div><dt className="text-xs text-muted">Business time zone</dt><dd className="mt-0.5">{b.timezone}</dd></div>
          <div><dt className="text-xs text-muted">Joined</dt><dd className="mt-0.5">{fmtAt(b.created_at, filters.tz)}</dd></div>
        </dl>
      </UsageCard>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-5">
        <Metric label="Orders / transactions" value={k.transactions.value} icon={ShoppingCart} sub={<ChangeNote {...k.transactions} />} />
        <div className="flex min-w-0 items-start gap-3 rounded-xl border border-border bg-card p-3.5">
          <span className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-xl bg-accent/10 text-accent"><Receipt size={16} /></span>
          <div className="min-w-0">
            <p className="truncate text-[11px] font-semibold uppercase tracking-wider text-muted">Transaction value</p>
            {k.value_by_currency.length ? k.value_by_currency.map((c) => <div key={c.currency}>
              <p className="truncate text-lg font-extrabold leading-tight tabular-nums">{formatMoney(c.value, c.currency, { showCode: true })}</p>
              <p className="truncate text-[10.5px] text-muted"><ChangeNote value={c.value} previous={c.previous} /></p></div>) : <p className="text-xl font-extrabold">—</p>}
          </div>
        </div>
        <Metric label="Active users" value={k.users_signed_in} icon={Users} sub={`Signed in this period · ${k.users_transacting} recorded transactions · ${k.users} in total`} />
        <Metric label="Last transaction" value={k.last_transaction ? fmtAt(k.last_transaction, filters.tz) : "None in period"} icon={Clock} />
        <Metric label="Last sign-in" value={k.last_login ? fmtAt(k.last_login, filters.tz) : "Never"} icon={Activity} />
      </div>

      <UsageCard title="Transactions over time" subtitle={`Qualifying transactions per ${data.window.granularity}`} action={grouping}>
        {data.series.every((p) => p.transactions === 0) ? <p className="py-12 text-center text-sm text-muted">No qualifying transactions in this period.</p> :
          <div className="h-64"><TrendChart points={points} color={colors.transactions} name="Transactions" theme={chartTheme} /></div>}
      </UsageCard>

      <div className="grid gap-4 lg:grid-cols-2">
        <section aria-labelledby="mod-title" className="space-y-2">
          <h2 id="mod-title" className="text-sm font-bold">Module usage</h2>
          <DataCard label="Module usage"><table className="w-full min-w-[420px] text-left text-sm">
            <thead><tr>{["Module", "Records this period", "Last record"].map((h) => <th key={h} scope="col" className={thClass}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-border">{data.modules.map((m) => <tr key={m.key}>
              <td className="px-4 py-2.5 font-medium">{m.label}</td>
              <td className="px-4 py-2.5 tabular-nums">{m.records ? m.records.toLocaleString() : <span className="text-muted">0</span>}</td>
              <td className="px-4 py-2.5 text-xs text-muted">{m.last_activity ? fmtAt(m.last_activity, filters.tz) : "Never used"}</td>
            </tr>)}</tbody>
          </table></DataCard>
        </section>
        <section aria-labelledby="recent-title" className="space-y-2">
          <h2 id="recent-title" className="text-sm font-bold">Recent transactions</h2>
          {data.recent.length === 0 ? <EmptyState title="No transactions" description="Nothing qualifying in this period." /> :
            <DataCard label="Recent transactions"><table className="w-full min-w-[420px] text-left text-sm">
              <thead><tr>{["Reference", "Type", "When", "Amount"].map((h) => <th key={h} scope="col" className={thClass}>{h}</th>)}</tr></thead>
              <tbody className="divide-y divide-border">{data.recent.map((r) => <tr key={r.id}>
                <td className="px-4 py-2.5 font-mono text-xs">{r.reference}</td>
                <td className="px-4 py-2.5">{r.kind === "sale" ? "Sale" : "Purchase"}</td>
                <td className="px-4 py-2.5 whitespace-nowrap text-xs">{fmtAt(r.at, filters.tz)}</td>
                <td className="px-4 py-2.5 text-right tabular-nums">{formatMoney(r.amount, r.currency, { showCode: true })}</td>
              </tr>)}</tbody>
            </table></DataCard>}
        </section>
      </div>
      <p className="text-xs text-muted">{data.definitions.sales} {data.definitions.purchases}</p>
    </div>
  );
}
