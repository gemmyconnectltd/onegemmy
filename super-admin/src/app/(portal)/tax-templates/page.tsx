"use client";

import { Suspense, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Building2, ClipboardCheck, FileText, Globe2, Landmark, Pencil, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { Badge, type Tone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { SearchBox, thClass } from "@/components/ui/DataTable";
import { Drawer } from "@/components/ui/Drawer";
import { EmptyState, ErrorState, Notice } from "@/components/ui/EmptyState";
import { Metric } from "@/components/ui/Metric";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { TableScroll } from "@/components/ui/TableScroll";
import { cn } from "@/lib/utils";
import { TAX_TYPES, taxTemplatesApi, type Bracket, type Jurisdiction, type JurisdictionInput, type TaxTemplate, type TemplateInput } from "@/lib/api/taxTemplates";

const KEY = ["tax-templates"] as const;
const STATUS: Record<TaxTemplate["status"], { label: string; tone: Tone }> = {
  pending_review: { label: "Pending review", tone: "amber" }, approved: { label: "Approved", tone: "green" }, retired: { label: "Retired", tone: "slate" },
};
const errorText = (e: unknown) => (e as { detail?: string })?.detail ?? (e as Error)?.message ?? "That did not work. Try again.";
const rateText = (t: TaxTemplate) => t.method === "brackets" ? `${t.brackets?.length ?? 0} bands` : t.rate == null ? "—" : t.method === "fixed" ? `${Number(t.rate)} fixed` : `${Number(t.rate)}%`;

type View = "all" | "in_use" | "review" | "empty";
const VIEWS: { key: View; label: string; test: (j: Jurisdiction) => boolean }[] = [
  { key: "all", label: "All", test: () => true },
  { key: "in_use", label: "In use", test: (j) => (j.businesses ?? 0) > 0 },
  { key: "review", label: "To review", test: (j) => (j.pending ?? 0) > 0 },
  { key: "empty", label: "No templates", test: (j) => j.templates === 0 },
];

export default function TaxTemplatesPage() {
  return <Suspense fallback={<PageLoader />}><TaxTemplates /></Suspense>;
}

/** Super Admin → Tax templates: every country Pesaa keeps tax rules for, the businesses using each (live, from their currency
 *  and country), and the templates waiting for professional review. ?country=KE opens that country. */
function TaxTemplates() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const jurisdictions = useQuery({ queryKey: [...KEY, "jurisdictions"], queryFn: () => taxTemplatesApi.jurisdictions().then((x) => x.data) });
  const [search, setSearch] = useState("");
  const [view, setView] = useState<View>("all");
  const detail = useRef<HTMLElement>(null);
  const all = jurisdictions.data ?? [];
  const asked = params.get("country")?.toUpperCase();
  const current = all.find((j) => j.code === asked) ?? all[0];
  const term = search.trim().toLowerCase();
  const matches = (j: Jurisdiction) => !term || j.name.toLowerCase().includes(term) || j.code.toLowerCase() === term || j.currency.toLowerCase() === term
    || (j.authority ?? "").toLowerCase().includes(term);
  const shown = all.filter((j) => matches(j) && VIEWS.find((v) => v.key === view)!.test(j));
  const templates = useQuery({ queryKey: [...KEY, "templates", current?.id], queryFn: () => taxTemplatesApi.templates(current!.id).then((x) => x.data), enabled: !!current });
  const [editingJurisdiction, setEditingJurisdiction] = useState<Jurisdiction | "new" | null>(null);
  const [editingTemplate, setEditingTemplate] = useState<{ value: TaxTemplate | null; approve?: boolean } | null>(null);

  const totals = {
    countries: all.length, inUse: all.filter((j) => (j.businesses ?? 0) > 0).length, businesses: all.reduce((n, j) => n + (j.businesses ?? 0), 0),
    pending: all.reduce((n, j) => n + (j.pending ?? 0), 0), templates: all.reduce((n, j) => n + j.templates, 0),
    urgent: all.filter((j) => (j.businesses ?? 0) > 0 && (j.pending ?? 0) > 0),
  };
  const open = (j: Jurisdiction) => {
    router.replace(`${pathname}?country=${j.code}`, { scroll: false });
    // On a phone the detail sits under the list: bring it into view.
    if (window.matchMedia("(max-width: 1023px)").matches) requestAnimationFrame(() => detail.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  };
  const counts = Object.fromEntries(VIEWS.map((v) => [v.key, all.filter((j) => matches(j) && v.test(j)).length])) as Record<View, number>;

  return (
    <div className="space-y-4">
      <PageHeader title="Tax templates" subtitle="Starting rules a business can copy into Tax Management. Each business's tax country follows its currency and country; a copied rule stays pending until that business approves it, and changing a template never changes a business's own rules."
        actions={<Button variant="secondary" onClick={() => setEditingJurisdiction("new")}><Plus size={15} aria-hidden />Add country</Button>} />

      {jurisdictions.isLoading ? <PageLoader variant="compact" /> : jurisdictions.isError ? <ErrorState message="Could not load the countries." onRetry={() => void jurisdictions.refetch()} />
        : !current ? <EmptyState icon={Landmark} title="No countries yet" action={<Button onClick={() => setEditingJurisdiction("new")}>Add country</Button>} /> : (<>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Metric label="Countries" value={totals.countries} sub={`${totals.templates} templates`} icon={Globe2} />
            <Metric label="In use" value={totals.inUse} sub={`${totals.businesses} ${totals.businesses === 1 ? "business" : "businesses"}`} icon={Building2} />
            <Metric label="To review" value={totals.pending} sub="Templates not yet approved" icon={ClipboardCheck} tone={totals.pending ? "bg-amber-500/10 text-amber-600" : undefined} />
            <Metric label="Urgent" value={totals.urgent.length} sub="Used by businesses, still pending" icon={AlertTriangle} tone={totals.urgent.length ? "bg-red-500/10 text-red-600" : undefined} />
          </div>
          {totals.urgent.length > 0 ? (
            <Notice>
              <span className="font-semibold">Review these first:</span> businesses in {totals.urgent.slice(0, 5).map((j, i) => <span key={j.id}>{i > 0 && ", "}<button type="button" className="font-semibold underline underline-offset-2 hover:no-underline" onClick={() => open(j)}>{j.name}</button></span>)}
              {totals.urgent.length > 5 && ` and ${totals.urgent.length - 5} more`} use templates nobody has reviewed yet. Approve one only once a qualified tax professional has checked it against current law.
            </Notice>
          ) : <Notice tone="blue">Only approve a template once a qualified tax professional has checked it against current law, and record who reviewed it and the source.</Notice>}

          <div className="grid gap-4 lg:grid-cols-[19rem_1fr]">
            <aside aria-label="Countries" className="h-fit space-y-2 lg:sticky lg:top-4">
              <SearchBox value={search} onChange={setSearch} placeholder="Search country, code or currency" />
              <div role="tablist" aria-label="Show" className="flex flex-wrap gap-1">
                {VIEWS.map((v) => (
                  <button key={v.key} type="button" role="tab" aria-selected={view === v.key} onClick={() => setView(v.key)}
                    className={cn("inline-flex h-7 items-center gap-1 rounded-md px-2.5 text-xs font-semibold transition-colors", view === v.key ? "bg-accent text-white" : "bg-surface text-muted hover:text-foreground")}>
                    {v.label}<span className={cn("tabular-nums", view === v.key ? "text-white/80" : "text-muted")}>{counts[v.key]}</span>
                  </button>))}
              </div>
              <ul className="max-h-[60vh] divide-y divide-border overflow-y-auto rounded-xl border border-border bg-card lg:max-h-[calc(100vh-18rem)]">
                {shown.length === 0 && <li className="px-4 py-6 text-center text-sm text-muted">No country matches.{(term || view !== "all") && <button type="button" className="mt-1 block w-full text-xs font-semibold text-accent hover:underline" onClick={() => { setSearch(""); setView("all"); }}>Show all countries</button>}</li>}
                {shown.map((j) => {
                  const active = j.id === current.id;
                  return (
                    <li key={j.id}>
                      <button type="button" onClick={() => open(j)} aria-current={active ? "true" : undefined}
                        className={cn("flex w-full items-center gap-3 border-l-2 px-3 py-2.5 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent",
                          active ? "border-accent bg-accent/5" : "border-transparent hover:bg-surface")}>
                        <span className={cn("flex h-8 w-10 flex-shrink-0 items-center justify-center rounded-md text-[11px] font-bold", active ? "bg-accent text-white" : "bg-surface text-muted")}>{j.code}</span>
                        <span className="min-w-0 flex-1">
                          <span className={cn("block truncate text-sm", active ? "font-semibold text-foreground" : "font-medium")}>{j.name}</span>
                          <span className="block truncate text-[11px] text-muted">{j.currency} · {j.templates ? `${j.templates} template${j.templates === 1 ? "" : "s"}` : "No templates"}{j.is_active ? "" : " · hidden"}</span>
                        </span>
                        <span className="flex flex-shrink-0 flex-col items-end gap-1">
                          {!!j.businesses && <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-foreground" title={`${j.businesses} ${j.businesses === 1 ? "business uses" : "businesses use"} this country`}><Building2 size={11} aria-hidden className="text-muted" />{j.businesses}</span>}
                          {!!j.pending && <span className="h-2 w-2 rounded-full bg-amber-500" title={`${j.pending} to review`} aria-label={`${j.pending} to review`} />}
                        </span>
                      </button>
                    </li>);
                })}
              </ul>
              <p className="px-1 text-[11px] text-muted">{shown.length} of {all.length} countries</p>
            </aside>

            <section ref={detail} aria-label={current.name} className="h-fit scroll-mt-4 rounded-xl border border-border bg-card">
              <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2"><h2 className="pesaa-card-title">{current.name}</h2><Badge>{current.code}</Badge>{!current.is_active && <Badge tone="slate">Hidden from businesses</Badge>}</div>
                  <p className="mt-0.5 text-xs text-muted">{current.authority ?? "No tax authority recorded"}</p>
                </div>
                <div className="flex gap-2">
                  <Button variant="secondary" size="sm" onClick={() => setEditingJurisdiction(current)}><Pencil size={13} aria-hidden />Edit country</Button>
                  <Button size="sm" onClick={() => setEditingTemplate({ value: null })}><Plus size={14} aria-hidden />Add template</Button>
                </div>
              </header>
              <dl className="grid grid-cols-2 gap-px border-b border-border bg-border sm:grid-cols-4">
                {[["Currency", current.currency], ["Businesses", (current.businesses ?? 0).toLocaleString()], ["Templates", current.templates], ["To review", current.pending ?? 0]].map(([k, v]) => (
                  <div key={k} className="bg-card px-5 py-3"><dt className="text-[11px] font-semibold uppercase tracking-wider text-muted">{k}</dt><dd className="text-lg font-extrabold tracking-tight tabular-nums">{v}</dd></div>))}
              </dl>
              {current.notes && <p className="border-b border-border px-5 py-2.5 text-xs text-muted">{current.notes}</p>}
              {templates.isLoading ? <PageLoader variant="compact" /> : templates.isError ? <ErrorState message="Could not load the templates." onRetry={() => void templates.refetch()} />
                : !templates.data?.length ? <EmptyState icon={FileText} title={`No templates for ${current.name} yet`} description="Add the taxes that apply here, with the law or notice they come from. Businesses see them only once approved."
                  action={<Button size="sm" onClick={() => setEditingTemplate({ value: null })}><Plus size={14} aria-hidden />Add template</Button>} /> : (
                  <TableScroll>
                    <table className="w-full text-sm">
                      <thead className="bg-surface/50 text-left"><tr>
                        <th className={thClass}>Template</th><th className={thClass}>Tax</th><th className={`${thClass} text-right`}>Rate</th><th className={thClass}>In force</th><th className={thClass}>Status</th><th className={thClass}><span className="sr-only">Actions</span></th>
                      </tr></thead>
                      <tbody className="divide-y divide-border">{[...templates.data].sort((a, b) => order(a) - order(b) || a.code.localeCompare(b.code)).map((t) => (
                        <tr key={t.id} className={cn("align-top", t.status === "retired" && "opacity-60")}>
                          <td className="px-4 py-3"><span className="block font-medium">{t.name}</span><span className="block font-mono text-[11px] text-muted">{t.code}</span>
                            {t.source && <span className="mt-0.5 block max-w-md truncate text-[11px] text-muted" title={t.source}>Source: {t.source}</span>}</td>
                          <td className="px-4 py-3 text-xs">{t.tax_type_label}{t.treatment && <span className="block text-muted">{TREATMENT[t.treatment] ?? t.treatment}</span>}</td>
                          <td className="px-4 py-3 text-right font-semibold tabular-nums">{rateText(t)}</td>
                          <td className="px-4 py-3 text-xs">{dateText(t.effective_from)}{t.effective_to ? ` – ${dateText(t.effective_to)}` : " onwards"}</td>
                          <td className="px-4 py-3"><Badge tone={STATUS[t.status].tone} dot>{STATUS[t.status].label}</Badge>
                            {t.status === "approved" && t.review_reference && <span className="mt-0.5 block max-w-[12rem] truncate text-[11px] text-muted" title={t.review_reference}>{t.review_reference}</span>}</td>
                          <td className="px-4 py-3 text-right"><div className="flex justify-end gap-1">
                            {t.status === "pending_review" && <Button size="xs" onClick={() => setEditingTemplate({ value: t, approve: true })}><ShieldCheck size={12} aria-hidden />Review</Button>}
                            <Button size="xs" variant="ghost" onClick={() => setEditingTemplate({ value: t })}>Edit</Button>
                          </div></td>
                        </tr>))}</tbody>
                    </table>
                  </TableScroll>)}
            </section>
          </div>
        </>)}
      {editingJurisdiction && <JurisdictionForm value={editingJurisdiction === "new" ? null : editingJurisdiction} onClose={() => setEditingJurisdiction(null)}
        onSaved={(code) => router.replace(`${pathname}?country=${code}`, { scroll: false })} />}
      {editingTemplate && current && <TemplateForm jurisdiction={current} value={editingTemplate.value} approve={editingTemplate.approve} onClose={() => setEditingTemplate(null)} />}
    </div>
  );
}

const order = (t: TaxTemplate) => ({ pending_review: 0, approved: 1, retired: 2 })[t.status];
const TREATMENT: Record<string, string> = { standard: "Standard-rated", zero_rated: "Zero-rated", exempt: "Exempt", out_of_scope: "Outside the scope" };
const dateText = (d: string) => (d <= "2000-01-01" ? "Not set" : new Date(`${d}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }));

function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <fieldset className="space-y-3">
      <legend className="mb-1"><span className="block text-sm font-semibold text-foreground">{title}</span>{hint && <span className="block text-xs text-muted">{hint}</span>}</legend>
      {children}
    </fieldset>
  );
}

function JurisdictionForm({ value, onClose, onSaved }: { value: Jurisdiction | null; onClose: () => void; onSaved: (code: string) => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState<JurisdictionInput>({ code: value?.code ?? "", name: value?.name ?? "", currency: value?.currency ?? "", authority: value?.authority ?? "", is_active: value?.is_active ?? true, notes: value?.notes ?? "" });
  const save = useMutation({ mutationFn: taxTemplatesApi.saveJurisdiction, onSuccess: () => { void qc.invalidateQueries({ queryKey: KEY }); onSaved(f.code); onClose(); } });
  const dirty = !value ? !!(f.code || f.name || f.currency) : f.name !== value.name || f.currency !== value.currency || (f.authority ?? "") !== (value.authority ?? "") || f.is_active !== value.is_active || (f.notes ?? "") !== (value.notes ?? "");
  return (
    <Drawer open onClose={onClose} side="center" size="lg" dirty={dirty} title={value ? `Edit ${value.name}` : "Add country"} description="A country businesses can choose as their tax country.">
      <form className="space-y-5 p-5" onSubmit={(e) => { e.preventDefault(); save.mutate({ ...f, id: value?.id, authority: f.authority || null, notes: f.notes || null }); }}>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Code" required hint="ISO country code, e.g. KE"><Input required minLength={2} maxLength={10} value={f.code} disabled={!!value} className="font-mono uppercase" onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} /></Field>
          <Field label="Name" required className="sm:col-span-2"><Input required minLength={2} maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Kenya" /></Field>
          <Field label="Currency" required hint="ISO code, e.g. KES"><Input required minLength={3} maxLength={3} value={f.currency} className="font-mono uppercase" onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} /></Field>
          <Field label="Tax authority" className="sm:col-span-2"><Input maxLength={160} value={f.authority ?? ""} onChange={(e) => setF({ ...f, authority: e.target.value })} placeholder="Kenya Revenue Authority" /></Field>
        </div>
        <label className="flex items-start gap-2.5 rounded-lg border border-border p-3 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 accent-(--primary)" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />
          <span><span className="block font-medium">Businesses can choose this country</span><span className="block text-xs text-muted">Hidden countries stay for businesses already using them.</span></span>
        </label>
        <Field label="Notes"><Textarea rows={3} maxLength={2000} value={f.notes ?? ""} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
        {save.isError && <p role="alert" className="text-sm text-red-600">{errorText(save.error)}</p>}
        <FormFooter submitLabel={save.isPending ? "Saving…" : value ? "Save changes" : "Add country"} disabled={save.isPending} onCancel={onClose} />
      </form>
    </Drawer>
  );
}

/** Add or edit a template. Opened with `approve`, it starts on "Approved" with the review fields to fill in. */
function TemplateForm({ jurisdiction, value, approve = false, onClose }: { jurisdiction: Jurisdiction; value: TaxTemplate | null; approve?: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const placeholderDate = !!value && value.effective_from <= "2000-01-01";
  const initial: TemplateInput = {
    jurisdiction_id: jurisdiction.id, tax_type: value?.tax_type ?? "vat", code: value?.code ?? "", name: value?.name ?? "", treatment: value?.treatment ?? (value ? null : "standard"),
    method: value?.method ?? "percentage", rate: value?.rate ?? "", brackets: value?.brackets ?? [{ upto: null, rate: "" }], recoverable: value?.recoverable ?? (value ? null : true),
    effective_from: value && !(approve && placeholderDate) ? value.effective_from : "", effective_to: value?.effective_to ?? null, status: approve ? "approved" : value?.status ?? "pending_review",
    review_reference: value?.review_reference ?? "", source: value?.source ?? "", notes: value?.notes ?? "",
  };
  const [f, setF] = useState<TemplateInput>(initial);
  const [problem, setProblem] = useState<string | null>(null);
  const save = useMutation({ mutationFn: taxTemplatesApi.saveTemplate, onSuccess: () => { void qc.invalidateQueries({ queryKey: KEY }); onClose(); } });
  const bands = f.brackets ?? [];
  const setBand = (i: number, b: Partial<Bracket>) => setF({ ...f, brackets: bands.map((x, j) => (j === i ? { ...x, ...b } : x)) });
  const dirty = JSON.stringify(f) !== JSON.stringify(initial);
  const submit = () => {
    setProblem(null);
    if (f.method === "brackets") {
      const limits = bands.slice(0, -1).map((b) => Number(b.upto));
      if (bands.slice(0, -1).some((b) => !b.upto) || limits.some((n, i) => i > 0 && n <= limits[i - 1])) return setProblem("Each band needs an upper limit above the one before; only the last band is open-ended.");
    }
    if (f.effective_to && f.effective_to < f.effective_from) return setProblem("“In force until” must be after “In force from”.");
    if (f.status === "approved" && !f.source?.trim()) return setProblem("Record the source (law, notice or guidance) before approving.");
    save.mutate({
      ...f, id: value?.id, rate: f.method === "brackets" ? null : f.rate || null, brackets: f.method === "brackets" ? bands.map((b) => ({ upto: b.upto || null, rate: b.rate })) : null,
      treatment: f.tax_type === "vat" ? f.treatment : null, recoverable: f.tax_type === "vat" ? f.recoverable : null, effective_to: f.effective_to || null,
      review_reference: f.review_reference || null, source: f.source || null, notes: f.notes || null,
    });
  };
  const summary = f.method === "brackets" ? `${bands.length} progressive band${bands.length === 1 ? "" : "s"}` : f.rate === "" || f.rate == null ? "no rate yet" : f.method === "fixed" ? `${Number(f.rate).toLocaleString()} ${jurisdiction.currency} fixed` : `${Number(f.rate)}%`;
  return (
    <Drawer open onClose={onClose} side="center" size="xl" dirty={dirty} title={approve ? `Review ${value?.name ?? "template"}` : value ? `Edit ${value.code}` : "Add template"}
      description={`${jurisdiction.name} (${jurisdiction.code}) · ${jurisdiction.currency}`}>
      <form className="space-y-6 p-5" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        {approve && <Notice tone="blue">Check the rate, the date it applies from and the source against current law. Approving makes this template available to every business in {jurisdiction.name}; each business still approves its own copy.</Notice>}
        <Section title="The tax">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Tax" required><Select value={f.tax_type} onChange={(e) => setF({ ...f, tax_type: e.target.value as TemplateInput["tax_type"] })}>{TAX_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
            <Field label="Code" required hint="Letters, digits, - _ ."><Input required minLength={2} maxLength={30} pattern="[A-Za-z0-9_.\-]+" value={f.code} className="font-mono uppercase" onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} placeholder="VAT-S" /></Field>
            <Field label="Name" required><Input required minLength={2} maxLength={160} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="VAT standard rate" /></Field>
            {f.tax_type === "vat" && <Field label="VAT treatment"><Select value={f.treatment ?? ""} onChange={(e) => setF({ ...f, treatment: e.target.value || null })}>
              <option value="">—</option>{Object.entries(TREATMENT).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>}
          </div>
          {f.tax_type === "vat" && <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-(--primary)" checked={!!f.recoverable} onChange={(e) => setF({ ...f, recoverable: e.target.checked || null })} />VAT on purchases with this code can be claimed back</label>}
        </Section>
        <Section title="How it is calculated" hint={`Businesses will see: ${f.name || "this tax"}, ${summary}.`}>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Method" required><Select value={f.method} onChange={(e) => setF({ ...f, method: e.target.value as TemplateInput["method"] })}>
              <option value="percentage">Percentage</option><option value="brackets">Progressive bands</option><option value="fixed">Fixed amount</option></Select></Field>
            {f.method !== "brackets" && <Field label={f.method === "fixed" ? `Amount (${jurisdiction.currency})` : "Rate (%)"} required><Input type="number" inputMode="decimal" required min={0} max={f.method === "percentage" ? 100 : undefined} step="0.0001" value={f.rate ?? ""} onChange={(e) => setF({ ...f, rate: e.target.value })} /></Field>}
          </div>
          {f.method === "brackets" && (
            <div className="space-y-2 rounded-xl border border-border p-4">
              <p className="text-xs text-muted">Lowest band first. Leave the last band&apos;s upper limit empty: it covers everything above.</p>
              {bands.map((b, i) => (
                <div key={i} className="flex items-end gap-2">
                  <span className="mb-2.5 w-14 text-xs text-muted">{i === 0 ? "From 0" : `Band ${i + 1}`}</span>
                  <Field label={`Up to (${jurisdiction.currency})`} className="flex-1"><Input type="number" inputMode="decimal" min={0} value={b.upto ?? ""} onChange={(e) => setBand(i, { upto: e.target.value || null })} placeholder={i === bands.length - 1 ? "and above" : ""} /></Field>
                  <Field label="Rate (%)" className="flex-1"><Input type="number" inputMode="decimal" required min={0} max={100} step="0.0001" value={b.rate} onChange={(e) => setBand(i, { rate: e.target.value })} /></Field>
                  <Button type="button" variant="ghost" aria-label={`Remove band ${i + 1}`} disabled={bands.length < 2} onClick={() => setF({ ...f, brackets: bands.filter((_, j) => j !== i) })}><Trash2 size={15} aria-hidden /></Button>
                </div>))}
              <Button type="button" variant="secondary" size="sm" onClick={() => setF({ ...f, brackets: [...bands, { upto: null, rate: "" }] })}><Plus size={14} aria-hidden />Add band</Button>
            </div>)}
        </Section>
        <Section title="When it applies">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="In force from" required hint={approve && placeholderDate ? "The seeded template had no real start date: set the date the law applies from." : undefined}><Input type="date" required value={f.effective_from} onChange={(e) => setF({ ...f, effective_from: e.target.value })} /></Field>
            <Field label="In force until" hint="Empty: still in force"><Input type="date" min={f.effective_from || undefined} value={f.effective_to ?? ""} onChange={(e) => setF({ ...f, effective_to: e.target.value || null })} /></Field>
          </div>
        </Section>
        <Section title="Review" hint="Only approve once a qualified tax professional has checked it.">
          <div role="radiogroup" aria-label="Status" className="grid gap-2 sm:grid-cols-3">
            {(Object.keys(STATUS) as TaxTemplate["status"][]).map((k) => (
              <label key={k} className={cn("flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-sm", f.status === k ? "border-accent bg-accent/5 font-semibold" : "border-border")}>
                <input type="radio" name="status" className="size-4 accent-(--primary)" checked={f.status === k} onChange={() => setF({ ...f, status: k })} />{STATUS[k].label}
              </label>))}
          </div>
          <Field label="Source" required={f.status === "approved"} hint="The law, notice or guidance the figures come from"><Textarea rows={2} maxLength={2000} value={f.source ?? ""} onChange={(e) => setF({ ...f, source: e.target.value })} /></Field>
          <Field label="Review reference" required={f.status === "approved"} hint="Who reviewed it and when, e.g. “J. Doe, CPA, 12 Dec 2026”"><Input maxLength={2000} required={f.status === "approved"} value={f.review_reference ?? ""} onChange={(e) => setF({ ...f, review_reference: e.target.value })} /></Field>
          <Field label="Notes"><Textarea rows={2} maxLength={2000} value={f.notes ?? ""} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
        </Section>
        {(problem || save.isError) && <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/5 px-3 py-2 text-sm text-red-700">{problem ?? errorText(save.error)}</p>}
        <FormFooter submitLabel={save.isPending ? "Saving…" : f.status === "approved" && value?.status !== "approved" ? "Approve template" : value ? "Save changes" : "Add template"} disabled={save.isPending} onCancel={onClose} />
      </form>
    </Drawer>
  );
}
