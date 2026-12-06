"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { AlarmClock, Banknote, ClipboardCheck, Landmark, Wallet } from "lucide-react";
import { DepositDrawer } from "@/components/cash/DepositDrawer";
import { ExplainDrawer } from "@/components/cash/ExplainDrawer";
import { Amount, CASH_BASE, CaseBadge, DepositBadge, Empty, Panel, shortDate, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { Button } from "@/components/ui/Button";
import { LoadError } from "@/components/ui/LoadState";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { StatCard } from "@/components/ui/StatCard";
import { TableWrap } from "@/components/ui/Table";
import { useCashDashboard, type Batch, type CaseRow } from "@/lib/api/cashControl";
import { periodRange, type PeriodValue } from "@/lib/period";

export default function UndepositedOverviewPage() {
  return <Suspense fallback={null}><Overview /></Suspense>;
}

function Overview() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const [period, setPeriod] = useState<PeriodValue>({ key: "last30" });
  const range = periodRange(period);
  const q = useCashDashboard(range.from, range.to);
  const [explain, setExplain] = useState<Batch | null>(null);
  const [deposit, setDeposit] = useState<string[] | null>(null);
  const d = q.data;
  const k = d?.kpis;
  if (q.isError) return <LoadError error={q.error} onRetry={() => q.refetch()} />;

  const caseList = (rows: CaseRow[] | undefined, empty: string) => !rows?.length ? <Empty>{empty}</Empty> : (
    <ul className="divide-y divide-border">{rows.map((c) => (
      <li key={c.id}><button type="button" onClick={() => links.openCase(c.id)} className="flex w-full items-center justify-between gap-3 py-2.5 text-left hover:bg-surface">
        <span className="min-w-0"><span className="block truncate text-sm font-medium">{c.cashier ?? "Unassigned"} · {c.branch ?? "No branch"}</span>
          <span className="block truncate text-xs text-muted">{c.reference} · {c.reason_label} · expected {shortDate(c.expected_date)}</span></span>
        <span className="flex shrink-0 flex-col items-end gap-1"><Amount value={c.outstanding} tone={c.overdue ? "overdue" : "held"} /><CaseBadge status={c.display_status} escalated={c.escalated} /></span>
      </button></li>))}</ul>
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <p className="text-xs text-muted">{d ? `Tracking till cash since ${shortDate(d.tracking_from)}. Figures come from the posted sales and deposits.` : " "}</p>
        <PeriodFilter value={period} onChange={setPeriod} label="Collected in" clearable={false} />
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <StatCard label="Physical cash collected" icon={Banknote} loading={!k} value={k ? money(k.collected) : "—"} hint={k ? `${k.collections} cash sales in the period` : undefined} href={`${CASH_BASE}/collections`} />
        <StatCard label="Currently undeposited" icon={Wallet} tone={k && Number(k.undeposited) > 0 ? "warning" : "default"} loading={!k} value={k ? money(k.undeposited) : "—"} hint={k ? `${k.batches_held} batch${k.batches_held === 1 ? "" : "es"} hold cash` : undefined} href={`${CASH_BASE}/collections?open=1`} />
        <StatCard label="Pending manager approval" icon={ClipboardCheck} tone={k && k.pending_count ? "warning" : "default"} loading={!k} value={k ? money(k.pending_approval) : "—"} hint={k ? `${k.pending_count} case${k.pending_count === 1 ? "" : "s"}` : undefined} href={`${CASH_BASE}/approvals`} />
        <StatCard label="Overdue retained cash" icon={AlarmClock} tone={k && k.overdue_count ? "danger" : "default"} loading={!k} value={k ? money(k.overdue) : "—"} hint={k ? `${k.overdue_count} past the expected date` : undefined} href={`${CASH_BASE}/reports?status=overdue`} />
        <StatCard label="Deposits today" icon={Landmark} loading={!k} value={k ? money(k.deposits_today) : "—"} hint={k ? `${k.deposits_today_count} confirmed` : undefined} href={`${CASH_BASE}/deposits`} />
      </div>

      {d && d.unexplained.length > 0 && (
        <Panel title={`Cash held without an explanation (${k?.unexplained_count})`} className="border-(--warning)/50">
          <ul className="divide-y divide-border">{d.unexplained.map((b) => (
            <li key={b.key} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
              <span className="min-w-0"><span className="block text-sm font-medium">{b.cashier ?? "Unassigned"} · {b.branch ?? "No branch"}</span>
                <span className="block text-xs text-muted">Collected {shortDate(b.business_date)} · {b.age_days} day{b.age_days === 1 ? "" : "s"} ago</span></span>
              <span className="flex items-center gap-2"><Amount value={b.outstanding} tone="held" />
                {d.can.deposit && <><Button size="sm" variant="secondary" onClick={() => setExplain(b)}>Explain</Button><Button size="sm" onClick={() => setDeposit([b.key])}>Deposit</Button></>}</span>
            </li>))}</ul>
        </Panel>
      )}

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Cash by branch">
          {!d?.by_branch.length ? <Empty>No cash collected yet.</Empty> : (
            <TableWrap><table><thead><tr><th>Branch</th><th className="text-right">Collected</th><th className="text-right">Deposited</th><th className="text-right">Undeposited now</th></tr></thead>
              <tbody>{d.by_branch.map((r) => <tr key={r.id ?? "none"}><td>{r.name}</td><td className="text-right tabular-nums">{money(r.collected)}</td><td className="text-right tabular-nums">{money(r.banked)}</td><td className="text-right"><Amount value={r.outstanding} tone="held" /></td></tr>)}</tbody></table></TableWrap>)}
        </Panel>
        <Panel title="Cash by cashier">
          {!d?.by_cashier.length ? <Empty>No cash collected yet.</Empty> : (
            <TableWrap><table><thead><tr><th>Cashier</th><th className="text-right">Collected</th><th className="text-right">Deposited</th><th className="text-right">Undeposited now</th></tr></thead>
              <tbody>{d.by_cashier.map((r) => <tr key={r.id ?? "none"}><td>{r.name}</td><td className="text-right tabular-nums">{money(r.collected)}</td><td className="text-right tabular-nums">{money(r.banked)}</td><td className="text-right"><Amount value={r.outstanding} tone="held" /></td></tr>)}</tbody></table></TableWrap>)}
        </Panel>
        <Panel title="Pending retention approvals" action={<Link href={`${CASH_BASE}/approvals`} className="text-xs font-semibold text-accent hover:underline">Open inbox</Link>}>{caseList(d?.pending, "Nothing is waiting for review.")}</Panel>
        <Panel title="Overdue retention cases">{caseList(d?.overdue, "No retained cash is past its expected deposit date.")}</Panel>
        <Panel title="Upcoming expected deposits">{caseList(d?.upcoming, "No retained cash is due to be deposited.")}</Panel>
        <Panel title="Recent deposits" action={<Link href={`${CASH_BASE}/deposits`} className="text-xs font-semibold text-accent hover:underline">All deposits</Link>}>
          {!d?.recent_deposits.length ? <Empty>No deposits recorded yet.</Empty> : (
            <ul className="divide-y divide-border">{d.recent_deposits.map((r) => (
              <li key={r.id}><button type="button" onClick={() => links.openDeposit(r.id)} className="flex w-full items-center justify-between gap-3 py-2.5 text-left hover:bg-surface">
                <span className="min-w-0"><span className="block text-sm font-medium">{r.bank_account ?? "—"}</span><span className="block text-xs text-muted">{r.reference} · {shortDate(r.deposit_date)} · {r.branch ?? "No branch"}</span></span>
                <span className="flex shrink-0 flex-col items-end gap-1"><span className="tabular-nums font-semibold">{money(r.amount)}</span><DepositBadge status={r.status} /></span></button></li>))}</ul>)}
        </Panel>
      </div>

      <Panel title="Recent collection batches" action={<Link href={`${CASH_BASE}/collections`} className="text-xs font-semibold text-accent hover:underline">Cash collections</Link>}>
        {!d?.recent_batches.length ? <Empty>No cash collected in this period.</Empty> : (
          <TableWrap><table><thead><tr><th>Business day</th><th>Branch</th><th>Cashier</th><th className="text-right">Collected</th><th className="text-right">Deposited</th><th className="text-right">Held</th><th>Status</th></tr></thead>
            <tbody>{d.recent_batches.map((b) => (
              <tr key={b.key}><td>{shortDate(b.business_date)}</td><td>{b.branch ?? "—"}</td><td>{b.cashier ?? "—"}</td><td className="text-right tabular-nums">{money(b.collected)}</td>
                <td className="text-right tabular-nums">{money(b.banked)}</td><td className="text-right"><Amount value={b.outstanding} tone="held" /></td>
                <td>{b.case ? <button type="button" onClick={() => links.openCase(b.case!.id)}><CaseBadge status={b.case.display_status} escalated={b.case.escalated} /></button>
                  : Number(b.outstanding) <= 0 ? <span className="text-xs text-(--success)">All deposited</span> : b.needs_explanation ? <span className="text-xs text-(--warning)">Needs explanation</span> : <span className="text-xs text-muted">Today&apos;s cash</span>}</td></tr>))}</tbody></table></TableWrap>)}
      </Panel>

      <ExplainDrawer batch={explain} onClose={() => setExplain(null)} onDone={(c) => links.openCase(c.id)} />
      <DepositDrawer open={deposit !== null} onClose={() => setDeposit(null)} initialBatches={deposit ?? []} onDone={(dep) => links.openDeposit(dep.id)} />
    </div>
  );
}
