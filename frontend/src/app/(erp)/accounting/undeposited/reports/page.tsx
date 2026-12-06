"use client";

import { Suspense, useState, type ReactNode } from "react";
import { useSearchParams } from "next/navigation";
import { Amount, CaseBadge, DepositBadge, Empty, FilterBar, PersonPicker, ReportActions, caseLabel, dateTime, shortDate, useCashMoney, useRecordLinks, type Column, PeriodField } from "@/components/cash/shared";
import { Field, Select } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { TableWrap } from "@/components/ui/Table";
import { useCashOptions, useCashReport, type CaseDisplay, type DepositRow, type Filters, type Reconciliation, type ReportKind } from "@/lib/api/cashControl";
import { ALL_TIME, periodLabel, periodRange, type PeriodValue } from "@/lib/period";
import { cn } from "@/lib/utils";

export default function CashReportsPage() {
  return <Suspense fallback={null}><Reports /></Suspense>;
}

const KINDS: { kind: ReportKind; title: string; about: string }[] = [
  { kind: "aging", title: "Undeposited funds by reason & aging", about: "Cash still held, why, and for how long" },
  { kind: "branches", title: "Cash retention by branch", about: "Collected, deposited and held per branch" },
  { kind: "cashiers", title: "Cash retention by cashier", about: "Who holds cash, and for how long" },
  { kind: "deposits", title: "Deposit history", about: "Every deposit and its status" },
  { kind: "approvals", title: "Retention approval history", about: "Every review decision and comment" },
  { kind: "reconciliations", title: "Reconciliation variances", about: "Cash counts against the books" },
];
const STATUSES: CaseDisplay[] = ["pending_review", "clarification", "rejected", "approved", "partially_deposited", "overdue", "closed", "draft"];

interface AgingRow { batch: string; case: string | null; case_id: string | null; business_date: string; branch: string | null; cashier: string | null; collected: string; banked: string;
  outstanding: string; reason: string; explanation: string | null; expected_date: string | null; age_days: number; band: string; status: CaseDisplay | "unexplained" | "held"; overdue: boolean;
  last_action: { kind: string; by: string | null; at: string } | null }
interface Aging { rows: AgingRow[]; bands: { band: string; outstanding: string }[]; reasons: { reason: string; outstanding: string }[]; total: string; overdue: string }
interface AccRow { id: string | null; name: string; collected: string; banked: string; outstanding: string; overdue: string; batches: number; unexplained: number; last_count?: string; last_variance?: string }
interface Decision { case: string; case_id: string; decision: string; by: string; comment: string | null; at: string }
type Data = Partial<Aging> & { rows?: unknown[]; items?: unknown[] };

const sum = <T,>(rows: T[], f: (r: T) => string | number) => rows.reduce((s, r) => s + Number(f(r) || 0), 0);
const DECISION: Record<string, string> = { approved: "Approved", rejected: "Rejected", clarification: "Clarification requested", submitted: "Submitted for review" };

