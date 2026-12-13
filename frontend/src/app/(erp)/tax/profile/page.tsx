"use client";

import Link from "next/link";
import { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { TableWrap } from "@/components/ui/Table";
import { ErrorNote, Panel, StatusBadge, TaxPageHeader, errorText, runAction, shortDate, TAX_TABLE } from "@/components/tax/shared";
import { TAX_TYPES, taxApi, useTaxAction, useTaxJurisdictions, useTaxProfile, type Profile, type Registration } from "@/lib/api/taxManagement";
import { useAuth } from "@/lib/auth";

const NEW_REGISTRATION: Partial<Registration> = { tax_type: "vat", status: "active", filing_frequency: "monthly" };

export default function TaxProfilePage() {
  const { hasPermission } = useAuth();
  const canEdit = hasPermission("tax_settings:update");
  const q = useTaxProfile();
  const [editing, setEditing] = useState<Partial<Registration> | null>(null);
  if (q.isError) return <LoadError title="Could not load the tax profile" error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  return (
    <>
      <TaxPageHeader title="Tax Profile" description="Who the business is to the tax authority, its registrations and its filing calendar." />
      {!p ? <Skeleton className="h-64" /> : (
        <>
          <div className="grid gap-4 xl:grid-cols-3">
            <IdentityPanel key={[p.legal_name, p.tin, p.contact_name, p.contact_email, p.contact_phone].join("|")} profile={p} canEdit={canEdit} />
            <Panel title="VAT" description="Set in Business Settings → Financial, where sales read it">
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div><dt className="text-xs text-muted">Registered</dt><dd className="font-medium">{p.vat.registered ? "Yes" : "No"}</dd></div>
                <div><dt className="text-xs text-muted">VAT number</dt><dd className="font-medium">{p.vat.number ?? "—"}</dd></div>
                <div><dt className="text-xs text-muted">Registered from</dt><dd className="font-medium">{shortDate(p.vat.registered_from)}</dd></div>
                <div><dt className="text-xs text-muted">Prices are</dt><dd className="font-medium">{p.vat.pricing_mode === "inclusive" ? "VAT-inclusive" : "VAT-exclusive"}</dd></div>
              </dl>
              <Link href="/settings/financial" className="mt-3 inline-block text-xs font-semibold text-accent hover:underline">Change VAT settings</Link>
            </Panel>
          </div>
          <Panel title="Registrations and filing calendar" description="Each registration creates its obligations (periods) with their filing and payment deadlines" flush
            action={canEdit && p.registrations.length > 0 ? <Button size="sm" onClick={() => setEditing(NEW_REGISTRATION)}><Plus aria-hidden />Add registration</Button> : undefined}>
            {!p.registrations.length ? (
              <div className="flex flex-col items-center gap-3 px-4 pb-8 pt-2 text-center">
                <p className="text-sm text-muted">No registrations yet. Add VAT (and PAYE, withholding… when registered) with how often you file: Pesaa then creates each period and its deadlines.</p>
                {canEdit && <Button onClick={() => setEditing(NEW_REGISTRATION)}><Plus aria-hidden />Add registration</Button>}
              </div>) : (
              <TableWrap className={`rounded-none border-0 ${TAX_TABLE}`}>
                <table>
                  <thead><tr><th>Tax</th><th>Number</th><th>From</th><th>Until</th><th>Files</th><th>Return due</th><th>Payment due</th><th>Status</th><th><span className="sr-only">Edit</span></th></tr></thead>
                  <tbody>{p.registrations.map((r) => (
                    <tr key={r.id}><td className="font-medium">{r.tax_type_label}</td><td className="font-mono text-xs">{r.registration_number ?? "—"}</td>
                      <td>{shortDate(r.effective_from)}</td><td>{shortDate(r.effective_to)}</td><td>{r.filing_frequency ? r.filing_frequency.replace(/^\w/, (c) => c.toUpperCase()) : <span className="text-(--warning)">Not set</span>}</td>
                      <td>{r.filing_due_days != null ? `${r.filing_due_days} days after` : "—"}</td><td>{r.payment_due_days != null ? `${r.payment_due_days} days after` : "—"}</td>
                      <td><StatusBadge status={r.status} /></td>
                      <td>{canEdit && <Button variant="ghost" size="sm" onClick={() => setEditing(r)} aria-label={`Edit ${r.tax_type_label} registration`}><Pencil aria-hidden /></Button>}</td></tr>))}</tbody>
                </table>
              </TableWrap>)}
          </Panel>
        </>
      )}
      {editing && <RegistrationForm value={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function IdentityPanel({ profile, canEdit }: { profile: Profile; canEdit: boolean }) {
  const countries = useTaxJurisdictions();
  const [form, setForm] = useState(() => ({ jurisdiction_code: profile.jurisdiction_code, legal_name: profile.legal_name ?? "", tin: profile.tin ?? "", contact_name: profile.contact_name ?? "", contact_email: profile.contact_email ?? "", contact_phone: profile.contact_phone ?? "" }));
  const [error, setError] = useState<string | null>(null);
  const save = useTaxAction(taxApi.updateProfile);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });
  return (
    <Panel title="Tax identity" description={profile.jurisdiction ? `${profile.jurisdiction.name} · ${profile.jurisdiction.authority ?? ""}` : profile.jurisdiction_code} className="xl:col-span-2">
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); setError(null); void runAction(() => save.mutateAsync(form), "Tax profile saved", setError); }}>
        <Field label="Country" hint="Follows your base currency and country automatically, or choose it. Codes you already have stay as they are.">
          <Select value={form.jurisdiction_code} disabled={!canEdit} onChange={(e) => setForm({ ...form, jurisdiction_code: e.target.value })}>
            {!(countries.data ?? []).some((c) => c.code === form.jurisdiction_code) && <option value={form.jurisdiction_code}>{profile.jurisdiction?.name ?? form.jurisdiction_code}</option>}
            {(countries.data ?? []).map((c) => <option key={c.code} value={c.code}>{c.name} ({c.currency})</option>)}
          </Select>
        </Field>
        <Field label="Legal name"><Input value={form.legal_name} onChange={set("legal_name")} disabled={!canEdit} maxLength={255} /></Field>
        <Field label="Tax identification number (TIN)"><Input value={form.tin} onChange={set("tin")} disabled={!canEdit} maxLength={50} /></Field>
        <Field label="Tax contact"><Input value={form.contact_name} onChange={set("contact_name")} disabled={!canEdit} maxLength={160} /></Field>
        <Field label="Contact email"><Input type="email" value={form.contact_email} onChange={set("contact_email")} disabled={!canEdit} maxLength={255} /></Field>
        <Field label="Contact phone"><Input value={form.contact_phone} onChange={set("contact_phone")} disabled={!canEdit} maxLength={50} /></Field>
        <div className="flex items-end justify-end">{canEdit && <Button type="submit" loading={save.isPending} loadingLabel="Saving…">Save profile</Button>}</div>
        <div className="sm:col-span-2"><ErrorNote error={error} /></div>
      </form>
    </Panel>
  );
}

