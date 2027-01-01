"use client";

import { useState } from "react";
import { Check, ListPlus, Pencil, Plus } from "lucide-react";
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
import { insuranceApi, useCommonInsurers, useInsuranceRefresh, useInsurers, type CommonInsurer, type Insurer, type InsurerInput } from "@/lib/api/insurance";
import { useSubmit } from "@/lib/useSubmit";

/** The insurers the business bills: how much each pays by default and how long it takes to pay. */
export default function InsurersPage() {
  const insurers = useInsurers();
  const { hasPermission } = useAuth();
  const canManage = hasPermission("insurance:approve");
  const [editing, setEditing] = useState<Insurer | "new" | null>(null);
  const [common, setCommon] = useState(false);
  const rows = insurers.data ?? [];
  return (
    <>
      <InsuranceHeader title="Insurers" description="Who you bill for patients' medicines, the share each pays and how soon it pays.">
        {canManage && <Button variant="secondary" onClick={() => setCommon(true)}><ListPlus aria-hidden />Add Rwanda&apos;s insurers</Button>}
        {canManage && <Button onClick={() => setEditing("new")}><Plus aria-hidden />Add insurer</Button>}
      </InsuranceHeader>
      <TableState loading={insurers.isLoading} error={insurers.error} onRetry={() => void insurers.refetch()} empty={!insurers.isLoading && rows.length === 0}
        title="No insurers yet" hint="Add the insurers your patients use (for example RSSB, MMI or a private insurer). Then add patients' cards."
        action={canManage ? <Button size="sm" onClick={() => setCommon(true)}><ListPlus aria-hidden />Add Rwanda&apos;s insurers</Button> : undefined} />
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
      {common && <CommonInsurers onClose={() => setCommon(false)} />}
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
  const presets = useCommonInsurers(!insurer);
  const pick = (c: CommonInsurer) => set({ name: c.name, code: c.code, coverage: String(c.coverage_percent), notes: `${c.description} Check the share and payment days against your agreement.` });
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
        {!insurer && (presets.data ?? []).some((c) => !c.added) && (
          <div>
            <p className="mb-1.5 text-xs font-medium text-muted">Common in Rwanda: pick one to fill in the form</p>
            <div className="flex flex-wrap gap-1.5">
              {(presets.data ?? []).filter((c) => !c.added).map((c) => (
                <Button key={c.code} type="button" size="sm" variant={values.code === c.code ? "primary" : "secondary"} onClick={() => pick(c)}>{c.code}</Button>
              ))}
            </div>
          </div>
        )}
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

const KINDS: Record<string, string> = { public: "Public", community: "Community", employer: "Employer scheme", private: "Private" };

/** Rwanda's common health insurers, all ticked to start: the business unticks the ones it doesn't work with and adds the rest in one save. */
function CommonInsurers({ onClose }: { onClose: () => void }) {
  const list = useCommonInsurers();
  const refresh = useInsuranceRefresh();
  const rows = list.data ?? [];
  const [off, setOff] = useState<Set<string>>(new Set());
  const chosen = rows.filter((c) => !c.added && !off.has(c.code)).map((c) => c.code);
  const save = useSubmit((codes: string[]) => insuranceApi.addCommonInsurers(codes), {
    success: (res) => `${res.data.added.length} insurer${res.data.added.length === 1 ? "" : "s"} added.`,
    onSuccess: () => { void refresh(); onClose(); },
  });
  const toggle = (code: string) => setOff((s) => { const n = new Set(s); if (n.has(code)) n.delete(code); else n.add(code); return n; });
  return (
    <Drawer open side="center" size="xl" onClose={() => !save.busy && onClose()} title="Add Rwanda's insurers"
      description="All are ticked: untick the ones you don't work with. The share each pays is a starting point; check it against your agreement and edit it later.">
      <form onSubmit={(e) => { e.preventDefault(); if (chosen.length) void save.submit(chosen); }} noValidate className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={[]} error={save.error} />
        <TableState loading={list.isLoading} error={list.error} onRetry={() => void list.refetch()} empty={false} />
        <fieldset disabled={save.busy} className="grid gap-2 sm:grid-cols-2">
          <legend className="sr-only">Insurers to add</legend>
          {rows.map((c) => {
            const on = !c.added && !off.has(c.code);
            return (
              <label key={c.code} className={`flex items-start gap-3 rounded-lg border px-3 py-2.5 ${c.added ? "border-border bg-muted/30 opacity-70" : on ? "border-(--primary) bg-(--primary)/5" : "border-border"}`}>
                {c.added ? <Check size={16} className="mt-0.5 shrink-0 text-(--primary)" aria-hidden />
                  : <input type="checkbox" className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--primary)]" checked={on} onChange={() => toggle(c.code)} aria-label={`Add ${c.name}`} />}
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{c.name}</span>
                  <span className="block text-xs text-muted">{c.added ? "Already added" : `${KINDS[c.kind] ?? c.kind} · pays ${percent(c.coverage_percent)}`}</span>
                </span>
              </label>
            );
          })}
        </fieldset>
        <FormActions onCancel={onClose} busy={save.busy} disabled={!chosen.length}
          submitLabel={chosen.length ? `Add ${chosen.length} insurer${chosen.length === 1 ? "" : "s"}` : "All added"} />
      </form>
    </Drawer>
  );
}
