"use client";

import { CashPageHeader } from "@/components/cash/PageHeader";
import { Suspense, useState } from "react";
import { AckBadge, TillBadge } from "@/components/cash/TillDrawers";
import { Amount, Badge, CardList, DepositBadge, Empty, Panel, RecordCard, Segments, shortDate, todayISO, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary, FormRow, FormSection, MoneyField } from "@/components/ui/FormKit";
import { Pagination } from "@/components/ui/Pagination";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { useAppConfig } from "@/lib/appConfig";
import { apiErrorMessage } from "@/lib/api/errors";
import { cashControlApi, newClientKey, useCashMutation, useCashOptions, useCashPreview, useCashReconciliations, useMovements, useTills, type Reconciliation } from "@/lib/api/cashControl";
import { cn } from "@/lib/utils";

export default function CashReconciliationPage() {
  return <Suspense fallback={null}><Workspace /></Suspense>;
}

type View = "tills" | "handovers" | "counts";

/** Where a cash difference happened: at a till's close, between people handing cash over, or in a count against the books. */
function Workspace() {
  const [view, setView] = useState<View>("tills");
  return (
    <>
    <CashPageHeader title="Reconciliation" description="Cash counts and till closings against the books." />
    <div className="space-y-5">
      <Segments label="Reconcile" value={view} onChange={setView} items={[
        { value: "tills", label: "Till closings" }, { value: "handovers", label: "Cash handovers" }, { value: "counts", label: "Cash counts against the books" }]} />
      {view === "tills" ? <TillClosings /> : view === "handovers" ? <Handovers /> : <Reconcile />}
    </div>
    </>
  );
}

function TillClosings() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const [onlyDiff, setOnlyDiff] = useState(true);
  const [page, setPage] = useState(1);
  const q = useTills({ status: "closed", variance: onlyDiff || undefined }, page, 25);
  const rows = q.data?.items ?? [];
  const net = rows.reduce((t, r) => t + Number(r.variance ?? 0), 0);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={onlyDiff} onChange={(e) => { setOnlyDiff(e.target.checked); setPage(1); }} />Only closings with a difference</label>
        {!!rows.length && <p className="text-xs text-muted">Net difference on this page <span className={cn("font-semibold tabular-nums", net !== 0 ? "text-(--error)" : "text-(--success)")}>{money(net)}</span></p>}
      </div>
      <TableState loading={q.isLoading} error={q.error} onRetry={() => q.refetch()} empty={!rows.length} title={onlyDiff ? "No closing differences" : "No closed tills"}
        hint="Each closed till compares the cash counted with what it should have held." />
      {!!rows.length && <>
        <CardList>{rows.map((t) => <RecordCard key={t.id} onClick={() => links.openTill(t.id)} title={`${t.till} · ${t.cashier ?? "—"}`} subtitle={`${t.branch ?? "No branch"} · closed ${shortDate(t.closed_at)}`}
          amount={<span className={cn("tabular-nums font-semibold", Number(t.variance) !== 0 ? "text-(--error)" : "text-(--success)")}>{Number(t.variance) === 0 ? "Matched" : money(t.variance)}</span>}
          status={<TillBadge status={t.status} review={t.review_status} variance={t.variance} />} />)}</CardList>
        <TableWrap className="hidden sm:block"><table>
          <thead><tr><th>Till</th><th>Cashier</th><th>Closed</th><th className="text-right">Expected</th><th className="text-right">Counted</th><th className="text-right">Difference</th><th>Explanation</th><th>Review</th></tr></thead>
          <tbody>{rows.map((t) => (
            <tr key={t.id} className={cn("cursor-pointer", Number(t.variance) !== 0 && "bg-(--error)/5")} onClick={() => links.openTill(t.id)}>
              <td><span className="font-semibold">{t.till}</span><span className="block font-mono text-[11px] text-muted">{t.reference}</span></td><td>{t.cashier ?? "—"}</td>
              <td className="whitespace-nowrap">{shortDate(t.closed_at)}</td><td className="text-right tabular-nums">{money(t.expected)}</td><td className="text-right tabular-nums">{money(t.counted)}</td>
              <td className={cn("text-right tabular-nums font-semibold", Number(t.variance) !== 0 ? "text-(--error)" : "text-(--success)")}>{Number(t.variance) === 0 ? "—" : money(t.variance)}</td>
              <td className="max-w-64"><span className="line-clamp-2">{t.variance_reason ?? "—"}</span></td><td><TillBadge status={t.status} review={t.review_status} variance={t.variance} /></td></tr>))}</tbody>
        </table></TableWrap>
        <Pagination page={page} pageSize={25} total={q.data?.total ?? 0} onPageChange={setPage} itemLabel="closings" className="rounded-xl border border-border bg-card" />
      </>}
    </div>
  );
}

