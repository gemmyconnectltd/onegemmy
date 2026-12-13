"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useState } from "react";
import { AlarmClock, AlertTriangle, ArrowDownToLine, ArrowUpFromLine, CheckCircle2, ClipboardCheck, FileText, Info, Landmark, ListChecks, Scale, Wallet } from "lucide-react";
import { buttonVariants } from "@/components/ui/Button";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { StatCard } from "@/components/ui/StatCard";
import { TableWrap } from "@/components/ui/Table";
import { Empty, Panel, PanelLink, StatusBadge, TAX_BASE, TaxPageHeader, rateLabel, shortDate, useTaxMoney, words, TAX_TABLE } from "@/components/tax/shared";
import { useTaxOverview } from "@/lib/api/taxManagement";
import { useAuth } from "@/lib/auth";
import { periodLabel, periodRange, type PeriodValue } from "@/lib/period";
import { cn } from "@/lib/utils";

const TaxTrendChart = dynamic(() => import("@/components/tax/TaxCharts"), { ssr: false, loading: () => <div className="h-full w-full animate-pulse rounded-lg bg-surface/60" aria-hidden /> });

const HEALTH_ICON = { ok: CheckCircle2, info: Info, warning: AlertTriangle, critical: AlertTriangle } as const;
const HEALTH_TONE = { ok: "text-(--success)", info: "text-muted", warning: "text-(--warning)", critical: "text-(--error)" } as const;

