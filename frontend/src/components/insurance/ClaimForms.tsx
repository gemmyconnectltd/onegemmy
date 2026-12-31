"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Badge, ClaimBadge, day, money, percent } from "@/components/insurance/shared";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { TableWrap } from "@/components/ui/Table";
import { insuranceApi, useClaim, useClaims, useInsuranceRefresh, useInsurers, type Claim, type ClaimDetail, type DecisionInput, type RemittanceInput } from "@/lib/api/insurance";
import { useCan } from "@/lib/can";
import { businessDay } from "@/lib/date";
import { toast } from "@/lib/feedback";
import { activeCurrency } from "@/lib/money";
import { useSubmit } from "@/lib/useSubmit";

const today = () => businessDay(new Date()) ?? "";
const round = (n: number) => Math.round(n * 100) / 100;

/** What the insurer still covers: the approved amount once it answered. */
const shareOf = (c: Claim) => c.approved_amount ?? c.claimed_amount;
/** An answer can be recorded until the insurer pays; an approval can still be lowered. */
export const canAnswer = (c: Claim) => c.status === "Pending" || c.status === "Submitted" || (c.status === "Approved" && c.paid_amount === 0);

/** One claim: the sale it comes from, the insurer's decision and every payment against it. */
export function ClaimDrawer({ id, onClose, canDecide, onDecide }: { id: string; onClose: () => void; canDecide: boolean; onDecide: (c: Claim) => void }) {
  const claim = useClaim(id);
  const c = claim.data;
  const [undoing, setUndoing] = useState<ClaimDetail["payments"][number] | null>(null);
  const refresh = useInsuranceRefresh();
  const row = (label: string, value: React.ReactNode) => <div className="flex justify-between gap-3 py-1.5 text-sm"><dt className="text-muted">{label}</dt><dd className="text-right">{value}</dd></div>;
  return (
    <Drawer open side="center" size="lg" onClose={onClose} title={c ? `Claim ${c.reference}` : "Claim"} description={c ? `${c.provider_name} · ${c.customer_name ?? "Patient"}` : undefined}
      footer={c && canDecide && canAnswer(c) ? <div className="flex justify-end"><Button variant={c.status === "Approved" ? "outline" : "default"} onClick={() => onDecide(c)}>{c.status === "Approved" ? "Change decision" : "Record decision"}</Button></div> : undefined}>
      <div className="space-y-4 p-4 sm:p-5">
        {claim.isLoading && <Skeleton className="h-40" />}
        {claim.isError && <LoadError error={claim.error} onRetry={() => void claim.refetch()} />}
        {c && (
          <>
            <div className="flex flex-wrap items-center gap-2"><ClaimBadge status={c.status} overdue={c.overdue} />{c.insurer_reference && <span className="text-xs text-muted">Insurer ref. {c.insurer_reference}</span>}</div>
            <dl className="divide-y divide-border rounded-xl border border-border px-4">
              {row("Sale", c.order_number ? <Link href={`/sales/orders?q=${encodeURIComponent(c.order_number)}`} className="font-mono text-xs text-primary hover:underline">{c.order_number}</Link> : "—")}
              {c.plan_name && row("Plan", c.plan_name)}
              {row("Member number", <span className="font-mono text-xs">{c.member_number}</span>)}
              {row("Sale total", money(c.sale_total))}
              {row(`Insurer's share (${percent(c.coverage_percent)})`, money(c.claimed_amount))}
              {row("Patient's part (co-pay)", money(c.copay_amount))}
              {c.returned_amount > 0 && row("Taken off for returned items", money(c.returned_amount))}
              {c.approved_amount != null && row("Approved by the insurer", money(c.approved_amount))}
              {c.rejected_amount > 0 && row("Rejected, now owed by the patient", <span className="text-(--danger)">{money(c.rejected_amount)}</span>)}
              {row("Paid by the insurer", money(c.paid_amount))}
              {row("Still owed by the insurer", <span className="font-semibold">{money(c.outstanding)}</span>)}
              {row("Claim date", day(c.claim_date))}
              {row("Due", day(c.due_date))}
              {c.submitted_at && row("Sent", day(c.submitted_at))}
              {c.rejection_reason && row("Why rejected", c.rejection_reason)}
            </dl>
            {c.items.length > 0 && (
              <section aria-label="Items on this claim">
                <h3 className="mb-2 text-sm font-semibold">Items</h3>
                <TableWrap><table><thead><tr className="text-left"><th>Item</th><th className="text-right">Covered</th><th className="text-right">Insurer</th><th className="text-right">Patient</th></tr></thead>
                  <tbody>{c.items.map((i, n) => <tr key={n}><td>{i.product_name}<span className="block text-xs text-muted">Quantity {i.quantity}</span></td><td className="text-right tabular-nums">{percent(i.coverage_percent)}</td>
                    <td className="text-right tabular-nums">{money(i.insurer_amount)}</td><td className="text-right tabular-nums">{money(i.patient_amount)}</td></tr>)}</tbody>
                </table></TableWrap>
              </section>
            )}
            <section aria-label="Insurer payments">
              <h3 className="mb-2 text-sm font-semibold">Insurer payments</h3>
              {c.payments.length === 0 ? <p className="text-sm text-muted">Nothing received yet.</p> : (
                <TableWrap><table><thead><tr className="text-left"><th>Payment</th><th>Date</th><th>Reference</th><th className="text-right">Amount</th>{canDecide && <th className="text-right"><span className="sr-only">Actions</span></th>}</tr></thead>
                  <tbody>{c.payments.map((p) => <tr key={p.id}>
                    <td>{p.reference}{p.reversed_at && <span className="block"><Badge tone="neutral">Undone</Badge></span>}{p.reversal_reason && <span className="block text-xs text-muted">{p.reversal_reason}</span>}</td>
                    <td>{day(p.paid_on)}</td><td>{p.payment_reference ?? "—"}</td><td className={`text-right tabular-nums ${p.reversed_at ? "text-muted line-through" : ""}`}>{money(p.amount)}</td>
                    {canDecide && <td className="text-right">{!p.reversed_at && <Button size="sm" variant="ghost" aria-label={`Undo payment ${p.reference}`} onClick={() => setUndoing(p)}>Undo</Button>}</td>}
                  </tr>)}</tbody>
                </table></TableWrap>
              )}
            </section>
            <ClaimNotesForm key={c.id} claim={c} />
          </>
        )}
      </div>
      <ReasonDialog open={!!undoing} title={`Undo payment ${undoing?.reference ?? ""}`} danger confirmLabel="Undo payment" onClose={() => setUndoing(null)}
        message={undoing ? `The whole ${money(undoing.total)} is taken back out of the account${undoing.claims > 1 ? `, and all ${undoing.claims} claims it covered are` : ", and this claim is"} owed again.` : ""}
        onConfirm={async (reason) => { await insuranceApi.undoPayment(undoing!.id, reason); void refresh(); toast("Payment undone."); }} />
    </Drawer>
  );
}

