"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Landmark, Plus, Trash2 } from "lucide-react";
import { Badge, type Tone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { thClass } from "@/components/ui/DataTable";
import { Drawer } from "@/components/ui/Drawer";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { TableScroll } from "@/components/ui/TableScroll";
import { TAX_TYPES, taxTemplatesApi, type Bracket, type Jurisdiction, type JurisdictionInput, type TaxTemplate, type TemplateInput } from "@/lib/api/taxTemplates";

const KEY = ["tax-templates"] as const;
const STATUS: Record<TaxTemplate["status"], { label: string; tone: Tone }> = {
  pending_review: { label: "Pending review", tone: "amber" }, approved: { label: "Approved", tone: "green" }, retired: { label: "Retired", tone: "slate" },
};
const errorText = (e: unknown) => (e as { detail?: string })?.detail ?? (e as Error)?.message ?? "That did not work. Try again.";
const rateText = (t: TaxTemplate) => t.method === "brackets" ? `${t.brackets?.length ?? 0} bands` : t.rate == null ? "—" : t.method === "fixed" ? `${Number(t.rate)} fixed` : `${Number(t.rate)}%`;

export default function TaxTemplatesPage() {
  const jurisdictions = useQuery({ queryKey: [...KEY, "jurisdictions"], queryFn: () => taxTemplatesApi.jurisdictions().then((x) => x.data) });
  const [selected, setSelected] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [onlyPending, setOnlyPending] = useState(false);
  const current = jurisdictions.data?.find((j) => j.id === selected) ?? jurisdictions.data?.[0];
  const term = search.trim().toLowerCase();
  const shown = (jurisdictions.data ?? []).filter((j) => (!term || j.name.toLowerCase().includes(term) || j.code.toLowerCase() === term || j.currency.toLowerCase() === term)
    && (!onlyPending || (j.businesses ?? 0) > 0));
  const templates = useQuery({ queryKey: [...KEY, "templates", current?.id], queryFn: () => taxTemplatesApi.templates(current!.id).then((x) => x.data), enabled: !!current });
  const [editingJurisdiction, setEditingJurisdiction] = useState<Jurisdiction | "new" | null>(null);
  const [editingTemplate, setEditingTemplate] = useState<TaxTemplate | "new" | null>(null);

  return (
    <div className="space-y-4">
      <PageHeader title="Tax templates" subtitle="Starting rules a business can copy into Tax Management. A copied rule stays pending until that business approves it, and changing a template never changes a business's own rules."
        actions={<Button variant="secondary" onClick={() => setEditingJurisdiction("new")}><Plus size={15} aria-hidden />Add jurisdiction</Button>} />
      <p className="rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-foreground">Only mark a template approved once a qualified tax professional has checked it against current law, and record where it came from.</p>
      {jurisdictions.isLoading ? <PageLoader variant="compact" /> : jurisdictions.isError ? <ErrorState message="Could not load the jurisdictions." onRetry={() => void jurisdictions.refetch()} />
        : !current ? <EmptyState icon={Landmark} title="No jurisdictions yet" action={<Button onClick={() => setEditingJurisdiction("new")}>Add jurisdiction</Button>} /> : (
          <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
            <div className="h-fit space-y-2">
            <Input aria-label="Search countries" placeholder={`Search ${jurisdictions.data!.length} countries`} value={search} onChange={(e) => setSearch(e.target.value)} />
            <label className="flex items-center gap-2 px-1 text-xs text-muted"><input type="checkbox" className="size-4 accent-(--primary)" checked={onlyPending} onChange={(e) => setOnlyPending(e.target.checked)} /> Only countries businesses use</label>
            <ul className="max-h-[70vh] divide-y divide-border overflow-y-auto rounded-xl border border-border bg-card">
              {shown.length === 0 && <li className="px-4 py-3 text-sm text-muted">No country matches.</li>}
              {shown.map((j) => (
                <li key={j.id}><button type="button" onClick={() => setSelected(j.id)} className={`flex w-full items-center justify-between gap-2 px-4 py-3 text-left hover:bg-surface ${j.id === current.id ? "bg-surface" : ""}`}>
                  <span className="min-w-0"><span className="block text-sm font-medium">{j.name} <span className="text-muted">({j.code})</span></span>
                    <span className="block text-xs text-muted">{j.currency} · {j.templates} templates{j.pending ? ` (${j.pending} to review)` : ""}{j.is_active ? "" : " · inactive"}</span></span>
                  {!!j.businesses && <Badge tone={j.pending ? "amber" : "green"}>{j.businesses} {j.businesses === 1 ? "business" : "businesses"}</Badge>}
                </button></li>))}
            </ul>
            </div>
            <section className="rounded-xl border border-border bg-card">
              <header className="flex flex-wrap items-start justify-between gap-3 px-5 pt-4 pb-3">
                <div><h2 className="pesaa-card-title">{current.name}</h2><p className="text-xs text-muted">{current.authority ?? "No authority recorded"} · {current.currency} · {current.businesses ?? 0} {current.businesses === 1 ? "business uses" : "businesses use"} it</p></div>
                <div className="flex gap-2">
                  <Button variant="secondary" size="sm" onClick={() => setEditingJurisdiction(current)}>Edit jurisdiction</Button>
                  <Button size="sm" onClick={() => setEditingTemplate("new")}><Plus size={14} aria-hidden />Add template</Button>
                </div>
              </header>
              {templates.isLoading ? <PageLoader variant="compact" /> : templates.isError ? <ErrorState message="Could not load the templates." onRetry={() => void templates.refetch()} />
                : !templates.data?.length ? <EmptyState title="No templates for this jurisdiction" /> : (
                  <TableScroll>
                    <table className="w-full text-sm">
                      <thead className="border-y border-border bg-surface/50 text-left"><tr>
                        <th className={thClass}>Code</th><th className={thClass}>Tax</th><th className={`${thClass} text-right`}>Rate</th><th className={thClass}>In force</th><th className={thClass}>Status</th><th className={thClass}><span className="sr-only">Actions</span></th>
                      </tr></thead>
                      <tbody className="divide-y divide-border">{templates.data.map((t) => (
                        <tr key={t.id}>
                          <td className="px-4 py-3"><span className="block font-medium">{t.code}</span><span className="block text-xs text-muted">{t.name}</span></td>
                          <td className="px-4 py-3">{t.tax_type_label}</td>
                          <td className="px-4 py-3 text-right tabular-nums">{rateText(t)}</td>
                          <td className="px-4 py-3 text-xs">{t.effective_from}{t.effective_to ? ` – ${t.effective_to}` : " onwards"}</td>
                          <td className="px-4 py-3"><Badge tone={STATUS[t.status].tone}>{STATUS[t.status].label}</Badge></td>
                          <td className="px-4 py-3 text-right"><button type="button" className="text-xs font-semibold text-accent hover:underline" onClick={() => setEditingTemplate(t)}>Edit</button></td>
                        </tr>))}</tbody>
                    </table>
                  </TableScroll>)}
            </section>
          </div>)}
      {editingJurisdiction && <JurisdictionForm value={editingJurisdiction === "new" ? null : editingJurisdiction} onClose={() => setEditingJurisdiction(null)} />}
      {editingTemplate && current && <TemplateForm jurisdiction={current} value={editingTemplate === "new" ? null : editingTemplate} onClose={() => setEditingTemplate(null)} />}
    </div>
  );
}

function JurisdictionForm({ value, onClose }: { value: Jurisdiction | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState<JurisdictionInput>({ code: value?.code ?? "", name: value?.name ?? "", currency: value?.currency ?? "", authority: value?.authority ?? "", is_active: value?.is_active ?? true, notes: value?.notes ?? "" });
  const save = useMutation({ mutationFn: taxTemplatesApi.saveJurisdiction, onSuccess: () => { void qc.invalidateQueries({ queryKey: KEY }); onClose(); } });
  return (
    <Drawer open onClose={onClose} side="center" size="lg" title={value ? "Edit jurisdiction" : "Add jurisdiction"}>
      <form className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); save.mutate({ ...f, id: value?.id, authority: f.authority || null, notes: f.notes || null }); }}>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Code" required hint="e.g. RW"><Input required minLength={2} maxLength={10} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} /></Field>
          <Field label="Name" required className="sm:col-span-2"><Input required minLength={2} maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Currency" required hint="ISO code, e.g. RWF"><Input required minLength={3} maxLength={3} value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} /></Field>
          <Field label="Tax authority" className="sm:col-span-2"><Input maxLength={160} value={f.authority ?? ""} onChange={(e) => setF({ ...f, authority: e.target.value })} /></Field>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />Businesses can choose this jurisdiction</label>
        <Field label="Notes"><Textarea rows={3} maxLength={2000} value={f.notes ?? ""} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
        {save.isError && <p role="alert" className="text-sm text-red-600">{errorText(save.error)}</p>}
        <FormFooter submitLabel={save.isPending ? "Saving…" : "Save"} disabled={save.isPending} onCancel={onClose} />
      </form>
    </Drawer>
  );
}

