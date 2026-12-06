"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { apiErrorMessage } from "@/lib/api/errors";
import { cashControlApi, newClientKey, useCashMutation, useCashOptions, type Batch, type CaseDetail } from "@/lib/api/cashControl";
import { emptyRetention, RetentionFields, retentionProblem } from "./RetentionFields";
import { shortDate, useCashMoney } from "./shared";

/** Explain cash that stays in the till without depositing any of it (the bank was closed, it is operating cash…). */
export function ExplainDrawer({ batch, onClose, onDone }: { batch: Batch | null; onClose: () => void; onDone?: (c: CaseDetail) => void }) {
  return batch ? <ExplainForm batch={batch} onClose={onClose} onDone={onDone} /> : null;
}

function ExplainForm({ batch, onClose, onDone }: { batch: Batch; onClose: () => void; onDone?: (c: CaseDetail) => void }) {
  const money = useCashMoney();
  const options = useCashOptions();
  const [clientKey] = useState(newClientKey);
  const [value, setValue] = useState(emptyRetention);
  const [error, setError] = useState("");
  const held = Number(batch.available);
  const problem = retentionProblem(value, options.data, held);
  const save = useCashMutation(cashControlApi.openCase);
  const submit = async () => {
    if (problem || save.isPending || !value.reason) return;
    setError("");
    try {
      const evidence = value.evidence;
      let result = (await save.mutateAsync({ client_key: clientKey, batch_key: batch.key, reason: value.reason, explanation: value.explanation.trim(),
        expected_date: value.expected_date, reviewer_id: value.reviewer_id || null, submit: true })).data;
      if (evidence && result.status === "draft") {
        await cashControlApi.attachEvidence(result.id, evidence);
        result = (await cashControlApi.submitCase(result.id)).data;
      }
      onDone?.(result);
      onClose();
    } catch (cause) {
      setError(apiErrorMessage(cause));
    }
  };
  return (
    <Drawer open onClose={onClose} size="xl" title="Explain cash still held" description={`${shortDate(batch.business_date)} · ${batch.branch ?? "No branch"} · ${batch.cashier ?? "Unassigned"}`}
      footer={<div className="flex flex-col gap-2">
        {(error || problem) && <p role={error ? "alert" : "status"} className={`text-xs ${error ? "text-(--error)" : "text-muted"}`}>{error || problem}</p>}
        <div className="flex gap-2"><Button variant="secondary" className="flex-1" onClick={onClose}>Cancel</Button>
          <Button className="flex-1" disabled={!!problem} loading={save.isPending} loadingLabel="Saving…" onClick={submit}>Submit explanation</Button></div></div>}>
      <div className="space-y-4">
        <dl className="grid grid-cols-3 gap-3 rounded-xl border border-border bg-surface p-4 text-sm">
          <div><dt className="text-xs text-muted">Collected</dt><dd className="font-semibold tabular-nums">{money(batch.collected)}</dd></div>
          <div><dt className="text-xs text-muted">Deposited</dt><dd className="font-semibold tabular-nums">{money(Number(batch.banked) + Number(batch.pending))}</dd></div>
          <div><dt className="text-xs text-muted">Held</dt><dd className="font-semibold tabular-nums text-(--warning)">{money(held)}</dd></div>
        </dl>
        <RetentionFields value={value} onChange={setValue} options={options.data} held={held} branchId={batch.branch_id} />
      </div>
    </Drawer>
  );
}