function ClaimNotesForm({ claim }: { claim: ClaimDetail }) {
  const can = useCan();
  const refresh = useInsuranceRefresh();
  const [notes, setNotes] = useState(claim.notes ?? "");
  const save = useSubmit(() => insuranceApi.saveNotes(claim.id, notes.trim() || null), { success: "Notes saved.", errorToast: true, onSuccess: () => { void refresh(); } });
  const allowed = can("insurance", "update");
  if (!allowed && !claim.notes) return null;
  return (
    <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); void save.submit(); }}>
      <Field label="Internal notes"><Textarea rows={2} maxLength={2000} disabled={!allowed || save.busy} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
      {allowed && notes.trim() !== (claim.notes ?? "") && <Button type="submit" size="sm" variant="outline" loading={save.busy} loadingLabel="Saving…">Save notes</Button>}
    </form>
  );
}

/** Mark the chosen claims as sent to their insurer, with the insurer's batch or claim number when there is one. */
export function SendForm({ claims, onClose, onSent }: { claims: Claim[]; onClose: () => void; onSent: () => void }) {
  const refresh = useInsuranceRefresh();
  const [reference, setReference] = useState("");
  const send = useSubmit(() => insuranceApi.submit(claims.map((c) => c.id), reference.trim() || null), {
    success: (r) => r.message || "Claims marked as sent.",
    onSuccess: () => { void refresh(); onSent(); onClose(); },
  });
  const insurers = [...new Set(claims.map((c) => c.provider_name))];
  return (
    <Drawer open side="center" size="md" onClose={() => !send.busy && onClose()} title={`Mark ${claims.length} claim${claims.length === 1 ? "" : "s"} as sent`}
      description={`${insurers.join(", ")} · ${money(claims.reduce((t, c) => t + c.claimed_amount, 0))}`}>
      <form onSubmit={(e) => { e.preventDefault(); void send.submit(); }} className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary error={send.error} />
        <FieldErrors errors={send.fieldErrors}>
          <Field label="Insurer's batch or claim number" name="insurer_reference" hint="Optional: the number the insurer gave this submission.">
            <Input maxLength={100} value={reference} onChange={(e) => setReference(e.target.value)} disabled={send.busy} /></Field>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={send.busy} submitLabel="Mark as sent" busyLabel="Saving…" />
      </form>
    </Drawer>
  );
}

