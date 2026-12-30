"use client";

import { useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormErrorSummary, MoneyField } from "@/components/ui/FormKit";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { useAppConfig } from "@/lib/appConfig";
import type { ApiInsuranceClaim, InsuranceClaimAction } from "@/lib/api";
import { useDecideInsuranceClaim, usePayInsuranceClaim, usePharmacyInsuranceClaim, useReverseInsuranceClaimPayment, useSaveInsuranceClaimNotes, useSubmitInsuranceClaim } from "@/lib/api/hooks";
import { useCan } from "@/lib/can";
import { businessDay, fmtDate } from "@/lib/date";
import { askConfirm, toast } from "@/lib/feedback";
import { useSubmit } from "@/lib/useSubmit";
import { ClaimStatusBadge, PageError, dateLabel, moneyLabel, percentLabel } from "./InsuranceShared";

const PAID_BY: Record<string, string> = { bank: "Bank transfer", mobile: "Mobile money", cash: "Cash" };
type Step = "partially_approve" | "reject" | "cancel" | "pay";
const STEP_TITLE: Record<Step, string> = { partially_approve: "The insurer accepted part of it", reject: "The insurer refused it", cancel: "Withdraw this claim", pay: "Record the insurer's payment" };
const today = () => businessDay(new Date()) ?? "";

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="flex items-start justify-between gap-3"><dt className="text-muted">{label}</dt><dd className="text-right font-medium">{children}</dd></div>;
}

/** Everything about one claim, and only the next steps it allows. */
export function InsuranceClaimDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const query = usePharmacyInsuranceClaim(id);
  const claim = query.data;
  return (
    <Drawer open onClose={onClose} title={claim ? `Claim ${claim.claim_number}` : "Insurance claim"} description={claim ? `${claim.patient_name} · ${claim.provider_name}` : undefined} size="lg">
      {claim ? <ClaimDetails key={claim.id} claim={claim} /> : <div className="p-5">{query.isError ? <PageError error={query.error} fallback="The claim could not be loaded." /> : <p role="status" className="text-sm text-muted">Loading…</p>}</div>}
    </Drawer>
  );
}