export default function TaxOverviewPage() {
  const money = useTaxMoney();
  const { hasPermission } = useAuth();
  const [period, setPeriod] = useState<PeriodValue>({ key: "month" });
  const range = periodRange(period);
  const q = useTaxOverview(range.from, range.to);
  const d = q.data;
  const k = d?.kpis;
  if (q.isError) return <LoadError title="Could not load the tax overview" error={q.error} onRetry={() => q.refetch()} />;
  const company = !!d && d.health.length > 0;

  return (
    <>
      <TaxPageHeader title="Tax Overview" description="Tax charged and claimable, what is owed, what is due next and whether the setup is complete.">
        <PeriodFilter value={period} onChange={setPeriod} label="Dates" clearable={false} />
      </TaxPageHeader>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <StatCard label="Tax charged (output)" icon={ArrowUpFromLine} loading={!k} value={k ? money(k.output_tax) : "—"} hint={periodLabel(period)} href={`${TAX_BASE}/ledger?direction=output`} />
        <StatCard label="Tax claimable (input)" icon={ArrowDownToLine} loading={!k} value={k ? money(k.input_tax) : "—"} hint={k && Number(k.non_recoverable) ? `${money(k.non_recoverable)} not claimable` : "Purchases and expenses"} href={`${TAX_BASE}/ledger?direction=input`} />
        <StatCard label="Net tax for the dates" icon={Scale} loading={!k} value={k ? money(k.net_tax) : "—"} hint={k ? `VAT net ${money(k.vat_net)}` : undefined} />
        {company ? <>
          <StatCard label="Outstanding liabilities" icon={Wallet} tone={Number(k?.outstanding ?? 0) > 0 ? "warning" : "default"} loading={!k} value={k ? money(k.outstanding ?? 0) : "—"} hint="All open obligations" href={`${TAX_BASE}/periods`} />
          <StatCard label="Overdue filings and payments" icon={AlarmClock} tone={k?.overdue ? "danger" : "default"} loading={!k} value={k ? String(k.overdue ?? 0) : "—"} hint={k?.next_due ? `Next: ${k.next_due.label}, ${shortDate(k.next_due.date)}` : "Nothing due soon"} href={`${TAX_BASE}/periods?status=overdue`} />
          <StatCard label="Paid this year" icon={Landmark} loading={!k} value={k ? money(k.paid_ytd ?? 0) : "—"} hint={d?.pending.payments ? `${d.pending.payments} payment${d.pending.payments === 1 ? "" : "s"} waiting for approval` : "Posted tax payments"} href={`${TAX_BASE}/payments`} />
        </> : <StatCard label="Taxable sales" icon={Landmark} loading={!k} value={k ? money(k.taxable_sales) : "—"} hint="Your branches" />}
      </div>

      {company && (
        <nav aria-label="Tax actions" className="flex flex-wrap gap-2">
          {hasPermission("tax_payments:create") && <Link className={buttonVariants({ variant: "outline" })} href={`${TAX_BASE}/payments?new=1`}><Wallet size={15} className="text-accent" aria-hidden />Record a tax payment</Link>}
          {hasPermission("tax_returns:create") && <Link className={buttonVariants({ variant: "outline" })} href={`${TAX_BASE}/periods`}><FileText size={15} className="text-accent" aria-hidden />Prepare a return</Link>}
          {hasPermission("tax_reconciliation:create") && <Link className={buttonVariants({ variant: "outline" })} href={`${TAX_BASE}/reconciliation`}><Scale size={15} className="text-accent" aria-hidden />Reconcile</Link>}
          {hasPermission("tax_rules:read") && <Link className={buttonVariants({ variant: "outline" })} href={`${TAX_BASE}/rules`}><ListChecks size={15} className="text-accent" aria-hidden />Review rules{d?.pending.rules ? ` (${d.pending.rules} waiting)` : ""}</Link>}
        </nav>
      )}

      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title="Tax charged and claimable" description="The last 12 months, from the tax ledger" className="xl:col-span-2">
          <div className="h-64">{d ? <TaxTrendChart data={d.trend.map((t) => ({ label: t.label, output: Number(t.output), input: Number(t.input) }))} /> : <Skeleton className="h-full" />}</div>
        </Panel>
        <Panel title="By tax" description="For the selected dates" flush>
          {!d ? <div className="p-4"><Skeleton className="h-32" /></div> : !d.by_type.length ? <Empty>No tax recorded for these dates.</Empty> : (
            <ul className="divide-y divide-border">{d.by_type.map((t) => (
              <li key={t.tax_type} className="flex items-center justify-between gap-3 px-4 py-2.5 md:px-5">
                <span className="min-w-0"><span className="block text-sm font-medium">{t.label}</span>
                  <span className="block text-xs text-muted">Charged {money(t.output)} · claimable {money(t.input)}</span></span>
                <span className="shrink-0 text-sm font-semibold tabular-nums">{money(t.net)}</span>
              </li>))}</ul>)}
        </Panel>
      </div>

      {company && (
        <>
          <Panel title="Obligations" description="Open periods with money owed or a filing due" icon={ClipboardCheck} flush
            action={hasPermission("tax_returns:read") ? <PanelLink href={`${TAX_BASE}/periods`}>All periods</PanelLink> : undefined}>
            {!d.obligations.length ? <Empty>No open obligations. Add your registrations in the <Link href={`${TAX_BASE}/profile`} className="font-semibold text-accent hover:underline">Tax Profile</Link>, or <Link href={`${TAX_BASE}/periods`} className="font-semibold text-accent hover:underline">add periods</Link>.</Empty> : (
              <TableWrap className={`rounded-none border-0 ${TAX_TABLE}`}>
                <table>
                  <thead><tr><th>Tax</th><th>Period</th><th>Filing due</th><th>Payment due</th><th className="text-right">Outstanding</th><th>Status</th></tr></thead>
                  <tbody>{d.obligations.map((o) => (
                    <tr key={o.id}><td>{o.tax_type_label}</td><td>{o.label}</td>
                      <td className={cn("whitespace-nowrap", o.filing_overdue && "text-(--error)")}>{shortDate(o.filing_due)}</td>
                      <td className={cn("whitespace-nowrap", o.overdue && "text-(--error)")}>{shortDate(o.payment_due)}</td>
                      <td className="text-right font-semibold tabular-nums">{money(o.outstanding)}</td><td><StatusBadge status={o.status} overdue={o.overdue || o.filing_overdue} /></td></tr>))}</tbody>
                </table>
              </TableWrap>)}
          </Panel>
          <Panel title="Setup health" description={(() => { const n = d.health.filter((h) => !h.ok).length; return n ? `${n} ${n === 1 ? "thing needs" : "things need"} attention` : "Everything is set up"; })()} flush
            action={<PanelLink href={`${TAX_BASE}/settings`}>Settings</PanelLink>}>
            <ul className="grid border-t border-border sm:grid-cols-2 xl:grid-cols-3">{[...d.health].sort((a, b) => Number(a.ok) - Number(b.ok)).map((h) => {
              const Icon = HEALTH_ICON[h.level];
              return (
                <li key={h.key} className="border-b border-border sm:border-r"><Link href={h.link} className="flex h-full items-start gap-3 px-4 py-2.5 hover:bg-surface md:px-5">
                  <Icon size={16} className={cn("mt-0.5 shrink-0", HEALTH_TONE[h.level])} aria-hidden />
                  <span className="min-w-0"><span className="block text-sm font-medium">{h.title}</span><span className="block text-xs text-muted">{h.detail}</span></span>
                </Link></li>);
            })}</ul>
          </Panel>
        </>
      )}

      <div className="grid items-start gap-4 xl:grid-cols-3">
        <Panel title="VAT by branch" description="Charged less claimable, for the selected dates" flush>
          {!d ? <div className="p-4"><Skeleton className="h-24" /></div> : !d.branches.length ? <Empty>No VAT for these dates.</Empty> : (
            <ul className="divide-y divide-border">{d.branches.map((b) => (
              <li key={b.branch_id ?? "none"} className="flex items-center justify-between gap-3 px-4 py-2.5 md:px-5">
                <span className="min-w-0 truncate text-sm font-medium">{b.name}</span><span className="shrink-0 text-sm font-semibold tabular-nums">{money(b.net)}</span>
              </li>))}</ul>)}
        </Panel>
        <Panel title="Recent tax transactions" description="The latest lines with tax, from the tax ledger" className="xl:col-span-2" flush
          action={<PanelLink href={`${TAX_BASE}/ledger`}>Tax ledger</PanelLink>}>
          {!d ? <div className="p-4"><Skeleton className="h-32" /></div> : !d.recent.length ? <Empty>No tax transactions yet.</Empty> : (
            <TableWrap className={`rounded-none border-0 ${TAX_TABLE}`}>
              <table>
                <thead><tr><th>Date</th><th>Source</th><th>Tax</th><th>Rate</th><th className="text-right">Taxable</th><th className="text-right">Tax</th></tr></thead>
                <tbody>{d.recent.map((e) => (
                  <tr key={e.id}><td className="whitespace-nowrap">{shortDate(e.transaction_date)}</td>
                    <td><span className="font-mono text-xs">{e.source_reference ?? e.journal_reference}</span> <span className="text-xs text-muted">{words(e.event_type)}</span></td>
                    <td>{e.tax_type_label} · {e.direction === "output" ? "charged" : "claimable"}</td><td>{rateLabel(e.tax_rate)}</td>
                    <td className="text-right tabular-nums">{money(e.taxable_amount)}</td><td className="text-right font-semibold tabular-nums">{money(e.tax_amount)}</td></tr>))}</tbody>
              </table>
            </TableWrap>)}
        </Panel>
      </div>

    </>
  );
}
