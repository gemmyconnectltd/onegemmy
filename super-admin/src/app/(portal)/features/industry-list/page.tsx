"use client";

import { useState } from "react";
import { ChevronRight, Eye, EyeOff, Pencil, Plus, Trash2, X } from "lucide-react";
import type { CatalogueIndustry, CatalogueKind, IndustryCatalogue } from "@/lib/api/admin";
import { apiErrorMessage } from "@/lib/api/client";
import { useAddIndustry, useAddKind, useDeleteIndustry, useDeleteKind, useIndustryCatalogue, useUpdateIndustry, useUpdateKind } from "@/lib/api/hooks";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Drawer } from "@/components/ui/Drawer";
import { ErrorState } from "@/components/ui/EmptyState";
import { Field, Input, Select } from "@/components/ui/Form";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { cn } from "@/lib/utils";

type Notice = { ok: boolean; text: string } | null;
type KindDraft = { label: string; template: string };
type Form =
  | { mode: "add-industry" }
  | { mode: "edit-industry"; industry: CatalogueIndustry }
  | { mode: "add-kind"; industry: CatalogueIndustry }
  | { mode: "edit-kind"; industry: CatalogueIndustry; kind: CatalogueKind };

const businesses = (n: number) => `${n} business${n === 1 ? "" : "es"}`;