function ClaimDetails({ claim }: { claim: ApiInsuranceClaim }) {
  const { currency } = useAppConfig();
  const can = useCan();
  const money = (value: number | string | null) => moneyLabel(value, currency);
  const [step, setStep] = useState<Step | null>(null);
  const [reversing, setReversing] = useState(false);
  const [notes, setNotes] = useState(claim.notes ?? "");
  const send = useSubmitInsuranceClaim();
  const decide = useDecideInsuranceClaim();
  const reverse = useReverseInsuranceClaimPayment();
  const saveNotes = useSaveInsuranceClaimNotes();
  const submitClaim = useSubmit(() => send.mutateAsync(claim.id), { success: "Claim marked as sent", errorToast: true });
  const approve = useSubmit(() => decide.mutateAsync({ id: claim.id, data: { decision: "approved" } }), { success: "Claim accepted in full", errorToast: true });
  const noteSave = useSubmit(() => saveNotes.mutateAsync({ id: claim.id, notes: notes.trim() || null }), { success: "Notes saved", errorToast: true });
  const busy = submitClaim.busy || approve.busy;
  const canDecide = can("pharmacy", "approve");
  const allowed = (action: InsuranceClaimAction) => claim.actions.includes(action) && (action === "submit" ? can("pharmacy", "update") : canDecide);
  const waiting = claim.actions.length > 0 && !claim.actions.some(allowed);

  return (
    <div className="space-y-5 p-4 text-sm sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface p-4">
        <div><p className="text-xs text-muted">Insurer covers</p><p className="text-lg font-extrabold tracking-tight sm:text-xl">{money(claim.share)}</p>{Number(claim.share) !== Number(claim.insurer_amount) && <p className="text-xs text-muted">of {money(claim.insurer_amount)} claimed</p>}</div>
        <ClaimStatusBadge status={claim.status} />
      </div>

      {!step && (claim.actions.some(allowed) ? <div className="flex flex-wrap gap-2" role="group" aria-label="Next steps">
        {allowed("submit") && <Button loading={submitClaim.busy} loadingLabel="Saving…" disabled={busy} onClick={() => void submitClaim.submit()}>Mark as sent to insurer</Button>}
        {allowed("pay") && <Button disabled={busy} onClick={() => setStep("pay")}>Record payment</Button>}
        {allowed("approve") && <Button loading={approve.busy} loadingLabel="Saving…" disabled={busy} onClick={async () => { if (await askConfirm({ title: "Accepted in full", message: `${claim.provider_name} agreed to pay ${money(claim.share)}?`, confirmLabel: "Accepted in full" })) void approve.submit(); }}>Accepted in full</Button>}
        {allowed("partially_approve") && <Button variant="outline" disabled={busy} onClick={() => setStep("partially_approve")}>Accepted in part</Button>}
        {allowed("reject") && <Button variant="outline" disabled={busy} onClick={() => setStep("reject")}>Refused</Button>}
        {allowed("cancel") && <Button variant="ghost" disabled={busy} onClick={() => setStep("cancel")}>Withdraw</Button>}
        {allowed("reverse_payment") && <Button variant="outline" disabled={busy} onClick={() => setReversing(true)}>Undo payment</Button>}
      </div> : waiting && <p className="text-xs text-muted">The next step needs someone with approval rights for Pharmacy.</p>)}
      {step && <StepForm key={step} claim={claim} step={step} currency={currency} onDone={() => setStep(null)} />}

      {claim.rejection_reason && <p className="rounded-xl border border-amber-500/40 bg-amber-500/5 p-3 text-xs"><span className="font-semibold">Reason:</span> {claim.rejection_reason}</p>}

      <section aria-label="Items on this claim" className="rounded-xl border border-border">
        <ul className="divide-y divide-border">{claim.items.map((item) => <li key={item.id} className="flex items-start justify-between gap-3 px-3 py-2.5">
          <span className="min-w-0"><span className="block break-words font-medium">{item.product_name_snapshot}</span><span className="text-xs text-muted">Quantity {Number(item.quantity)} · {percentLabel(item.insurer_percent)} covered</span></span>
          <span className="shrink-0 text-right tabular-nums"><span className="block font-medium">{money(item.insurer_amount)}</span><span className="text-xs text-muted">Patient {money(item.patient_amount)}</span></span>
        </li>)}</ul>
      </section>

      <dl className="space-y-1.5 border-t border-border pt-4">
        <Row label="Sale"><Link href={`/sales/orders?q=${encodeURIComponent(claim.order_number)}`} className="font-mono text-xs text-accent hover:underline">{claim.order_number}</Link></Row>
        <Row label="Sale date">{claim.sold_at ? fmtDate(claim.sold_at) : "—"}</Row>
        <Row label="Sale total">{money(claim.gross_amount)}</Row>
        <Row label="Patient's part at the sale">{money(claim.patient_amount)}</Row>
        {Number(claim.returned_amount) > 0 && <Row label="Taken off for returned items">{money(claim.returned_amount)}</Row>}
        <Row label="Plan">{claim.plan_name}</Row>
        <Row label="Card number"><span className="font-mono text-xs">{claim.member_number}</span></Row>
        {claim.submitted_at && <Row label="Sent on">{fmtDate(claim.submitted_at)}</Row>}
        {claim.approved_at && <Row label="Accepted on">{fmtDate(claim.approved_at)}</Row>}
        {claim.paid_amount != null && <Row label="Payment received">{money(claim.paid_amount)} · {PAID_BY[claim.payment_method ?? ""] ?? claim.payment_method} · {dateLabel(claim.paid_on)}{claim.payment_reference && <span className="block text-xs text-muted">Ref. {claim.payment_reference}</span>}</Row>}
      </dl>

      <div className="space-y-2 border-t border-border pt-4">
        <Field label="Internal notes"><Textarea rows={3} maxLength={2000} disabled={!can("pharmacy", "update")} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
        {can("pharmacy", "update") && notes.trim() !== (claim.notes ?? "") && <Button size="sm" variant="outline" loading={noteSave.busy} loadingLabel="Saving…" onClick={() => void noteSave.submit()}>Save notes</Button>}
      </div>
      <ReasonDialog open={reversing} title="Undo this payment" message={`${money(claim.paid_amount)} is taken back out of the account and the claim waits for payment again.`} confirmLabel="Undo payment" danger onClose={() => setReversing(false)}
        onConfirm={async (reason) => { await reverse.mutateAsync({ id: claim.id, reason }); toast("Payment undone"); }} />
    </div>
  );
}

