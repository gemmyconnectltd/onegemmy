"use client";

import { CashPageHeader } from "@/components/cash/PageHeader";
import { useState } from "react";
import { shortDate } from "@/components/cash/shared";
import { Field, Input } from "@/components/ui/Form";
import { FormActions, FormErrorSummary, FormRow, FormSection, MoneyField } from "@/components/ui/FormKit";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { Toggle } from "@/components/ui/Toggle";
import { useAppConfig } from "@/lib/appConfig";
import { apiErrorMessage } from "@/lib/api/errors";
import { cashControlApi, useCashMutation, useCashPolicy, type Policy, type Reason } from "@/lib/api/cashControl";

/** The business's own retention rules. Nothing here is a universal limit. */
export default function RetentionPolicyPage() {
  const q = useCashPolicy();
  if (q.isError) return <LoadError error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Skeleton className="h-96 max-w-3xl" />;
  if (!q.data.can.configure) return <p className="text-sm text-muted">Only the owner, an administrator or someone allowed to set the cash retention policy can change it.</p>;
  return <PolicyForm initial={q.data} reasons={q.data.reasons} />;
}

function Switch({ checked, onChange, title, description }: { checked: boolean; onChange: (v: boolean) => void; title: string; description: string }) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-lg border border-border p-3">
      <div><p className="text-sm font-medium">{title}</p><p className="mt-0.5 text-xs text-muted">{description}</p></div>
      <Toggle checked={checked} onChange={onChange} label={title} />
    </div>
  );
}

