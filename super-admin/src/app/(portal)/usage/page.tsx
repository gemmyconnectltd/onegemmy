"use client";

import { Suspense } from "react";
import { useAdminFeatureUsage, useAdminUsageBreakdown } from "@/lib/api/hooks";
import { PageLoader } from "@/components/ui/PageLoader";
import { PageHeader } from "@/components/ui/PageHeader";
import { ErrorState } from "@/components/ui/EmptyState";
import { DataCard, thClass } from "@/components/ui/DataTable";
import { AiUsagePanel } from "@/components/admin/AiUsagePanel";
import { TransactionAnalytics } from "@/components/usage/TransactionAnalytics";
import { CurrencySalesList, EngagementDistribution, ModuleAdoptionTable, UsageCard, fmtCount, formatMoney } from "@/components/usage/UsageShared";

function CurrencyAmounts({ amounts }: { amounts: Record<string, number> }) {
  const entries = Object.entries(amounts).sort(([a], [b]) => a.localeCompare(b));
  return <>{entries.length ? entries.map(([currency, amount]) => <p key={currency}>{formatMoney(amount, currency, { showCode: true })}</p>) : "—"}</>;
}

export default function AdminUsagePage() {
  return <div className="space-y-6">
    <PageHeader title="Platform Usage" subtitle="Which businesses use Pesaa, how much they transact and when." />
    <Suspense fallback={<PageLoader variant="compact" />}><TransactionAnalytics /></Suspense>
    <AllTimeUsage />
    <AiUsagePanel />
  </div>;
}

/** Totals since each business joined: engagement, sales per currency, module adoption and plans. Loads on its own, so the
 *  filtered activity above never waits for it. */
function AllTimeUsage() {
  const report = useAdminUsageBreakdown();
  const modules = useAdminFeatureUsage();
  const data = report.data;
  const updated = report.dataUpdatedAt ? new Date(report.dataUpdatedAt).toLocaleTimeString() : null;
  const heading = <div className="border-t border-border pt-6">
    <h2 className="text-base font-bold">All-time usage</h2>
    <p className="text-xs text-muted">Totals since each business joined{updated ? ` · updated ${updated}` : ""}. The filters above don&apos;t apply here.</p>
  </div>;
  if (report.isLoading) return <>{heading}<PageLoader variant="compact" /></>;
  if (report.isError || !data) return <>{heading}<ErrorState message="Could not load all-time usage." onRetry={() => void report.refetch()} /></>;
  const counts = Object.fromEntries(data.engagement.map((t) => [t.tier, t.tenants])) as Record<"dormant" | "light" | "moderate" | "heavy", number>;
  return <>
    {heading}
    <div className="grid gap-4 lg:grid-cols-2">
      <UsageCard title="Tenant Engagement" subtitle={`By total orders recorded · ${fmtCount(data.summary.total_tenants)} businesses`}><EngagementDistribution counts={counts} /></UsageCard>
      <UsageCard title="Tenant Sales" subtitle="Completed orders per currency · never combined"><CurrencySalesList amounts={data.summary.revenue_by_currency} /></UsageCard>
    </div>
    <UsageCard title="Module Adoption" subtitle={`Businesses with at least one record in the module, out of ${modules.data?.total_tenants ?? "—"}. A feature switched on but unused doesn't count.`}>
      {modules.isLoading ? <PageLoader variant="compact" /> : modules.isError || !modules.data ? <ErrorState message="Could not load module adoption." onRetry={() => void modules.refetch()} /> : <ModuleAdoptionTable modules={modules.data.modules} totalTenants={modules.data.total_tenants} />}
    </UsageCard>
    <section aria-labelledby="plan-title" className="space-y-2">
      <h2 id="plan-title" className="text-sm font-bold">Usage by plan</h2>
      <DataCard label="Usage by plan"><table className="w-full min-w-[720px] text-left text-sm"><thead><tr>{["Plan", "Businesses", "Users", "Orders", "Products", "Sales per currency"].map((h) => <th key={h} scope="col" className={thClass}>{h}</th>)}</tr></thead><tbody className="divide-y divide-border">{data.by_plan.map((p) => <tr key={p.plan}><td className="px-4 py-3 capitalize">{p.plan_name ?? p.plan}</td><td className="px-4 py-3 tabular-nums">{p.tenants}</td><td className="px-4 py-3 tabular-nums">{p.users}</td><td className="px-4 py-3 tabular-nums">{p.orders}</td><td className="px-4 py-3 tabular-nums">{p.products}</td><td className="px-4 py-3 tabular-nums"><CurrencyAmounts amounts={p.revenue_by_currency} /></td></tr>)}</tbody></table></DataCard>
    </section>
  </>;
}
