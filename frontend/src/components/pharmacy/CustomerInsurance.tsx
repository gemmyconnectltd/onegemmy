"use client";

import { useState } from "react";
import { Plus, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormErrorSummary, FormRow, FormSection } from "@/components/ui/FormKit";
import { useCustomerInsurance, useSaveCustomerInsurance } from "@/lib/api/hooks";
import type { ApiInsuranceCoverage, InsuranceCoverageInput } from "@/lib/api";
import { useCan } from "@/lib/can";
import { INSURANCE_TYPES, RELATIONSHIPS, useInsuranceOn } from "@/lib/insurance";
import { useSubmit } from "@/lib/useSubmit";
import { DrawerFooter, PageError, dateLabel, percentLabel } from "./InsuranceShared";
import { PlanPicker } from "./Pickers";

export interface CardForm { plan_id: string; plan_label: string; member_number: string; insurance_type: string; relationship_to_member: string; valid_from: string; valid_until: string }
export const EMPTY_CARD: CardForm = { plan_id: "", plan_label: "", member_number: "", insurance_type: "", relationship_to_member: "self", valid_from: "", valid_until: "" };

/** The card as the API takes it (empty fields are "not given"). */
export const cardInput = (card: CardForm) => ({
  plan_id: card.plan_id, member_number: card.member_number.trim(), insurance_type: card.insurance_type || null,
  relationship_to_member: card.relationship_to_member, valid_from: card.valid_from || null, valid_until: card.valid_until || null,
});

/** What is missing before a card can be saved; null when it is complete. */
export const cardProblem = (card: CardForm) => !card.plan_id ? "Choose the insurance plan on the customer's card." : !card.member_number.trim() ? "Enter the number on the insurance card." : null;

