"use client";

import { useState, type ReactNode } from "react";
import { Check, Download, HelpCircle, Paperclip, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary, FormRow, FormSection } from "@/components/ui/FormKit";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { apiErrorMessage } from "@/lib/api/errors";
import { cashControlApi, useCashCase, useCashCollection, useCashDeposit, useCashMutation, type CaseDetail } from "@/lib/api/cashControl";
import { DepositDrawer } from "./DepositDrawer";
import { TillView } from "./TillDrawers";
import { Amount, CaseBadge, CollectionBadge, DepositBadge, DepositedBar, Timeline, dateTime, daysLabel, plural, progressLabel, reviewLabel, shortDate, todayISO, useCashMoney, useRecordLinks } from "./shared";

/** Collection, deposit and retained-cash details, opened from ?collection= / ?deposit= / ?case= on any page of the section. */
export function RecordDrawers() {
  const links = useRecordLinks();
  return (
    <>
      {links.collection && <CollectionDrawer id={links.collection} onClose={() => links.openCollection(null)} onOpenDeposit={links.openDeposit} onOpenCase={links.openCase} />}
      {links.deposit && <DepositDetailDrawer id={links.deposit} onClose={() => links.openDeposit(null)} onOpenCase={links.openCase} />}
      {links.till && (
        <Drawer open onClose={() => links.openTill(null)} size="wide" title="Till session">
          <div className="p-4 sm:p-5"><TillView id={links.till} onOpenDeposit={links.openDeposit} /></div>
        </Drawer>
      )}
      {links.case && (
        <Drawer open onClose={() => links.openCase(null)} size="wide" title="Retained cash">
          <div className="p-4 sm:p-5"><CaseView id={links.case} onOpenDeposit={links.openDeposit} /></div>
        </Drawer>
      )}
    </>
  );
}

export function Fact({ label, children }: { label: string; children: ReactNode }) {
  return <div className="min-w-0"><dt className="text-xs text-muted">{label}</dt><dd className="mt-0.5 break-words text-sm font-medium">{children}</dd></div>;
}

function Hero({ label, value, tone, children }: { label: string; value: string; tone?: "held" | "overdue" | "clear"; children?: ReactNode }) {
  const color = tone === "overdue" ? "text-(--error)" : tone === "held" ? "text-(--warning)" : tone === "clear" ? "text-(--success)" : "text-foreground";
  return (
    <div className="rounded-xl border border-border bg-surface p-4">
      <p className="text-xs font-medium text-muted">{label}</p>
      <p className={`mt-1 text-2xl font-extrabold tracking-tight tabular-nums ${color}`}>{value}</p>
      {children}
    </div>
  );
}