/** The insurer's answer: how much of the claim it accepts. What it rejects goes back to the patient's balance on the sale. */
export function DecisionForm({ claim, onClose }: { claim: Claim; onClose: () => void }) {
  const refresh = useInsuranceRefresh();
  const share = shareOf(claim);
  const lowering = claim.status === "Approved";  // it was accepted; only a lower amount changes anything
  const [approved, setApproved] = useState(lowering ? "" : String(share));
  const [due, setDue] = useState("");
  const [reason, setReason] = useState("");
  const [reference, setReference] = useState(claim.insurer_reference ?? "");
  const [tried, setTried] = useState(false);
  const amount = Number(approved);
  const valid = approved.trim() !== "" && amount >= 0 && (lowering ? amount < share : amount <= share);
  const rejected = valid ? round(share - amount) : 0;
  const problems = {
    approved_amount: !valid ? (lowering ? `Enter less than the ${money(share)} already approved.` : `Enter an amount between 0 and the ${money(share)} claimed.`) : null,
    reason: rejected > 0 && !reason.trim() ? "Say why the insurer rejected part of it, so the patient can be told." : null,
  };
  const list = tried ? Object.values(problems).filter((p): p is string => !!p) : [];
  const decide = useSubmit((body: DecisionInput) => insuranceApi.decide(claim.id, body), {
    success: "Insurer's decision recorded.",
    onSuccess: () => { void refresh(); onClose(); },
  });
  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTried(true);
    if (Object.values(problems).some(Boolean)) return;
    void decide.submit({ approved_amount: amount, reason: reason.trim() || null, insurer_reference: reference.trim() || null, patient_due_date: rejected > 0 ? due || null : null });
  }
  return (
    <Drawer open side="center" size="md" onClose={() => !decide.busy && onClose()} title={`Insurer's decision on ${claim.reference}`}
      description={`${claim.provider_name} · ${claim.customer_name ?? "Patient"} · ${money(share)} ${lowering ? "approved" : "claimed"}`}>
      <form onSubmit={submit} noValidate className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={list} error={decide.error} />
        <FieldErrors errors={decide.fieldErrors}>
          <fieldset disabled={decide.busy} className="space-y-3">
            <div className="flex flex-wrap gap-2">
              {!lowering && <Button type="button" size="sm" variant="outline" onClick={() => setApproved(String(share))}>Approved in full</Button>}
              <Button type="button" size="sm" variant="outline" onClick={() => setApproved("0")}>Rejected in full</Button>
            </div>
            <Field label={`Amount approved (${activeCurrency().code})`} required name="approved_amount" error={tried && problems.approved_amount}>
              <Input inputMode="decimal" value={approved} onChange={(e) => setApproved(e.target.value)} /></Field>
            {rejected > 0 && (
              <p role="status" className="rounded-lg border border-(--warning)/40 bg-(--warning)/5 px-3 py-2 text-sm">
                <span className="font-semibold">{money(rejected)}</span> is rejected. It moves to {claim.customer_name ?? "the patient"}&apos;s balance on sale {claim.order_number ?? ""}.
              </p>
            )}
            <Field label="Why the insurer rejected it" required={rejected > 0} name="reason" error={tried && problems.reason}>
              <Textarea rows={2} maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Not covered, over the limit, missing prescription…" /></Field>
            {rejected > 0 && <Field label="Patient pays it by" name="patient_due_date" hint="Empty: two weeks from today."><Input type="date" min={today()} value={due} onChange={(e) => setDue(e.target.value)} /></Field>}
            <Field label="Insurer's claim number" name="insurer_reference"><Input maxLength={100} value={reference} onChange={(e) => setReference(e.target.value)} /></Field>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={decide.busy} submitLabel="Record decision" />
      </form>
    </Drawer>
  );
}