function RegistrationForm({ value, onClose }: { value: Partial<Registration>; onClose: () => void }) {
  const [f, setF] = useState<Partial<Registration>>(value);
  const [error, setError] = useState<string | null>(null);
  const add = useTaxAction(taxApi.addRegistration);
  const update = useTaxAction(taxApi.updateRegistration);
  const existing = !!value.id;
  const busy = add.isPending || update.isPending;
  const num = (v: string) => (v === "" ? null : Number(v));
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const body = { registration_number: f.registration_number || null, status: f.status, effective_to: f.effective_to || null, filing_frequency: f.filing_frequency || null,
      filing_due_days: f.filing_due_days ?? null, payment_due_days: f.payment_due_days ?? null, authority: f.authority || null, notes: f.notes || null };
    try {
      if (existing) await update.mutateAsync({ id: value.id!, ...body });
      else await add.mutateAsync({ ...body, tax_type: f.tax_type, effective_from: f.effective_from });
      onClose();
    } catch (err) { setError(errorText(err)); }
  };
  return (
    <Drawer open onClose={onClose} side="center" size="xl" title={existing ? "Edit registration" : "Add registration"} description="The filing calendar creates this tax's periods and their deadlines."
      footer={<form onSubmit={submit}><FormFooter submitLabel={existing ? "Save" : "Add registration"} busy={busy} onCancel={onClose} disabled={busy || (!existing && !f.effective_from)} /></form>}>
      <div className="grid gap-4 p-5 sm:grid-cols-2">
        <ErrorNote error={error} />
        <Field label="Tax" required className="sm:col-span-2"><Select value={f.tax_type} disabled={existing} onChange={(e) => setF({ ...f, tax_type: e.target.value as Registration["tax_type"] })}>
          {TAX_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
        <Field label="Registration number"><Input value={f.registration_number ?? ""} onChange={(e) => setF({ ...f, registration_number: e.target.value })} maxLength={60} /></Field>
        <Field label="Status"><Select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
          <option value="active">Active</option><option value="suspended">Suspended</option><option value="deregistered">Deregistered</option></Select></Field>
        <Field label="Registered from" required><Input type="date" value={f.effective_from ?? ""} disabled={existing} onChange={(e) => setF({ ...f, effective_from: e.target.value })} /></Field>
        <Field label="Registered until" hint="Leave empty while registered"><Input type="date" value={f.effective_to ?? ""} onChange={(e) => setF({ ...f, effective_to: e.target.value })} /></Field>
        <Field label="Files"><Select value={f.filing_frequency ?? ""} onChange={(e) => setF({ ...f, filing_frequency: (e.target.value || null) as Registration["filing_frequency"] })}>
          <option value="">Not set</option><option value="monthly">Monthly</option><option value="quarterly">Quarterly</option><option value="annual">Annually</option></Select></Field>
        <Field label="Authority"><Input value={f.authority ?? ""} onChange={(e) => setF({ ...f, authority: e.target.value })} maxLength={160} placeholder="e.g. Rwanda Revenue Authority" /></Field>
        <Field label="Return due (days after the period ends)" hint="As your authority sets it"><Input type="number" min={0} max={365} value={f.filing_due_days ?? ""} onChange={(e) => setF({ ...f, filing_due_days: num(e.target.value) })} /></Field>
        <Field label="Payment due (days after the period ends)"><Input type="number" min={0} max={365} value={f.payment_due_days ?? ""} onChange={(e) => setF({ ...f, payment_due_days: num(e.target.value) })} /></Field>
        <Field label="Notes" className="sm:col-span-2"><Textarea rows={2} value={f.notes ?? ""} onChange={(e) => setF({ ...f, notes: e.target.value })} maxLength={2000} /></Field>
      </div>
    </Drawer>
  );
}
