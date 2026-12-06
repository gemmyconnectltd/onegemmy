"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { AlarmClock, AlertTriangle, ArrowDownToLine, Banknote, ClipboardCheck, Landmark, Scale, ShieldCheck, Undo2, Wallet } from "lucide-react";
import { DepositDrawer } from "@/components/cash/DepositDrawer";
import { ExplainDrawer } from "@/components/cash/ExplainDrawer";
import { Amount, CASH_BASE, CaseBadge, DepositedBar, Empty, Panel, PanelLink, Segments, agoLabel, dateTime, plural, shortDate, useCashMoney, useRecordLinks, PeriodField } from "@/components/cash/shared";
import { Button } from "@/components/ui/Button";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { StatCard } from "@/components/ui/StatCard";
import { useCashDashboard, usePendingSummary, useTillOverview, type Activity, type Batch, type CaseRow } from "@/lib/api/cashControl";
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
  const tills = useTillOverview(tillManagementEnabled);  // the same figure as the Approvals badge, refreshed by every change
  const [monitor, setMonitor] = useState<"pending" | "upcoming" | "overdue">("pending");
  const [explain, setExplain] = useState<Batch | null>(null);
  const [deposit, setDeposit] = useState<string[] | null>(null);
  const d = q.data;
  const k = d?.kpis;
  if (q.isError) return <LoadError error={q.error} onRetry={() => q.refetch()} />;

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
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-muted">{d ? <>Tracking till cash since {shortDate(d.tracking_from)} · figures come from posted sales and deposits</> : " "}</p>
        <PeriodField label="Period" value={period} onChange={setPeriod} clearable={false} align="end" className="w-full sm:w-auto" />
      </div>

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <section className="flex min-w-0 flex-col justify-between gap-4 rounded-xl border border-border bg-card p-5" aria-label="Undeposited cash">
          {!k ? <Skeleton className="h-28" /> : <>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="flex items-center gap-1.5 text-xs font-medium text-muted"><Wallet size={14} aria-hidden />Undeposited cash now</p>
                <Link href={`${CASH_BASE}/collections?open=1`} className={cn("mt-1 block text-3xl font-extrabold tracking-tight tabular-nums hover:underline", Number(k.undeposited) > 0 ? "text-(--warning)" : "text-(--success)")}>{money(k.undeposited)}</Link>
                <p className="mt-1 text-xs text-muted">{Number(k.undeposited) > 0 ? `Held in ${plural(k.batches_held, "collection batch", "collection batches")}` : "Every franc collected has been deposited"}</p>
              </div>
              {d?.can.deposit && Number(k.undeposited) > 0 && <Button onClick={() => setDeposit([])}><ArrowDownToLine aria-hidden />Deposit cash</Button>}
            </div>
            <div>
              <div className="mb-2 flex flex-wrap justify-between gap-2 text-xs"><span className="text-muted">{periodLabel(period)}</span>
                <span><span className="text-muted">Collected</span> <span className="font-semibold tabular-nums">{money(collected)}</span> · <span className="text-muted">Deposited</span> <span className="font-semibold tabular-nums">{money(banked)}</span></span></div>
              <DepositedBar collected={collected} deposited={banked} held={collected - banked} />
            </div>
          </>}
        </section>
        <div className="grid grid-cols-2 gap-3">
          <StatCard label="Cash collected" icon={Banknote} loading={!k} value={k ? money(k.collected) : "—"} hint={k ? `${plural(k.collections, "cash sale")} · ${periodLabel(period)}` : undefined} href={`${CASH_BASE}/collections`} />
          <StatCard label="Pending approval" icon={ClipboardCheck} tone={pending?.count ? "warning" : "default"} loading={!pending} value={pending ? money(pending.amount) : "—"} hint={pending ? plural(pending.count, "case") : undefined} href={`${CASH_BASE}/undeposited?status=review:pending_review`} />
          <StatCard label="Overdue retained cash" icon={AlarmClock} tone={k?.overdue_count ? "danger" : "default"} loading={!k} value={k ? money(k.overdue) : "—"} hint={k ? `${plural(k.overdue_count, "case")} past the expected date` : undefined} href={`${CASH_BASE}/undeposited?status=overdue`} />
          <StatCard label="Deposits today" icon={Landmark} loading={!k} value={k ? money(k.deposits_today) : "—"} hint={k ? `${k.deposits_today_count} confirmed` : undefined} href={`${CASH_BASE}/deposits`} />
        </div>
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

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Branch accountability" description={`Collected and deposited in ${periodLabel(period).toLowerCase()}; held is what is undeposited now`} action={<PanelLink href={`${CASH_BASE}/reports`}>Reports</PanelLink>}>
          {!d ? <Skeleton className="h-32" /> : !d.by_branch.length ? <Empty>No cash collected yet.</Empty> : (
            <ul className="space-y-4">{d.by_branch.map((r) => {
              const c = Number(r.collected), b = Number(r.banked);
              return (
                <li key={r.id ?? "none"}>
                  <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2"><span className="text-sm font-semibold">{r.name}</span>
                    <span className="text-xs"><span className="text-muted">Held</span> <Amount value={r.outstanding} tone="held" /></span></div>
                  <DepositedBar collected={c} deposited={b} held={c - b} compact />
                  <p className="mt-1 text-xs text-muted tabular-nums">{money(b)} of {money(c)} deposited</p>
                </li>
              );
            })}</ul>)}
        </Panel>

        <Panel title="Retention monitoring" description="Cash still held, and what it is waiting for" action={<PanelLink href={`${CASH_BASE}/undeposited`}>Retained cash</PanelLink>}>
          <Segments label="Monitoring" value={monitor} onChange={setMonitor} items={[
            { value: "pending", label: "Pending review", count: d?.pending.length, tone: "warning" },
            { value: "upcoming", label: "Upcoming", count: d?.upcoming.length },
            { value: "overdue", label: "Overdue", count: d?.overdue.length, tone: "error" },
          ]} />
          <div className="mt-2">{!d ? <Skeleton className="h-32" /> : monitor === "pending" ? caseRows(d.pending, "Nothing is waiting for review.")
            : monitor === "upcoming" ? caseRows(d.upcoming, "No retained cash is due to be deposited.") : caseRows(d.overdue, "No retained cash is past its expected deposit date.")}</div>
        </Panel>
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Panel title="Recent activity" description="Collections, deposits, review decisions and cash counts" flush>
          {!d ? <div className="px-4 pb-4"><Skeleton className="h-40" /></div> : !d.activity.length ? <div className="px-4 pb-4"><Empty>Nothing has happened yet.</Empty></div>
            : <ul className="divide-y divide-border border-t border-border">{d.activity.map(activityRow)}</ul>}
        </Panel>
        {tillManagementEnabled && <Panel title="Active tills" description={tills.data ? `${money(tills.data.kpis.cash_in_tills)} expected in ${plural(tills.data.kpis.open_tills, "open till")}` : undefined}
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

      <ExplainDrawer batch={explain} onClose={() => setExplain(null)} onDone={(c) => links.openCase(c.id)} />
      <DepositDrawer open={deposit !== null} onClose={() => setDeposit(null)} initialBatches={deposit ?? []} onDone={(dep) => links.openDeposit(dep.id)} />
    </div>
  );
}