function TemplateForm({ jurisdiction, value, onClose }: { jurisdiction: Jurisdiction; value: TaxTemplate | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState<TemplateInput>({
    jurisdiction_id: jurisdiction.id, tax_type: value?.tax_type ?? "vat", code: value?.code ?? "", name: value?.name ?? "", treatment: value?.treatment ?? null,
    method: value?.method ?? "percentage", rate: value?.rate ?? "", brackets: value?.brackets ?? [{ upto: null, rate: "" }], recoverable: value?.recoverable ?? null,
    effective_from: value?.effective_from ?? "", effective_to: value?.effective_to ?? null, status: value?.status ?? "pending_review",
    review_reference: value?.review_reference ?? "", source: value?.source ?? "", notes: value?.notes ?? "",
  });
  const save = useMutation({ mutationFn: taxTemplatesApi.saveTemplate, onSuccess: () => { void qc.invalidateQueries({ queryKey: KEY }); onClose(); } });
  const bands = f.brackets ?? [];
  const setBand = (i: number, b: Partial<Bracket>) => setF({ ...f, brackets: bands.map((x, j) => (j === i ? { ...x, ...b } : x)) });
  const submit = () => save.mutate({
    ...f, id: value?.id, rate: f.method === "brackets" ? null : f.rate || null, brackets: f.method === "brackets" ? bands.map((b) => ({ upto: b.upto || null, rate: b.rate })) : null,
    treatment: f.tax_type === "vat" ? f.treatment : null, effective_to: f.effective_to || null,
    review_reference: f.review_reference || null, source: f.source || null, notes: f.notes || null,
  });
  return (
    <Drawer open onClose={onClose} side="center" size="xl" title={value ? `Edit ${value.code}` : "Add template"} description={`${jurisdiction.name} (${jurisdiction.code})`}>
      <form className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Tax" required><Select value={f.tax_type} onChange={(e) => setF({ ...f, tax_type: e.target.value as TemplateInput["tax_type"] })}>{TAX_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
          <Field label="Code" required hint="Letters, digits, - _ ."><Input required minLength={2} maxLength={30} pattern="[A-Za-z0-9_.\-]+" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} /></Field>
          <Field label="Name" required><Input required minLength={2} maxLength={160} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          {f.tax_type === "vat" && <Field label="VAT treatment"><Select value={f.treatment ?? ""} onChange={(e) => setF({ ...f, treatment: e.target.value || null })}>
            <option value="">—</option><option value="standard">Standard-rated</option><option value="zero_rated">Zero-rated</option><option value="exempt">Exempt</option><option value="out_of_scope">Outside the scope</option></Select></Field>}
          <Field label="Method" required><Select value={f.method} onChange={(e) => setF({ ...f, method: e.target.value as TemplateInput["method"] })}>
            <option value="percentage">Percentage</option><option value="brackets">Progressive bands</option><option value="fixed">Fixed amount</option></Select></Field>
          {f.method !== "brackets" && <Field label={f.method === "fixed" ? "Amount" : "Rate (%)"} required><Input type="number" required min={0} step="0.0001" value={f.rate ?? ""} onChange={(e) => setF({ ...f, rate: e.target.value })} /></Field>}
        </div>
        {f.method === "brackets" && (
          <fieldset className="space-y-2 rounded-xl border border-border p-4">
            <legend className="px-1 text-xs font-semibold">Bands, lowest first (leave the last &ldquo;up to&rdquo; empty)</legend>
            {bands.map((b, i) => (
              <div key={i} className="flex items-end gap-2">
                <Field label="Up to" className="flex-1"><Input type="number" min={0} value={b.upto ?? ""} onChange={(e) => setBand(i, { upto: e.target.value || null })} placeholder="and above" /></Field>
                <Field label="Rate (%)" className="flex-1"><Input type="number" required min={0} step="0.0001" value={b.rate} onChange={(e) => setBand(i, { rate: e.target.value })} /></Field>
                <Button type="button" variant="ghost" aria-label="Remove band" disabled={bands.length < 2} onClick={() => setF({ ...f, brackets: bands.filter((_, j) => j !== i) })}><Trash2 size={15} aria-hidden /></Button>
              </div>))}
            <Button type="button" variant="secondary" size="sm" onClick={() => setF({ ...f, brackets: [...bands, { upto: null, rate: "" }] })}><Plus size={14} aria-hidden />Add band</Button>
          </fieldset>)}
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="In force from" required><Input type="date" required value={f.effective_from} onChange={(e) => setF({ ...f, effective_from: e.target.value })} /></Field>
          <Field label="In force until"><Input type="date" value={f.effective_to ?? ""} onChange={(e) => setF({ ...f, effective_to: e.target.value || null })} /></Field>
          <Field label="Status" required><Select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value as TemplateInput["status"] })}>
            <option value="pending_review">Pending review</option><option value="approved">Approved (professionally reviewed)</option><option value="retired">Retired</option></Select></Field>
        </div>
        {f.tax_type === "vat" && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.recoverable} onChange={(e) => setF({ ...f, recoverable: e.target.checked || null })} />VAT on purchases with this code can be claimed back</label>}
        <Field label="Source" hint="The law, notice or guidance the figures come from"><Textarea rows={2} maxLength={2000} value={f.source ?? ""} onChange={(e) => setF({ ...f, source: e.target.value })} /></Field>
        <Field label="Review reference" required={f.status === "approved"} hint="Who reviewed it and when; required to approve"><Input maxLength={2000} required={f.status === "approved"} value={f.review_reference ?? ""} onChange={(e) => setF({ ...f, review_reference: e.target.value })} /></Field>
        <Field label="Notes"><Textarea rows={2} maxLength={2000} value={f.notes ?? ""} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
        {save.isError && <p role="alert" className="text-sm text-red-600">{errorText(save.error)}</p>}
        <FormFooter submitLabel={save.isPending ? "Saving…" : "Save template"} disabled={save.isPending} onCancel={onClose} />
      </form>
    </Drawer>
  );
}
