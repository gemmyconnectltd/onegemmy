"use client";

import { useState } from "react";
import { RELATIONSHIPS } from "@/components/insurance/shared";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select } from "@/components/ui/Form";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { Toggle } from "@/components/ui/Toggle";
import { useCustomers } from "@/lib/api/hooks";
import { insuranceApi, useInsuranceRefresh, useInsurers, type CardInput, type InsuranceCard, type Relationship } from "@/lib/api/insurance";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { useSubmit } from "@/lib/useSubmit";

/** Add or change a patient's insurance card. `patient` fixes the patient (used at the till, where the customer is already chosen). */
export function CardForm({ card, patient, onClose, onSaved }: {
  card: InsuranceCard | null; patient?: { id: string; name: string }; onClose: () => void; onSaved?: (card: InsuranceCard) => void;
}) {
  const refresh = useInsuranceRefresh();
  const insurers = useInsurers(true);
  const [search, setSearch] = useState("");
  const customers = useCustomers(1, 20, useDebouncedValue(search) || undefined, undefined, { enabled: !card && !patient });
  const [values, setValues] = useState({
    customerId: card?.customer_id ?? patient?.id ?? "", customerName: card?.customer_name ?? patient?.name ?? "",
    providerId: card?.provider_id ?? "", member: card?.member_number ?? "", holder: card?.holder_name ?? "",
    relationship: (card?.relationship_to_holder ?? "self") as Relationship, coverage: card?.coverage_percent != null ? String(card.coverage_percent) : "",
    expires: card?.expires_on ?? "", active: card?.is_active ?? true,
  });
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof values>) => setValues((v) => ({ ...v, ...patch }));
  const save = useSubmit((body: CardInput) => (card ? insuranceApi.updateCard(card.id, body) : insuranceApi.addCard(body)).then((r) => r.data), {
    success: card ? "Insurance card updated." : "Insurance card added.",
    onSuccess: (saved) => { void refresh(); onSaved?.(saved); onClose(); },
  });
  const coverage = Number(values.coverage);
  const problems = {
    customer_id: !values.customerId ? "Select the patient." : null,
    provider_id: !values.providerId ? "Select the insurer." : null,
    member_number: !values.member.trim() ? "Enter the member number on the card." : null,
    holder_name: values.relationship !== "self" && !values.holder.trim() ? "Enter the name of the member this patient depends on." : null,
    coverage_percent: values.coverage.trim() && !(coverage >= 0 && coverage <= 100) ? "Enter a share between 0 and 100%, or leave it empty." : null,
  };
  const shown = (key: keyof typeof problems) => (tried ? problems[key] : null);
  const list = tried ? Object.values(problems).filter((p): p is string => !!p) : [];
  const insurer = (insurers.data ?? []).find((p) => p.id === values.providerId);
  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTried(true);
    if (Object.values(problems).some(Boolean)) return;
    void save.submit({
      ...(card ? {} : { customer_id: values.customerId }), provider_id: values.providerId, member_number: values.member.trim(),
      holder_name: values.holder.trim() || null, relationship_to_holder: values.relationship,
      coverage_percent: values.coverage.trim() ? coverage : null, expires_on: values.expires || null, is_active: values.active,
    });
  }
  const fixedPatient = !!card || !!patient;
  return (
    <Drawer open side="center" size="lg" onClose={() => !save.busy && onClose()} title={card ? "Edit insurance card" : "Add an insurance card"}
      description="The till bills the insurer's share of each sale to this card; the patient pays the rest.">
      <form onSubmit={submit} noValidate className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={list} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-2">
            <Field label="Patient" required name="customer_id" error={shown("customer_id")} className="sm:col-span-2">
              {fixedPatient ? <p className="rounded-lg border border-border bg-surface px-3 py-2 text-sm">{values.customerName || "—"}</p> : (
                <SearchSelect label="Patient" value={values.customerId} selectedLabel={values.customerName} query={search} onQueryChange={setSearch}
                  loading={customers.isFetching} error={customers.isError ? customers.error : undefined} onRetry={() => void customers.refetch()}
                  items={(customers.data?.items ?? []).map((c) => ({ id: c.id, label: c.name, hint: c.phone ?? undefined }))}
                  onSelect={(id) => set({ customerId: id, customerName: customers.data?.items.find((c) => c.id === id)?.name ?? "" })}
                  placeholder="Search your customers…" emptyText="No customer matches. Add the patient in Customers first." />
              )}
            </Field>
            <Field label="Insurer" required name="provider_id" error={shown("provider_id")}>
              <Select value={values.providerId} onChange={(e) => set({ providerId: e.target.value })}>
                <option value="">Select…</option>
                {(insurers.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name} ({p.coverage_percent}%)</option>)}
              </Select>
            </Field>
            <Field label="Member number" required name="member_number" error={shown("member_number")}>
              <Input maxLength={80} value={values.member} onChange={(e) => set({ member: e.target.value })} /></Field>
            <Field label="The patient is" name="relationship_to_holder">
              <Select value={values.relationship} onChange={(e) => set({ relationship: e.target.value as Relationship })}>
                {RELATIONSHIPS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </Select>
            </Field>
            <Field label="Member's name" name="holder_name" required={values.relationship !== "self"} error={shown("holder_name")}
              hint={values.relationship === "self" ? "Only for a dependant." : undefined}>
              <Input maxLength={150} value={values.holder} onChange={(e) => set({ holder: e.target.value })} disabled={values.relationship === "self"} /></Field>
            <Field label="Share the insurer pays (%)" name="coverage_percent" error={shown("coverage_percent")}
              hint={insurer ? `Empty uses ${insurer.name}'s ${insurer.coverage_percent}%.` : "Empty uses the insurer's share."}>
              <Input inputMode="decimal" value={values.coverage} onChange={(e) => set({ coverage: e.target.value })} /></Field>
            <Field label="Expires on" name="expires_on"><Input type="date" value={values.expires} onChange={(e) => set({ expires: e.target.value })} /></Field>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5 sm:col-span-2">
              <span><span className="block text-sm font-medium">Card in use</span><span className="block text-xs text-muted">A switched-off card can&apos;t be used at the till.</span></span>
              <Toggle checked={values.active} onChange={(active) => set({ active })} label="Card in use" />
            </div>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={card ? "Save changes" : "Add card"} />
      </form>
    </Drawer>
  );
}
