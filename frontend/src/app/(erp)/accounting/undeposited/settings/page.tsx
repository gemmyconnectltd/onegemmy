"use client";

import { useState } from "react";
import { Panel, shortDate } from "@/components/cash/shared";
import { Button } from "@/components/ui/Button";
import { Field, Input } from "@/components/ui/Form";
import { LoadError } from "@/components/ui/LoadState";
import { Toggle } from "@/components/ui/Toggle";
import { apiErrorMessage } from "@/lib/api/errors";
import { cashControlApi, useCashMutation, useCashPolicy, type Policy, type Reason } from "@/lib/api/cashControl";

/** The business's own retention rules: nothing here is a universal limit. */
export default function RetentionPolicyPage() {
  const q = useCashPolicy();
  if (q.isError) return <LoadError error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <p className="text-sm text-muted">Loading…</p>;
  if (!q.data.can.configure) return <p className="text-sm text-muted">Only the owner, an administrator or someone allowed to set the cash retention policy can change it.</p>;
  return <PolicyForm initial={q.data} reasons={q.data.reasons} />;
}

function PolicyForm({ initial, reasons }: { initial: Policy; reasons: { value: Reason; label: string }[] }) {
  const [p, setP] = useState(initial);
  const [bands, setBands] = useState(initial.aging_bands.join(", "));
  const [message, setMessage] = useState("");
  const save = useCashMutation(cashControlApi.savePolicy);
  const set = (patch: Partial<Policy>) => { setMessage(""); setP((x) => ({ ...x, ...patch })); };
  const parsedBands = bands.split(",").map((s) => Number(s.trim())).filter((n) => Number.isFinite(n));
  const bandsOk = parsedBands.length > 0 && parsedBands.every((n, i) => n >= 0 && n <= 365 && Number.isInteger(n) && (i === 0 || n > parsedBands[i - 1]));
  const submit = async () => {
    if (!bandsOk) return;
    try {
      await save.mutateAsync({ approval_threshold: String(Number(p.approval_threshold) || 0), manager_limit: p.manager_limit === null || p.manager_limit === "" ? null : String(Number(p.manager_limit)),
        max_retention_days: p.max_retention_days, escalate_after_days: p.escalate_after_days, explanation_min: p.explanation_min, evidence_reasons: p.evidence_reasons,
        independent_approval: p.independent_approval, confirm_deposits: p.confirm_deposits, aging_bands: parsedBands, tracking_from: p.tracking_from });
      setMessage("Retention policy saved.");
    } catch (e) { setMessage(apiErrorMessage(e)); }
  };
  const num = (v: string) => (v === "" ? 0 : Math.max(0, Math.round(Number(v))));
  return (
    <div className="grid max-w-4xl gap-4">
      <Panel title="Approval">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Review cash held from" hint="Retained cash at or above this amount waits for a manager. 0 = every case is reviewed.">
            <Input type="number" min={0} step="any" value={p.approval_threshold} onChange={(e) => set({ approval_threshold: e.target.value })} /></Field>
          <Field label="Manager approval limit" hint="Above this amount only the owner or an administrator can approve. Empty = no limit.">
            <Input type="number" min={0} step="any" value={p.manager_limit ?? ""} onChange={(e) => set({ manager_limit: e.target.value === "" ? null : e.target.value })} /></Field>
        </div>
        <div className="mt-4 space-y-3">
          <div className="flex items-center gap-3"><Toggle checked={p.independent_approval} onChange={(v: boolean) => set({ independent_approval: v })} label="Independent approval: nobody approves cash they collected or explained, or signs off their own count" /><span className="text-sm">Independent approval: nobody approves cash they collected or explained, or signs off their own count</span></div>
          <div className="flex items-center gap-3"><Toggle checked={p.confirm_deposits} onChange={(v: boolean) => set({ confirm_deposits: v })} label="Finance confirms deposits against the bank before they reach the books" /><span className="text-sm">Finance confirms deposits against the bank before they reach the books</span></div>
        </div>
      </Panel>
      <Panel title="Holding period">
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Maximum days cash may be held" hint="A later expected date needs the owner or an administrator."><Input type="number" min={0} max={60} value={p.max_retention_days} onChange={(e) => set({ max_retention_days: num(e.target.value) })} /></Field>
          <Field label="Escalate when overdue by (days)" hint="Shown to the owner as escalated."><Input type="number" min={0} max={60} value={p.escalate_after_days} onChange={(e) => set({ escalate_after_days: num(e.target.value) })} /></Field>
          <Field label="Aging bands (days)" hint={bandsOk ? "Increasing day counts, e.g. 1, 3, 7, 14" : "Use increasing whole numbers, e.g. 1, 3, 7, 14"}><Input value={bands} onChange={(e) => { setMessage(""); setBands(e.target.value); }} /></Field>
        </div>
      </Panel>
      <Panel title="Explanations and evidence">
        <Field label="Shortest explanation (characters)" hint="&quot;Other&quot; always needs at least 20." className="max-w-xs"><Input type="number" min={3} max={500} value={p.explanation_min} onChange={(e) => set({ explanation_min: Math.max(3, num(e.target.value)) })} /></Field>
        <fieldset className="mt-4"><legend className="text-[13px] font-medium">Evidence required for</legend>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">{reasons.map((r) => (
            <label key={r.value} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={p.evidence_reasons.includes(r.value)}
              onChange={(e) => set({ evidence_reasons: e.target.checked ? [...p.evidence_reasons, r.value] : p.evidence_reasons.filter((x) => x !== r.value) })} />{r.label}</label>))}</div>
        </fieldset>
      </Panel>
      <Panel title="Tracking">
        <Field label="Track till cash from" hint={`Cash collected before this day is left out (currently ${shortDate(initial.tracking_from)}).`} className="max-w-xs">
          <Input type="date" value={p.tracking_from} onChange={(e) => set({ tracking_from: e.target.value })} /></Field>
      </Panel>
      <div className="flex items-center gap-3">
        <Button onClick={submit} disabled={!bandsOk} loading={save.isPending} loadingLabel="Saving…">Save policy</Button>
        {message && <p role="status" className="text-sm text-muted">{message}</p>}
      </div>
    </div>
  );
}
