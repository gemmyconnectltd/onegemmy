"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { FileDropzone, FormActions, FormErrorSummary, FormRow, FormSection, MoneyField } from "@/components/ui/FormKit";
import { useAppConfig } from "@/lib/appConfig";
import { apiErrorMessage } from "@/lib/api/errors";
import { planDeposit } from "@/lib/cashPlan";
import { cashControlApi, newClientKey, useCashBatches, useCashCollections, useCashMutation, useCashOptions, useCashReviewers, type Batch, type Collection, type DepositDetail } from "@/lib/api/cashControl";
import { emptyRetention, RetentionFields, retentionProblem, type RetentionDraft } from "./RetentionFields";
import { dateTime, plural, shortDate, todayISO, useCashMoney } from "./shared";

/** Bank till cash in one focused step: choose the cash (whole batches or single receipts), the account and the amount, then review.
 *  Cash left in a batch is explained in the same form. Allocation follows the server: oldest cash first. */
/** The cash of one till handover, banked as one deposit that names the handover (keeps the chain from the till to the bank). */
export interface HandoverPreset { id: string; reference: string; paymentIds: string[]; available: number; branchId: string | null }

export function DepositDrawer({ open, onClose, initialBatches = [], onDone, handover }: {
  open: boolean; onClose: () => void; initialBatches?: string[]; onDone?: (deposit: DepositDetail) => void; handover?: HandoverPreset;
}) {
  if (!open) return null;
  return handover ? <HandoverDepositForm preset={handover} onClose={onClose} onDone={onDone} /> : <DepositForm onClose={onClose} initialBatches={initialBatches} onDone={onDone} />;
}