/** Money an insurer paid, spread over its open claims (the oldest first by default). Posted: the account it landed in, from Insurance Receivable. */
export function PaymentForm({ initialProvider, onClose }: { initialProvider?: string; onClose: () => void }) {
  const refresh = useInsuranceRefresh();
  const insurers = useInsurers();
  const [provider, setProvider] = useState(initialProvider ?? "");
  const open = useClaims({ status: "open", provider_id: provider || undefined }, 1, 200);
  const claims = useMemo(() => (provider ? (open.data?.items ?? []).filter((c) => c.outstanding > 0) : []).sort((a, b) => a.claim_date.localeCompare(b.claim_date)), [open.data, provider]);
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const [method, setMethod] = useState<RemittanceInput["payment_method"]>("bank");
  const [reference, setReference] = useState("");
  const [paidOn, setPaidOn] = useState(today());
  const [notes, setNotes] = useState("");
  const [tried, setTried] = useState(false);
  const lines = claims.map((c) => ({ claim: c, value: amounts[c.id] ?? "" })).filter((l) => l.value.trim() !== "");
  const total = round(lines.reduce((t, l) => t + (Number(l.value) || 0), 0));
  const bad = lines.find((l) => !(Number(l.value) > 0) || Number(l.value) > l.claim.outstanding + 0.001);
  const problems = {
    provider_id: !provider ? "Select the insurer that paid." : null,
    lines: provider && !lines.length ? "Enter what was paid on at least one claim." : null,
    line: bad ? `Claim ${bad.claim.reference}: enter an amount above 0 and no more than the ${money(bad.claim.outstanding)} it still owes.` : null,
    paid_on: !paidOn ? "Enter the date the money arrived." : null,
  };
  const list = tried ? Object.values(problems).filter((p): p is string => !!p) : [];
  const save = useSubmit((body: RemittanceInput) => insuranceApi.recordPayment(body), {
    success: (r) => `Payment ${r.data.reference} of ${money(r.data.amount)} recorded.`,
    onSuccess: () => { void refresh(); onClose(); },
  });
  const fillAll = () => setAmounts(Object.fromEntries(claims.map((c) => [c.id, String(c.outstanding)])));
  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTried(true);
    if (Object.values(problems).some(Boolean)) return;
    void save.submit({
      provider_id: provider, amount: total, payment_method: method, payment_reference: reference.trim() || null, paid_on: paidOn, notes: notes.trim() || null,
      lines: lines.map((l) => ({ claim_id: l.claim.id, amount: Number(l.value) })),
    });
  }
  return (
    <Drawer open side="center" size="wide" onClose={() => !save.busy && onClose()} title="Record an insurer payment"
      description="Enter what the insurer paid on each claim, as on its statement. The total goes to the account you choose.">
      <form onSubmit={submit} noValidate className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={list} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Insurer" required name="provider_id" error={tried && problems.provider_id}>
                <Select value={provider} onChange={(e) => { setProvider(e.target.value); setAmounts({}); }}>
                  <option value="">Select…</option>
                  {(insurers.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.outstanding ? ` · ${money(p.outstanding)} owed` : ""}</option>)}
                </Select>
              </Field>
              <Field label="Received into" required name="payment_method">
                <Select value={method} onChange={(e) => setMethod(e.target.value as RemittanceInput["payment_method"])}>
                  <option value="bank">Bank</option><option value="mobile">Mobile money</option><option value="cash">Cash</option>
                </Select>
              </Field>
              <Field label="Date received" required name="paid_on" error={tried && problems.paid_on}><Input type="date" max={today()} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} /></Field>
              <Field label="Transfer reference" name="payment_reference"><Input maxLength={100} value={reference} onChange={(e) => setReference(e.target.value)} /></Field>
              <Field label="Notes" name="notes" className="sm:col-span-2"><Input maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            </div>
            {provider && (
              <section aria-label="Claims paid">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold">Claims paid</h3>
                  {claims.length > 0 && <Button type="button" size="sm" variant="outline" onClick={fillAll}>Paid every claim in full</Button>}
                </div>
                {open.isLoading ? <Skeleton className="h-24" /> : open.isError ? <LoadError error={open.error} onRetry={() => void open.refetch()} /> :
                  claims.length === 0 ? <p className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-sm text-muted">This insurer owes nothing on open claims.</p> : (
                  <TableWrap>
                    <table>
                      <thead><tr className="text-left"><th>Claim</th><th>Patient</th><th>Due</th><th className="text-right">Still owed</th><th className="text-right">Paid now</th></tr></thead>
                      <tbody>
                        {claims.map((c) => (
                          <tr key={c.id}>
                            <td>{c.reference}<span className="block text-xs text-muted">{day(c.claim_date)}</span></td>
                            <td>{c.customer_name ?? "—"}</td>
                            <td className={c.overdue ? "text-(--danger)" : ""}>{day(c.due_date)}</td>
                            <td className="text-right tabular-nums">{money(c.outstanding)}</td>
                            <td className="text-right"><Input aria-label={`Paid now on ${c.reference}`} inputMode="decimal" className="ml-auto w-32 text-right tabular-nums"
                              value={amounts[c.id] ?? ""} onChange={(e) => setAmounts((a) => ({ ...a, [c.id]: e.target.value }))} placeholder="0" /></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </TableWrap>
                )}
              </section>
            )}
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={total > 0 ? `Record ${money(total)}` : "Record payment"} busyLabel="Recording…" sticky>
          {lines.length > 0 && <span className="mr-auto text-sm text-muted">{lines.length} claim{lines.length === 1 ? "" : "s"} · total <span className="font-semibold text-foreground">{money(total)}</span></span>}
        </FormActions>
      </form>
    </Drawer>
  );
}