function PolicyForm({ initial, reasons }: { initial: Policy; reasons: { value: Reason; label: string }[] }) {
  const { currency } = useAppConfig();
  const [p, setP] = useState(initial);
  const [bands, setBands] = useState(initial.aging_bands.join(", "));
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const save = useCashMutation(cashControlApi.savePolicy);
  const set = (patch: Partial<Policy>) => { setSaved(false); setP((x) => ({ ...x, ...patch })); };
  const parsed = bands.split(",").map((s) => s.trim()).filter(Boolean).map(Number);
  const bandsOk = parsed.length > 0 && parsed.every((v, i) => Number.isInteger(v) && v >= 0 && v <= 365 && (i === 0 || v > parsed[i - 1]));
  const whole = (v: string, min = 0, max = 60) => Math.min(max, Math.max(min, Math.round(Number(v) || 0)));
  const submit = async () => {
    if (!bandsOk || save.isPending) return;
    setError("");
    try {
      await save.mutateAsync({ approval_threshold: p.approval_threshold || "0", manager_limit: p.manager_limit ? p.manager_limit : null,
        approve_comment_above: p.approve_comment_above ? p.approve_comment_above : null, till_variance_threshold: p.till_variance_threshold || "0",
        max_retention_days: p.max_retention_days, escalate_after_days: p.escalate_after_days, explanation_min: p.explanation_min, evidence_reasons: p.evidence_reasons,
        independent_approval: p.independent_approval, confirm_deposits: p.confirm_deposits, aging_bands: parsed, tracking_from: p.tracking_from });
      setSaved(true);
    } catch (e) { setError(apiErrorMessage(e)); }
  };
  return (
    <>
    <CashPageHeader title="Settings" description="The retention policy: when retained cash needs a manager, deadlines and aging bands." deposit={false} />
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); void submit(); }} aria-label="Retention policy">
      <FormErrorSummary errors={error || (!bandsOk ? "Aging bands must be increasing whole numbers of days, e.g. 1, 3, 7, 14" : null)} />
      <FormSection title="Approval" description="When retained cash needs a manager, and how far a manager can go.">
        <MoneyField label="Review cash held from" currency={currency} value={p.approval_threshold} onChange={(v) => set({ approval_threshold: v })}
          hint="Cash held at or above this amount waits for a manager. 0 means every case is reviewed." />
        <MoneyField label="Comment required to approve from" currency={currency} value={p.approve_comment_above ?? ""} onChange={(v) => set({ approve_comment_above: v || null })}
          hint="Approving cash held at or above this amount needs a comment. Leave empty to keep comments optional." />
        <MoneyField label="Manager approval limit" currency={currency} value={p.manager_limit ?? ""} onChange={(v) => set({ manager_limit: v || null })}
          hint="Above this amount only the owner or an administrator can approve. Leave empty for no limit." />
        <FormRow><Switch checked={p.independent_approval} onChange={(v) => set({ independent_approval: v })} title="Independent approval"
          description="Nobody approves cash they collected or explained, or signs off their own cash count." /></FormRow>
        <FormRow><Switch checked={p.confirm_deposits} onChange={(v) => set({ confirm_deposits: v })} title="Finance confirms deposits"
          description="Deposits by people without banking approval wait until finance checks them against the bank, then reach the books." /></FormRow>
      </FormSection>

      <FormSection title="Till closing" description="When a till is closed with a difference between the count and the expected cash.">
        <MoneyField label="Review differences from" currency={currency} value={p.till_variance_threshold} onChange={(v) => set({ till_variance_threshold: v })}
          hint="A closing difference at or above this amount waits for a manager. 0 means every difference is reviewed; every difference is always explained." />
      </FormSection>

      <FormSection title="Holding period" description="How long cash may stay in the till before it needs attention.">
        <Field label="Maximum days cash may be held" hint="A later expected date needs the owner or an administrator."><Input type="number" min={0} max={60} value={p.max_retention_days} onChange={(e) => set({ max_retention_days: whole(e.target.value) })} /></Field>
        <Field label="Escalate when overdue by (days)" hint="The case is then flagged as escalated."><Input type="number" min={0} max={60} value={p.escalate_after_days} onChange={(e) => set({ escalate_after_days: whole(e.target.value) })} /></Field>
      </FormSection>

      <details className="group rounded-xl border border-border bg-card">
        <summary className="cursor-pointer list-none px-4 py-4 sm:px-5"><span className="pesaa-card-title">Advanced</span><span className="ml-2 text-xs text-muted">Explanations, evidence, aging bands and tracking start</span></summary>
        <div className="space-y-5 border-t border-border p-4 sm:p-5">
          <FormSection variant="plain" title="Explanations and evidence">
            <Field label="Shortest explanation (characters)" hint="&quot;Other&quot; always needs at least 20."><Input type="number" min={3} max={500} value={p.explanation_min} onChange={(e) => set({ explanation_min: whole(e.target.value, 3, 500) })} /></Field>
            <FormRow>
              <fieldset><legend className="mb-2 text-[13px] font-medium">Evidence required for</legend>
                <div className="grid gap-2 sm:grid-cols-2">{reasons.map((r) => (
                  <label key={r.value} className="flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm"><input type="checkbox" checked={p.evidence_reasons.includes(r.value)}
                    onChange={(e) => set({ evidence_reasons: e.target.checked ? [...p.evidence_reasons, r.value] : p.evidence_reasons.filter((x) => x !== r.value) })} />{r.label}</label>))}</div>
              </fieldset>
            </FormRow>
          </FormSection>
          <FormSection variant="plain" title="Reporting and tracking">
            <Field label="Aging bands (days)" hint="Increasing day counts, e.g. 1, 3, 7, 14"><Input value={bands} onChange={(e) => { setSaved(false); setBands(e.target.value); }} aria-invalid={!bandsOk || undefined} /></Field>
            <Field label="Track till cash from" hint={`Cash collected before this day is left out (now ${shortDate(initial.tracking_from)}).`}><Input type="date" value={p.tracking_from} onChange={(e) => set({ tracking_from: e.target.value })} /></Field>
          </FormSection>
        </div>
      </details>

      {saved && <p role="status" className="text-sm font-semibold text-(--success)">Retention policy saved.</p>}
      <FormActions submitLabel="Save policy" busy={save.isPending} disabled={!bandsOk} sticky />
    </form>
    </>
  );
}
