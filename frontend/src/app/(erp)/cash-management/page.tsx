"use client";

import { Suspense, useState } from "react";
import { Activity as ActivityIcon, AlarmClock, AlertTriangle, Archive, ArrowDownToLine, Banknote, ClipboardCheck, Landmark, Scale, ShieldCheck, Undo2, Wallet } from "lucide-react";
import { CashPageHeader } from "@/components/cash/PageHeader";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { CASH_MODULE_NAME } from "@/lib/navigation";
import { DepositDrawer } from "@/components/cash/DepositDrawer";
import { ExplainDrawer } from "@/components/cash/ExplainDrawer";
import { Amount, CASH_BASE, CaseBadge, DepositedBar, Empty, Panel, PanelLink, Segments, agoLabel, dateTime, plural, shortDate, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { Button } from "@/components/ui/Button";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { StatCard } from "@/components/ui/StatCard";
import { useCashCases, useCashDashboard, usePendingSummary, useTillOverview, type Activity, type Batch, type CaseRow } from "@/lib/api/cashControl";
import { periodLabel, periodRange, type PeriodValue } from "@/lib/period";
import { cn } from "@/lib/utils";
import { tillManagementEnabled } from "@/lib/features";

export default function CashOverviewPage() {
  return <Suspense fallback={null}><Overview /></Suspense>;
}

const ACTIVITY_ICON = { collection: Banknote, deposit: ArrowDownToLine, decision: ShieldCheck, reconciliation: Scale, reversal: Undo2 } as const;

function Overview() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const [period, setPeriod] = useState<PeriodValue>({ key: "last30" });
  const range = periodRange(period);
  const q = useCashDashboard(range.from, range.to);
  const pending = usePendingSummary().pending;
  const cases = useCashCases({ status: "open" }, 1, 1);
  const openCases = cases.data?.summary?.counts?.open ?? 0;
  const tills = useTillOverview(tillManagementEnabled);  // the same figure as the Approvals badge, refreshed by every change
  const [monitor, setMonitor] = useState<"pending" | "upcoming" | "overdue">("pending");
  const [explain, setExplain] = useState<Batch | null>(null);
  const [deposit, setDeposit] = useState<string[] | null>(null);
  const d = q.data;
  const k = d?.kpis;
  if (q.isError) return <LoadError title="Could not load the overview" error={q.error} onRetry={() => q.refetch()} />;

  const caseRows = (rows: CaseRow[] | undefined, empty: string) => !rows?.length ? <Empty>{empty}</Empty> : (
    <ul className="-mx-4 divide-y divide-border">{rows.map((c) => (
      <li key={c.id}><button type="button" onClick={() => links.openCase(c.id)} className="flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left hover:bg-surface">
        <span className="min-w-0"><span className="block truncate text-sm font-medium">{c.cashier ?? "Unassigned"} · {c.branch ?? "No branch"}</span>
          <span className="block truncate text-xs text-muted">{c.reason_label} · expected {shortDate(c.expected_date)}{c.next_action ? ` · ${c.next_action}` : ""}</span></span>
        <span className="flex shrink-0 flex-col items-end gap-1"><Amount value={c.outstanding} tone={c.overdue ? "overdue" : "held"} /><CaseBadge c={c} /></span>
      </button></li>))}</ul>
  );
  const activityRow = (a: Activity, i: number) => {
    const Icon = ACTIVITY_ICON[a.kind];
    const open = a.ref ? () => (a.kind === "deposit" || a.kind === "reversal" ? links.openDeposit(a.ref) : a.kind === "decision" ? links.openCase(a.ref) : undefined) : undefined;
    const body = (
      <>
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-surface text-muted"><Icon size={15} aria-hidden /></span>
        <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{a.title}</span><span className="block truncate text-xs text-muted">{a.who ?? "—"}{a.branch ? ` · ${a.branch}` : ""} · {dateTime(a.at)}{a.detail ? ` · ${a.detail}` : ""}</span></span>
        <span className={cn("shrink-0 tabular-nums text-sm font-semibold", a.kind === "reconciliation" && Number(a.amount) !== 0 && "text-(--error)")}>
          {a.kind === "reconciliation" ? (Number(a.amount) === 0 ? "Matched" : money(a.amount)) : money(a.amount)}</span>
      </>
    );
    return <li key={`${a.kind}-${i}`}>{open ? <button type="button" onClick={open} className="flex w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-surface">{body}</button> : <div className="flex items-center gap-3 px-4 py-2.5">{body}</div>}</li>;
  };

  const collected = Number(k?.collected ?? 0);
  const banked = Number(k?.banked ?? 0);
  return (
    <>
      <CashPageHeader title={`${CASH_MODULE_NAME} Overview`} description={d ? `Till cash from the sale until it is deposited · tracking since ${shortDate(d.tracking_from)}` : "Till cash from the sale until it is deposited."}>
        <PeriodFilter value={range.from && range.to ? { key: "custom", from: range.from, to: range.to } : period} onChange={setPeriod} label="Dates" clearable={false} />
      </CashPageHeader>

      {/* Figures: the same six-card row as the Inventory Overview */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <StatCard label="Undeposited cash" icon={Wallet} tone={Number(k?.undeposited ?? 0) > 0 ? "warning" : "default"} loading={!k} value={k ? money(k.undeposited) : "—"}
          hint={k ? (Number(k.undeposited) > 0 ? `In ${plural(k.batches_held, "batch", "batches")} · now` : "Everything is deposited") : undefined} href={`${CASH_BASE}/collections?open=1`} />
        <StatCard label="Cash collected" icon={Banknote} loading={!k} value={k ? money(k.collected) : "—"} hint={k ? `${plural(k.collections, "cash sale")} · ${periodLabel(period)}` : undefined} href={`${CASH_BASE}/collections`} />
        <StatCard label="Total deposited" icon={Landmark} loading={!k} value={k ? money(k.banked) : "—"} hint={k ? `${money(k.deposits_today)} today` : undefined} href={`${CASH_BASE}/deposits`} />
        <StatCard label="Pending approval" icon={ClipboardCheck} tone={pending?.count ? "warning" : "default"} loading={!pending} value={pending ? money(pending.amount) : "—"} hint={pending ? plural(pending.count, "case") : undefined} href={`${CASH_BASE}/undeposited?status=review:pending_review`} />
        <StatCard label="Retained cash" icon={Archive} loading={!cases.data} value={cases.data ? plural(openCases, "open case") : "—"} hint={k && Number(k.unexplained) > 0 ? `${money(k.unexplained)} not explained` : "Kept in the till with a reason"} href={`${CASH_BASE}/undeposited`} />
        <StatCard label="Overdue cash" icon={AlarmClock} tone={k?.overdue_count ? "danger" : "default"} loading={!k} value={k ? money(k.overdue) : "—"} hint={k ? `${plural(k.overdue_count, "case")} past the expected date` : undefined} href={`${CASH_BASE}/undeposited?status=overdue`} />
      </div>

      {d && d.unexplained.length > 0 && (
        <section className="rounded-xl border border-(--warning)/40 bg-(--warning)/5" aria-label="Cash held without an explanation">
          <header className="flex flex-wrap items-center gap-2 px-4 pt-3 pb-2"><AlertTriangle size={16} className="text-(--warning)" aria-hidden />
            <h2 className="text-sm font-semibold">{money(k?.unexplained)} held without an explanation</h2><span className="text-xs text-muted">· {plural(k?.unexplained_count ?? 0, "batch", "batches")} from earlier days</span></header>
          <ul className="divide-y divide-(--warning)/20">{d.unexplained.map((b) => (
            <li key={b.key} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
              <span className="min-w-0"><span className="block text-sm font-medium">{b.cashier ?? "Unassigned"} · {b.branch ?? "No branch"}</span><span className="block text-xs text-muted">Collected {shortDate(b.business_date)} · {agoLabel(b.age_days)}</span></span>
              <span className="flex items-center gap-2"><Amount value={b.unexplained} tone="held" />
                {d.can.deposit && <><Button size="sm" variant="secondary" onClick={() => setExplain(b)}>Explain</Button><Button size="sm" onClick={() => setDeposit([b.key])}>Deposit</Button></>}</span>
            </li>))}</ul>
        </section>
      )}

      {/* What needs doing on the left; where the money stands on the right */}
      <div className="grid items-start gap-4 lg:grid-cols-3">
        <div className="min-w-0 space-y-4 lg:col-span-2">
        <Panel title="Retention monitoring" icon={ShieldCheck} description="Cash still held, and what it is waiting for" action={<PanelLink href={`${CASH_BASE}/undeposited`}>Retained cash</PanelLink>}>
          <Segments label="Monitoring" value={monitor} onChange={setMonitor} items={[
            { value: "pending", label: "Pending review", count: d?.pending.length, tone: "warning" },
            { value: "upcoming", label: "Upcoming", count: d?.upcoming.length },
            { value: "overdue", label: "Overdue", count: d?.overdue.length, tone: "error" },
          ]} />
          <div className="mt-2">{!d ? <Skeleton className="h-32" /> : monitor === "pending" ? caseRows(d.pending, "Nothing is waiting for review.")
            : monitor === "upcoming" ? caseRows(d.upcoming, "No retained cash is due to be deposited.") : caseRows(d.overdue, "No retained cash is past its expected deposit date.")}</div>
        </Panel>
        <Panel title="Recent activity" icon={ActivityIcon} description="Collections, deposits, review decisions and cash counts" flush>
          {!d ? <div className="px-4 pb-4"><Skeleton className="h-40" /></div> : !d.activity.length ? <div className="px-4 pb-4"><Empty>Nothing has happened yet.</Empty></div>
            : <ul className="divide-y divide-border border-t border-border">{d.activity.slice(0, 8).map(activityRow)}</ul>}
        </Panel>
        </div>
        <div className="min-w-0 space-y-4">
        <Panel title="Deposit progress" icon={Wallet} description={`${periodLabel(period)} · held is what is undeposited now`}
          action={d?.can.deposit && Number(k?.undeposited ?? 0) > 0 ? <Button size="sm" onClick={() => setDeposit([])}><ArrowDownToLine aria-hidden />Deposit cash</Button> : undefined}>
          {!k || !d ? <Skeleton className="h-40" /> : <div className="space-y-5">
            <div>
              <dl className="mb-3 grid grid-cols-3 gap-2 text-xs">
                <div><dt className="text-muted">Collected</dt><dd className="font-semibold tabular-nums text-foreground">{money(collected)}</dd></div>
                <div><dt className="text-muted">Deposited</dt><dd className="font-semibold tabular-nums text-(--success)">{money(banked)}</dd></div>
                <div><dt className="text-muted">Held now</dt><dd><Amount value={k.undeposited} tone="held" /></dd></div>
              </dl>
              <DepositedBar collected={collected} deposited={banked} held={collected - banked} />
            </div>
            <div className="border-t border-border pt-4">
              <div className="mb-3 flex items-center justify-between gap-2"><h3 className="text-xs font-semibold uppercase tracking-wider text-muted">By branch</h3><PanelLink href={`${CASH_BASE}/reports`}>Reports</PanelLink></div>
              {!d.by_branch.length ? <Empty>No cash collected yet.</Empty> : (
                <ul className="space-y-4">{d.by_branch.map((r) => {
                  const c = Number(r.collected), b = Number(r.banked);
                  return (
                    <li key={r.id ?? "none"}>
                      <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2"><span className="truncate text-sm font-semibold">{r.name}</span>
                        <span className="text-xs"><span className="text-muted">Held</span> <Amount value={r.outstanding} tone="held" /></span></div>
                      <DepositedBar collected={c} deposited={b} held={c - b} compact />
                      <p className="mt-1 text-xs text-muted tabular-nums">{money(b)} of {money(c)} deposited</p>
                    </li>
                  );
                })}</ul>)}
            </div>
          </div>}
        </Panel>
        {tillManagementEnabled && <Panel title="Active tills" icon={Banknote} description={tills.data ? `${money(tills.data.kpis.cash_in_tills)} expected in ${plural(tills.data.kpis.open_tills, "open till")}` : undefined}
          action={<PanelLink href={`${CASH_BASE}/tills`}>Till Management</PanelLink>} flush>
          {!tills.data ? <div className="px-4 pb-4"><Skeleton className="h-40" /></div> : !tills.data.open.length ? <div className="px-4 pb-4"><Empty>No till is open right now.</Empty></div> : (
            <ul className="divide-y divide-border border-t border-border">{tills.data.open.slice(0, 8).map((t) => (
              <li key={t.id}><button type="button" onClick={() => links.openTill(t.id)} className="flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left hover:bg-surface">
                <span className="min-w-0"><span className="block truncate text-sm font-medium">{t.till} · {t.cashier ?? "—"}</span><span className="block truncate text-xs text-muted">{t.branch ?? "No branch"} · opened {dateTime(t.opened_at)}</span></span>
                <span className="flex shrink-0 flex-col items-end"><Amount value={t.expected} /><span className="text-[11px] text-muted tabular-nums">{money(t.figures.cash_sales)} sales</span></span></button></li>))}</ul>)}
          {!!tills.data && (tills.data.kpis.pending_closures > 0 || tills.data.kpis.pending_handovers > 0) && <p className="border-t border-border px-4 py-2.5 text-xs text-(--warning)">
            {tills.data.kpis.pending_closures ? `${plural(tills.data.kpis.pending_closures, "closing")} to review` : ""}{tills.data.kpis.pending_closures && tills.data.kpis.pending_handovers ? " · " : ""}
            {tills.data.kpis.pending_handovers ? `${plural(tills.data.kpis.pending_handovers, "cash movement")} waiting for acknowledgement` : ""}</p>}
        </Panel>}
        </div>
      </div>

      <ExplainDrawer batch={explain} onClose={() => setExplain(null)} onDone={(c) => links.openCase(c.id)} />
      <DepositDrawer open={deposit !== null} onClose={() => setDeposit(null)} initialBatches={deposit ?? []} onDone={(dep) => links.openDeposit(dep.id)} />
    </>
  );
}
