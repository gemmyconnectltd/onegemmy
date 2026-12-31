"use client";

import { useState } from "react";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
import { fieldErrorsOf } from "@/lib/api/errors";
import { useInventoryRefresh } from "@/lib/api/inventoryManagement";
import { lotsApi, useLots, type DisposalMethod, type HoldReason, type Lot } from "@/lib/api/lots";
import { useSubmit } from "@/lib/useSubmit";
import { fmtDate } from "@/lib/date";
import { TableState } from "@/components/ui/TableState";
import { TimeLeft, qty } from "./batchParts";

const HOLD: [HoldReason, string][] = [["expired", "Expired"], ["damaged", "Damaged"], ["recalled", "Recalled by the maker or the authority"], ["other", "Other"]];
const METHODS: [DisposalMethod, string][] = [["destroyed", "Destroyed"], ["handed_over", "Handed over for safe disposal"], ["returned", "Returned to the supplier"], ["other", "Other"]];

/** Takes a batch, or part of it, out of stock until someone decides what happens to it. */
export function QuarantineForm({ lot, onClose }: { lot: Lot; onClose: () => void }) {
  const late = lot.days_left !== null && lot.days_left < 0;
  const [reason, setReason] = useState<HoldReason | "">(late ? "expired" : "");
  const [quantity, setQuantity] = useState(String(lot.remaining));
  const [note, setNote] = useState("");
  const [problems, setProblems] = useState<Record<string, string>>({});
  const refresh = useInventoryRefresh();
  const save = useSubmit(lotsApi.quarantine, { success: `Batch ${lot.batch_number} is in quarantine`, onSuccess: () => { refresh(); onClose(); } });
  const submit = () => {
    const n = Number(quantity), found: Record<string, string> = {};
    if (!reason) found.reason = "Choose why.";
    if (!(n > 0)) found.quantity = "Enter how many.";
    else if (n > lot.remaining) found.quantity = `Only ${qty(lot.remaining)} in stock.`;
    if (reason === "other" && !note.trim()) found.note = "Write why it is quarantined.";
    setProblems(found);
    if (reason && !Object.keys(found).length) void save.submit(lot.id, { reason, quantity: n === lot.remaining ? null : quantity, note: note.trim() || null });
  };
  return (
    <Drawer open onClose={onClose} side="center" size="md" title={`Quarantine batch ${lot.batch_number}`} description={`${lot.product_name}. It leaves the stock you can sell until it is returned or disposed of.`}>
      <form noValidate className="space-y-4 p-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <FieldErrors errors={{ ...fieldErrorsOf(save.error), ...problems }}>
          <Field label="Why" required name="reason">
            <Select value={reason} onChange={(e) => setReason(e.target.value as HoldReason)}>
              <option value="">Select…</option>
              {HOLD.filter(([key]) => key !== "expired" || late).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </Select>
          </Field>
          <Field label={lot.unit ? `Quantity (${lot.unit})` : "Quantity"} required name="quantity" hint={`${qty(lot.remaining)} of this batch in stock`}>
            <Input type="number" min="0" step="any" inputMode="decimal" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
          </Field>
          <Field label="Note" required={reason === "other"} name="note"><Textarea rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        </FieldErrors>
        <FormErrorSummary error={save.error} />
        <FormActions onCancel={onClose} submitLabel="Quarantine" busyLabel="Saving…" busy={save.busy} />
      </form>
    </Drawer>
  );
}

/** Quarantine from the medicine's page: first which batch, the one that expires first on top. */
export function QuarantineBatch({ productId, name, onClose }: { productId: string; name: string; onClose: () => void }) {
  const query = useLots(1, 100, { product_id: productId, status: "in_stock" });
  const [lot, setLot] = useState<Lot | null>(null);
  const choices = (query.data?.items ?? []).filter((r) => r.remaining > 0 && !r.disposal_requested_at);
  if (lot) return <QuarantineForm lot={lot} onClose={onClose} />;
  return (
    <Drawer open onClose={onClose} side="center" size="md" title="Quarantine a batch" description={`Which batch of ${name}?`}>
      {choices.length === 0 ? <TableState loading={query.isLoading} error={query.error} onRetry={() => void query.refetch()} empty title="No batch to quarantine" hint="Nothing is left in stock in any batch." /> : (
        <ul className="divide-y divide-border p-2">{choices.map((r) => (
          <li key={r.id}><button type="button" className="flex min-h-11 w-full items-center justify-between gap-3 rounded-lg px-3 py-3 text-left text-sm hover:bg-surface focus-visible:outline-2 focus-visible:outline-accent" onClick={() => setLot(r)}>
            <span className="min-w-0"><span className="block break-words font-mono text-xs font-semibold">{r.batch_number}</span><span className="text-xs text-muted">Expires {fmtDate(r.expiry_date)}{r.branch_name && ` · ${r.branch_name}`}</span></span>
            <span className="flex shrink-0 items-center gap-3"><TimeLeft days={r.days_left} /><span className="font-semibold">{qty(r.remaining, r.unit)}</span></span></button></li>))}</ul>
      )}
    </Drawer>
  );
}

/** Records what was done with quarantined stock. A manager's own record counts at once; anyone else's waits for a manager. */
export function DisposalForm({ lot, approves, onClose }: { lot: Lot; approves: boolean; onClose: () => void }) {
  const [method, setMethod] = useState<DisposalMethod | "">("");
  const [note, setNote] = useState("");
  const [problems, setProblems] = useState<Record<string, string>>({});
  const refresh = useInventoryRefresh();
  const save = useSubmit(lotsApi.dispose, { success: (r) => (r.disposal_requested_at ? "Sent to a manager for approval" : "Disposal recorded"), onSuccess: () => { refresh(); onClose(); } });
  const submit = () => {
    const found: Record<string, string> = {};
    if (!method) found.method = "Choose what was done with it.";
    if (note.trim().length < 3) found.note = "Write where and how, or the certificate number.";
    setProblems(found);
    if (method && !Object.keys(found).length) void save.submit(lot.id, { method, note: note.trim() });
  };
  return (
    <Drawer open onClose={onClose} side="center" size="md" title={`Record disposal of batch ${lot.batch_number}`}
      description={`${qty(lot.on_hold, lot.unit)} of ${lot.product_name} in quarantine. ${approves ? "Its value is written off." : "A manager must approve it before its value is written off."}`}>
      <form noValidate className="space-y-4 p-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <FieldErrors errors={{ ...fieldErrorsOf(save.error), ...problems }}>
          <Field label="What was done" required name="method">
            <Select value={method} onChange={(e) => setMethod(e.target.value as DisposalMethod)}>
              <option value="">Select…</option>
              {METHODS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </Select>
          </Field>
          <Field label="Details" required name="note" hint="Where, how and with whom, or the certificate number">
            <Textarea rows={3} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </FieldErrors>
        <FormErrorSummary error={save.error} />
        <FormActions onCancel={onClose} submitLabel={approves ? "Record disposal" : "Send for approval"} busyLabel="Saving…" busy={save.busy} />
      </form>
    </Drawer>
  );
}
