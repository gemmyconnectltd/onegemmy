"use client";

import { useEffect, useId, useState } from "react";
import { CustomerInsurancePanel } from "@/components/insurance/CustomerInsurance";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select } from "@/components/ui/Form";
import { FormErrorSummary, MoneyField } from "@/components/ui/FormKit";
import type { ApiCustomer } from "@/lib/api";
import { useUpdateCustomer } from "@/lib/api/hooks";
import { useSubmit } from "@/lib/useSubmit";

const typeLabel = (t: string) => (t === "vip" ? "VIP" : t.charAt(0).toUpperCase() + t.slice(1));

/** Edit a customer of a business that works with insurers: their details and their insurance cards in one window, like NewCustomerPage.
 *  The Customers page (`office`) also sets the type, status and credit limit. Businesses without Insurance keep the short forms. */
export function EditCustomerPage({ customer, office, onClose, onSaved }: {
  customer: ApiCustomer; onClose: () => void; onSaved: (id: string, name: string) => void;
  /** `creditCurrency` only for someone who may set a credit limit. */
  office?: { types: string[]; creditCurrency?: string };
}) {
  const formId = useId();
  const [start] = useState({ type: customer.customer_type, name: customer.name, phone: customer.phone ?? "", address: customer.address ?? "", email: customer.email ?? "", tin: customer.tin ?? "",
    active: customer.is_active, creditLimit: customer.credit_daily_limit == null ? "" : String(customer.credit_daily_limit) });
  const [who, setWho] = useState(start);
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof who>) => setWho((w) => ({ ...w, ...patch }));
  const person = who.type !== "business" && who.type !== "wholesale";
  const update = useUpdateCustomer();

  // The till's shortcuts (F8 hold, F9 pay…) must not act on the sale behind this window.
  useEffect(() => {
    const stop = (e: KeyboardEvent) => { if (["F2", "F4", "F8", "F9"].includes(e.key)) { e.preventDefault(); e.stopImmediatePropagation(); } };
    window.addEventListener("keydown", stop, true);
    return () => window.removeEventListener("keydown", stop, true);
  }, []);

  const save = useSubmit(() => update.mutateAsync({ id: customer.id, data: {
    name: who.name.trim(), phone: who.phone.trim() || null, email: who.email.trim() || null, address: who.address.trim() || null, ...(who.tin.trim() ? { tin: who.tin.trim() } : {}),
    ...(office ? { customer_type: who.type, is_active: who.active } : {}), ...(office?.creditCurrency ? { credit_daily_limit: who.creditLimit.trim() || null } : {}),
  } }), { success: "Customer updated.", onSuccess: () => onSaved(customer.id, who.name.trim()) });

  const problems: Record<string, string> = {
    ...(who.name.trim() ? {} : { name: person ? "Enter the customer's name." : "Enter the business name." }),
    ...(start.tin && !who.tin.trim() ? { tin: "The TIN can't be removed. It appears on their receipts and invoices." } : {}),
  };
  const shown = tried ? problems : {};
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setTried(true);
    if (!Object.keys(problems).length) void save.submit();
  };

  return (
    <Drawer open side="center" size="document" title="Edit customer" description={customer.name} onClose={() => { if (!save.busy) onClose(); }} dirty={JSON.stringify(who) !== JSON.stringify(start)}>
      <div className="space-y-5 p-4 sm:p-6">
        <form id={formId} onSubmit={submit} noValidate className="space-y-5">
          <FormErrorSummary errors={Object.values(shown)} error={save.error} />
          <FieldErrors errors={save.fieldErrors}>
            <fieldset disabled={save.busy} className="grid min-w-0 gap-4 sm:grid-cols-2">
              <Field label={person ? "Full name" : "Business name"} required name="name" error={shown.name}><Input data-autofocus maxLength={255} value={who.name} onChange={(e) => set({ name: e.target.value })} /></Field>
              <Field label="Phone number" name="phone"><Input type="tel" maxLength={50} value={who.phone} onChange={(e) => set({ phone: e.target.value })} /></Field>
              <Field label="District or address (optional)" name="address"><Input value={who.address} onChange={(e) => set({ address: e.target.value })} /></Field>
              <Field label="Email (optional)" name="email"><Input type="email" maxLength={255} value={who.email} onChange={(e) => set({ email: e.target.value })} /></Field>
              {office && <>
                <Field label="Customer type" name="customer_type"><Select value={who.type} onChange={(e) => set({ type: e.target.value })}>{[...new Set([...office.types, start.type])].map((t) => <option key={t} value={t}>{typeLabel(t)}</option>)}</Select></Field>
                <Field label="Status" name="is_active"><Select value={who.active ? "active" : "inactive"} onChange={(e) => set({ active: e.target.value === "active" })}><option value="active">Active</option><option value="inactive">Inactive</option></Select></Field>
              </>}
              <Field label={start.tin ? "TIN" : "TIN (optional)"} required={!!start.tin} name="tin" error={shown.tin}><Input inputMode="numeric" maxLength={50} value={who.tin} onChange={(e) => set({ tin: e.target.value })} /></Field>
              {office?.creditCurrency && <MoneyField id="credit_daily_limit" label="Daily credit limit (optional)" aria-label="Customer daily credit limit" currency={office.creditCurrency} value={who.creditLimit} onChange={(creditLimit) => set({ creditLimit })} hint="Empty uses the business default. Zero requires approval for any credit." />}
            </fieldset>
          </FieldErrors>
        </form>
        {/* Outside the form: a card is saved on its own, in its own window */}
        <CustomerInsurancePanel customerId={customer.id} customerName={customer.name} />
      </div>
      <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-2 rounded-b-2xl border-t border-border bg-card p-3 sm:px-6 sm:py-4">
        <Button type="button" variant="outline" disabled={save.busy} onClick={onClose}>Cancel</Button>
        <Button type="submit" form={formId} disabled={save.busy} aria-busy={save.busy} className="min-w-40 sm:min-w-64">{save.busy ? "Saving…" : "Save changes"}</Button>
      </div>
    </Drawer>
  );
}