function TemplateSelect({ value, onChange, templates, id, label }: { value: string; onChange: (v: string) => void; templates: IndustryCatalogue["templates"]; id?: string; label?: string }) {
  return <Select id={id} aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
    <option value="">Choose a category template</option>
    {templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
  </Select>;
}

/** Add or edit an industry or one of its kinds, in a centred window. */
function IndustryForm({ form, data, onClose, onDone }: { form: Form; data: IndustryCatalogue; onClose: () => void; onDone: (text: string) => void }) {
  const addIndustry = useAddIndustry();
  const updateIndustry = useUpdateIndustry();
  const addKind = useAddKind();
  const updateKind = useUpdateKind();
  const editingIndustry = form.mode === "edit-industry" ? form.industry : null;
  const editingKind = form.mode === "edit-kind" ? form.kind : null;
  const [name, setName] = useState("");
  const [label, setLabel] = useState(editingIndustry?.label ?? editingKind?.label ?? "");
  const [template, setTemplate] = useState(editingKind?.template ?? "");
  const [kinds, setKinds] = useState<KindDraft[]>([{ label: "", template: "" }]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const busy = addIndustry.isPending || updateIndustry.isPending || addKind.isPending || updateKind.isPending;

  const title = { "add-industry": "Add an industry", "edit-industry": `Edit ${editingIndustry?.value}`, "add-kind": `Add a kind of business to ${"industry" in form ? form.industry.value : ""}`, "edit-kind": `Edit ${editingKind?.label}` }[form.mode];

  const submit = () => {
    if (busy) return;
    const problems: Record<string, string> = {};
    if (form.mode === "add-industry") {
      if (name.trim().length < 2) problems.name = "Give the industry a name.";
      else if (data.industries.some((i) => i.value.toLowerCase() === name.trim().toLowerCase())) problems.name = `There is already an industry called ${name.trim()}.`;
      kinds.forEach((k, n) => {
        if (k.label.trim().length < 2) problems[`kind-${n}`] = "Name this kind of business.";
        else if (!k.template) problems[`kind-${n}`] = "Choose its category template.";
      });
    } else if (form.mode === "edit-industry") {
      if (label.trim().length < 2) problems.label = "Write how the industry is shown at signup.";
    } else {
      if (label.trim().length < 2) problems.label = "Name this kind of business.";
      if (!template) problems.template = "Choose its category template.";
    }
    setErrors(problems);
    if (Object.keys(problems).length) return;
    setError("");
    const onError = (cause: unknown) => setError(apiErrorMessage(cause, "This couldn't be saved."));
    const done = (text: string) => () => { onDone(text); onClose(); };
    if (form.mode === "add-industry") {
      addIndustry.mutate({ name: name.trim(), label: label.trim() || undefined, kinds: kinds.map((k) => ({ label: k.label.trim(), template: k.template })) },
        { onSuccess: done(`${name.trim()} added. It is now offered at signup.`), onError });
    } else if (form.mode === "edit-industry") {
      updateIndustry.mutate({ value: form.industry.value, data: { label: label.trim() } }, { onSuccess: done(`${form.industry.value} updated.`), onError });
    } else if (form.mode === "add-kind") {
      addKind.mutate({ industry: form.industry.value, data: { label: label.trim(), template } }, { onSuccess: done(`${label.trim()} added to ${form.industry.value}.`), onError });
    } else {
      updateKind.mutate({ industry: form.industry.value, kind: form.kind.value, data: { label: label.trim(), template } }, { onSuccess: done(`${label.trim()} updated.`), onError });
    }
  };

  const err = (key: string) => errors[key] && <p className="mt-1 text-[12px] text-red-600" role="alert">{errors[key]}</p>;

  return <Drawer open onClose={onClose} side="center" size={form.mode === "add-industry" ? "lg" : "md"} title={title}
    description={form.mode === "add-industry" ? "It is offered at signup straight away, with its kinds of business." : form.mode === "edit-industry" ? "The name businesses are filed under can't change; the text shown at signup can." : "Each kind suggests a category template when the business sets up its products."}
    dirty footer={<div className="flex items-center justify-end gap-2">
      <Button variant="ghost" onClick={onClose}>Cancel</Button>
      <Button onClick={submit} disabled={busy}>{busy ? "Saving…" : form.mode.startsWith("add") ? "Add" : "Save"}</Button>
    </div>}>
    <div className="space-y-4 px-5 py-4">
      {error && <p role="alert" className="pesaa-badge-error rounded-lg px-3 py-2 text-sm">{error}</p>}

      {form.mode === "add-industry" && <Field label="Industry name" required hint="Short, e.g. Logistics. Businesses are filed under it, so it can't be changed later.">
        <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} aria-invalid={!!errors.name} placeholder="Logistics" />
      </Field>}
      {form.mode === "add-industry" && err("name")}

      {(form.mode === "add-industry" || form.mode === "edit-industry") && <Field label="Shown at signup as" hint="Add examples in brackets so people find themselves, e.g. Logistics (Courier, Transport).">
        <Input value={label} onChange={(e) => setLabel(e.target.value)} maxLength={100} aria-invalid={!!errors.label} placeholder={name ? `${name} (Example, Example)` : "Logistics (Courier, Transport)"} />
      </Field>}
      {form.mode === "edit-industry" && err("label")}

      {(form.mode === "add-kind" || form.mode === "edit-kind") && <>
        <Field label="Kind of business" required><Input value={label} onChange={(e) => setLabel(e.target.value)} maxLength={100} aria-invalid={!!errors.label} placeholder="Courier service" /></Field>
        {err("label")}
        <Field label="Category template" required hint="Suggested when the business imports its product categories."><TemplateSelect value={template} onChange={setTemplate} templates={data.templates} /></Field>
        {err("template")}
      </>}

      {form.mode === "add-industry" && <fieldset className="space-y-2">
        <legend className="mb-1 text-[13px] font-medium text-foreground">Kinds of business <span className="text-red-500">*</span></legend>
        <p className="text-[11px] text-muted">People choose one of these after the industry. Each suggests a category template.</p>
        {kinds.map((k, n) => <div key={n}>
          <div className="flex items-start gap-2">
            <Input aria-label={`Kind ${n + 1}`} value={k.label} onChange={(e) => setKinds(kinds.map((x, m) => m === n ? { ...x, label: e.target.value } : x))} placeholder="e.g. Courier service" maxLength={100} className="flex-1" />
            <div className="w-56 flex-shrink-0"><TemplateSelect value={k.template} onChange={(v) => setKinds(kinds.map((x, m) => m === n ? { ...x, template: v } : x))} templates={data.templates} label={`Category template for kind ${n + 1}`} /></div>
            <Button variant="ghost" size="icon" aria-label={`Remove kind ${n + 1}`} disabled={kinds.length === 1} onClick={() => setKinds(kinds.filter((_, m) => m !== n))}><X size={14} /></Button>
          </div>
          {err(`kind-${n}`)}
        </div>)}
        <Button variant="outline" size="sm" onClick={() => setKinds([...kinds, { label: "", template: kinds[kinds.length - 1]?.template ?? "" }])} disabled={kinds.length >= 30}><Plus size={13} aria-hidden /> Add another kind</Button>
      </fieldset>}
    </div>
  </Drawer>;
}

export default function IndustriesPage() {
  const query = useIndustryCatalogue();
  const updateIndustry = useUpdateIndustry();
  const deleteIndustry = useDeleteIndustry();
  const updateKind = useUpdateKind();
  const deleteKind = useDeleteKind();
  const { confirm, dialog } = useConfirmDialog();
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [form, setForm] = useState<Form | null>(null);
  const [notice, setNotice] = useState<Notice>(null);

  if (query.isLoading) return <PageLoader />;
  if (query.isError || !query.data) return <ErrorState message={apiErrorMessage(query.error, "Could not load the industries.")} onRetry={() => void query.refetch()} />;
  const data = query.data;
  const fail = (fallback: string) => (cause: unknown) => setNotice({ ok: false, text: apiErrorMessage(cause, fallback) });
  const ok = (text: string) => () => setNotice({ ok: true, text });

  const toggleIndustry = (i: CatalogueIndustry) => {
    setNotice(null);
    updateIndustry.mutate({ value: i.value, data: { active: !i.active } }, { onSuccess: ok(i.active ? `${i.value} is hidden from signup. Its ${businesses(i.businesses)} keep it.` : `${i.value} is offered at signup again.`), onError: fail("The industry couldn't be changed.") });
  };
  const removeIndustry = (i: CatalogueIndustry) => confirm({
    title: `Remove ${i.value}?`, message: "It and its kinds of business are removed for good. No business uses it.", confirmLabel: "Remove", danger: true,
    onConfirm: () => deleteIndustry.mutate(i.value, { onSuccess: ok(`${i.value} removed.`), onError: fail("The industry couldn't be removed.") }),
  });
  const toggleKind = (i: CatalogueIndustry, k: CatalogueKind) => {
    setNotice(null);
    updateKind.mutate({ industry: i.value, kind: k.value, data: { active: !k.active } }, { onSuccess: ok(k.active ? `${k.label} is hidden from signup.` : `${k.label} is offered again.`), onError: fail("The kind of business couldn't be changed.") });
  };
  const removeKind = (i: CatalogueIndustry, k: CatalogueKind) => confirm({
    title: `Remove ${k.label}?`, message: `It is removed from ${i.value} for good. No business uses it.`, confirmLabel: "Remove", danger: true,
    onConfirm: () => deleteKind.mutate({ industry: i.value, kind: k.value }, { onSuccess: ok(`${k.label} removed.`), onError: fail("The kind of business couldn't be removed.") }),
  });

  const shown = data.industries.filter((i) => i.active).length;
  const kindCount = data.industries.reduce((n, i) => n + i.kinds.length, 0);
  const added = data.industries.filter((i) => !i.builtin).length;

  return <div className="space-y-6">
    {dialog}
    {form && <IndustryForm form={form} data={data} onClose={() => setForm(null)} onDone={(text) => setNotice({ ok: true, text })} />}
    <PageHeader title="Industries"
      subtitle="The industries and kinds of business people choose from at signup. Changes show at signup straight away."
      actions={<Button size="sm" onClick={() => { setNotice(null); setForm({ mode: "add-industry" }); }}><Plus size={14} aria-hidden /> Add industry</Button>} />

    {notice && <p role={notice.ok ? "status" : "alert"} className={`rounded-lg px-3 py-2 text-sm ${notice.ok ? "pesaa-badge-success" : "pesaa-badge-error"}`}>{notice.text}</p>}

    <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {([["Industries", data.industries.length], ["Offered at signup", shown], ["Kinds of business", kindCount], ["Added by Pesaa", added]] as const).map(([label, value]) =>
        <div key={label} className="rounded-xl border border-border bg-card px-4 py-3"><dt className="text-[12px] text-muted">{label}</dt><dd className="text-lg sm:text-xl font-extrabold tracking-tight tabular-nums">{value}</dd></div>)}
    </dl>

    <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-card">
      {data.industries.map((i) => {
        const isOpen = !!open[i.value];
        const hiddenKinds = i.kinds.filter((k) => !k.active).length;
        return <li key={i.value} className={cn(!i.active && "bg-surface/40")}>
          <div className="flex flex-wrap items-center gap-3 px-4 py-3.5">
            <button type="button" onClick={() => setOpen({ ...open, [i.value]: !isOpen })} aria-expanded={isOpen} aria-label={`${isOpen ? "Hide" : "Show"} kinds of ${i.value}`}
              className="flex min-w-0 flex-1 items-center gap-2 text-left">
              <ChevronRight size={15} aria-hidden className={cn("flex-shrink-0 text-muted transition-transform", isOpen && "rotate-90")} />
              <span className="min-w-0">
                <span className={cn("flex flex-wrap items-center gap-1.5 text-sm font-bold", i.active ? "text-foreground" : "text-muted")}>
                  {i.value}
                  {!i.builtin && <Badge tone="blue">Added</Badge>}
                  {!i.active && <Badge tone="slate">Hidden</Badge>}
                </span>
                <span className="block truncate text-[12px] text-muted">{i.label !== i.value ? `Shown as “${i.label}” · ` : ""}{businesses(i.businesses)} · {i.kinds.length} kind{i.kinds.length === 1 ? "" : "s"}{hiddenKinds ? ` (${hiddenKinds} hidden)` : ""}</span>
              </span>
            </button>
            <div className="flex flex-shrink-0 items-center gap-1">
              <Button variant="ghost" size="sm" onClick={() => setForm({ mode: "edit-industry", industry: i })}><Pencil size={13} aria-hidden /> Edit</Button>
              {i.value !== "Other" && <Button variant="ghost" size="sm" disabled={updateIndustry.isPending} onClick={() => toggleIndustry(i)}>
                {i.active ? <><EyeOff size={13} aria-hidden /> Hide</> : <><Eye size={13} aria-hidden /> Show</>}
              </Button>}
              {!i.builtin && <Button variant="ghost" size="sm" disabled={i.businesses > 0 || deleteIndustry.isPending} title={i.businesses ? "Move its businesses to another industry first" : undefined}
                onClick={() => removeIndustry(i)} aria-label={`Remove ${i.value}`}><Trash2 size={13} aria-hidden /></Button>}
            </div>
          </div>
          {isOpen && <div className="border-t border-border bg-surface/30 px-4 py-3 sm:pl-11">
            <ul className="divide-y divide-border overflow-hidden rounded-lg border border-border bg-card">
              {i.kinds.map((k) => <li key={k.value} className="flex flex-wrap items-center gap-3 px-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className={cn("flex flex-wrap items-center gap-1.5 text-[13px] font-semibold", k.active ? "text-foreground" : "text-muted")}>
                    {k.label}{!k.builtin && <Badge tone="blue">Added</Badge>}{!k.active && <Badge tone="slate">Hidden</Badge>}
                  </p>
                  <p className="text-[12px] text-muted">Template: {k.template_name} · {businesses(k.businesses)}</p>
                </div>
                <div className="flex flex-shrink-0 items-center gap-1">
                  <Button variant="ghost" size="sm" onClick={() => setForm({ mode: "edit-kind", industry: i, kind: k })} aria-label={`Edit ${k.label}`}><Pencil size={13} aria-hidden /></Button>
                  <Button variant="ghost" size="sm" disabled={updateKind.isPending} onClick={() => toggleKind(i, k)} aria-label={`${k.active ? "Hide" : "Show"} ${k.label}`}>
                    {k.active ? <EyeOff size={13} aria-hidden /> : <Eye size={13} aria-hidden />}
                  </Button>
                  {!k.builtin && <Button variant="ghost" size="sm" disabled={k.businesses > 0 || deleteKind.isPending} onClick={() => removeKind(i, k)} aria-label={`Remove ${k.label}`}
                    title={k.businesses ? "Businesses use it: hide it instead" : undefined}><Trash2 size={13} aria-hidden /></Button>}
                </div>
              </li>)}
            </ul>
            <Button variant="outline" size="sm" className="mt-3" onClick={() => setForm({ mode: "add-kind", industry: i })}><Plus size={13} aria-hidden /> Add kind of business</Button>
          </div>}
        </li>;
      })}
    </ul>
    <p className="text-[12px] text-muted">Built-in industries and kinds can be renamed or hidden, not removed. Hidden ones are no longer offered at signup; businesses already in them keep them. To decide which modules an industry gets, use Modules by industry.</p>
  </div>;
}
