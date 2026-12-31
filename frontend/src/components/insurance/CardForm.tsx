"use client";

import { useState } from "react";
import { INSURANCE_TYPES, RELATIONSHIPS, percent } from "@/components/insurance/shared";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { Toggle } from "@/components/ui/Toggle";
import { useCustomers } from "@/lib/api/hooks";
import { insuranceApi, useInsuranceRefresh, useInsurers, usePlans, type CardInput, type InsuranceCard, type Insurer, type Relationship } from "@/lib/api/insurance";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { useSubmit } from "@/lib/useSubmit";

export interface CardValues {
  providerId: string; planId: string; member: string; type: string; relationship: Relationship; holder: string; coverage: string; from: string; expires: string;
  /** The chosen insurer has plans, so the card must name one. */
  needsPlan: boolean;
}
export const EMPTY_CARD: CardValues = { providerId: "", planId: "", member: "", type: "", relationship: "self", holder: "", coverage: "", from: "", expires: "", needsPlan: false };

/** The card as the API takes it (empty fields are "not given"). */
export const cardBody = (v: CardValues): Omit<CardInput, "customer_id"> => ({
  provider_id: v.providerId, plan_id: v.planId || null, member_number: v.member.trim(), insurance_type: v.type || null, relationship_to_holder: v.relationship,
  holder_name: v.relationship === "self" ? null : v.holder.trim() || null, coverage_percent: v.coverage.trim() ? Number(v.coverage) : null,
  valid_from: v.from || null, expires_on: v.expires || null,
});

export function cardProblems(v: CardValues): Record<string, string> {
  const share = Number(v.coverage);
  const out: Record<string, string> = {};
  if (!v.providerId) out.provider_id = "Select the insurer.";
  if (v.needsPlan && !v.planId) out.plan_id = "Select the plan on the card.";
  if (!v.member.trim()) out.member_number = "Enter the member number on the card.";
  if (v.relationship !== "self" && !v.holder.trim()) out.holder_name = "Enter the name of the member this patient depends on.";
  if (v.coverage.trim() && !(share >= 0 && share <= 100)) out.coverage_percent = "Enter a share between 0 and 100%, or leave it empty.";
  if (v.from && v.expires && v.expires < v.from) out.expires_on = "The card can't expire before it starts.";
  return out;
}