function Handovers() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const [status, setStatus] = useState<"" | "pending" | "disputed" | "acknowledged">("");
  const [page, setPage] = useState(1);
  const q = useMovements({ ack_status: status || undefined }, page, 25);
  const rows = q.data?.items ?? [];
  return (
    <div className="space-y-3">
      <Segments label="Status" value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[{ value: "", label: "All" }, { value: "pending", label: "Waiting" },
        { value: "disputed", label: "Different amount", tone: "error" }, { value: "acknowledged", label: "Acknowledged" }]} />
      <TableState loading={q.isLoading} error={q.error} onRetry={() => q.refetch()} empty={!rows.length} title="No cash has changed hands" hint="Cash in, cash out and handovers at close appear here with what the receiver confirmed." />
      {!!rows.length && <>
        <CardList>{rows.map((m) => <RecordCard key={m.id} onClick={m.session_id ? () => links.openTill(m.session_id!) : undefined} title={`${m.kind_label} · ${m.from ?? "—"} → ${m.to ?? "—"}`}
          subtitle={`${m.reference} · ${shortDate(m.created_at)}`} amount={<Amount value={m.amount} />} status={<AckBadge status={m.ack_status} />} />)}</CardList>
        <TableWrap className="hidden sm:block"><table>
          <thead><tr><th>Movement</th><th>From → to</th><th>Till</th><th>When</th><th className="text-right">Sent</th><th className="text-right">Received</th><th className="text-right">Difference</th><th>Status</th></tr></thead>
          <tbody>{rows.map((m) => (
            <tr key={m.id} className={cn(m.session_id && "cursor-pointer", m.ack_status === "disputed" && "bg-(--error)/5")} onClick={m.session_id ? () => links.openTill(m.session_id!) : undefined}>
              <td><span className="font-medium">{m.kind_label}</span><span className="block font-mono text-[11px] text-muted">{m.reference}</span></td>
              <td>{m.from ?? "—"} → {m.to ?? "—"}</td><td>{m.till ?? "—"}</td><td className="whitespace-nowrap">{shortDate(m.created_at)}</td>
              <td className="text-right tabular-nums">{money(m.amount)}</td><td className="text-right tabular-nums">{m.acknowledged_amount != null ? money(m.acknowledged_amount) : "—"}</td>
              <td className={cn("text-right tabular-nums font-semibold", Number(m.difference ?? 0) !== 0 && "text-(--error)")}>{m.difference == null || Number(m.difference) === 0 ? "—" : money(m.difference)}</td>
              <td><AckBadge status={m.ack_status} />{m.ack_note && <span className="block text-[11px] text-muted">{m.ack_note}</span>}</td></tr>))}</tbody>
        </table></TableWrap>
        <Pagination page={page} pageSize={25} total={q.data?.total ?? 0} onPageChange={setPage} itemLabel="movements" className="rounded-xl border border-border bg-card" />
      </>}
    </div>
  );
}

const STATUS: Record<Reconciliation["status"], [string, "warning" | "success" | "error"]> = {
  submitted: ["Waiting for sign-off", "warning"], signed_off: ["Signed off", "success"], returned: ["Returned", "error"],
};

/** Books against the physical count, side by side. A difference is explained and signed off; it is never adjusted away here. */
function Comparison({ books, counted }: { books: number; counted: number | null }) {
  const money = useCashMoney();
  const max = Math.max(books, counted ?? 0, 1);
  const variance = counted === null ? null : counted - books;
  const bar = (label: string, value: number | null, tone: string) => (
    <div>
      <div className="mb-1 flex justify-between text-xs"><span className="text-muted">{label}</span><span className="font-semibold tabular-nums">{value === null ? "Not counted yet" : money(value)}</span></div>
      <div className="h-2.5 overflow-hidden rounded-full bg-surface"><div className={cn("h-full rounded-full", tone)} style={{ width: `${value === null ? 0 : (value / max) * 100}%` }} /></div>
    </div>
  );
  return (
    <div className="space-y-3">
      {bar("Books: cash on hand", books, "bg-foreground/60")}
      {bar("Counted", counted, variance !== null && Math.abs(variance) > 0.004 ? "bg-(--error)" : "bg-(--success)")}
      {variance !== null && (
        <p className={cn("rounded-lg px-3 py-2 text-sm font-semibold", Math.abs(variance) < 0.005 ? "bg-(--success)/10 text-(--success)" : "bg-(--error)/10 text-(--error)")}>
          {Math.abs(variance) < 0.005 ? "The count matches the books" : `${variance > 0 ? "Over" : "Short"} by ${money(Math.abs(variance))}`}
        </p>
      )}
    </div>
  );
}

