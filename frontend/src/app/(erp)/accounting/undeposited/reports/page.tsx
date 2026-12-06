"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Amount, CaseBadge, DepositBadge, Empty, Panel, caseLabel, dateTime, shortDate, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { Field, Select } from "@/components/ui/Form";
import { LoadError } from "@/components/ui/LoadState";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { TableWrap } from "@/components/ui/Table";
import { useCashOptions, useCashReport, type CaseDisplay, type DepositRow, type Filters, type Reconciliation, type ReportKind } from "@/lib/api/cashControl";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";

const KINDS: { kind: ReportKind; label: string }[] = [
  { kind: "aging", label: "Reason & aging" }, { kind: "deposits", label: "Deposit history" }, { kind: "approvals", label: "Retention approvals" },
  { kind: "branches", label: "Branch accountability" }, { kind: "cashiers", label: "Cashier accountability" }, { kind: "reconciliations", label: "Reconciliation variances" },
];
const STATUSES: CaseDisplay[] = ["pending_review", "clarification", "rejected", "approved", "partially_deposited", "overdue", "closed", "draft"];

interface AgingRow { batch: string; case: string | null; case_id: string | null; business_date: string; branch: string | null; cashier: string | null; collected: string; banked: string;
  outstanding: string; reason: string; explanation: string | null; expected_date: string | null; age_days: number; band: string; status: CaseDisplay | "unexplained" | "held"; overdue: boolean;
  last_action: { kind: string; by: string | null; at: string } | null }
interface Aging { rows: AgingRow[]; bands: { band: string; outstanding: string }[]; reasons: { reason: string; outstanding: string }[]; total: string; overdue: string }
interface Accountability { rows: { id: string | null; name: string; collected: string; banked: string; outstanding: string; overdue: string; batches: number; unexplained: number; last_count?: string; last_variance?: string }[] }
interface Approvals { rows: { case: string; case_id: string; decision: string; by: string; comment: string | null; at: string }[] }

export default function CashReportsPage() {
  return <Suspense fallback={null}><Reports /></Suspense>;
}

