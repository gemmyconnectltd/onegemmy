"use client";

import { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { Badge, InsuranceHeader, money, percent } from "@/components/insurance/shared";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary, MoneyField } from "@/components/ui/FormKit";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { Toggle } from "@/components/ui/Toggle";
import { useAuth } from "@/lib/auth";
import { useAppConfig } from "@/lib/appConfig";
import { insuranceApi, useInsuranceRefresh, useInsurers, type Insurer, type InsurerInput } from "@/lib/api/insurance";
import { useSubmit } from "@/lib/useSubmit";

/** The insurers the business bills: how much each pays by default and how long it takes to pay. */
export default function InsurersPage() {
  const insurers = useInsurers();
  const { hasPermission } = useAuth();
  const canManage = hasPermission("insurance:approve");
  const [editing, setEditing] = useState<Insurer | "new" | null>(null);
  const rows = insurers.data ?? [];
  return (
    <>
      <InsuranceHeader title="Insurers" description="Who you bill for patients' medicines, the share each pays and how soon it pays.">
        {canManage && <Button onClick={() => setEditing("new")}><Plus aria-hidden />Add insurer</Button>}
      </InsuranceHeader>
      <TableState loading={insurers.isLoading} error={insurers.error} onRetry={() => void insurers.refetch()} empty={!insurers.isLoading && rows.length === 0}
        title="No insurers yet" hint="Add the insurers your patients use (for example RSSB, MMI or a private insurer). Then add patients' cards."
        action={canManage ? <Button size="sm" onClick={() => setEditing("new")}><Plus aria-hidden />Add insurer</Button> : undefined} />
      {rows.length > 0 && (
        <TableWrap>
          <table>
            <thead><tr className="text-left"><th>Insurer</th><th className="text-right">Pays</th><th className="text-right">Pays within</th><th className="text-right">Plans</th><th className="text-right">Cards</th>
              <th className="text-right">Open claims</th><th className="text-right">Owed to you</th><th className="text-right">Overdue</th><th>Status</th>
              {canManage && <th className="text-right"><span className="sr-only">Actions</span></th>}</tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id}>
                  <td><span className="font-medium">{p.name}</span>{p.code && <span className="ml-1.5 text-xs text-muted">{p.code}</span>}
                    {(p.contact_name || p.phone || p.email) && <span className="block text-xs text-muted">{[p.contact_name, p.phone, p.email].filter(Boolean).join(" · ")}</span>}</td>
                  <td className="text-right tabular-nums">{percent(p.coverage_percent)}{p.maximum_amount != null && <span className="block text-xs text-muted">Up to {money(p.maximum_amount)} a sale</span>}</td>
                  <td className="text-right tabular-nums">{p.payment_terms_days} days</td>
                  <td className="text-right tabular-nums">{p.plans || "—"}</td>
                  <td className="text-right tabular-nums">{p.cards}</td>
                  <td className="text-right tabular-nums">{p.open_claims}</td>
                  <td className="text-right tabular-nums">{money(p.outstanding)}</td>
                  <td className={`text-right tabular-nums ${p.overdue > 0 ? "text-(--danger) font-medium" : ""}`}>{money(p.overdue)}</td>
                  <td>{p.is_active ? <Badge tone="success">Active</Badge> : <Badge tone="neutral">Switched off</Badge>}</td>
                  {canManage && <td className="text-right"><Button size="sm" variant="ghost" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p)}><Pencil size={14} aria-hidden /></Button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}
      {editing && <InsurerForm insurer={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function InsurerForm({ insurer, onClose }: { insurer: Insurer | null; onClose: () => void }) {
  const refresh = useInsuranceRefresh();
  const { currency } = useAppConfig();
  const [values, setValues] = useState({
    name: insurer?.name ?? "", code: insurer?.code ?? "", coverage: String(insurer?.coverage_percent ?? 100), terms: String(insurer?.payment_terms_days ?? 30),
    phone: insurer?.phone ?? "", email: insurer?.email ?? "", notes: insurer?.notes ?? "", active: insurer?.is_active ?? true,
    contact: insurer?.contact_name ?? "", maximum: insurer?.maximum_amount != null ? String(insurer.maximum_amount) : "",
  });
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof values>) => setValues((v) => ({ ...v, ...patch }));
  const save = useSubmit((body: InsurerInput) => insurer ? insuranceApi.updateInsurer(insurer.id, body) : insuranceApi.addInsurer(body), {
    success: insurer ? "Insurer updated." : "Insurer added.",
    onSuccess: () => { void refresh(); onClose(); },
  });
  const coverage = Number(values.coverage);
  const terms = Number(values.terms);
  const problems = {
    name: values.name.trim().length < 2 ? "Enter the insurer's name." : null,
    coverage_percent: values.coverage.trim() === "" || !(coverage >= 0 && coverage <= 100) ? "Enter a share between 0 and 100%." : null,
    payment_terms_days: values.terms.trim() === "" || !Number.isInteger(terms) || terms < 0 || terms > 365 ? "Enter a whole number of days between 0 and 365." : null,
    email: values.email.trim() && !/^\S+@\S+\.\S+$/.test(values.email.trim()) ? "Enter a valid email address." : null,
  };
  const shown = (key: keyof typeof problems) => (tried ? problems[key] : null);
  const list = tried ? Object.values(problems).filter((p): p is string => !!p) : [];
  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTried(true);
    if (Object.values(problems).some(Boolean)) return;
    void save.submit({
      name: values.name.trim(), code: values.code.trim() || null, coverage_percent: coverage, payment_terms_days: terms,
      maximum_amount: values.maximum.trim() ? Number(values.maximum) : null, contact_name: values.contact.trim() || null,
      phone: values.phone.trim() || null, email: values.email.trim() || null, notes: values.notes.trim() || null, is_active: values.active,
    });
  }
  return (
    <Drawer open side="center" size="lg" onClose={() => !save.busy && onClose()} title={insurer ? `Edit ${insurer.name}` : "Add an insurer"}
      description="The share is what the insurer pays by default. Its plans, coverage rules or a patient's card can say otherwise.">
      <form onSubmit={submit} noValidate className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={list} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-2">
            <Field label="Name" required name="name" error={shown("name")}><Input maxLength={150} value={values.name} onChange={(e) => set({ name: e.target.value })} placeholder="RSSB" /></Field>
            <Field label="Short code" name="code" hint="Optional, as printed on cards."><Input maxLength={30} value={values.code} onChange={(e) => set({ code: e.target.value })} /></Field>
            <Field label="Share the insurer pays (%)" required name="coverage_percent" error={shown("coverage_percent")}>
              <Input inputMode="decimal" value={values.coverage} onChange={(e) => set({ coverage: e.target.value })} /></Field>
            <Field label="Pays within (days)" required name="payment_terms_days" error={shown("payment_terms_days")} hint="A claim is overdue after this.">
              <Input inputMode="numeric" value={values.terms} onChange={(e) => set({ terms: e.target.value })} /></Field>
            <MoneyField label="Most it pays for one sale" currency={currency} hint="Optional. A plan has its own limit." value={values.maximum} onChange={(maximum) => set({ maximum })} />
            <Field label="Contact person" name="contact_name"><Input maxLength={150} value={values.contact} onChange={(e) => set({ contact: e.target.value })} /></Field>
            <Field label="Phone" name="phone"><Input maxLength={50} value={values.phone} onChange={(e) => set({ phone: e.target.value })} /></Field>
            <Field label="Email" name="email" error={shown("email")}><Input type="email" maxLength={150} value={values.email} onChange={(e) => set({ email: e.target.value })} /></Field>
            <Field label="Notes" name="notes" className="sm:col-span-2"><Textarea rows={2} maxLength={2000} value={values.notes} onChange={(e) => set({ notes: e.target.value })} /></Field>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5 sm:col-span-2">
              <span><span className="block text-sm font-medium">Active</span><span className="block text-xs text-muted">A switched-off insurer can&apos;t be used at the till.</span></span>
              <Toggle checked={values.active} onChange={(active) => set({ active })} label="Active" />
            </div>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={insurer ? "Save changes" : "Add insurer"} />
      </form>
    </Drawer>
  );
}