function Reconcile() {
  const money = useCashMoney();
  const { currency } = useAppConfig();
  const links = useRecordLinks();
  const options = useCashOptions();
  const [branch, setBranch] = useState("");
  const [asOf, setAsOf] = useState(todayISO());
  const [counted, setCounted] = useState("");
  const [reference, setReference] = useState("");
  const [explanation, setExplanation] = useState("");
  const [key, setKey] = useState(newClientKey);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [status, setStatus] = useState<"" | Reconciliation["status"]>("");
  const [page, setPage] = useState(1);
  const [returning, setReturning] = useState<Reconciliation | null>(null);
  const can = options.data?.can;
  const preview = useCashPreview(asOf, branch || null, !!can?.reconcile);
  const list = useCashReconciliations({ status: status || undefined }, page, 20);
  const save = useCashMutation(cashControlApi.reconcile);
  const review = useCashMutation(({ id, action, comment }: { id: string; action: "sign_off" | "return"; comment?: string }) => cashControlApi.reviewReconciliation(id, action, comment));
  const books = Number(preview.data?.system_balance ?? 0);
  const count = counted === "" ? null : Number(counted);
  const variance = count === null ? null : count - books;
  const differs = variance !== null && Math.abs(variance) > 0.004;
  const problem = count === null ? "Enter the cash counted" : differs && explanation.trim().length < 10 ? "Explain the difference (at least 10 characters)" : null;

  const submit = async () => {
    if (problem || save.isPending) return;
    setError(""); setDone("");
    try {
      await save.mutateAsync({ client_key: key, branch_id: branch || null, as_of: asOf, counted: Number(counted).toFixed(2), deposit_reference: reference.trim() || undefined, explanation: explanation.trim() || undefined });
      setCounted(""); setReference(""); setExplanation(""); setKey(newClientKey()); setDone("Count submitted for sign-off.");
    } catch (cause) { setError(apiErrorMessage(cause)); }
  };

  const signOff = (r: Reconciliation) => review.mutateAsync({ id: r.id, action: "sign_off" }).catch((e) => setError(apiErrorMessage(e)));
  return (
    <div className="space-y-5">
      {can?.reconcile && (
        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <form className="space-y-4 rounded-xl border border-border bg-card p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); void submit(); }} aria-label="Count the cash">
            <FormErrorSummary errors={error} />
            <FormSection variant="plain" title="Count the cash" description="Count the till or safe, then compare it with the books.">
              {can.sees_all && <Field label="Branch"><Select value={branch} onChange={(e) => setBranch(e.target.value)}>
                <option value="">{options.data?.branches.length === 1 ? options.data.branches[0].name : "All branches"}</option>{options.data?.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>}
              <Field label="Counted on"><Input type="date" max={todayISO()} value={asOf} onChange={(e) => setAsOf(e.target.value)} /></Field>
              <MoneyField label="Cash counted" required currency={currency} value={counted} onChange={setCounted} />
              <Field label="Deposit slip or bank reference" hint="Optional"><Input value={reference} maxLength={100} onChange={(e) => setReference(e.target.value)} /></Field>
              <FormRow><Field label="Explanation" required={differs} hint="Why the count differs. The books are not changed: an authorised person posts any correction separately.">
                <Textarea rows={3} value={explanation} maxLength={2000} onChange={(e) => setExplanation(e.target.value)} /></Field></FormRow>
            </FormSection>
            {problem && <p role="status" className="text-xs text-muted">{problem}</p>}
            {done && <p role="status" className="text-xs font-semibold text-(--success)">{done}</p>}
            <FormActions submitLabel="Submit for sign-off" busyLabel="Submitting…" busy={save.isPending} disabled={!!problem} />
          </form>

          <Panel title="What the books say" description={`${preview.data?.cash_account ?? "Cash on hand"} on ${shortDate(asOf)}`}>
            {preview.isError ? <p className="text-sm text-(--error)">{apiErrorMessage(preview.error)}</p> : (
              <div className="space-y-4">
                <Comparison books={books} counted={count} />
                <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-border bg-border text-sm">
                  <div className="bg-card p-3"><dt className="text-xs text-muted">Undeposited sales cash</dt><dd className="mt-0.5 font-bold tabular-nums">{money(preview.data?.undeposited)}</dd></div>
                  <div className="bg-card p-3"><dt className="text-xs text-muted">Deposits confirmed that day</dt><dd className="mt-0.5 font-bold tabular-nums">{money(preview.data?.deposits_confirmed)}</dd></div>
                </dl>
                <div>
                  <p className="mb-2 text-xs font-semibold text-muted">Supporting deposits that day</p>
                  {preview.data?.deposits.length ? <ul className="divide-y divide-border rounded-xl border border-border">{preview.data.deposits.map((d) => (
                    <li key={d.id}><button type="button" onClick={() => links.openDeposit(d.id)} className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm hover:bg-surface">
                      <span className="min-w-0"><span className="font-mono text-xs font-semibold">{d.reference}</span><span className="block truncate text-xs text-muted">{d.bank_account ?? "—"}{d.bank_reference ? ` · ${d.bank_reference}` : ""}</span></span>
                      <span className="flex items-center gap-2"><DepositBadge status={d.status} /><span className="tabular-nums font-semibold">{money(d.amount)}</span></span></button></li>))}</ul>
                    : <p className="text-sm text-muted">No deposits recorded that day.</p>}
                </div>
              </div>
            )}
          </Panel>
        </div>
      )}

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="pesaa-section-title">Cash counts</h2>
          <Segments label="Status" value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[{ value: "", label: "All" }, { value: "submitted", label: "Waiting for sign-off" }, { value: "signed_off", label: "Signed off" }, { value: "returned", label: "Returned" }]} /></div>
        <TableState loading={list.isLoading} error={list.error} onRetry={() => list.refetch()} empty={!list.data?.items.length} filtered={!!status} onClearFilters={() => setStatus("")}
          title="No cash counts yet" hint="Count the till and compare it with the books." />
        {!!list.data?.items.length && <>
          <CardList>{list.data.items.map((r) => (
            <RecordCard key={r.id} title={`${r.branch ?? "All branches"} · ${shortDate(r.as_of)}`} subtitle={`${r.reference} · counted ${money(r.counted)} · books ${money(r.system_balance)}`}
              amount={<span className={cn("tabular-nums font-semibold", Number(r.variance) !== 0 ? "text-(--error)" : "text-(--success)")}>{Number(r.variance) === 0 ? "Matched" : money(r.variance)}</span>}
              status={<Badge tone={STATUS[r.status][1]}>{STATUS[r.status][0]}</Badge>}
              meta={r.can_review ? <span className="flex gap-1.5"><Button size="sm" variant="secondary" onClick={() => setReturning(r)}>Return</Button><Button size="sm" onClick={() => signOff(r)}>Sign off</Button></span> : undefined} />))}
          </CardList>
          <TableWrap className="hidden sm:block">
            <table>
              <thead><tr><th>Count</th><th>Branch</th><th>Day</th><th className="text-right">Books</th><th className="text-right">Counted</th><th className="text-right">Variance</th><th>Explanation</th><th>Status</th><th className="text-right"><span className="sr-only">Sign-off</span></th></tr></thead>
              <tbody>{list.data.items.map((r) => (
                <tr key={r.id} className={Number(r.variance) !== 0 ? "bg-(--error)/5" : undefined}>
                  <td className="font-mono text-xs">{r.reference}{r.deposit_reference && <span className="block font-sans text-[11px] text-muted">{r.deposit_reference}</span>}</td>
                  <td>{r.branch ?? "All"}</td><td className="whitespace-nowrap">{shortDate(r.as_of)}</td><td className="text-right tabular-nums">{money(r.system_balance)}</td>
                  <td className="text-right tabular-nums">{money(r.counted)}</td>
                  <td className={cn("text-right tabular-nums font-semibold", Number(r.variance) !== 0 ? "text-(--error)" : "text-(--success)")}>{Number(r.variance) === 0 ? "—" : money(r.variance)}</td>
                  <td className="max-w-64"><span className="line-clamp-2" title={r.explanation ?? undefined}>{r.explanation ?? "—"}</span>{r.review_comment && <span className="block text-xs text-muted">Reviewer: {r.review_comment}</span>}</td>
                  <td><Badge tone={STATUS[r.status][1]}>{STATUS[r.status][0]}</Badge><span className="block text-[11px] text-muted">{r.prepared_by}{r.reviewed_by ? ` → ${r.reviewed_by}` : ""}</span></td>
                  <td className="whitespace-nowrap text-right">{r.can_review && <span className="inline-flex gap-1.5">
                    <Button size="sm" variant="secondary" onClick={() => setReturning(r)}>Return</Button>
                    <Button size="sm" loading={review.isPending && review.variables?.id === r.id} onClick={() => signOff(r)}>Sign off</Button></span>}</td></tr>))}</tbody>
            </table>
          </TableWrap>
          <Pagination page={page} pageSize={20} total={list.data.total} onPageChange={setPage} itemLabel="counts" className="rounded-xl border border-border bg-card" />
        </>}
        {!can?.reconcile && options.data && <Empty>Only branch managers and finance can count and sign off cash.</Empty>}
      </div>
      <ReasonDialog open={!!returning} title="Return this count" message="Say what must be checked again. The count stays on record." confirmLabel="Return count"
        onClose={() => setReturning(null)} onConfirm={async (comment) => { await review.mutateAsync({ id: returning!.id, action: "return", comment }); }} />
    </div>
  );
}