function Figures({ items }: { items: { label: string; value: ReactNode; tone?: "warning" | "error" | "success" }[] }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-border bg-border sm:grid-cols-4">
      {items.map((i) => <div key={i.label} className="bg-card p-4"><dt className="text-xs text-muted">{i.label}</dt>
        <dd className={cn("mt-1 text-lg font-extrabold tracking-tight tabular-nums sm:text-xl", i.tone === "warning" && "text-(--warning)", i.tone === "error" && "text-(--error)", i.tone === "success" && "text-(--success)")}>{i.value}</dd></div>)}
    </dl>
  );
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
  const q = useCashReport<Data>(kind, filters);
  const data = q.data;
  const meta = KINDS.find((k) => k.kind === kind)!;
  const branchName = options.data?.branches.find((b) => b.id === branch)?.name ?? "All branches";
  const subtitle = `${periodLabel(period)} · ${branchName}${cashier ? ` · ${options.data?.cashiers.find((c) => c.id === cashier)?.name ?? ""}` : ""}`;
  const filtered = !!branch || !!cashier || !!reason || !!status || !!band || period.key !== "all";
  const clear = () => { setPeriod(ALL_TIME); setBranch(""); setCashier(""); setReason(""); setStatus(""); setBand(""); };

  let figures: ReactNode = null, table: ReactNode = null, actions: ReactNode = null;
  if (data && kind === "aging") {
    const rows = (data.rows ?? []) as AgingRow[];
    const cols: Column<AgingRow>[] = [{ label: "Case or batch", value: (r) => r.case ?? r.batch }, { label: "Business day", value: (r) => r.business_date }, { label: "Branch", value: (r) => r.branch },
      { label: "Cashier", value: (r) => r.cashier }, { label: "Collected", value: (r) => r.collected, numeric: true }, { label: "Deposited to date", value: (r) => r.banked, numeric: true },
      { label: "Outstanding", value: (r) => r.outstanding, numeric: true }, { label: "Reason", value: (r) => r.reason }, { label: "Explanation", value: (r) => r.explanation },
      { label: "Expected", value: (r) => r.expected_date }, { label: "Age (days)", value: (r) => r.age_days, numeric: true }, { label: "Aging band", value: (r) => r.band },
      { label: "Status", value: (r) => (r.status === "unexplained" ? "Not explained" : r.status === "held" ? "Today's cash" : caseLabel(r.status)) },
      { label: "Last action", value: (r) => (r.last_action ? `${r.last_action.kind} by ${r.last_action.by ?? "system"} ${r.last_action.at}` : "") }];
    actions = <ReportActions title={meta.title} subtitle={subtitle} rows={rows} columns={cols} filename="undeposited-funds-aging.csv" totals={[{ label: "Total held", value: money(data.total) }, { label: "Overdue", value: money(data.overdue) }]} />;
    figures = (
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Figures items={[{ label: "Total held", value: money(data.total), tone: "warning" }, { label: "Overdue", value: money(data.overdue), tone: Number(data.overdue) > 0 ? "error" : undefined },
          { label: "Batches", value: rows.length }, { label: "Not explained", value: rows.filter((r) => r.status === "unexplained").length }]} />
        <div className="grid grid-cols-2 gap-4 rounded-xl border border-border bg-card p-4 text-sm">
          <div><p className="mb-2 text-xs font-semibold text-muted">By age</p><dl className="space-y-1">{data.bands?.map((b) => <div key={b.band} className="flex justify-between gap-2"><dt>{b.band}</dt><dd className="tabular-nums font-semibold">{money(b.outstanding)}</dd></div>)}</dl></div>
          <div><p className="mb-2 text-xs font-semibold text-muted">By reason</p>{data.reasons?.length ? <dl className="space-y-1">{data.reasons.map((r) => <div key={r.reason} className="flex justify-between gap-2"><dt className="truncate">{r.reason}</dt><dd className="tabular-nums font-semibold">{money(r.outstanding)}</dd></div>)}</dl> : <p className="text-muted">No cash held</p>}</div>
        </div>
      </div>
    );
    table = !rows.length ? <Empty>No undeposited cash matches these filters.</Empty> : (
      <TableWrap><table>
        <thead><tr><th>Case / batch</th><th>Branch</th><th>Cashier</th><th className="text-right">Collected</th><th className="text-right">Deposited</th><th className="text-right">Outstanding</th>
          <th>Reason and explanation</th><th>Expected</th><th className="text-right">Age</th><th>Status</th><th>Last action</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.batch} className={r.overdue ? "bg-(--error)/5" : undefined}>
            <td>{r.case_id ? <button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={() => links.openCase(r.case_id!)}>{r.case}</button> : <span className="text-xs text-muted">No case</span>}<span className="block text-[11px] text-muted">{shortDate(r.business_date)}</span></td>
            <td>{r.branch ?? "—"}</td><td>{r.cashier ?? "—"}</td><td className="text-right tabular-nums">{money(r.collected)}</td><td className="text-right tabular-nums">{money(r.banked)}</td>
            <td className="text-right"><Amount value={r.outstanding} tone={r.overdue ? "overdue" : "held"} /></td>
            <td className="max-w-64"><span className="font-medium">{r.reason}</span>{r.explanation && <span className="block truncate text-xs text-muted" title={r.explanation}>{r.explanation}</span>}</td>
            <td className="whitespace-nowrap">{shortDate(r.expected_date)}</td><td className="text-right tabular-nums">{r.age_days}d<span className="block text-[11px] text-muted">{r.band}</span></td>
            <td>{r.status === "unexplained" ? <span className="text-xs font-semibold text-(--warning)">Not explained</span> : r.status === "held" ? <span className="text-xs text-muted">Today&apos;s cash</span> : <CaseBadge status={r.status} />}</td>
            <td className="text-xs text-muted">{r.last_action ? `${DECISION[r.last_action.kind] ?? r.last_action.kind.replace("_", " ")} · ${r.last_action.by ?? "System"} · ${dateTime(r.last_action.at)}` : "—"}</td></tr>))}</tbody>
        <tfoot><tr className="font-semibold"><td colSpan={3}>Total</td><td className="text-right tabular-nums">{money(sum(rows, (r) => r.collected))}</td><td className="text-right tabular-nums">{money(sum(rows, (r) => r.banked))}</td><td className="text-right tabular-nums">{money(data.total)}</td><td colSpan={5} /></tr></tfoot>
      </table></TableWrap>
    );
  } else if (data && (kind === "branches" || kind === "cashiers")) {
    const rows = (data.rows ?? []) as AccRow[];
    const who = kind === "branches" ? "Branch" : "Cashier";
    const cols: Column<AccRow>[] = [{ label: who, value: (r) => r.name }, { label: "Batches", value: (r) => r.batches, numeric: true }, { label: "Collected", value: (r) => r.collected, numeric: true },
      { label: "Deposited", value: (r) => r.banked, numeric: true }, { label: "Undeposited", value: (r) => r.outstanding, numeric: true }, { label: "Overdue", value: (r) => r.overdue, numeric: true },
      { label: "Not explained", value: (r) => r.unexplained, numeric: true }, ...(kind === "branches" ? [{ label: "Last cash count", value: (r: AccRow) => r.last_count ? `${r.last_count} (${r.last_variance})` : "Never" }] : [])];
    const c = sum(rows, (r) => r.collected), b = sum(rows, (r) => r.banked);
    actions = <ReportActions title={meta.title} subtitle={subtitle} rows={rows} columns={cols} filename={`cash-retention-by-${kind === "branches" ? "branch" : "cashier"}.csv`} />;
    figures = <Figures items={[{ label: "Collected", value: money(c) }, { label: "Deposited", value: money(b), tone: "success" }, { label: "Undeposited", value: money(sum(rows, (r) => r.outstanding)), tone: "warning" },
      { label: "Share deposited", value: c > 0 ? `${((b / c) * 100).toFixed(1)}%` : "—" }]} />;
    table = !rows.length ? <Empty>No cash collected in this period.</Empty> : (
      <TableWrap><table>
        <thead><tr><th>{who}</th><th className="text-right">Batches</th><th className="text-right">Collected</th><th className="text-right">Deposited</th><th className="text-right">Undeposited</th>
          <th className="text-right">Overdue</th><th className="text-right">Not explained</th>{kind === "branches" && <th>Last cash count</th>}</tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id ?? "none"}><td className="font-medium">{r.name}</td><td className="text-right tabular-nums">{r.batches}</td><td className="text-right tabular-nums">{money(r.collected)}</td>
          <td className="text-right tabular-nums">{money(r.banked)}</td><td className="text-right"><Amount value={r.outstanding} tone="held" /></td><td className="text-right"><Amount value={r.overdue} tone="overdue" /></td>
          <td className="text-right tabular-nums">{r.unexplained}</td>{kind === "branches" && <td>{r.last_count ? <>{shortDate(r.last_count)} <span className={cn("tabular-nums", Number(r.last_variance) !== 0 && "text-(--error)")}>· {money(r.last_variance)}</span></> : <span className="text-muted">Never counted</span>}</td>}</tr>)}</tbody>
        <tfoot><tr className="font-semibold"><td>Total</td><td className="text-right tabular-nums">{sum(rows, (r) => r.batches)}</td><td className="text-right tabular-nums">{money(c)}</td><td className="text-right tabular-nums">{money(b)}</td>
          <td className="text-right tabular-nums">{money(sum(rows, (r) => r.outstanding))}</td><td className="text-right tabular-nums">{money(sum(rows, (r) => r.overdue))}</td><td className="text-right tabular-nums">{sum(rows, (r) => r.unexplained)}</td>{kind === "branches" && <td />}</tr></tfoot>
      </table></TableWrap>
    );
  } else if (data && kind === "deposits") {
    const rows = (data.items ?? []) as DepositRow[];
    const cols: Column<DepositRow>[] = [{ label: "Deposit", value: (r) => r.reference }, { label: "Date", value: (r) => r.deposit_date }, { label: "Branch", value: (r) => r.branch }, { label: "Into", value: (r) => r.bank_account },
      { label: "Bank reference", value: (r) => r.bank_reference }, { label: "Recorded by", value: (r) => r.created_by }, { label: "Amount", value: (r) => r.amount, numeric: true }, { label: "Status", value: (r) => r.status }];
    const confirmed = rows.filter((r) => r.status === "confirmed");
    actions = <ReportActions title={meta.title} subtitle={subtitle} rows={rows} columns={cols} filename="cash-deposits.csv" totals={[{ label: "Confirmed", value: money(sum(confirmed, (r) => r.amount)) }]} />;
    figures = <Figures items={[{ label: "Confirmed", value: money(sum(confirmed, (r) => r.amount)), tone: "success" }, { label: "Waiting for finance", value: money(sum(rows.filter((r) => r.status === "pending"), (r) => r.amount)), tone: "warning" },
      { label: "Reversed", value: money(sum(rows.filter((r) => r.status === "reversed"), (r) => r.amount)) }, { label: "Deposits", value: rows.length }]} />;
    table = !rows.length ? <Empty>No deposits in this period.</Empty> : (
      <TableWrap><table>
        <thead><tr><th>Deposit</th><th>Date</th><th>Branch</th><th>Into</th><th>Bank reference</th><th>Recorded by</th><th className="text-right">Amount</th><th>Status</th></tr></thead>
        <tbody>{rows.map((d) => <tr key={d.id}><td><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={() => links.openDeposit(d.id)}>{d.reference}</button></td>
          <td className="whitespace-nowrap">{shortDate(d.deposit_date)}</td><td>{d.branch ?? "—"}</td><td>{d.bank_account ?? "—"}</td><td>{d.bank_reference ?? "—"}</td><td>{d.created_by ?? "—"}</td>
          <td className="text-right tabular-nums">{money(d.amount)}</td><td><DepositBadge status={d.status} /></td></tr>)}</tbody>
        <tfoot><tr className="font-semibold"><td colSpan={6}>Confirmed total</td><td className="text-right tabular-nums">{money(sum(confirmed, (r) => r.amount))}</td><td /></tr></tfoot>
      </table></TableWrap>
    );
  } else if (data && kind === "approvals") {
    const rows = (data.rows ?? []) as Decision[];
    const cols: Column<Decision>[] = [{ label: "Case", value: (r) => r.case }, { label: "Decision", value: (r) => DECISION[r.decision] ?? r.decision }, { label: "By", value: (r) => r.by }, { label: "When", value: (r) => r.at }, { label: "Comment", value: (r) => r.comment }];
    actions = <ReportActions title={meta.title} subtitle={subtitle} rows={rows} columns={cols} filename="retention-approvals.csv" />;
    const count = (k: string) => rows.filter((r) => r.decision === k).length;
    figures = <Figures items={[{ label: "Approved", value: count("approved"), tone: "success" }, { label: "Rejected", value: count("rejected"), tone: count("rejected") ? "error" : undefined },
      { label: "Clarification requested", value: count("clarification"), tone: count("clarification") ? "warning" : undefined }, { label: "Submitted", value: count("submitted") }]} />;
    table = !rows.length ? <Empty>No retention decisions in this period.</Empty> : (
      <TableWrap><table>
        <thead><tr><th>Case</th><th>Decision</th><th>By</th><th>When</th><th>Comment</th></tr></thead>
        <tbody>{rows.map((r, i) => <tr key={`${r.case_id}-${i}`}><td><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={() => links.openCase(r.case_id)}>{r.case}</button></td>
          <td>{DECISION[r.decision] ?? r.decision}</td><td>{r.by}</td><td className="whitespace-nowrap">{dateTime(r.at)}</td><td className="max-w-96">{r.comment ?? <span className="text-muted">—</span>}</td></tr>)}</tbody>
      </table></TableWrap>
    );
  } else if (data && kind === "reconciliations") {
    const rows = (data.items ?? []) as Reconciliation[];
    const cols: Column<Reconciliation>[] = [{ label: "Count", value: (r) => r.reference }, { label: "Branch", value: (r) => r.branch ?? "All" }, { label: "Day", value: (r) => r.as_of },
      { label: "Books", value: (r) => r.system_balance, numeric: true }, { label: "Counted", value: (r) => r.counted, numeric: true }, { label: "Variance", value: (r) => r.variance, numeric: true },
      { label: "Explanation", value: (r) => r.explanation }, { label: "Status", value: (r) => r.status }, { label: "Reviewed by", value: (r) => r.reviewed_by }];
    const differing = rows.filter((r) => Number(r.variance) !== 0);
    actions = <ReportActions title={meta.title} subtitle={subtitle} rows={rows} columns={cols} filename="cash-reconciliation-variances.csv" totals={[{ label: "Net variance", value: money(sum(rows, (r) => r.variance)) }]} />;
    figures = <Figures items={[{ label: "Counts", value: rows.length }, { label: "With a difference", value: differing.length, tone: differing.length ? "error" : "success" },
      { label: "Net variance", value: money(sum(rows, (r) => r.variance)), tone: sum(rows, (r) => r.variance) !== 0 ? "error" : undefined }, { label: "Waiting for sign-off", value: rows.filter((r) => r.status === "submitted").length }]} />;
    table = !rows.length ? <Empty>No cash counts in this period.</Empty> : (
      <TableWrap><table>
        <thead><tr><th>Count</th><th>Branch</th><th>Day</th><th className="text-right">Books</th><th className="text-right">Counted</th><th className="text-right">Variance</th><th>Explanation</th><th>Reviewed by</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id} className={Number(r.variance) !== 0 ? "bg-(--error)/5" : undefined}><td className="font-mono text-xs">{r.reference}</td><td>{r.branch ?? "All"}</td><td className="whitespace-nowrap">{shortDate(r.as_of)}</td>
          <td className="text-right tabular-nums">{money(r.system_balance)}</td><td className="text-right tabular-nums">{money(r.counted)}</td>
          <td className={cn("text-right tabular-nums font-semibold", Number(r.variance) !== 0 && "text-(--error)")}>{money(r.variance)}</td><td className="max-w-72"><span className="line-clamp-2">{r.explanation ?? "—"}</span></td><td>{r.reviewed_by ?? <span className="text-muted">Waiting</span>}</td></tr>)}</tbody>
        <tfoot><tr className="font-semibold"><td colSpan={3}>Total</td><td className="text-right tabular-nums">{money(sum(rows, (r) => r.system_balance))}</td><td className="text-right tabular-nums">{money(sum(rows, (r) => r.counted))}</td><td className="text-right tabular-nums">{money(sum(rows, (r) => r.variance))}</td><td colSpan={2} /></tr></tfoot>
      </table></TableWrap>
    );
  }

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[240px_minmax(0,1fr)]">
      <nav aria-label="Reports" className="hidden rounded-xl border border-border bg-card p-1.5 lg:block">
        {KINDS.map((k) => (
          <button key={k.kind} type="button" aria-current={kind === k.kind || undefined} onClick={() => setKind(k.kind)}
            className={cn("block w-full rounded-lg px-3 py-2.5 text-left transition-colors", kind === k.kind ? "bg-accent/10" : "hover:bg-surface")}>
            <span className={cn("block text-sm font-semibold", kind === k.kind && "text-accent")}>{k.title}</span><span className="block text-xs text-muted">{k.about}</span>
          </button>))}
      </nav>
      <div className="min-w-0 space-y-4">
        <Field label="Report" className="lg:hidden"><Select value={kind} onChange={(e) => setKind(e.target.value as ReportKind)}>{KINDS.map((k) => <option key={k.kind} value={k.kind}>{k.title}</option>)}</Select></Field>
        <header className="flex flex-wrap items-start justify-between gap-3">
          <div><h2 className="pesaa-section-title">{meta.title}</h2><p className="mt-0.5 text-xs text-muted">{subtitle}</p></div>{actions}
        </header>
        <FilterBar active={filtered} onClear={clear}>
          <PeriodField label="Business day" value={period} onChange={setPeriod} className="w-full sm:w-auto" />
          <Field label="Branch" className="w-full sm:w-40"><Select value={branch} onChange={(e) => setBranch(e.target.value)}><option value="">All branches</option>{options.data?.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
          {(kind === "aging" || kind === "cashiers" || kind === "approvals") && <div className="w-full sm:w-52"><PersonPicker label="Cashier" value={cashier} onChange={setCashier} people={options.data?.cashiers ?? []} allLabel="All cashiers" /></div>}
          {kind === "aging" && <>
            <Field label="Reason" className="w-full sm:w-48"><Select value={reason} onChange={(e) => setReason(e.target.value)}><option value="">All reasons</option>{options.data?.reasons.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}<option value="none">Not explained</option></Select></Field>
            <Field label="Status" className="w-full sm:w-48"><Select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Any status</option>{STATUSES.map((s) => <option key={s} value={s}>{caseLabel(s)}</option>)}<option value="unexplained">Not explained</option></Select></Field>
            <Field label="Age" className="w-full sm:w-36"><Select value={band} onChange={(e) => setBand(e.target.value)}><option value="">Any age</option>{data?.bands?.map((b) => <option key={b.band} value={b.band}>{b.band}</option>)}</Select></Field>
          </>}
        </FilterBar>
        {q.isError ? <LoadError error={q.error} onRetry={() => q.refetch()} /> : !data ? <div className="space-y-3"><Skeleton className="h-20" /><Skeleton className="h-48" /></div> : <>{figures}{table}</>}
      </div>
    </div>
  );
}
