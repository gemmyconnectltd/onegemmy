"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { apiErrorMessage } from "@/lib/api/errors";
import { cashControlApi, newClientKey, useCashBatches, useCashMutation, useCashOptions, type Batch, type DepositDetail } from "@/lib/api/cashControl";
import { emptyRetention, RetentionFields, retentionProblem, type RetentionDraft } from "./RetentionFields";
import { shortDate, todayISO, useCashMoney } from "./shared";

/** Bank till cash: choose the collection batches, the account, the amount. Anything left in the batches is explained in the same step.
 *  Allocation follows the server: oldest cash first. */
export function DepositDrawer({ open, onClose, initialBatches = [], onDone }: {
  open: boolean; onClose: () => void; initialBatches?: string[]; onDone?: (deposit: DepositDetail) => void;
}) {
  return open ? <DepositForm onClose={onClose} initialBatches={initialBatches} onDone={onDone} /> : null;
}

function DepositForm({ onClose, initialBatches, onDone }: { onClose: () => void; initialBatches: string[]; onDone?: (d: DepositDetail) => void }) {
  const money = useCashMoney();
  const options = useCashOptions();
  const batches = useCashBatches({ open_only: true });
  const [clientKey] = useState(newClientKey);
  const [selected, setSelected] = useState<string[]>(initialBatches);
  const [amountText, setAmountText] = useState<string | null>(null);
  const [account, setAccount] = useState("");
  const [date, setDate] = useState(todayISO());
  const [reference, setReference] = useState("");
  const [notes, setNotes] = useState("");
  const [slip, setSlip] = useState<File | null>(null);
  const [more, setMore] = useState(false);
  const [retention, setRetention] = useState<RetentionDraft>(emptyRetention);
  const [error, setError] = useState("");
  const save = useCashMutation(cashControlApi.createDeposit);

  const open = (batches.data ?? []).filter((b) => Number(b.available) > 0);
  const chosen = open.filter((b) => selected.includes(b.key)).sort((a, b) => a.first_at.localeCompare(b.first_at));
  const branchId = chosen[0]?.branch_id ?? null;
  const available = chosen.reduce((s, b) => s + Number(b.available), 0);
  const collected = chosen.reduce((s, b) => s + Number(b.collected), 0);
  const banked = chosen.reduce((s, b) => s + Number(b.banked) + Number(b.pending), 0);
  const amount = amountText === null ? available : Number(amountText || 0);
  const accountId = account || options.data?.deposit_accounts[0]?.id || "";

  // Oldest cash first, as the server allocates: which batches keep cash, and whether that cash is already explained.
  const left = chosen.map((b, i) => {
    const before = chosen.slice(0, i).reduce((sum, x) => sum + Number(x.available), 0);
    const take = Math.min(Number(b.available), Math.max(amount - before, 0));
    return { batch: b, held: Number(b.available) - take };
  });
  const unexplained = left.filter((l) => l.held > 0.004 && !l.batch.case);
  const held = unexplained.reduce((s, l) => s + l.held, 0);
  const remaining = available - amount;

  const problem = !chosen.length ? "Choose the cash collections to deposit"
    : !accountId ? "There is no bank or mobile-money account yet: add one in Cash & Bank"
    : !(amount > 0) ? "Enter the amount deposited"
    : amount > available + 0.004 ? `You can deposit at most ${money(available)} from these collections`
    : date > todayISO() ? "The deposit date can't be in the future"
    : held > 0 ? retentionProblem(retention, options.data, held) : null;

  const toggle = (b: Batch) => {
    setAmountText(null);
    setSelected((s) => s.includes(b.key) ? s.filter((k) => k !== b.key) : branchId && b.branch_id !== branchId ? s : [...s, b.key]);
  };

  const submit = async () => {
    if (problem || save.isPending) return;
    setError("");
    try {
      const res = await save.mutateAsync({
        client_key: clientKey, batch_keys: chosen.map((b) => b.key), amount: amount.toFixed(2), bank_account_id: accountId, deposit_date: date,
        bank_reference: reference.trim() || undefined, notes: notes.trim() || undefined,
        retention: held > 0 && retention.reason ? { reason: retention.reason, explanation: retention.explanation.trim(),
          expected_date: retention.expected_date, reviewer_id: retention.reviewer_id || null } : null,
      });
      const deposit = res.data;
      if (slip) await cashControlApi.attachSlip(deposit.id, slip).catch(() => undefined);
      if (retention.evidence) {
        for (const c of deposit.cases.filter((x) => x.status === "draft")) {
          await cashControlApi.attachEvidence(c.id, retention.evidence);
          await cashControlApi.submitCase(c.id);
        }
      }
      onDone?.(deposit);
      onClose();
    } catch (cause) {
      setError(apiErrorMessage(cause));
    }
  };

  return (
    <Drawer open onClose={onClose} side="center" size="wide" title="Record a cash deposit" description="Cash taken from the till to the bank or mobile money"
      footer={<div className="flex flex-col gap-2">
        {(error || problem) && <p role={error ? "alert" : "status"} className={`text-xs ${error ? "text-(--error)" : "text-muted"}`}>{error || problem}</p>}
        <div className="flex gap-2"><Button variant="secondary" className="flex-1" onClick={onClose} disabled={save.isPending}>Cancel</Button>
          <Button className="flex-1" onClick={submit} disabled={!!problem} loading={save.isPending} loadingLabel="Recording…">Record deposit</Button></div>
      </div>}>
      <div className="space-y-5">
        <section aria-labelledby="dep-cash" className="space-y-2">
          <h3 id="dep-cash" className="text-sm font-semibold">1. Cash to deposit</h3>
          {batches.isLoading ? <p className="text-sm text-muted">Loading cash still to deposit…</p>
            : !open.length ? <p className="rounded-lg border border-border bg-surface p-4 text-sm text-muted">All collected cash has been deposited.</p>
            : <ul className="max-h-64 divide-y divide-border overflow-y-auto rounded-xl border border-border">
              {open.map((b) => {
                const other = !!branchId && b.branch_id !== branchId;
                return (
                  <li key={b.key}>
                    <label className={`flex cursor-pointer items-center gap-3 px-3 py-2.5 text-sm ${other ? "opacity-50" : "hover:bg-surface"}`}>
                      <input type="checkbox" checked={selected.includes(b.key)} disabled={other} onChange={() => toggle(b)} aria-label={`${shortDate(b.business_date)} ${b.cashier ?? ""}`} />
                      <span className="min-w-0 flex-1"><span className="font-medium">{shortDate(b.business_date)} · {b.cashier ?? "Unassigned"}</span>
                        <span className="block text-xs text-muted">{b.branch ?? "No branch"} · {b.collections} cash sale{b.collections === 1 ? "" : "s"}{b.case ? ` · ${b.case.reference}` : ""}</span></span>
                      <span className="text-right tabular-nums font-semibold">{money(b.available)}</span>
                    </label>
                  </li>
                );
              })}
            </ul>}
          {branchId && <p className="text-xs text-muted">A deposit banks one branch&apos;s cash; other branches are greyed out.</p>}
        </section>

        <section aria-labelledby="dep-where" className="space-y-3">
          <h3 id="dep-where" className="text-sm font-semibold">2. Deposit</h3>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Deposited into" required>
              <Select value={accountId} onChange={(e) => setAccount(e.target.value)}>
                {options.data?.deposit_accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </Select>
            </Field>
            <Field label="Amount" required><Input type="number" inputMode="decimal" min={0} step="any" className="text-right tabular-nums"
              value={amountText ?? (available ? available.toFixed(2) : "")} onChange={(e) => setAmountText(e.target.value)} /></Field>
            <Field label="Deposit date" required><Input type="date" max={todayISO()} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Bank reference" hint="From the deposit slip or the mobile-money message"><Input value={reference} maxLength={100} onChange={(e) => setReference(e.target.value)} /></Field>
            <Field label="Deposit slip" hint="Optional: PDF or photo, up to 5 MB"><Input type="file" accept="application/pdf,image/png,image/jpeg,image/webp" onChange={(e) => setSlip(e.target.files?.[0] ?? null)} /></Field>
          </div>
          {more ? <Field label="Notes"><Textarea rows={2} value={notes} maxLength={1000} onChange={(e) => setNotes(e.target.value)} /></Field>
            : <button type="button" className="text-xs font-semibold text-accent hover:underline" onClick={() => setMore(true)}>Add a note</button>}
        </section>

        {chosen.length > 0 && (
          <dl className="grid grid-cols-2 gap-3 rounded-xl border border-border bg-surface p-4 text-sm sm:grid-cols-4">
            <div><dt className="text-xs text-muted">Cash collected</dt><dd className="font-semibold tabular-nums">{money(collected)}</dd></div>
            <div><dt className="text-xs text-muted">Already deposited</dt><dd className="font-semibold tabular-nums">{money(banked)}</dd></div>
            <div><dt className="text-xs text-muted">Depositing now</dt><dd className="font-semibold tabular-nums text-(--success)">{money(amount || 0)}</dd></div>
            <div><dt className="text-xs text-muted">Remaining</dt><dd className={`font-semibold tabular-nums ${remaining > 0.004 ? "text-(--warning)" : ""}`}>{money(Math.max(remaining, 0))}</dd></div>
          </dl>
        )}

        {held > 0.004 && <RetentionFields value={retention} onChange={setRetention} options={options.data} held={held} branchId={branchId} />}
        {remaining > 0.004 && held <= 0.004 && <p className="text-xs text-muted">The cash left is already explained in its retention case; the deposit is added to that case&apos;s history.</p>}
      </div>
    </Drawer>
  );
}
