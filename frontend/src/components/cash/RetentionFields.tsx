"use client";

import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { FileDropzone, FormRow, FormSection } from "@/components/ui/FormKit";
import { useCashReviewers, type Options, type Reason } from "@/lib/api/cashControl";
import { addDays, PersonPicker, todayISO, useCashMoney } from "./shared";

export interface RetentionDraft { reason: Reason | ""; explanation: string; expected_date: string; reviewer_id: string; evidence: File | null }
export const emptyRetention = (): RetentionDraft => ({ reason: "", explanation: "", expected_date: addDays(todayISO(), 1), reviewer_id: "", evidence: null });

/** What must be said when cash stays undeposited. The amount is worked out, never typed. */
export function retentionProblem(d: RetentionDraft, options: Options | undefined, held: number, reviewersAvailable = true): string | null {
  if (!options) return "Loading the retention policy…";
  const p = options.policy;
  if (!d.reason) return "Choose why the cash is still held";
  const least = d.reason === "other" ? Math.max(p.explanation_min, 20) : p.explanation_min;
  if (d.explanation.trim().length < least) return `Explain in at least ${least} characters${d.reason === "other" ? " (\"Other\" needs a detailed explanation)" : ""}`;
  if (!d.expected_date || d.expected_date < todayISO()) return "The expected deposit date can't be earlier than today";
  if (held >= Number(p.approval_threshold) && reviewersAvailable && !d.reviewer_id) return "Choose the manager who will review it";
  if (p.evidence_reasons.includes(d.reason) && !d.evidence) return "Attach supporting evidence: it is required for this reason";
  return null;
}

export function RetentionFields({ value, onChange, options, held, branchId, cashierId }: {
  value: RetentionDraft; onChange: (v: RetentionDraft) => void; options: Options | undefined; held: number; branchId: string | null | undefined;
  /** The cashier whose cash it is: with independent approval on, they (and you) are not offered as reviewers. */
  cashierId?: string | null;
}) {
  const money = useCashMoney();
  const reviewers = useCashReviewers(branchId, !!options, cashierId);
  const policy = options?.policy;
  const needsReview = policy ? held >= Number(policy.approval_threshold) : true;
  const evidence = !!(policy && value.reason && policy.evidence_reasons.includes(value.reason as Reason));
  const set = (patch: Partial<RetentionDraft>) => onChange({ ...value, ...patch });
  const late = policy && value.expected_date > addDays(todayISO(), policy.max_retention_days);
  return (
    <div className="rounded-xl border border-(--warning)/40 bg-(--warning)/5 p-4 sm:p-5">
      <FormSection variant="plain" title={`Cash still held: ${money(held)}`}
        description={`This amount stays in the till. Say why and when it will be deposited${needsReview ? "; a manager reviews it" : "; it is below the review threshold, so it is recorded as accepted"}.`}>
        <Field label="Reason" required>
          <Select value={value.reason} onChange={(e) => set({ reason: e.target.value as Reason })}>
            <option value="">Choose a reason</option>
            {options?.reasons.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </Select>
        </Field>
        <Field label="Expected deposit date" required hint={late ? `More than ${policy?.max_retention_days} days: the owner or an administrator must approve it` : undefined}>
          <Input type="date" min={todayISO()} value={value.expected_date} onChange={(e) => set({ expected_date: e.target.value })} />
        </Field>
        <FormRow>
          <Field label="Explanation" required hint={value.reason === "other" ? "Give the full details: \"Other\" needs a detailed explanation" : undefined}>
            <Textarea rows={3} value={value.explanation} onChange={(e) => set({ explanation: e.target.value })} placeholder="What happened, and what will be done with the cash" maxLength={2000} />
          </Field>
        </FormRow>
        {needsReview && <FormRow>{reviewers.isLoading ? <p className="text-xs text-muted">Loading managers…</p>
          : !reviewers.data?.length ? <p className="rounded-lg bg-(--error)/10 px-3 py-2 text-xs text-(--error)">No independent manager can review this cash. It will wait as escalated until the owner assigns one or turns independent approval off.</p> : (
          <PersonPicker label="Reviewing manager" required value={value.reviewer_id} onChange={(id) => set({ reviewer_id: id })} placeholder="Search managers"
            people={reviewers.data.map((r) => ({ id: r.id, name: r.name, hint: [r.role, r.email].filter(Boolean).join(" · ") || undefined }))} />
        )}</FormRow>}
        {evidence && <FormRow>
          <FileDropzone label="Supporting evidence (required)" files={value.evidence ? [value.evidence] : []} onChange={(files) => set({ evidence: files[0] ?? null })}
            maxFiles={1} accept={["application/pdf", "image/png", "image/jpeg", "image/webp"]} />
        </FormRow>}
      </FormSection>
    </div>
  );
}
