"use client";

import { CashPageHeader } from "@/components/cash/PageHeader";
import { Suspense, useState } from "react";
import { CaseView } from "@/components/cash/RecordDrawers";
import { AcknowledgeDrawer, TillBadge, TillView } from "@/components/cash/TillDrawers";
import { Button } from "@/components/ui/Button";
import { Amount, CaseBadge, DepositBadge, Empty, Panel, Segments, daysLabel, shortDate, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { Drawer } from "@/components/ui/Drawer";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { useCashInbox, type CaseRow, type CashMove } from "@/lib/api/cashControl";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { cn } from "@/lib/utils";
import { tillManagementEnabled } from "@/lib/features";

export default function CashApprovalsPage() {
  return <Suspense fallback={null}><Approvals /></Suspense>;
}

type Queue = "review" | "mine" | "tills" | "acks" | "deposits" | "counts";

/** The approval workspace: the queue on the left, the selected case beside it (a drawer on phones). Decisions happen in place. */
function Approvals() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const q = useCashInbox();
  const [queue, setQueue] = useState<Queue | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const wide = useMediaQuery("(min-width: 1024px)");
  const [ack, setAck] = useState<CashMove | null>(null);
  if (q.isError) return <LoadError error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  const queues = d ? ([
    d.can.review ? { value: "review" as const, label: "To review", count: d.review.length, tone: "warning" as const } : null,
    { value: "mine" as const, label: "Waiting for you", count: d.mine.length, tone: "warning" as const },
    tillManagementEnabled ? { value: "tills" as const, label: "Till closings", count: d.tills.length + d.my_tills.length, tone: "warning" as const } : null,
    tillManagementEnabled ? { value: "acks" as const, label: "Cash to acknowledge", count: d.acknowledgements.length, tone: "warning" as const } : null,
    d.can.confirm ? { value: "deposits" as const, label: "Deposits to confirm", count: d.deposits.length } : null,
    d.can.confirm && tillManagementEnabled ? { value: "counts" as const, label: "Cash counts to sign off", count: d.reconciliations.length } : null,
  ].filter(Boolean) as { value: Queue; label: string; count: number; tone?: "warning" }[]) : [];
  const active = queue ?? queues.find((x) => x.count > 0)?.value ?? queues[0]?.value ?? "mine";
  const cases: CaseRow[] = d ? (active === "review" ? d.review : active === "mine" ? d.mine : []) : [];
  const tills = d ? [...d.tills, ...d.my_tills] : [];
  const current = selected && (cases.some((c) => c.id === selected) || (active === "tills" && tills.some((t) => t.id === selected))) ? selected : null;

  const caseList = (
    <ul className="divide-y divide-border">{cases.map((c) => (
      <li key={c.id}>
        <button type="button" aria-current={current === c.id || undefined} onClick={() => setSelected(c.id)}
          className={cn("w-full px-4 py-3 text-left transition-colors hover:bg-surface", current === c.id && "bg-accent/5 shadow-[inset_3px_0_0_var(--accent)]")}>
          <span className="flex items-start justify-between gap-3">
            <span className="min-w-0"><span className="block truncate text-sm font-semibold">{c.cashier ?? "Unassigned"} · {c.branch ?? "No branch"}</span>
              <span className="block truncate text-xs text-muted">{c.reason_label} · expected {shortDate(c.expected_date)} · age {daysLabel(c.age_days).toLowerCase()}</span></span>
            <Amount value={c.outstanding} tone={c.overdue ? "overdue" : "held"} />
          </span>
          <span className="mt-1.5 flex items-center justify-between gap-2"><span className="line-clamp-1 text-xs text-muted">{c.explanation}</span><CaseBadge c={c} /></span>
        </button>
      </li>))}</ul>
  );

  return (
    <>
    <CashPageHeader title="Approvals" description="Retained cash and deposits waiting for a decision from you." />
    <div className="space-y-4">
      {!d ? <Skeleton className="h-9 w-80" /> : <Segments label="Queue" value={active} onChange={(v) => { setQueue(v); setSelected(null); }} items={queues} />}
      {!d ? <Skeleton className="h-64" /> : active === "acks" ? (
        <Panel title="Cash waiting for your acknowledgement" description="Confirm the cash you received, or record what you actually got" flush>
          {d.acknowledgements.length ? <ul className="divide-y divide-border border-t border-border">{d.acknowledgements.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <span className="min-w-0"><span className="block text-sm font-semibold">{m.kind_label} · {m.from ?? "—"} → {m.to ?? "—"}</span>
                <span className="block text-xs text-muted">{m.reference}{m.till ? ` · ${m.till}` : ""}{m.branch ? ` · ${m.branch}` : ""} · {shortDate(m.created_at)}{m.reason ? ` · ${m.reason}` : ""}</span></span>
              <span className="flex items-center gap-2"><Amount value={m.amount} /><Button size="sm" onClick={() => setAck(m)}>Acknowledge</Button></span>
            </li>))}</ul> : <div className="px-4 pb-4"><Empty>No cash is waiting for you.</Empty></div>}
        </Panel>
      ) : active === "tills" ? (!tills.length ? <Panel title="No till closings waiting"><Empty>Closings with a difference to review, or sent back to you, appear here.</Empty></Panel> : (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
          <section className="overflow-hidden rounded-xl border border-border bg-card" aria-label="Till closings"><ul className="divide-y divide-border">{tills.map((t) => (
            <li key={t.id}><button type="button" aria-current={current === t.id || undefined} onClick={() => setSelected(t.id)}
              className={cn("w-full px-4 py-3 text-left transition-colors hover:bg-surface", current === t.id && "bg-accent/5 shadow-[inset_3px_0_0_var(--accent)]")}>
              <span className="flex items-start justify-between gap-3"><span className="min-w-0"><span className="block truncate text-sm font-semibold">{t.till} · {t.cashier ?? "—"}</span>
                <span className="block truncate text-xs text-muted">{t.branch ?? "No branch"} · closed {shortDate(t.closed_at)}</span></span>
                <span className={cn("tabular-nums font-semibold", Number(t.variance) !== 0 && "text-(--error)")}>{money(t.variance)}</span></span>
              <span className="mt-1.5 flex items-center justify-between gap-2"><span className="line-clamp-1 text-xs text-muted">{t.variance_reason}</span><TillBadge status={t.status} review={t.review_status} variance={t.variance} /></span>
            </button></li>))}</ul></section>
          <section className="hidden min-w-0 rounded-xl border border-border bg-card p-4 sm:p-5 lg:block" aria-label="Selected till">
            {current ? <TillView key={current} id={current} onOpenDeposit={links.openDeposit} /> : <Empty>Choose a closing on the left to see the count, the expected cash and the explanation.</Empty>}
          </section>
        </div>
      )) : active === "deposits" ? (
        <Panel title="Deposits waiting for finance" description="Check each against the bank statement or slip, then confirm it into the books" flush>
          {d.deposits.length ? <ul className="divide-y divide-border border-t border-border">{d.deposits.map((x) => (
            <li key={x.id}><button type="button" onClick={() => links.openDeposit(x.id)} className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-surface">
              <span className="min-w-0"><span className="block truncate text-sm font-semibold">{x.bank_account ?? "—"} · {x.branch ?? "No branch"}</span><span className="block truncate text-xs text-muted">{x.reference} · {shortDate(x.deposit_date)} · {x.created_by ?? "—"}{x.bank_reference ? ` · ${x.bank_reference}` : ""}</span></span>
              <span className="flex shrink-0 flex-col items-end gap-1"><Amount value={x.amount} /><DepositBadge status={x.status} /></span></button></li>))}</ul>
            : <div className="px-4 pb-4"><Empty>No deposits are waiting for confirmation.</Empty></div>}
        </Panel>
      ) : active === "counts" ? (
        <Panel title="Cash counts to sign off" description="Sign off or return them on the Reconciliation page" flush>
          {d.reconciliations.length ? <ul className="divide-y divide-border border-t border-border">{d.reconciliations.map((r) => (
            <li key={r.id} className="flex items-center justify-between gap-3 px-4 py-3"><span className="min-w-0"><span className="block text-sm font-semibold">{r.branch ?? "All branches"} · {shortDate(r.as_of)}</span><span className="block text-xs text-muted">{r.reference} · counted by {r.prepared_by ?? "—"}</span></span>
              <span className={cn("tabular-nums text-sm font-semibold", Number(r.variance) !== 0 ? "text-(--error)" : "text-(--success)")}>{Number(r.variance) === 0 ? "Matches the books" : money(r.variance)}</span></li>))}</ul>
            : <div className="px-4 pb-4"><Empty>No cash counts are waiting.</Empty></div>}
        </Panel>
      ) : !cases.length ? (
        <Panel title={active === "review" ? "Nothing to review" : "Nothing waiting for you"}><Empty>{active === "review" ? "Retained cash you can decide on appears here." : "Rejected cases, clarification requests and drafts of yours appear here."}</Empty></Panel>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
          <section className="overflow-hidden rounded-xl border border-border bg-card" aria-label="Queue">{caseList}</section>
          <section className="hidden min-w-0 rounded-xl border border-border bg-card p-4 sm:p-5 lg:block" aria-label="Selected case">
            {current ? <CaseView key={current} id={current} onOpenDeposit={links.openDeposit} /> : <Empty>Choose a case on the left to see everything needed to decide.</Empty>}
          </section>
        </div>
      )}
      {current && !wide && (
        <Drawer open onClose={() => setSelected(null)} size="wide" title={active === "tills" ? "Till closing" : "Retained cash"}>
          <div className="p-4 sm:p-5">{active === "tills" ? <TillView id={current} onOpenDeposit={links.openDeposit} /> : <CaseView id={current} onOpenDeposit={links.openDeposit} />}</div></Drawer>
      )}
      <AcknowledgeDrawer move={ack} onClose={() => setAck(null)} />
    </div>
    </>
  );
}