function StepForm({ claim, step, currency, onDone }: { claim: ApiInsuranceClaim; step: Step; currency: string; onDone: () => void }) {
  const [amount, setAmount] = useState(step === "pay" ? String(Number(claim.share)) : "");
  const [reason, setReason] = useState("");
  const [due, setDue] = useState("");
  const [paidOn, setPaidOn] = useState(today);
  const [method, setMethod] = useState<"bank" | "mobile" | "cash">("bank");
  const [reference, setReference] = useState("");
  const decide = useDecideInsuranceClaim();
  const pay = usePayInsuranceClaim();
  const submit = useSubmit(
    async () => step === "pay" ? pay.mutateAsync({ id: claim.id, data: { amount, paid_on: paidOn, method, reference: reference.trim() || undefined } })
      : decide.mutateAsync({ id: claim.id, data: { decision: step === "partially_approve" ? "partially_approved" : step === "reject" ? "rejected" : "cancelled",
        approved_amount: step === "partially_approve" ? amount : undefined, reason: reason.trim() || undefined, patient_due_date: due || undefined } }),
    { success: step === "pay" ? "Payment recorded" : "Claim updated", onSuccess: onDone },
  );
  const refused = step === "partially_approve" ? Math.max(0, Number(claim.share) - Number(amount || 0)) : Number(claim.share);
  return (
    <form className="space-y-4 rounded-xl border border-border p-4" onSubmit={(e) => { e.preventDefault(); void submit.submit(); }}>
      <h3 className="pesaa-card-title">{STEP_TITLE[step]}</h3>
      <FormErrorSummary error={submit.error} />
      <FieldErrors errors={submit.fieldErrors}>
        <div className="grid gap-4 sm:grid-cols-2">
          {(step === "pay" || step === "partially_approve") && <div><MoneyField required label={step === "pay" ? "Amount received" : "Amount the insurer accepted"} currency={currency} value={amount} onChange={setAmount} hint={step === "pay" ? "Paid less? First record what the insurer accepted." : `Below ${moneyLabel(claim.share, currency)}`} />
            {(submit.fieldErrors.amount || submit.fieldErrors.approved_amount) && <p className="mt-1 text-xs text-(--error)">{submit.fieldErrors.amount || submit.fieldErrors.approved_amount}</p>}</div>}
          {step === "pay" ? <>
            <Field label="Received on" name="paid_on" required><Input type="date" required max={today()} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} /></Field>
            <Field label="Received by" name="method" required><Select value={method} onChange={(e) => setMethod(e.target.value as typeof method)}><option value="bank">Bank transfer</option><option value="mobile">Mobile money</option><option value="cash">Cash</option></Select></Field>
            <Field label="Reference" name="reference" required={method !== "cash"}><Input value={reference} maxLength={100} required={method !== "cash"} onChange={(e) => setReference(e.target.value)} placeholder="e.g. bank transfer number" /></Field>
          </> : <>
            <Field label="Customer pays the rest by" name="patient_due_date" hint="Two weeks from today when left empty"><Input type="date" min={today()} value={due} onChange={(e) => setDue(e.target.value)} /></Field>
            <Field label="Reason" name="reason" required className="sm:col-span-2"><Textarea required rows={2} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={step === "cancel" ? "Why the claim is withdrawn" : "What the insurer said"} /></Field>
          </>}
        </div>
      </FieldErrors>
      {step !== "pay" && refused > 0 && <p className="text-xs text-muted">{claim.patient_name} will owe <strong className="text-foreground">{moneyLabel(refused, currency)}</strong>, added to their debts.</p>}
      <div className="flex gap-2"><Button type="button" variant="secondary" disabled={submit.busy} onClick={onDone}>Back</Button><Button type="submit" loading={submit.busy} loadingLabel="Saving…">{step === "pay" ? "Record payment" : "Save"}</Button></div>
    </form>
  );
}
