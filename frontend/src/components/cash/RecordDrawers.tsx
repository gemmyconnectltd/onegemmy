"use client";

import { useState } from "react";
import { Download, Paperclip } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Textarea } from "@/components/ui/Form";
import { LoadError } from "@/components/ui/LoadState";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { apiErrorMessage } from "@/lib/api/errors";
import { cashControlApi, useCashCase, useCashDeposit, useCashMutation, type CaseEvent } from "@/lib/api/cashControl";
import { DepositDrawer } from "./DepositDrawer";
import { CaseBadge, CollectionBadge, DepositBadge, dateTime, shortDate, todayISO, useCashMoney, useRecordLinks } from "./shared";

/** Deposit and retention-case details, opened from ?deposit= / ?case= on any Undeposited funds page. */
export function RecordDrawers() {
  const links = useRecordLinks();
  return (
    <>
      {links.deposit && <DepositDetailDrawer id={links.deposit} onClose={() => links.openDeposit(null)} onOpenCase={links.openCase} />}
      {links.case && <CaseDrawer id={links.case} onClose={() => links.openCase(null)} onOpenDeposit={links.openDeposit} />}
    </>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="min-w-0"><dt className="text-xs text-muted">{label}</dt><dd className="mt-0.5 break-words text-sm font-medium">{children}</dd></div>;
}

function Figure({ label, value, tone }: { label: string; value: string; tone?: "warning" | "success" | "error" }) {
  const color = tone === "warning" ? "text-(--warning)" : tone === "success" ? "text-(--success)" : tone === "error" ? "text-(--error)" : "text-foreground";
  return <div className="min-w-0 rounded-xl border border-border bg-card p-3"><p className="text-[11px] font-medium text-muted">{label}</p><p className={`mt-1 text-lg font-extrabold tracking-tight tabular-nums sm:text-xl ${color}`}>{value}</p></div>;
}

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
      {q.isLoading ? <p className="text-sm text-muted">Loading…</p> : q.isError || !d ? <LoadError error={q.error} onRetry={() => q.refetch()} /> : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2"><DepositBadge status={d.status} />{d.journal && <span className="font-mono text-xs text-muted">Journal {d.journal}</span>}{d.reversal_journal && <span className="font-mono text-xs text-muted">· reversed by {d.reversal_journal}</span>}</div>
          <div className="grid grid-cols-2 gap-3"><Figure label="Amount" value={money(d.amount)} tone={d.status === "confirmed" ? "success" : undefined} /><Figure label="Collections" value={String(d.allocations.length)} /></div>
          <dl className="grid grid-cols-2 gap-4">
            <Fact label="Into">{d.bank_account ?? "—"}</Fact><Fact label="From">{d.cash_account ?? "—"}</Fact>
            <Fact label="Bank reference">{d.bank_reference ?? "—"}</Fact><Fact label="Recorded by">{d.created_by ?? "—"} · {dateTime(d.created_at)}</Fact>
            {d.confirmed_by && <Fact label="Confirmed by">{d.confirmed_by} · {dateTime(d.confirmed_at)}</Fact>}
            {d.reversed_by && <Fact label="Reversed by">{d.reversed_by} · {dateTime(d.reversed_at)}</Fact>}
            {d.reason && <Fact label={d.status === "reversed" ? "Reversal reason" : "Reason"}>{d.reason}</Fact>}
            {d.notes && <Fact label="Notes">{d.notes}</Fact>}
          </dl>
          <section className="space-y-2">
            <h3 className="text-sm font-semibold">Deposit slip</h3>
            {d.slip ? <Button variant="secondary" size="sm" onClick={() => cashControlApi.slip(d.id, d.slip!.name)}><Download aria-hidden />{d.slip.name}</Button>
              : <p className="text-sm text-muted">No slip attached.</p>}
            {d.can.attach && <label className="flex items-center gap-2 text-xs font-semibold text-accent"><Paperclip size={14} aria-hidden />{d.slip ? "Replace slip" : "Attach slip"}
              <input type="file" className="sr-only" accept="application/pdf,image/png,image/jpeg,image/webp" onChange={(e) => { const f = e.target.files?.[0]; if (f) attach.mutateAsync(f).catch((x) => setError(apiErrorMessage(x))); }} /></label>}
          </section>
          <section className="space-y-2">
            <h3 className="text-sm font-semibold">Cash this deposit banks</h3>
            <ul className="divide-y divide-border rounded-xl border border-border">{d.allocations.map((a) => (
              <li key={a.payment_id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm"><span className="min-w-0"><span className="font-mono text-xs">{a.sale}</span><span className="block text-xs text-muted">{a.receipt} · {a.cashier ?? "—"} · {dateTime(a.paid_at)}</span></span><span className="tabular-nums font-semibold">{money(a.amount)}</span></li>))}</ul>
          </section>
          {d.cases.length > 0 && <section className="space-y-2"><h3 className="text-sm font-semibold">Retention cases</h3>
            <div className="flex flex-wrap gap-2">{d.cases.map((c) => <Button key={c.id} variant="secondary" size="sm" onClick={() => onOpenCase(c.id)}>{c.reference}</Button>)}</div></section>}
        </div>)}
      <ReasonDialog open={ask !== null} title={ask === "reverse" ? "Reverse this deposit" : "Reject this deposit"} danger={ask === "reverse"} minLength={5}
        message={ask === "reverse" ? "A reversing journal moves the money back to cash on hand. The deposit and its history stay; the cash becomes undeposited again." : "The cash this deposit named becomes available to deposit again."}
        confirmLabel={ask === "reverse" ? "Reverse deposit" : "Reject deposit"} onClose={() => setAsk(null)} onConfirm={(reason) => run(ask!, reason)} />
    </Drawer>
  );
}

const EVENT: Record<string, string> = {
  opened: "Opened", submitted: "Submitted for review", approved: "Approved", rejected: "Rejected", clarification: "Clarification requested",
  response: "Response", note: "Note", expected_date: "Expected date changed", deposit: "Deposit", deposit_reversed: "Deposit reversed",
  deposit_rejected: "Deposit rejected", closed: "Closed", reopened: "Reopened", evidence: "Evidence attached", escalated: "Escalated",
};

function Timeline({ events }: { events: CaseEvent[] }) {
  const money = useCashMoney();
  return (
    <ol className="space-y-3 border-l border-border pl-4">
      {events.map((e) => {
        const d = e.data ?? {};
        const extra = e.kind === "expected_date" ? `${shortDate(String(d.before))} → ${shortDate(String(d.after))}`
          : e.kind === "deposit" || e.kind === "deposit_reversed" || e.kind === "deposit_rejected" ? `${d.deposit ?? ""} · ${money(String(d.amount ?? 0))}`
          : e.kind === "opened" ? `Held ${money(String(d.retained ?? 0))} · expected ${shortDate(String(d.expected_date))}` : null;
        return (
          <li key={e.id} className="relative">
            <span className="absolute -left-[21px] top-1.5 h-2 w-2 rounded-full bg-accent" aria-hidden />
            <p className="text-sm font-semibold">{EVENT[e.kind] ?? e.kind}<span className="font-normal text-muted"> · {e.actor ?? "System"} · {dateTime(e.at)}</span></p>
            {extra && <p className="text-xs text-muted">{extra}</p>}
            {e.comment && <p className="mt-0.5 whitespace-pre-line text-sm">{e.comment}</p>}
          </li>
        );
      })}
    </ol>
  );
}

function CaseDrawer({ id, onClose, onOpenDeposit }: { id: string; onClose: () => void; onOpenDeposit: (id: string) => void }) {
  const money = useCashMoney();
  const q = useCashCase(id);
  const decide = useCashMutation(({ action, comment }: { action: "approve" | "reject" | "clarify"; comment?: string }) => cashControlApi.decideCase(id, action, comment));
  const respond = useCashMutation((body: { comment: string; expected_date?: string | null; resubmit?: boolean }) => cashControlApi.respondCase(id, body));
  const submit = useCashMutation(() => cashControlApi.submitCase(id));
  const attach = useCashMutation((file: File) => cashControlApi.attachEvidence(id, file));
  const [comment, setComment] = useState("");
  const [note, setNote] = useState("");
  const [newDate, setNewDate] = useState("");
  const [depositing, setDepositing] = useState(false);
  const [error, setError] = useState("");
  const c = q.data;
  const act = async (action: "approve" | "reject" | "clarify") => {
    setError("");
    if (action !== "approve" && comment.trim().length < 3) { setError("Add a comment explaining the decision"); return; }
    try { await decide.mutateAsync({ action, comment: comment.trim() || undefined }); setComment(""); } catch (e) { setError(apiErrorMessage(e)); }
  };
  const answer = async () => {
    setError("");
    try { await respond.mutateAsync({ comment: note.trim(), expected_date: newDate || null, resubmit: true }); setNote(""); setNewDate(""); } catch (e) { setError(apiErrorMessage(e)); }
  };
  const outstanding = c ? Number(c.outstanding) : 0;
  return (
    <Drawer open onClose={onClose} size="xl" title={c ? `Retained cash ${c.reference}` : "Retained cash"} description={c ? `${shortDate(c.business_date)} · ${c.branch ?? "No branch"} · ${c.cashier ?? "Unassigned"}` : undefined}>
      {q.isLoading ? <p className="text-sm text-muted">Loading…</p> : q.isError || !c ? <LoadError error={q.error} onRetry={() => q.refetch()} /> : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2"><CaseBadge status={c.display_status} escalated={c.escalated} /><span className="text-xs text-muted">{c.age_days} day{c.age_days === 1 ? "" : "s"} old</span></div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Figure label="Cash collected" value={money(c.collected)} /><Figure label="Deposited" value={money(c.banked)} tone="success" />
            <Figure label="Held when opened" value={money(c.retained)} /><Figure label="Still held" value={money(c.outstanding)} tone={c.overdue ? "error" : outstanding > 0 ? "warning" : "success"} />
          </div>
          <dl className="grid grid-cols-2 gap-4">
            <Fact label="Reason">{c.reason_label}</Fact><Fact label="Expected deposit date">{shortDate(c.expected_date)}{c.overdue ? " · overdue" : ""}</Fact>
            <Fact label="Prepared by">{c.prepared_by ?? "—"} · {dateTime(c.created_at)}</Fact><Fact label="Reviewing manager">{c.needs_review ? c.reviewer ?? "—" : "Not needed (below threshold)"}</Fact>
            {c.decided_by && <Fact label="Last decision by">{c.decided_by} · {dateTime(c.decided_at)}</Fact>}
            <div className="col-span-2"><Fact label="Explanation (as first given)"><span className="whitespace-pre-line font-normal">{c.explanation}</span></Fact></div>
          </dl>

          <section className="space-y-2">
            <h3 className="text-sm font-semibold">Evidence{c.evidence_required ? " (required for this reason)" : ""}</h3>
            {c.evidence ? <Button variant="secondary" size="sm" onClick={() => cashControlApi.evidence(c.id, c.evidence!.name)}><Download aria-hidden />{c.evidence.name}</Button> : <p className="text-sm text-muted">Nothing attached.</p>}
            {c.can.respond && <label className="flex items-center gap-2 text-xs font-semibold text-accent"><Paperclip size={14} aria-hidden />{c.evidence ? "Replace evidence" : "Attach evidence"}
              <input type="file" className="sr-only" accept="application/pdf,image/png,image/jpeg,image/webp" onChange={(e) => { const f = e.target.files?.[0]; if (f) attach.mutateAsync(f).catch((x) => setError(apiErrorMessage(x))); }} /></label>}
          </section>

          {error && <p role="alert" className="text-sm text-(--error)">{error}</p>}
          {c.can.submit && <Button onClick={() => submit.mutateAsync(undefined).catch((e) => setError(apiErrorMessage(e)))} loading={submit.isPending}>Submit for review</Button>}
          {c.can.review && (
            <section className="space-y-2 rounded-xl border border-border p-4">
              <h3 className="text-sm font-semibold">Review</h3>
              <Field label="Comment" hint="Required to reject or ask for clarification"><Textarea rows={2} value={comment} maxLength={2000} onChange={(e) => setComment(e.target.value)} /></Field>
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => act("approve")} loading={decide.isPending && decide.variables?.action === "approve"}>Approve</Button>
                <Button variant="secondary" onClick={() => act("clarify")}>Request clarification</Button>
                <Button variant="destructive" onClick={() => act("reject")}>Reject</Button>
              </div>
            </section>
          )}
          {c.can.respond && (
            <section className="space-y-2 rounded-xl border border-border p-4">
              <h3 className="text-sm font-semibold">{c.status === "rejected" || c.status === "clarification" ? "Answer the reviewer" : "Add a note"}</h3>
              <Field label="Note" required><Textarea rows={2} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} /></Field>
              <Field label="New expected deposit date" hint="Leave empty to keep it"><Input type="date" min={todayISO()} value={newDate} onChange={(e) => setNewDate(e.target.value)} /></Field>
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" disabled={note.trim().length < 3} loading={respond.isPending} onClick={answer}>{c.status === "rejected" || c.status === "clarification" ? "Send and resubmit" : "Save note"}</Button>
                {outstanding > 0 && <Button onClick={() => setDepositing(true)}>Deposit the cash held</Button>}
              </div>
            </section>
          )}

          <section className="space-y-2"><h3 className="text-sm font-semibold">History</h3><Timeline events={c.events} /></section>
          {c.deposits.length > 0 && <section className="space-y-2"><h3 className="text-sm font-semibold">Deposits</h3>
            <ul className="divide-y divide-border rounded-xl border border-border">{c.deposits.map((d) => (
              <li key={d.id}><button type="button" onClick={() => onOpenDeposit(d.id)} className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm hover:bg-surface">
                <span><span className="font-mono text-xs">{d.reference}</span><span className="block text-xs text-muted">{shortDate(d.deposit_date)}{d.bank_reference ? ` · ${d.bank_reference}` : ""}</span></span>
                <span className="flex items-center gap-2"><DepositBadge status={d.status} /><span className="tabular-nums font-semibold">{money(d.for_batch)}</span></span></button></li>))}</ul></section>}
          {c.collections.length > 0 && <section className="space-y-2"><h3 className="text-sm font-semibold">Cash sales in this batch</h3>
            <ul className="divide-y divide-border rounded-xl border border-border">{c.collections.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm"><span><span className="font-mono text-xs">{r.sale}</span><span className="block text-xs text-muted">{r.receipt} · {dateTime(r.paid_at)}</span></span>
                <span className="flex items-center gap-2"><CollectionBadge status={r.status} /><span className="tabular-nums">{money(r.collected)}</span></span></li>))}</ul></section>}
        </div>)}
      <DepositDrawer open={depositing} onClose={() => setDepositing(false)} initialBatches={c ? [`${c.business_date}~${c.branch_id ?? "-"}~${c.cashier_id ?? "-"}`] : []} />
    </Drawer>
  );
}
