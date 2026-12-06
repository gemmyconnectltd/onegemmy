"use client";

import { Suspense, useState } from "react";
import { Badge, CardList, DepositBadge, Empty, Panel, RecordCard, Segments, shortDate, todayISO, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary, FormRow, FormSection, MoneyField } from "@/components/ui/FormKit";
import { Pagination } from "@/components/ui/Pagination";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { useAppConfig } from "@/lib/appConfig";
import { apiErrorMessage } from "@/lib/api/errors";
import { cashControlApi, newClientKey, useCashMutation, useCashOptions, useCashPreview, useCashReconciliations, type Reconciliation } from "@/lib/api/cashControl";
import { cn } from "@/lib/utils";

export default function CashReconciliationPage() {
  return <Suspense fallback={null}><Reconcile /></Suspense>;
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