function Reports() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const params = useSearchParams();
  const options = useCashOptions();
  const [kind, setKind] = useState<ReportKind>("aging");
  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const [branch, setBranch] = useState("");
  const [cashier, setCashier] = useState("");
  const [reason, setReason] = useState("");
  const [status, setStatus] = useState(params.get("status") ?? "");
  const [band, setBand] = useState("");
  const range = periodRange(period);
  const filters: Filters = { start: range.from, end: range.to, branch_id: branch || undefined, cashier_id: cashier || undefined,
    ...(kind === "aging" ? { reason: reason || undefined, status: status || undefined, band: band || undefined } : {}) };
  const q = useCashReport<Aging & Accountability & Approvals & { items: (DepositRow | Reconciliation)[] }>(kind, filters);
  const data = q.data;
  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Report" className="no-scrollbar flex gap-1 overflow-x-auto">
        {KINDS.map((k) => <button key={k.kind} role="tab" type="button" aria-selected={kind === k.kind} onClick={() => setKind(k.kind)}
          className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold ${kind === k.kind ? "bg-accent/10 text-accent" : "text-muted hover:text-foreground"}`}>{k.label}</button>)}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <PeriodFilter value={period} onChange={setPeriod} label="Business day" />
        <Field label="Branch" className="w-40"><Select value={branch} onChange={(e) => setBranch(e.target.value)}><option value="">All branches</option>{options.data?.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
        {kind !== "branches" && kind !== "deposits" && kind !== "reconciliations" && <Field label="Cashier" className="w-44"><Select value={cashier} onChange={(e) => setCashier(e.target.value)}><option value="">All cashiers</option>{options.data?.cashiers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>}
        {kind === "aging" && <>
          <Field label="Reason" className="w-48"><Select value={reason} onChange={(e) => setReason(e.target.value)}><option value="">All reasons</option>{options.data?.reasons.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}<option value="none">Not explained</option></Select></Field>
          <Field label="Status" className="w-48"><Select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Any status</option>{STATUSES.map((s) => <option key={s} value={s}>{caseLabel(s)}</option>)}<option value="unexplained">Not explained</option></Select></Field>
          <Field label="Age" className="w-36"><Select value={band} onChange={(e) => setBand(e.target.value)}><option value="">Any age</option>{data?.bands?.map((b) => <option key={b.band} value={b.band}>{b.band}</option>)}</Select></Field>
        </>}
      </div>
      {q.isError ? <LoadError error={q.error} onRetry={() => q.refetch()} /> : !data ? <Empty>Loading…</Empty> : kind === "aging" ? (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title="By age"><dl className="space-y-1.5">{data.bands.map((b) => <div key={b.band} className="flex justify-between text-sm"><dt>{b.band}</dt><dd className="tabular-nums font-semibold">{money(b.outstanding)}</dd></div>)}
              <div className="flex justify-between border-t border-border pt-1.5 text-sm"><dt className="font-semibold">Total held</dt><dd className="tabular-nums font-semibold">{money(data.total)}</dd></div>
              <div className="flex justify-between text-sm text-(--error)"><dt>Of which overdue</dt><dd className="tabular-nums font-semibold">{money(data.overdue)}</dd></div></dl></Panel>
            <Panel title="By reason">{data.reasons.length ? <dl className="space-y-1.5">{data.reasons.map((r) => <div key={r.reason} className="flex justify-between text-sm"><dt>{r.reason}</dt><dd className="tabular-nums font-semibold">{money(r.outstanding)}</dd></div>)}</dl> : <Empty>No cash is held.</Empty>}</Panel>
          </div>
          {!data.rows.length ? <Empty>No undeposited cash matches these filters.</Empty> : (
            <TableWrap><table>
              <thead><tr><th>Batch / case</th><th>Branch</th><th>Cashier</th><th className="text-right">Collected</th><th className="text-right">Deposited to date</th><th className="text-right">Outstanding</th>
                <th>Reason and explanation</th><th>Expected</th><th className="text-right">Age</th><th>Status</th><th>Last action</th></tr></thead>
              <tbody>{data.rows.map((r) => (
                <tr key={r.batch} className={r.overdue ? "bg-(--error)/5" : undefined}>
                  <td>{r.case_id ? <button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={() => links.openCase(r.case_id!)}>{r.case}</button> : <span className="font-mono text-xs">{r.batch.slice(0, 10)}</span>}<span className="block text-[11px] text-muted">{shortDate(r.business_date)}</span></td>
                  <td>{r.branch ?? "—"}</td><td>{r.cashier ?? "—"}</td><td className="text-right tabular-nums">{money(r.collected)}</td><td className="text-right tabular-nums">{money(r.banked)}</td>
                  <td className="text-right"><Amount value={r.outstanding} tone={r.overdue ? "overdue" : "held"} /></td>
                  <td className="max-w-72"><span className="font-medium">{r.reason}</span>{r.explanation && <span className="block truncate text-xs text-muted" title={r.explanation}>{r.explanation}</span>}</td>
                  <td>{shortDate(r.expected_date)}</td><td className="text-right tabular-nums">{r.age_days}d<span className="block text-[11px] text-muted">{r.band}</span></td>
                  <td>{r.status === "unexplained" ? <span className="text-xs font-semibold text-(--warning)">Not explained</span> : r.status === "held" ? <span className="text-xs text-muted">Today&apos;s cash</span> : <CaseBadge status={r.status} />}</td>
                  <td className="text-xs text-muted">{r.last_action ? `${r.last_action.kind.replace("_", " ")} · ${r.last_action.by ?? "System"} · ${dateTime(r.last_action.at)}` : "—"}</td></tr>))}</tbody>
            </table></TableWrap>)}
        </>
      ) : kind === "deposits" ? (
        !data.items?.length ? <Empty>No deposits in this period.</Empty> : <TableWrap><table>
          <thead><tr><th>Deposit</th><th>Date</th><th>Branch</th><th>Into</th><th>Bank reference</th><th>Recorded by</th><th className="text-right">Amount</th><th>Status</th></tr></thead>
          <tbody>{(data.items as DepositRow[]).map((d) => <tr key={d.id}><td><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={() => links.openDeposit(d.id)}>{d.reference}</button></td>
            <td>{shortDate(d.deposit_date)}</td><td>{d.branch ?? "—"}</td><td>{d.bank_account ?? "—"}</td><td>{d.bank_reference ?? "—"}</td><td>{d.created_by ?? "—"}</td><td className="text-right tabular-nums">{money(d.amount)}</td><td><DepositBadge status={d.status} /></td></tr>)}</tbody>
        </table></TableWrap>
      ) : kind === "approvals" ? (
        !(data as unknown as Approvals).rows?.length ? <Empty>No retention decisions yet.</Empty> : <TableWrap><table>
          <thead><tr><th>Case</th><th>Decision</th><th>By</th><th>When</th><th>Comment</th></tr></thead>
          <tbody>{(data as unknown as Approvals).rows.map((r, i) => <tr key={`${r.case_id}-${i}`}><td><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={() => links.openCase(r.case_id)}>{r.case}</button></td>
            <td className="capitalize">{r.decision === "clarification" ? "Clarification requested" : r.decision === "submitted" ? "Submitted" : r.decision}</td><td>{r.by}</td><td>{dateTime(r.at)}</td><td>{r.comment ?? "—"}</td></tr>)}</tbody>
        </table></TableWrap>
      ) : kind === "reconciliations" ? (
        !data.items?.length ? <Empty>No cash counts in this period.</Empty> : <TableWrap><table>
          <thead><tr><th>Count</th><th>Branch</th><th>Day</th><th className="text-right">Books</th><th className="text-right">Counted</th><th className="text-right">Variance</th><th>Explanation</th><th>Reviewed by</th></tr></thead>
          <tbody>{(data.items as Reconciliation[]).map((r) => <tr key={r.id}><td className="font-mono text-xs">{r.reference}</td><td>{r.branch ?? "All"}</td><td>{shortDate(r.as_of)}</td><td className="text-right tabular-nums">{money(r.system_balance)}</td>
            <td className="text-right tabular-nums">{money(r.counted)}</td><td className={`text-right tabular-nums font-semibold ${Number(r.variance) !== 0 ? "text-(--error)" : ""}`}>{money(r.variance)}</td><td className="max-w-72 truncate">{r.explanation ?? "—"}</td><td>{r.reviewed_by ?? "Waiting"}</td></tr>)}</tbody>
        </table></TableWrap>
      ) : (
        !(data as unknown as Accountability).rows?.length ? <Empty>No cash collected in this period.</Empty> : <TableWrap><table>
          <thead><tr><th>{kind === "branches" ? "Branch" : "Cashier"}</th><th className="text-right">Batches</th><th className="text-right">Collected</th><th className="text-right">Deposited</th><th className="text-right">Undeposited</th>
            <th className="text-right">Overdue</th><th className="text-right">Not explained</th>{kind === "branches" && <th>Last cash count</th>}</tr></thead>
          <tbody>{(data as unknown as Accountability).rows.map((r) => <tr key={r.id ?? "none"}><td>{r.name}</td><td className="text-right tabular-nums">{r.batches}</td><td className="text-right tabular-nums">{money(r.collected)}</td>
            <td className="text-right tabular-nums">{money(r.banked)}</td><td className="text-right"><Amount value={r.outstanding} tone="held" /></td><td className="text-right"><Amount value={r.overdue} tone={Number(r.overdue) > 0 ? "overdue" : undefined} /></td>
            <td className="text-right tabular-nums">{r.unexplained}</td>{kind === "branches" && <td>{r.last_count ? `${shortDate(r.last_count)} · ${money(r.last_variance)}` : "Never counted"}</td>}</tr>)}</tbody>
        </table></TableWrap>
      )}
    </div>
  );
}
