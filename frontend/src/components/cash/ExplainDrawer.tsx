"use client";

import { useState } from "react";
import { Drawer } from "@/components/ui/Drawer";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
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
      footer={<form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-2">
        {problem && !error && <p role="status" className="text-xs text-muted">{problem}</p>}
        <FormActions onCancel={onClose} submitLabel="Submit explanation" busy={save.isPending} disabled={!!problem} />
      </form>}>
      <div className="space-y-5 p-4 sm:p-5">
        <FormErrorSummary errors={error} />
        <dl className="grid grid-cols-3 gap-px overflow-hidden rounded-xl border border-border bg-border text-sm">
          <div className="bg-card p-3"><dt className="text-xs text-muted">Collected</dt><dd className="mt-0.5 font-bold tabular-nums">{money(batch.collected)}</dd></div>
          <div className="bg-card p-3"><dt className="text-xs text-muted">Deposited</dt><dd className="mt-0.5 font-bold tabular-nums">{money(Number(batch.banked) + Number(batch.pending))}</dd></div>
          <div className="bg-card p-3"><dt className="text-xs text-muted">Held</dt><dd className="mt-0.5 font-bold tabular-nums text-(--warning)">{money(held)}</dd></div>
        </dl>
        <RetentionFields value={value} onChange={setValue} options={options.data} held={held} branchId={batch.branch_id} />
      </div>
    </Drawer>
  );
}