function HandoverDepositForm({ preset, onClose, onDone }: { preset: HandoverPreset; onClose: () => void; onDone?: (d: DepositDetail) => void }) {
  const money = useCashMoney();
  const { currency } = useAppConfig();
  const options = useCashOptions();
  const [clientKey] = useState(newClientKey);
  const [amountText, setAmountText] = useState<string | null>(null);
  const [account, setAccount] = useState("");
  const [date, setDate] = useState(todayISO());
  const [reference, setReference] = useState("");
  const [slips, setSlips] = useState<File[]>([]);
  const [retention, setRetention] = useState<RetentionDraft>(emptyRetention);
  const [error, setError] = useState("");
  const reviewers = useCashReviewers(preset.branchId, true);
  const save = useCashMutation(async ({ body, slip, evidence }: { body: Parameters<typeof cashControlApi.createDeposit>[0]; slip?: File; evidence?: File | null }) => {
    const deposit = (await cashControlApi.createDeposit(body)).data;
    if (slip) await cashControlApi.attachSlip(deposit.id, slip).catch(() => undefined);
    if (evidence) for (const c of deposit.cases.filter((x) => x.review_status === "draft")) { await cashControlApi.attachEvidence(c.id, evidence); await cashControlApi.submitCase(c.id); }
    return deposit;
  });
  const amount = amountText === null ? preset.available : n(amountText || 0);
  const held = Math.max(preset.available - amount, 0);
  const accountId = account || options.data?.deposit_accounts[0]?.id || "";
  const over = amount > preset.available + 0.004;
  const problem = !preset.paymentIds.length ? "The sales cash of this handover has already been deposited" : !accountId ? "There is no bank or mobile-money account yet"
    : !(amount > 0) ? "Enter the amount deposited" : over ? `At most ${money(preset.available)} of sales cash is left in this handover`
    : held > 0.004 ? retentionProblem(retention, options.data, held, (reviewers.data?.length ?? 1) > 0) : null;
  const submit = async () => {
    if (problem || save.isPending) return;
    setError("");
    try {
      const deposit = await save.mutateAsync({ body: { client_key: clientKey, payment_ids: preset.paymentIds, amount: amount.toFixed(2), bank_account_id: accountId, deposit_date: date,
        bank_reference: reference.trim() || undefined, handover_id: preset.id,
        retention: held > 0.004 && retention.reason ? { reason: retention.reason, explanation: retention.explanation.trim(), expected_date: retention.expected_date, reviewer_id: retention.reviewer_id || null } : null },
        slip: slips[0], evidence: retention.evidence });
      onDone?.(deposit);
      onClose();
    } catch (cause) { setError(apiErrorMessage(cause)); }
  };
  return (
    <Drawer open onClose={onClose} side="center" size="wide" title={`Deposit the cash of ${preset.reference}`} description="Sales cash handed over at a till's close, taken to the bank"
      footer={<form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-2">
        <p className="text-sm">Depositing <span className={`font-bold tabular-nums ${over ? "text-(--error)" : "text-(--success)"}`}>{money(amount || 0)}</span>{held > 0.004 && <span className="text-muted"> · still held <span className="font-semibold text-(--warning)">{money(held)}</span></span>}</p>
        {problem && !error && <p role="status" className="text-xs text-muted">{problem}</p>}
        <FormActions onCancel={onClose} submitLabel="Record deposit" busyLabel="Recording…" busy={save.isPending} disabled={!!problem} />
      </form>}>
      <div className="space-y-5 p-4 sm:p-5">
        <FormErrorSummary errors={error} />
        <p className="rounded-xl border border-border bg-surface p-4 text-sm"><span className="font-semibold">{money(preset.available)}</span> of sales cash from {plural(preset.paymentIds.length, "cash sale")} in this handover is still to be deposited. Opening cash and other cash in the handover are not sales cash and are not counted here.</p>
        <FormSection variant="plain" columns={3} title="Deposit details">
          <Field label="Deposited into" required><Select value={accountId} onChange={(e) => setAccount(e.target.value)}>{options.data?.deposit_accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select></Field>
          <MoneyField label="Amount" required currency={currency} value={amountText ?? preset.available.toFixed(2)} onChange={setAmountText} />
          <Field label="Deposit date" required><Input type="date" max={todayISO()} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
          <Field label="Bank reference"><Input value={reference} maxLength={100} onChange={(e) => setReference(e.target.value)} /></Field>
          <FormRow><FileDropzone label="Deposit slip (optional)" files={slips} onChange={setSlips} maxFiles={1} accept={["application/pdf", "image/png", "image/jpeg", "image/webp"]} /></FormRow>
        </FormSection>
        {held > 0.004 && <RetentionFields value={retention} onChange={setRetention} options={options.data} held={held} branchId={preset.branchId} />}
      </div>
    </Drawer>
  );
}

const n = (v: string | number | null | undefined) => Number(v ?? 0);


function Receipts({ batch, picked, onToggle }: { batch: Batch; picked: Record<string, Collection>; onToggle: (c: Collection) => void }) {
  const money = useCashMoney();
  const q = useCashCollections({ batch: batch.key, open_only: true }, 1, 200, "paid_at");
  if (q.isLoading) return <p className="py-2 pl-10 text-xs text-muted">Loading receipts…</p>;
  const rows = (q.data?.items ?? []).filter((r) => n(r.available) > 0);
  return (
    <ul className="border-t border-border bg-surface/60">
      {rows.map((r) => (
        <li key={r.id}>
          <label className="flex cursor-pointer items-center gap-3 py-2 pr-3 pl-10 text-sm hover:bg-surface">
            <input type="checkbox" checked={!!picked[r.id]} onChange={() => onToggle(r)} aria-label={`Receipt ${r.receipt}`} />
            <span className="min-w-0 flex-1"><span className="font-mono text-xs">{r.sale}</span><span className="block text-[11px] text-muted">{r.receipt} · {dateTime(r.paid_at)}</span></span>
            <span className="tabular-nums">{money(r.available)}</span>
          </label>
        </li>))}
    </ul>
  );
}

function DepositForm({ onClose, initialBatches, onDone }: { onClose: () => void; initialBatches: string[]; onDone?: (d: DepositDetail) => void }) {
  const money = useCashMoney();
  const { currency } = useAppConfig();
  const options = useCashOptions();
  const batches = useCashBatches({ open_only: true });
  const [clientKey] = useState(newClientKey);
  const [whole, setWhole] = useState<string[]>(initialBatches);
  const [picked, setPicked] = useState<Record<string, Collection>>({});
  const [expanded, setExpanded] = useState<string | null>(null);
  const [amountText, setAmountText] = useState<string | null>(null);
  const [account, setAccount] = useState("");
  const [date, setDate] = useState(todayISO());
  const [reference, setReference] = useState("");
  const [notes, setNotes] = useState("");
  const [slips, setSlips] = useState<File[]>([]);
  const [retention, setRetention] = useState<RetentionDraft>(emptyRetention);
  const [error, setError] = useState("");
  // The deposit, its slip and any evidence are one save, so the counts and lists refresh once everything is recorded.
  const save = useCashMutation(async ({ body, slip, evidence }: { body: Parameters<typeof cashControlApi.createDeposit>[0]; slip?: File; evidence?: File | null }) => {
    const deposit = (await cashControlApi.createDeposit(body)).data;
    if (slip) await cashControlApi.attachSlip(deposit.id, slip).catch(() => undefined);
    if (evidence) {
      for (const c of deposit.cases.filter((x) => x.review_status === "draft")) {
        await cashControlApi.attachEvidence(c.id, evidence);
        await cashControlApi.submitCase(c.id);
      }
    }
    return deposit;
  });

  const open = (batches.data ?? []).filter((b) => n(b.available) > 0).sort((a, b) => a.first_at.localeCompare(b.first_at));
  const pickedList = Object.values(picked);
  // What is chosen in each batch: the whole batch, or some of its receipts.
  const chosen = open.map((b) => ({ batch: b, amount: whole.includes(b.key) ? n(b.available) : pickedList.filter((r) => r.batch === b.key).reduce((s, r) => s + n(r.available), 0) }))
    .filter((x) => x.amount > 0);
  const branchId = chosen[0]?.batch.branch_id ?? null;
  const available = chosen.reduce((s, x) => s + x.amount, 0);
  const collected = chosen.reduce((s, x) => s + n(x.batch.collected), 0);
  const before = chosen.reduce((s, x) => s + n(x.batch.banked) + n(x.batch.pending), 0);
  const amount = amountText === null ? available : n(amountText || 0);
  const accountId = account || options.data?.deposit_accounts[0]?.id || "";
  // Oldest cash first, as the server allocates; a batch keeps whatever this deposit does not take.
  // Held cash no case explains (the newest cash of a batch) is banked last, so what stays of it after this deposit needs a reason.
  const plan = planDeposit(chosen.map((x) => ({ key: x.batch.key, amount: x.amount, available: n(x.batch.available), unexplained: n(x.batch.unexplained) })), amount);
  const left = plan.rows.map((r, i) => ({ batch: chosen[i].batch, held: r.held, unexplained: r.unexplained }));
  const held = plan.unexplained;
  const heldCashier = left.find((l) => l.unexplained > 0.004)?.batch.cashier_id ?? null;
  const reviewers = useCashReviewers(branchId, held > 0.004, heldCashier);
  const remaining = plan.remaining;
  const over = amount > available + 0.004;

  const problem = !chosen.length ? "Choose the cash to deposit"
    : !accountId ? "There is no bank or mobile-money account yet: add one in Cash & Bank"
    : !(amount > 0) ? "Enter the amount deposited"
    : over ? `At most ${money(available)} can be deposited from the cash chosen`
    : date > todayISO() ? "The deposit date can't be in the future"
    : held > 0.004 ? retentionProblem(retention, options.data, held, (reviewers.data?.length ?? 1) > 0) : null;

  const sameBranch = (b: Batch) => !branchId || b.branch_id === branchId;
  const toggleBatch = (b: Batch) => {
    if (!sameBranch(b)) return;
    setAmountText(null);
    setPicked((p) => Object.fromEntries(Object.entries(p).filter(([, r]) => r.batch !== b.key)));
    setWhole((w) => (w.includes(b.key) ? w.filter((k) => k !== b.key) : [...w, b.key]));
  };
  const toggleReceipt = (r: Collection) => {
    setAmountText(null);
    setWhole((w) => w.filter((k) => k !== r.batch));
    setPicked((p) => { const next = { ...p }; if (next[r.id]) delete next[r.id]; else next[r.id] = r; return next; });
  };

  const submit = async () => {
    if (problem || save.isPending) return;
    setError("");
    try {
      const deposit = await save.mutateAsync({ body: {
        client_key: clientKey, batch_keys: chosen.filter((x) => whole.includes(x.batch.key)).map((x) => x.batch.key),
        payment_ids: pickedList.filter((r) => !whole.includes(r.batch)).map((r) => r.id), amount: amount.toFixed(2), bank_account_id: accountId,
        deposit_date: date, bank_reference: reference.trim() || undefined, notes: notes.trim() || undefined,
        retention: held > 0.004 && retention.reason ? { reason: retention.reason, explanation: retention.explanation.trim(), expected_date: retention.expected_date, reviewer_id: retention.reviewer_id || null } : null,
      }, slip: slips[0], evidence: retention.evidence });
      onDone?.(deposit);
      onClose();
    } catch (cause) {
      setError(apiErrorMessage(cause));
    }
  };

  const review: [string, number, string][] = [["Cash collected", collected, ""], ["Previously deposited", before, ""], ["This deposit", amount || 0, "text-(--success)"],
    ["Remaining", Math.max(remaining, 0), remaining > 0.004 ? "text-(--warning)" : ""]];
  if (over) review[2][2] = "text-(--error)";
  return (
    <Drawer open onClose={onClose} side="center" size="wide" title="Record a cash deposit" description="Cash taken from the till to the bank or mobile money"
      footer={<form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-sm">
          <span>Depositing <span className={`font-bold tabular-nums ${over ? "text-(--error)" : "text-(--success)"}`}>{money(amount || 0)}</span>{over && <span className="text-(--error)"> · over the {money(available)} available</span>}</span>
          {remaining > 0.004 && <span className="text-muted">Still held <span className="font-semibold tabular-nums text-(--warning)">{money(remaining)}</span></span>}
        </div>
        {problem && !error && <p role="status" className="text-xs text-muted">{problem}</p>}
        <FormActions onCancel={onClose} submitLabel="Record deposit" busyLabel="Recording…" busy={save.isPending} disabled={!!problem} />
      </form>}>
      <div className="space-y-6 p-4 sm:p-5">
        <FormErrorSummary errors={error} />
        <FormSection variant="plain" columns={1} title="1. Select cash" description={chosen.length ? `${money(available)} selected` : "Tick whole batches, or open a batch to pick single receipts"}>
          {batches.isLoading ? <p className="text-sm text-muted">Loading cash still to deposit…</p>
            : !open.length ? <p className="rounded-xl border border-border bg-surface p-4 text-sm text-muted">All collected cash has been deposited.</p>
            : <ul className="max-h-72 divide-y divide-border overflow-y-auto rounded-xl border border-border">
              {open.map((b) => {
                const disabled = !sameBranch(b);
                const some = pickedList.some((r) => r.batch === b.key);
                const isOpen = expanded === b.key;
                return (
                  <li key={b.key} className={disabled ? "opacity-50" : undefined}>
                    <div className="flex items-center gap-3 px-3 py-2.5">
                      <input type="checkbox" checked={whole.includes(b.key)} ref={(el) => { if (el) el.indeterminate = some && !whole.includes(b.key); }} disabled={disabled}
                        onChange={() => toggleBatch(b)} aria-label={`All cash of ${b.cashier ?? "unassigned"} on ${shortDate(b.business_date)}`} />
                      <button type="button" disabled={disabled} onClick={() => setExpanded(isOpen ? null : b.key)} className="flex min-w-0 flex-1 items-center gap-2 text-left" aria-expanded={isOpen}>
                        {isOpen ? <ChevronDown size={14} className="shrink-0 text-muted" aria-hidden /> : <ChevronRight size={14} className="shrink-0 text-muted" aria-hidden />}
                        <span className="min-w-0"><span className="block truncate text-sm font-medium">{shortDate(b.business_date)} · {b.cashier ?? "Unassigned"}</span>
                          <span className="block truncate text-xs text-muted">{b.branch ?? "No branch"} · {plural(b.collections, "cash sale")}{b.case ? ` · ${b.case.reference}` : ""}</span></span>
                      </button>
                      <span className="tabular-nums text-sm font-semibold">{money(b.available)}</span>
                    </div>
                    {isOpen && !disabled && <Receipts batch={b} picked={picked} onToggle={toggleReceipt} />}
                  </li>
                );
              })}
            </ul>}
          {branchId && <p className="text-xs text-muted">One deposit banks one branch&apos;s cash; other branches are greyed out.</p>}
        </FormSection>

        <FormSection variant="plain" columns={3} title="2. Deposit details">
            <Field label="Deposited into" required>
              <Select value={accountId} onChange={(e) => setAccount(e.target.value)}>
                {options.data?.deposit_accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </Select>
            </Field>
            <MoneyField label="Amount" required currency={currency} hint={amount > 0 && amount < available - 0.004 ? "Partial deposit: the rest stays held" : "All the cash chosen; lower it for a partial deposit"}
              value={amountText ?? (available ? available.toFixed(2) : "")} onChange={setAmountText} />
            <Field label="Deposit date" required><Input type="date" max={todayISO()} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
            <Field label="Bank reference" hint="From the slip or the mobile-money message"><Input value={reference} maxLength={100} onChange={(e) => setReference(e.target.value)} /></Field>
            <FormRow><FileDropzone label="Deposit slip (optional)" files={slips} onChange={setSlips} maxFiles={1} accept={["application/pdf", "image/png", "image/jpeg", "image/webp"]} /></FormRow>
            <FormRow><details>
              <summary className="cursor-pointer text-xs font-semibold text-accent">Add a note</summary>
              <Field label="Notes" className="mt-2"><Textarea rows={2} value={notes} maxLength={1000} onChange={(e) => setNotes(e.target.value)} /></Field>
            </details></FormRow>
        </FormSection>

        <FormSection variant="plain" columns={1} title="3. Review">
          {chosen.length ? (
            <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-border bg-border sm:grid-cols-4">
              {review.map(([label, value, tone]) => (
                <div key={label} className="bg-card p-3"><dt className="text-xs text-muted">{label}</dt><dd className={`mt-0.5 font-bold tabular-nums ${tone}`}>{money(value)}</dd></div>))}
            </dl>
          ) : <p className="text-sm text-muted">Choose cash in step 1 to see the totals.</p>}
          {held > 0.004 && <RetentionFields value={retention} onChange={setRetention} options={options.data} held={held} branchId={branchId}
            cashierId={heldCashier} />}
          {remaining > 0.004 && held <= 0.004 && <p className="text-xs text-muted">The cash left is explained by its open retained-cash case; this deposit is added to that case&apos;s history.</p>}
        </FormSection>
      </div>
    </Drawer>
  );
}