function Section({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return <section className="space-y-2"><div className="flex items-center justify-between gap-2"><h3 className="text-sm font-semibold">{title}</h3>{action}</div>{children}</section>;
}

function FileLink({ label, onDownload, onUpload, canUpload }: { label: string | null; onDownload: () => void; onUpload: (f: File) => void; canUpload: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      {label ? <Button variant="secondary" size="sm" onClick={onDownload}><Download aria-hidden />{label}</Button> : <span className="text-sm text-muted">Nothing attached</span>}
      {canUpload && <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-semibold text-accent hover:underline"><Paperclip size={14} aria-hidden />{label ? "Replace" : "Attach"}
        <input type="file" className="sr-only" accept="application/pdf,image/png,image/jpeg,image/webp" onChange={(e) => { const f = e.target.files?.[0]; if (f) onUpload(f); e.target.value = ""; }} /></label>}
    </div>
  );
}

function Loading() {
  return <div className="space-y-3" aria-busy><Skeleton className="h-24" /><Skeleton className="h-16" /><Skeleton className="h-40" /></div>;
}

// ── One collection ───────────────────────────────────────────────────────────

function CollectionDrawer({ id, onClose, onOpenDeposit, onOpenCase }: { id: string; onClose: () => void; onOpenDeposit: (id: string) => void; onOpenCase: (id: string) => void }) {
  const money = useCashMoney();
  const q = useCashCollection(id);
  const c = q.data;
  return (
    <Drawer open onClose={onClose} size="xl" title={c ? `Cash sale ${c.sale}` : "Cash collection"} description={c ? `${c.receipt} · ${dateTime(c.paid_at)}` : undefined}>
      <div className="p-4 sm:p-5">{q.isLoading ? <Loading /> : q.isError || !c ? <LoadError error={q.error} onRetry={() => q.refetch()} /> : (
        <div className="space-y-5">
          <Hero label="Available to deposit" value={money(c.available)} tone={Number(c.available) > 0 ? "held" : "clear"}>
            <div className="mt-3"><DepositedBar collected={Number(c.collected)} deposited={Number(c.banked)} held={Number(c.outstanding)} /></div>
          </Hero>
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            <Fact label="Cash collected">{money(c.collected)}</Fact><Fact label="Deposited">{money(c.banked)}</Fact>
            <Fact label="Waiting for finance">{money(c.pending)}</Fact><Fact label="Cashier">{c.cashier ?? "—"}</Fact>
            <Fact label="Branch">{c.branch ?? "—"}</Fact><Fact label="Business day">{shortDate(c.business_date)}</Fact>
          </dl>
          <div className="flex items-center gap-2"><CollectionBadge status={c.status} /></div>
          <Section title="Deposits of this cash">
            {c.deposits.length ? <ul className="divide-y divide-border rounded-xl border border-border">{c.deposits.map((d) => (
              <li key={d.id}><button type="button" onClick={() => onOpenDeposit(d.id)} className="flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left hover:bg-surface">
                <span><span className="font-mono text-xs font-semibold">{d.reference}</span><span className="block text-xs text-muted">{shortDate(d.deposit_date)}{d.bank_reference ? ` · ${d.bank_reference}` : ""}</span></span>
                <span className="flex items-center gap-2"><DepositBadge status={d.status} /><Amount value={d.amount} /></span></button></li>))}</ul>
              : <p className="text-sm text-muted">None of this cash has been deposited yet.</p>}
          </Section>
          {c.case && <Section title="Retained cash for this batch">
            <button type="button" onClick={() => onOpenCase(c.case!.id)} className="flex w-full items-center justify-between gap-3 rounded-xl border border-border px-3 py-2.5 text-left hover:bg-surface">
              <span><span className="font-mono text-xs font-semibold">{c.case.reference}</span><span className="block text-xs text-muted">{c.case.reason_label} · expected {shortDate(c.case.expected_date)}</span></span>
              <span className="flex flex-col items-end gap-1"><Amount value={c.case.outstanding} tone={c.case.overdue ? "overdue" : "held"} /><CaseBadge c={c.case} /></span></button>
          </Section>}
        </div>)}</div>
    </Drawer>
  );
}

// ── One deposit ──────────────────────────────────────────────────────────────

function DepositDetailDrawer({ id, onClose, onOpenCase }: { id: string; onClose: () => void; onOpenCase: (id: string) => void }) {
  const money = useCashMoney();
  const q = useCashDeposit(id);
  const decide = useCashMutation(({ action, reason }: { action: "confirm" | "reject" | "reverse"; reason?: string }) => cashControlApi.decideDeposit(id, action, reason));
  const attach = useCashMutation((file: File) => cashControlApi.attachSlip(id, file));
  const [ask, setAsk] = useState<"reject" | "reverse" | null>(null);
  const [error, setError] = useState("");
  const d = q.data;
  const run = async (action: "confirm" | "reject" | "reverse", reason?: string) => { setError(""); await decide.mutateAsync({ action, reason }); };
  return (
    <Drawer open onClose={onClose} size="xl" title={d ? `Deposit ${d.reference}` : "Deposit"} description={d ? `${shortDate(d.deposit_date)} · ${d.branch ?? "No branch"}` : undefined}
      footer={d && (d.can.confirm || d.can.reverse) ? <div className="flex flex-col gap-2">
        {error && <p role="alert" className="text-xs text-(--error)">{error}</p>}
        <div className="flex gap-2">
          {d.can.reject && <Button variant="secondary" className="flex-1" onClick={() => setAsk("reject")}>Reject</Button>}
          {d.can.confirm && <Button className="flex-1" loading={decide.isPending} loadingLabel="Confirming…" onClick={() => run("confirm").catch((e) => setError(apiErrorMessage(e)))}>Confirm against the bank</Button>}
          {d.can.reverse && <Button variant="destructive" className="flex-1" onClick={() => setAsk("reverse")}>Reverse deposit</Button>}
        </div></div> : undefined}>
      <div className="p-4 sm:p-5">{q.isLoading ? <Loading /> : q.isError || !d ? <LoadError error={q.error} onRetry={() => q.refetch()} /> : (
        <div className="space-y-5">
          <Hero label={`Deposited into ${d.bank_account ?? "the bank"}`} value={money(d.amount)} tone={d.status === "confirmed" ? "clear" : undefined}>
            <div className="mt-2 flex flex-wrap items-center gap-2"><DepositBadge status={d.status} />
              {d.journal && <span className="font-mono text-xs text-muted">Journal {d.journal}</span>}{d.reversal_journal && <span className="font-mono text-xs text-muted">· reversed by {d.reversal_journal}</span>}</div>
          </Hero>
          <dl className="grid grid-cols-2 gap-4">
            <Fact label="From">{d.cash_account ?? "—"}</Fact><Fact label="Bank reference">{d.bank_reference ?? "—"}</Fact>
            <Fact label="Recorded by">{d.created_by ?? "—"} · {dateTime(d.created_at)}</Fact>
            {d.confirmed_by && <Fact label="Confirmed by">{d.confirmed_by} · {dateTime(d.confirmed_at)}</Fact>}
            {d.reversed_by && <Fact label="Reversed by">{d.reversed_by} · {dateTime(d.reversed_at)}</Fact>}
            {d.reason && <div className="col-span-2"><Fact label={d.status === "reversed" ? "Reversal reason" : "Reason"}>{d.reason}</Fact></div>}
            {d.notes && <div className="col-span-2"><Fact label="Notes">{d.notes}</Fact></div>}
          </dl>
          <Section title="Deposit slip">
            <FileLink label={d.slip?.name ?? null} onDownload={() => cashControlApi.slip(d.id, d.slip!.name)} canUpload={d.can.attach} onUpload={(f) => attach.mutateAsync(f).catch((x) => setError(apiErrorMessage(x)))} />
          </Section>
          <Section title={`Cash this deposit banks · ${plural(d.allocations.length, "sale")}`}>
            <ul className="divide-y divide-border rounded-xl border border-border">{d.allocations.map((a) => (
              <li key={a.payment_id} className="flex items-center justify-between gap-3 px-3 py-2.5 text-sm"><span className="min-w-0"><span className="font-mono text-xs font-semibold">{a.sale}</span><span className="block truncate text-xs text-muted">{a.receipt} · {a.cashier ?? "—"} · {dateTime(a.paid_at)}</span></span><Amount value={a.amount} /></li>))}</ul>
          </Section>
          {d.cases.length > 0 && <Section title="Retained cash cases">
            <div className="flex flex-wrap gap-2">{d.cases.map((c) => <Button key={c.id} variant="secondary" size="sm" onClick={() => onOpenCase(c.id)}>{c.reference}</Button>)}</div></Section>}
        </div>)}</div>
      <ReasonDialog open={ask !== null} title={ask === "reverse" ? "Reverse this deposit" : "Reject this deposit"} danger={ask === "reverse"} minLength={5}
        message={ask === "reverse" ? "A reversing journal moves the money back to cash on hand. The deposit and its history stay; the cash becomes undeposited again." : "The cash this deposit named becomes available to deposit again."}
        confirmLabel={ask === "reverse" ? "Reverse deposit" : "Reject deposit"} onClose={() => setAsk(null)} onConfirm={(reason) => run(ask!, reason)} />
    </Drawer>
  );
}

// ── Retained cash (one case) ─────────────────────────────────────────────────

/** Everything a manager needs to decide, and everything a cashier needs to answer, in one view. Used in the drawer and inline in Approvals. */
export function CaseView({ id, onOpenDeposit }: { id: string; onOpenDeposit: (id: string) => void }) {
  const q = useCashCase(id);
  if (q.isLoading) return <Loading />;
  if (q.isError || !q.data) return <LoadError error={q.error} onRetry={() => q.refetch()} />;
  return <CaseBody c={q.data} onOpenDeposit={onOpenDeposit} />;
}

function CaseBody({ c, onOpenDeposit }: { c: CaseDetail; onOpenDeposit: (id: string) => void }) {
  const money = useCashMoney();
  const decide = useCashMutation(({ action, comment }: { action: "approve" | "reject" | "clarify"; comment?: string }) => cashControlApi.decideCase(c.id, action, comment));
  const respond = useCashMutation((body: { comment: string; expected_date?: string | null; resubmit?: boolean }) => cashControlApi.respondCase(c.id, body));
  const submit = useCashMutation(() => cashControlApi.submitCase(c.id));
  const attach = useCashMutation((file: File) => cashControlApi.attachEvidence(c.id, file));
  const [decision, setDecision] = useState<"reject" | "clarify" | null>(null);
  const [comment, setComment] = useState("");
  const [note, setNote] = useState("");
  const [newDate, setNewDate] = useState("");
  const [noting, setNoting] = useState(false);
  const [tab, setTab] = useState<"history" | "deposits" | "sales">("history");
  const [depositing, setDepositing] = useState(false);
  const [error, setError] = useState("");
  const outstanding = Number(c.outstanding);
  const answering = c.status === "open" && (c.review_status === "rejected" || c.review_status === "clarification");
  const commentNeeded = c.comment_required_from != null && Number(c.retained) >= Number(c.comment_required_from);

  const act = async (action: "approve" | "reject" | "clarify") => {
    setError("");
    if (action !== "approve" && comment.trim().length < 3) { setError("Add a comment for the cashier"); return; }
    if (action === "approve" && commentNeeded && comment.trim().length < 3) { setError(`Add a comment: approving ${money(c.comment_required_from)} or more needs one`); return; }
    try { await decide.mutateAsync({ action, comment: comment.trim() || undefined }); setComment(""); setDecision(null); } catch (e) { setError(apiErrorMessage(e)); }
  };
  const answer = async () => {
    setError("");
    try { await respond.mutateAsync({ comment: note.trim(), expected_date: newDate || null, resubmit: true }); setNote(""); setNewDate(""); setNoting(false); } catch (e) { setError(apiErrorMessage(e)); }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><p className="font-mono text-xs font-semibold text-muted">{c.reference}</p><p className="text-sm font-semibold">{c.cashier ?? "Unassigned"} · {c.branch ?? "No branch"}</p></div>
        <CaseBadge c={c} />
      </div>

      <Hero label={outstanding > 0 ? "Still held" : "All deposited"} value={money(c.outstanding)} tone={c.overdue ? "overdue" : outstanding > 0 ? "held" : "clear"}>
        <p className="mt-1 text-xs text-muted">{money(c.collected)} collected on {shortDate(c.business_date)} · {money(c.banked)} deposited to date · {money(c.retained)} held when the case was opened</p>
        <div className="mt-3"><DepositedBar collected={Number(c.collected)} deposited={Number(c.banked)} held={outstanding} compact /></div>
      </Hero>

      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        <Fact label="Review">{reviewLabel(c.review_status)}</Fact>
        <Fact label="Deposit progress">{progressLabel(c.deposit_progress)} · {money(c.deposited)} of {money(c.retained)}</Fact>
        <Fact label="Reason">{c.reason_label}</Fact>
        <Fact label="Expected deposit">{shortDate(c.expected_date)}{c.overdue && <span className="text-(--error)"> · overdue</span>}</Fact>
        <Fact label="Age">{daysLabel(c.age_days)}</Fact>
        <Fact label="Cashier">{c.cashier ?? "—"}</Fact>
        <Fact label="Reviewing manager">{c.needs_review ? c.reviewer ?? "—" : "Below the review threshold"}</Fact>
        <Fact label="Prepared by">{c.prepared_by ?? "—"}</Fact>
      </dl>
      <div className="rounded-xl border border-border p-4"><p className="text-xs text-muted">Explanation, as first given</p><p className="mt-1 whitespace-pre-line text-sm">{c.explanation}</p></div>

      <Section title={`Evidence${c.evidence_required ? " · required" : ""}`}>
        <FileLink label={c.evidence?.name ?? null} onDownload={() => cashControlApi.evidence(c.id, c.evidence!.name)} canUpload={c.can.respond}
          onUpload={(f) => attach.mutateAsync(f).catch((x) => setError(apiErrorMessage(x)))} />
      </Section>

      <FormErrorSummary errors={error} />

      {c.can.submit && <Button onClick={() => submit.mutateAsync(undefined).catch((e) => setError(apiErrorMessage(e)))} loading={submit.isPending}>Submit for review</Button>}

      {c.review_blocked && c.status === "open" && c.review_status === "pending_review" && (
        <p role="note" className="rounded-xl border border-border bg-surface px-4 py-3 text-sm text-muted">{c.review_blocked}{c.escalated && !c.reviewer ? " This case is escalated to the owner." : ""}</p>
      )}
      {c.can.review && (
        <section className="space-y-3 rounded-xl border border-accent/40 bg-accent/5 p-4 sm:p-5" aria-label="Decision">
          <h3 className="text-sm font-semibold">Your decision</h3>
          {decision ? (
            <>
              <Field label={decision === "reject" ? "Why is it rejected?" : "What should the cashier clarify?"} required>
                <Textarea rows={2} autoFocus value={comment} maxLength={2000} onChange={(e) => setComment(e.target.value)} /></Field>
              <div className="flex flex-wrap gap-2">
                <Button variant={decision === "reject" ? "destructive" : "default"} loading={decide.isPending} onClick={() => act(decision)}>{decision === "reject" ? "Reject" : "Send request"}</Button>
                <Button variant="ghost" onClick={() => { setDecision(null); setComment(""); setError(""); }}>Cancel</Button>
              </div>
            </>
          ) : (
            <>
            <Field label={commentNeeded ? "Comment" : "Comment (optional)"} required={commentNeeded}
              hint={commentNeeded ? `Required: approving ${money(c.comment_required_from)} or more needs a comment` : "Kept in the case history with your decision"}>
              <Textarea rows={2} value={comment} maxLength={2000} onChange={(e) => setComment(e.target.value)} /></Field>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => act("approve")} loading={decide.isPending && decide.variables?.action === "approve"} loadingLabel="Approving…"><Check aria-hidden />Approve</Button>
              <Button variant="secondary" onClick={() => setDecision("clarify")}><HelpCircle aria-hidden />Request clarification</Button>
              <Button variant="destructive" onClick={() => setDecision("reject")}><X aria-hidden />Reject</Button>
            </div>
            </>
          )}
        </section>
      )}

      {c.can.respond && (answering || noting) && (
        <form className="space-y-4 rounded-xl border border-border p-4 sm:p-5" aria-label="Reply" onSubmit={(e) => { e.preventDefault(); void answer(); }}>
          <FormSection variant="plain" title={answering ? "Answer the reviewer" : "Add a note"}>
            <FormRow><Field label="Note" required><Textarea rows={2} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} /></Field></FormRow>
            <Field label="New expected deposit date" hint="Optional: leave empty to keep it"><Input type="date" min={todayISO()} value={newDate} onChange={(e) => setNewDate(e.target.value)} /></Field>
          </FormSection>
          <FormActions onCancel={answering ? undefined : () => setNoting(false)} submitLabel={answering ? "Send and resubmit" : "Save note"} busy={respond.isPending} disabled={note.trim().length < 3} />
        </form>
      )}
      {c.can.respond && !answering && !noting && (
        <div className="flex flex-wrap gap-2">
          {outstanding > 0 && <Button onClick={() => setDepositing(true)}>Deposit the cash held</Button>}
          <Button variant="secondary" onClick={() => setNoting(true)}>Add a note or new date</Button>
        </div>
      )}

      <div>
        <div role="tablist" aria-label="Case records" className="flex gap-4 border-b border-border">
          {([["history", `History`], ["deposits", `Deposits (${c.deposits.length})`], ["sales", `Cash sales (${c.collections.length})`]] as const).map(([k, label]) => (
            <button key={k} role="tab" type="button" aria-selected={tab === k} onClick={() => setTab(k)}
              className={`-mb-px border-b-2 pb-2 text-xs font-semibold ${tab === k ? "border-accent text-accent" : "border-transparent text-muted hover:text-foreground"}`}>{label}</button>))}
        </div>
        <div className="pt-4">
          {tab === "history" ? <div className="space-y-4">
              {c.reviews.length > 0 && <ul className="divide-y divide-border rounded-xl border border-border" aria-label="Review decisions">{c.reviews.map((rv) => (
                <li key={rv.id} className="px-3 py-2.5 text-sm"><span className="font-semibold">{rv.decision === "clarification" ? "Clarification requested" : rv.decision === "approved" ? "Approved" : "Rejected"}</span>
                  <span className="text-muted"> · {rv.reviewer ?? "—"} · {dateTime(rv.reviewed_at)}</span>{rv.comments && <span className="mt-0.5 block">{rv.comments}</span>}</li>))}</ul>}
              <Timeline events={c.events} /></div>
            : tab === "deposits" ? (c.deposits.length ? <ul className="divide-y divide-border rounded-xl border border-border">{c.deposits.map((d) => (
              <li key={d.id}><button type="button" onClick={() => onOpenDeposit(d.id)} className="flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left hover:bg-surface">
                <span><span className="font-mono text-xs font-semibold">{d.reference}</span><span className="block text-xs text-muted">{shortDate(d.deposit_date)}{d.bank_reference ? ` · ${d.bank_reference}` : ""}</span></span>
                <span className="flex items-center gap-2"><DepositBadge status={d.status} /><Amount value={d.for_batch} /></span></button></li>))}</ul> : <p className="text-sm text-muted">No deposits from this batch yet.</p>)
            : <ul className="divide-y divide-border rounded-xl border border-border">{c.collections.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-3 px-3 py-2.5 text-sm"><span><span className="font-mono text-xs font-semibold">{r.sale}</span><span className="block text-xs text-muted">{r.receipt} · {dateTime(r.paid_at)}</span></span>
                <span className="flex items-center gap-2"><CollectionBadge status={r.status} /><Amount value={r.collected} /></span></li>))}</ul>}
        </div>
      </div>
      <DepositDrawer open={depositing} onClose={() => setDepositing(false)} initialBatches={[`${c.business_date}~${c.branch_id ?? "-"}~${c.cashier_id ?? "-"}`]} />
    </div>
  );
}