/** The fields of one insurance card. `prefix` matches the server's field names when the card is sent inside a customer. */
export function InsuranceCardFields({ card, onChange, prefix = "" }: { card: CardForm; onChange: (patch: Partial<CardForm>) => void; prefix?: string }) {
  return (
    <>
      <FormRow><Field label="Insurance plan" name={`${prefix}plan_id`} required><PlanPicker required value={card.plan_id} selectedLabel={card.plan_label} onPick={(id, label) => onChange({ plan_id: id, plan_label: label })} /></Field></FormRow>
      <Field label="Card number" name={`${prefix}member_number`} required><Input value={card.member_number} maxLength={100} required onChange={(e) => onChange({ member_number: e.target.value })} placeholder="e.g. MMI-00012345" /></Field>
      <Field label="The customer is" name={`${prefix}relationship_to_member`}><Select value={card.relationship_to_member} onChange={(e) => onChange({ relationship_to_member: e.target.value })}>{RELATIONSHIPS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
      <Field label="Insurance type" name={`${prefix}insurance_type`}><Select value={card.insurance_type} onChange={(e) => onChange({ insurance_type: e.target.value })}><option value="">Not specified</option>{INSURANCE_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
      <Field label="Valid from" name={`${prefix}valid_from`}><Input type="date" value={card.valid_from} onChange={(e) => onChange({ valid_from: e.target.value })} /></Field>
      <Field label="Valid until" name={`${prefix}valid_until`}><Input type="date" min={card.valid_from || undefined} value={card.valid_until} onChange={(e) => onChange({ valid_until: e.target.value })} /></Field>
    </>
  );
}

/** Add or edit one insurance card of a customer. */
export function InsuranceCardDrawer({ customerId, customerName, coverage, onClose, onSaved }: {
  customerId: string; customerName: string; coverage?: ApiInsuranceCoverage; onClose: () => void; onSaved?: (saved: ApiInsuranceCoverage) => void;
}) {
  const [card, setCard] = useState<CardForm>(coverage ? {
    plan_id: coverage.plan_id, plan_label: `${coverage.plan_name} · ${coverage.provider_name}`, member_number: coverage.member_number, insurance_type: coverage.insurance_type ?? "",
    relationship_to_member: coverage.relationship_to_member, valid_from: coverage.valid_from ?? "", valid_until: coverage.valid_until ?? "",
  } : EMPTY_CARD);
  const [active, setActive] = useState(coverage?.is_active ?? true);
  const [primary, setPrimary] = useState(coverage?.is_primary ?? true);
  const [notes, setNotes] = useState(coverage?.notes ?? "");
  const [missing, setMissing] = useState<string | null>(null);
  const save = useSaveCustomerInsurance();
  const relationships = RELATIONSHIPS.some(([v]) => v === card.relationship_to_member) ? card : { ...card, relationship_to_member: "other" };
  const submit = useSubmit(
    async () => {
      const data: InsuranceCoverageInput = { customer_id: customerId, ...cardInput(card), notes: notes.trim() || null, is_active: active, is_primary: primary };
      return save.mutateAsync({ id: coverage?.id, data });
    },
    { success: coverage ? "Insurance card updated" : "Insurance card added", onSuccess: (result) => { onSaved?.(result.data); onClose(); } },
  );
  return (
    <Drawer open onClose={() => { if (!submit.busy) onClose(); }} title={coverage ? "Edit insurance card" : "Add insurance card"} description={customerName} size="md"
      footer={<DrawerFooter formId="insurance-card-form" onCancel={onClose} busy={submit.busy} submitLabel={coverage ? "Save card" : "Add card"} />}>
      <form id="insurance-card-form" className="space-y-5 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); const problem = cardProblem(card); setMissing(problem); if (!problem) void submit.submit(); }}>
        <FormErrorSummary errors={missing} error={submit.error} />
        <FieldErrors errors={submit.fieldErrors}>
          <FormSection variant="plain" title="Insurance card">
            <InsuranceCardFields card={relationships} onChange={(patch) => { setMissing(null); setCard((c) => ({ ...c, ...patch })); }} />
            <FormRow><Field label="Notes" name="notes"><Textarea rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field></FormRow>
          </FormSection>
          <div className="space-y-2">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="h-4 w-4 accent-(--accent)" checked={primary} onChange={(e) => setPrimary(e.target.checked)} />Main card for this customer</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="h-4 w-4 accent-(--accent)" checked={active} onChange={(e) => setActive(e.target.checked)} />Active: can be used for sales</label>
          </div>
        </FieldErrors>
      </form>
    </Drawer>
  );
}

/** A customer's insurance cards, on their profile and in their details. Most customers have none, and pay 100% themselves. */
export function CustomerInsurancePanel({ customerId, customerName }: { customerId: string; customerName: string }) {
  const on = useInsuranceOn();
  const can = useCan();
  const cards = useCustomerInsurance(customerId, { enabled: on });
  const [open, setOpen] = useState<ApiInsuranceCoverage | "new" | null>(null);
  if (!on) return null;
  const canAdd = can("pharmacy", "create") || can("contacts", "create");
  return (
    <section aria-label="Insurance" className="rounded-xl border border-border bg-card p-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="pesaa-card-title flex items-center gap-2"><ShieldCheck size={15} className="text-accent" aria-hidden />Insurance</h2>
        {canAdd && <Button size="sm" variant="outline" onClick={() => setOpen("new")}><Plus size={14} aria-hidden />Add card</Button>}
      </div>
      {cards.isError ? <div className="mt-3"><PageError error={cards.error} fallback="The insurance cards could not be loaded." /></div>
        : cards.isLoading ? <p className="mt-2 text-xs text-muted">Loading…</p>
        : !cards.data?.length ? <p className="mt-2 text-xs text-muted">No insurance. This customer pays 100% of their purchases.</p>
        : <ul className="mt-3 divide-y divide-border">
            {cards.data.map((card) => (
              <li key={card.id} className="flex items-start justify-between gap-3 py-2.5 text-sm first:pt-0 last:pb-0">
                <div className="min-w-0">
                  <p className="font-medium">{card.provider_name} · {card.plan_name}</p>
                  <p className="text-xs text-muted">Card <span className="font-mono">{card.member_number}</span> · Insurer covers {percentLabel(card.default_insurer_percent)} by default{card.valid_until ? ` · Until ${dateLabel(card.valid_until)}` : ""}</p>
                  <p className="mt-1 flex flex-wrap gap-1.5">
                    {card.is_primary && card.is_active && <span className="pesaa-badge pesaa-badge-neutral">Main card</span>}
                    {card.unusable_reason ? <span className="pesaa-badge pesaa-badge-warning">{card.unusable_reason}</span> : <span className="pesaa-badge pesaa-badge-success">Can be used</span>}
                  </p>
                </div>
                {can("pharmacy", "update") && <Button size="sm" variant="outline" onClick={() => setOpen(card)}>Edit</Button>}
              </li>
            ))}
          </ul>}
      {open && <InsuranceCardDrawer customerId={customerId} customerName={customerName} coverage={open === "new" ? undefined : open} onClose={() => setOpen(null)} />}
    </section>
  );
}
