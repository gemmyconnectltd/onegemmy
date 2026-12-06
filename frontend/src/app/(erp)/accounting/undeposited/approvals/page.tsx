"use client";

import { Suspense } from "react";
import { Amount, CaseBadge, DepositBadge, Empty, Panel, shortDate, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { LoadError } from "@/components/ui/LoadState";
import { useCashInbox, type CaseRow } from "@/lib/api/cashControl";

export default function CashApprovalsPage() {
  return <Suspense fallback={null}><Approvals /></Suspense>;
}

function Approvals() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const q = useCashInbox();
  if (q.isError) return <LoadError error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  const cases = (rows: CaseRow[]) => (
    <ul className="divide-y divide-border">{rows.map((c) => (
      <li key={c.id}><button type="button" onClick={() => links.openCase(c.id)} className="grid w-full gap-2 py-3 text-left hover:bg-surface sm:grid-cols-[1fr_auto]">
        <span className="min-w-0">
          <span className="block text-sm font-semibold">{c.cashier ?? "Unassigned"} · {c.branch ?? "No branch"} <span className="font-mono text-xs font-normal text-muted">{c.reference}</span></span>
          <span className="block text-xs text-muted">{c.reason_label} · expected {shortDate(c.expected_date)} · held {c.age_days} day{c.age_days === 1 ? "" : "s"}</span>
          <span className="mt-1 line-clamp-2 block text-sm">{c.explanation}</span>
        </span>
        <span className="flex items-center gap-2 sm:flex-col sm:items-end"><Amount value={c.outstanding} tone={c.overdue ? "overdue" : "held"} /><CaseBadge status={c.display_status} escalated={c.escalated} /></span>
      </button></li>))}</ul>
  );
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      {(!d || d.can.review) && <Panel title={`Retained cash to review${d ? ` (${d.review.length})` : ""}`}>{!d ? <Empty>Loading…</Empty> : d.review.length ? cases(d.review) : <Empty>Nothing is waiting for your review.</Empty>}</Panel>}
      <Panel title={`Waiting for you${d ? ` (${d.mine.length})` : ""}`}>{!d ? <Empty>Loading…</Empty> : d.mine.length ? cases(d.mine) : <Empty>No rejected cases, clarifications or drafts of yours.</Empty>}</Panel>
      {d?.can.confirm && <Panel title={`Deposits to confirm (${d.deposits.length})`}>
        {d.deposits.length ? <ul className="divide-y divide-border">{d.deposits.map((x) => (
          <li key={x.id}><button type="button" onClick={() => links.openDeposit(x.id)} className="flex w-full items-center justify-between gap-3 py-2.5 text-left hover:bg-surface">
            <span><span className="block text-sm font-medium">{x.bank_account ?? "—"} · {x.branch ?? "No branch"}</span><span className="block text-xs text-muted">{x.reference} · {shortDate(x.deposit_date)} · {x.created_by ?? "—"}{x.bank_reference ? ` · ${x.bank_reference}` : ""}</span></span>
            <span className="flex flex-col items-end gap-1"><span className="tabular-nums font-semibold">{money(x.amount)}</span><DepositBadge status={x.status} /></span></button></li>))}</ul>
          : <Empty>No deposits are waiting for confirmation.</Empty>}
      </Panel>}
      {d?.can.confirm && <Panel title={`Cash counts to sign off (${d.reconciliations.length})`}>
        {d.reconciliations.length ? <ul className="divide-y divide-border">{d.reconciliations.map((r) => (
          <li key={r.id} className="flex items-center justify-between gap-3 py-2.5"><span><span className="block text-sm font-medium">{r.branch ?? "All branches"} · {shortDate(r.as_of)}</span><span className="block text-xs text-muted">{r.reference} · counted by {r.prepared_by ?? "—"}</span></span>
            <span className={`tabular-nums font-semibold ${Number(r.variance) !== 0 ? "text-(--error)" : "text-(--success)"}`}>{Number(r.variance) === 0 ? "No difference" : money(r.variance)}</span></li>))}</ul>
          : <Empty>No cash counts are waiting.</Empty>}
      </Panel>}
    </div>
  );
}
