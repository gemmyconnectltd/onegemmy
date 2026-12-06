"use client";

import { useState } from "react";
import { Empty, Panel, shortDate, todayISO, useCashMoney } from "@/components/cash/shared";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { apiErrorMessage } from "@/lib/api/errors";
import { cashControlApi, newClientKey, useCashMutation, useCashOptions, useCashPreview, useCashReconciliations, type Reconciliation } from "@/lib/api/cashControl";

const STATUS: Record<Reconciliation["status"], [string, string]> = { submitted: ["Waiting for sign-off", "pesaa-badge-warning"], signed_off: ["Signed off", "pesaa-badge-success"], returned: ["Returned", "pesaa-badge-error"] };

/** A physical count against the books. A difference is explained and signed off by finance; it is never adjusted away here. */
export default function CashReconciliationPage() {
  const money = useCashMoney();
  const options = useCashOptions();
  const [branch, setBranch] = useState("");
  const [asOf, setAsOf] = useState(todayISO());
  const [counted, setCounted] = useState("");
  const [reference, setReference] = useState("");
  const [explanation, setExplanation] = useState("");
  const [key, setKey] = useState(newClientKey);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [returning, setReturning] = useState<Reconciliation | null>(null);
  const preview = useCashPreview(asOf, branch || null, !!options.data?.can.reconcile);
  const list = useCashReconciliations({}, page, 20);
  const save = useCashMutation(cashControlApi.reconcile);
  const review = useCashMutation(({ id, action, comment }: { id: string; action: "sign_off" | "return"; comment?: string }) => cashControlApi.reviewReconciliation(id, action, comment));
  const system = Number(preview.data?.system_balance ?? 0);
  const variance = counted === "" ? null : Number(counted) - system;
  const problem = counted === "" ? "Enter the cash counted" : variance !== null && Math.abs(variance) > 0.004 && explanation.trim().length < 10 ? "Explain the difference (at least 10 characters)" : null;
  const submit = async () => {
    if (problem) return;
    setError("");
    try {
      await save.mutateAsync({ client_key: key, branch_id: branch || null, as_of: asOf, counted: Number(counted).toFixed(2), deposit_reference: reference.trim() || undefined, explanation: explanation.trim() || undefined });
      setCounted(""); setReference(""); setExplanation(""); setKey(newClientKey());
    } catch (cause) { setError(apiErrorMessage(cause)); }
  };
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,420px)_1fr]">
      <Panel title="Count the cash">
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            {options.data?.can.sees_all && <Field label="Branch"><Select value={branch} onChange={(e) => setBranch(e.target.value)}><option value="">{options.data.branches.length === 1 ? options.data.branches[0].name : "All branches"}</option>{options.data.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>}
            <Field label="Counted on"><Input type="date" max={todayISO()} value={asOf} onChange={(e) => setAsOf(e.target.value)} /></Field>
          </div>
          <dl className="grid grid-cols-3 gap-2 rounded-xl border border-border bg-surface p-3 text-sm">
            <div><dt className="text-xs text-muted">Books (cash on hand)</dt><dd className="font-semibold tabular-nums">{preview.data ? money(preview.data.system_balance) : "—"}</dd></div>
            <div><dt className="text-xs text-muted">Undeposited sales cash</dt><dd className="font-semibold tabular-nums">{preview.data ? money(preview.data.undeposited) : "—"}</dd></div>
            <div><dt className="text-xs text-muted">Deposits confirmed that day</dt><dd className="font-semibold tabular-nums">{preview.data ? money(preview.data.deposits_confirmed) : "—"}</dd></div>
          </dl>
          {preview.isError && <p className="text-xs text-(--error)">{apiErrorMessage(preview.error)}</p>}
          <Field label="Cash counted" required><Input type="number" inputMode="decimal" min={0} step="any" className="text-right tabular-nums" value={counted} onChange={(e) => setCounted(e.target.value)} /></Field>
          {variance !== null && <p className={`text-sm font-semibold ${Math.abs(variance) < 0.005 ? "text-(--success)" : "text-(--error)"}`}>{Math.abs(variance) < 0.005 ? "The count matches the books" : `Difference ${money(variance)} (${variance > 0 ? "more" : "less"} than the books)`}</p>}
          <Field label="Deposit slip or bank reference"><Input value={reference} maxLength={100} onChange={(e) => setReference(e.target.value)} /></Field>
          <Field label="Explanation" required={variance !== null && Math.abs(variance) > 0.004} hint="Why the count differs. The books are not changed: a correction is posted separately by an authorised person.">
            <Textarea rows={3} value={explanation} maxLength={2000} onChange={(e) => setExplanation(e.target.value)} /></Field>
          {(error || problem) && <p role={error ? "alert" : "status"} className={`text-xs ${error ? "text-(--error)" : "text-muted"}`}>{error || problem}</p>}
          <Button className="w-full" disabled={!!problem || !options.data?.can.reconcile} loading={save.isPending} loadingLabel="Saving…" onClick={submit}>Submit count for sign-off</Button>
        </div>
      </Panel>
      <Panel title="Cash counts">
        <TableState loading={list.isLoading} error={list.error} onRetry={() => list.refetch()} empty={!list.data?.items.length} title="No cash counts yet" hint="Count the till and compare it with the books." />
        {!!list.data?.items.length && (
          <TableWrap>
            <table>
              <thead><tr><th>Count</th><th>Branch</th><th>Day</th><th className="text-right">Books</th><th className="text-right">Counted</th><th className="text-right">Difference</th><th>Explanation</th><th>Status</th><th className="text-right">Sign-off</th></tr></thead>
              <tbody>{list.data.items.map((r) => (
                <tr key={r.id}><td className="font-mono text-xs">{r.reference}</td><td>{r.branch ?? "All"}</td><td>{shortDate(r.as_of)}</td><td className="text-right tabular-nums">{money(r.system_balance)}</td>
                  <td className="text-right tabular-nums">{money(r.counted)}</td><td className={`text-right tabular-nums font-semibold ${Number(r.variance) !== 0 ? "text-(--error)" : "text-(--success)"}`}>{money(r.variance)}</td>
                  <td className="max-w-64 truncate" title={r.explanation ?? undefined}>{r.explanation ?? "—"}{r.review_comment ? ` · ${r.review_comment}` : ""}</td>
                  <td><span className={`pesaa-badge ${STATUS[r.status][1]}`}>{STATUS[r.status][0]}</span><span className="block text-[11px] text-muted">{r.prepared_by}{r.reviewed_by ? ` → ${r.reviewed_by}` : ""}</span></td>
                  <td className="whitespace-nowrap text-right">{r.can_review && <span className="inline-flex gap-1.5">
                    <Button size="sm" variant="secondary" onClick={() => setReturning(r)}>Return</Button>
                    <Button size="sm" loading={review.isPending && review.variables?.id === r.id} onClick={() => review.mutateAsync({ id: r.id, action: "sign_off" }).catch((e) => setError(apiErrorMessage(e)))}>Sign off</Button></span>}</td></tr>))}</tbody>
            </table>
            <Pagination page={page} pageSize={20} total={list.data.total} onPageChange={setPage} itemLabel="counts" />
          </TableWrap>
        )}
        {!options.data?.can.reconcile && <Empty>Only branch managers and finance can count and sign off cash.</Empty>}
      </Panel>
      <ReasonDialog open={!!returning} title="Return this count" message="Say what must be checked again. The count stays on record." confirmLabel="Return count"
        onClose={() => setReturning(null)} onConfirm={async (comment) => { await review.mutateAsync({ id: returning!.id, action: "return", comment }); }} />
    </div>
  );
}