/** The fields of one card. `prefix` matches the server's field names when the card is sent inside a customer. */
export function CardFields({ card, onChange, problems = {}, prefix = "", lockInsurer = false }: { card: CardValues; onChange: (patch: Partial<CardValues>) => void; problems?: Record<string, string>; prefix?: string; /** The insurer was chosen before: show it, don't ask again. */ lockInsurer?: boolean }) {
  const insurers = useInsurers(true);
  const plans = usePlans({ provider_id: card.providerId || undefined, active: true }, 1, 200, !!card.providerId);
  const insurer = (insurers.data ?? []).find((p) => p.id === card.providerId);
  const options = card.providerId ? (plans.data?.items ?? []).filter((p) => p.provider_id === card.providerId) : [];
  const share = options.find((p) => p.id === card.planId)?.coverage_percent ?? insurer?.coverage_percent;
  const hasPlans = !!insurer?.plans;
  return (
    <>
      {!lockInsurer && <Field label="Insurer" required name={`${prefix}provider_id`} error={problems.provider_id}>
        <Select value={card.providerId} onChange={(e) => onChange({ providerId: e.target.value, planId: "", needsPlan: !!insurers.data?.find((p) => p.id === e.target.value)?.plans })}>
          <option value="">{insurers.isLoading ? "Loading…" : "Select…"}</option>
          {(insurers.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
      </Field>}
      {hasPlans && (
        <Field label="Plan" required name={`${prefix}plan_id`} error={problems.plan_id}>
          <Select value={card.planId} onChange={(e) => onChange({ planId: e.target.value })}>
            <option value="">{plans.isLoading ? "Loading…" : "Select…"}</option>
            {options.map((p) => <option key={p.id} value={p.id}>{p.name} ({percent(p.coverage_percent)})</option>)}
          </Select>
        </Field>
      )}
      <Field label="Member number" required name={`${prefix}member_number`} error={problems.member_number} hint="As printed on the card.">
        <Input maxLength={80} value={card.member} onChange={(e) => onChange({ member: e.target.value })} /></Field>
      <Field label="The patient is" name={`${prefix}relationship_to_holder`}>
        <Select value={card.relationship} onChange={(e) => onChange({ relationship: e.target.value as Relationship })}>
          {RELATIONSHIPS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </Select>
      </Field>
      {card.relationship !== "self" && (
        <Field label="Member's name" required name={`${prefix}holder_name`} error={problems.holder_name}>
          <Input maxLength={150} value={card.holder} onChange={(e) => onChange({ holder: e.target.value })} /></Field>
      )}
      <Field label="Insurance type" name={`${prefix}insurance_type`}>
        <Select value={card.type} onChange={(e) => onChange({ type: e.target.value })}>
          <option value="">Not specified</option>
          {INSURANCE_TYPES.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </Select>
      </Field>
      <Field label="Share the insurer pays (%)" name={`${prefix}coverage_percent`} error={problems.coverage_percent}
        hint={share == null ? "Only if this card has its own share." : `Empty uses ${percent(share)}.`}>
        <Input inputMode="decimal" value={card.coverage} onChange={(e) => onChange({ coverage: e.target.value })} /></Field>
      <Field label="Valid from" name={`${prefix}valid_from`}><Input type="date" value={card.from} onChange={(e) => onChange({ from: e.target.value })} /></Field>
      <Field label="Expires on" name={`${prefix}expires_on`} error={problems.expires_on}><Input type="date" min={card.from || undefined} value={card.expires} onChange={(e) => onChange({ expires: e.target.value })} /></Field>
    </>
  );
}

/** Add or change a patient's insurance card. `patient` fixes the patient (used at the till, where the customer is already chosen). */
export function CardForm({ card, patient, insurer, onClose, onSaved }: {
  card: InsuranceCard | null; patient?: { id: string; name: string }; /** Already chosen for a new card. */ insurer?: Insurer; onClose: () => void; onSaved?: (card: InsuranceCard) => void;
}) {
  const refresh = useInsuranceRefresh();
  const [search, setSearch] = useState("");
  const customers = useCustomers(1, 20, useDebouncedValue(search) || undefined, undefined, { enabled: !card && !patient });
  const [who, setWho] = useState({ id: card?.customer_id ?? patient?.id ?? "", name: card?.customer_name ?? patient?.name ?? "" });
  const [values, setValues] = useState<CardValues>(card ? {
    providerId: card.provider_id, planId: card.plan_id ?? "", member: card.member_number, type: card.insurance_type ?? "", relationship: card.relationship_to_holder,
    holder: card.holder_name ?? "", coverage: card.coverage_percent != null ? String(card.coverage_percent) : "", from: card.valid_from ?? "", expires: card.expires_on ?? "",
    needsPlan: !!card.plan_id,
  } : { ...EMPTY_CARD, providerId: insurer?.id ?? "", needsPlan: !!insurer?.plans });
  const [active, setActive] = useState(card?.is_active ?? true);
  const [primary, setPrimary] = useState(card?.is_primary ?? false);
  const [notes, setNotes] = useState(card?.notes ?? "");
  const [tried, setTried] = useState(false);
  const save = useSubmit((body: CardInput) => (card ? insuranceApi.updateCard(card.id, body) : insuranceApi.addCard(body)).then((r) => r.data), {
    success: card ? "Insurance card updated." : "Insurance card added.",
    onSuccess: (saved) => { void refresh(); onSaved?.(saved); onClose(); },
  });
  const problems = { ...(who.id ? {} : { customer_id: "Select the patient." }), ...cardProblems(values) } as Record<string, string>;
  const shown: Record<string, string> = tried ? problems : {};
  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTried(true);
    if (Object.keys(problems).length) return;
    void save.submit({ ...(card ? {} : { customer_id: who.id }), ...cardBody(values), notes: notes.trim() || null, is_active: active, is_primary: primary });
  }
  return (
    <Drawer open side="center" size="lg" onClose={() => !save.busy && onClose()} title={card ? "Edit insurance card" : "Add an insurance card"}
      description="The till bills the insurer's share of each sale to this card; the patient pays the rest.">
      <form onSubmit={submit} noValidate className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={Object.values(shown)} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-2">
            <Field label="Patient" required name="customer_id" error={shown.customer_id} className="sm:col-span-2">
              {card || patient ? <p className="rounded-lg border border-border bg-surface px-3 py-2 text-sm">{who.name || "—"}</p> : (
                <SearchSelect label="Patient" value={who.id} selectedLabel={who.name} query={search} onQueryChange={setSearch}
                  loading={customers.isFetching} error={customers.isError ? customers.error : undefined} onRetry={() => void customers.refetch()}
                  items={(customers.data?.items ?? []).map((c) => ({ id: c.id, label: c.name, hint: c.phone ?? undefined }))}
                  onSelect={(id) => setWho({ id, name: customers.data?.items.find((c) => c.id === id)?.name ?? "" })}
                  placeholder="Search your customers…" emptyText="No customer matches. Add the patient in Customers first." />
              )}
            </Field>
            <CardFields card={values} onChange={(patch) => setValues((v) => ({ ...v, ...patch }))} problems={shown} />
            <Field label="Notes" name="notes" className="sm:col-span-2"><Textarea rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5">
              <span><span className="block text-sm font-medium">Main card</span><span className="block text-xs text-muted">Listed first at the till.</span></span>
              <Toggle checked={primary} onChange={setPrimary} label="Main card" />
            </div>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5">
              <span><span className="block text-sm font-medium">Card in use</span><span className="block text-xs text-muted">A switched-off card can&apos;t be used at the till.</span></span>
              <Toggle checked={active} onChange={setActive} label="Card in use" />
            </div>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={card ? "Save changes" : "Add card"} />
      </form>
    </Drawer>
  );
}
