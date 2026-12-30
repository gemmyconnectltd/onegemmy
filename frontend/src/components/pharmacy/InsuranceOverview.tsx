"use client";

import Link from "next/link";
import { Banknote, CircleCheck, Clock, Send } from "lucide-react";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { useAppConfig } from "@/lib/appConfig";
import { usePharmacyInsuranceOverview } from "@/lib/api/hooks";
import { PageError, moneyLabel } from "./InsuranceShared";

const CLAIMS = "/pharmacy/insurance/claims";
const count = (n: number | undefined) => `${n ?? 0} claim${n === 1 ? "" : "s"}`;

export function InsuranceOverview() {
  const { currency } = useAppConfig();
  const overview = usePharmacyInsuranceOverview();
  const data = overview.data;
  const loading = !data;
  const setup = [
    { area: "Providers", what: "Insurance companies the pharmacy accepts", active: data?.active_provider_count, total: data?.provider_count, href: "/pharmacy/insurance/providers" },
    { area: "Plans", what: "Default share the insurer pays, limits and validity", active: data?.active_plan_count, total: data?.plan_count, href: "/pharmacy/insurance/plans" },
    { area: "Coverage rules", what: "Other shares for a product, a category or everything", active: data?.active_rule_count, total: data?.rule_count, href: "/pharmacy/insurance/rules" },
    { area: "Customers' cards", what: "Added in the customer's details or at the till", active: data?.active_patient_coverage_count, total: data?.patient_coverage_count, href: "/customers" },
  ];
  return (
    <div className="space-y-6">
      <header>
        <h1 className="pesaa-page-title text-foreground">Insurance overview</h1>
        <p className="mt-0.5 text-sm text-muted">What insurers owe the pharmacy, and the plans behind it. Customers without insurance pay 100% and never appear here.</p>
      </header>
      {overview.isError && <PageError error={overview.error} fallback="The insurance overview could not be loaded." />}
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <StatCard label="To send to insurers" value={moneyLabel(data?.to_submit_amount, currency)} hint={count(data?.to_submit_count)} icon={Send} href={`${CLAIMS}?status=draft`} tone={data?.to_submit_count ? "warning" : "default"} loading={loading} />
        <StatCard label="Waiting for an answer" value={moneyLabel(data?.awaiting_amount, currency)} hint={count(data?.awaiting_count)} icon={Clock} href={`${CLAIMS}?status=submitted`} loading={loading} />
        <StatCard label="Accepted, to collect" value={moneyLabel(data?.to_collect_amount, currency)} hint={count(data?.to_collect_count)} icon={Banknote} href={`${CLAIMS}?status=to_collect`} loading={loading} />
        <StatCard label="Received from insurers" value={moneyLabel(data?.paid_amount, currency)} hint={count(data?.paid_count)} icon={CircleCheck} href={`${CLAIMS}?status=paid`} loading={loading} />
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <section className="overflow-hidden rounded-xl border border-border bg-card">
          <div className="border-b border-border px-4 py-4"><h2 className="pesaa-section-title">Owed by each insurer</h2><p className="mt-1 text-xs text-muted">Every claim not paid yet, whatever its step.</p></div>
          {data?.owed_by_provider.length ? <TableScroll label="Owed by each insurer"><table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-surface text-xs font-semibold text-muted"><tr><th className="px-4 py-3">Insurer</th><th className="px-4 py-3 text-right">Claims</th><th className="px-4 py-3 text-right">Amount</th></tr></thead>
            <tbody className="divide-y divide-border">{data.owed_by_provider.map((row) => <tr key={row.provider_id}>
              <td className="px-4 py-3 font-medium"><Link className="text-accent hover:underline" href={`${CLAIMS}?provider=${row.provider_id}&name=${encodeURIComponent(row.provider_name)}`}>{row.provider_name}</Link></td>
              <td className="px-4 py-3 text-right tabular-nums">{row.claim_count}</td><td className="px-4 py-3 text-right font-semibold tabular-nums">{moneyLabel(row.amount, currency)}</td></tr>)}</tbody>
          </table></TableScroll> : <p className="px-4 py-6 text-sm text-muted">{loading ? "Loading…" : "No insurer owes the pharmacy anything."}</p>}
        </section>
        <section className="overflow-hidden rounded-xl border border-border bg-card">
          <div className="border-b border-border px-4 py-4"><h2 className="pesaa-section-title">Insurance setup</h2><p className="mt-1 text-xs text-muted">Decides how a sale is shared between the insurer and the customer.</p></div>
          <ul className="divide-y divide-border">{setup.map((row) => <li key={row.area}><Link href={row.href} className="flex items-center justify-between gap-3 px-4 py-3 text-sm hover:bg-surface focus-visible:outline-2 focus-visible:outline-accent">
            <span className="min-w-0"><span className="block font-medium">{row.area}</span><span className="block text-xs text-muted">{row.what}</span></span>
            <span className="shrink-0 text-right tabular-nums"><span className="font-semibold">{row.active ?? "—"}</span><span className="block text-xs text-muted">active of {row.total ?? "—"}</span></span>
          </Link></li>)}</ul>
        </section>
      </div>
    </div>
  );
}
