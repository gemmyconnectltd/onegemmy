"use client";

import { useState } from "react";
import { Calculator, ChevronDown, ChevronRight, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { TableWrap } from "@/components/ui/Table";
import { Badge, Empty, ErrorNote, Panel, StatusBadge, TaxPageHeader, errorText, rateLabel, runAction, shortDate, todayISO, useTaxMoney, TAX_TABLE } from "@/components/tax/shared";
import { TAX_TYPES, taxApi, useTaxAction, useTaxCodes, useTaxTemplates, type RuleVersion, type TaxCode, type TaxType } from "@/lib/api/taxManagement";
import { useAuth } from "@/lib/auth";

type Band = { upto: string; rate: string };
const method = (v: RuleVersion) => v.method === "brackets"
  ? `${v.brackets?.length ?? 0} bands (top ${rateLabel(v.brackets?.[v.brackets.length - 1]?.rate)})` : v.method === "fixed" ? `Fixed ${v.rate}` : rateLabel(v.rate);

/** Rules carried over from before dates were kept start on 1 Jan 2000: say "Always" rather than a made-up date. */
const since = (d: string) => (d <= "2000-01-01" ? "Always" : shortDate(d));

export default function TaxRulesPage() {
  const { hasPermission } = useAuth();
  const can = { create: hasPermission("tax_rules:create"), update: hasPermission("tax_rules:update"), approve: hasPermission("tax_rules:approve") };
  const q = useTaxCodes();
  const [type, setType] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [form, setForm] = useState<{ code?: TaxCode } | null>(null);
  const [approving, setApproving] = useState<{ v: RuleVersion; code: TaxCode } | null>(null);
  const [templates, setTemplates] = useState(false);
  const [preview, setPreview] = useState(false);
  const submit = useTaxAction(taxApi.submitVersion);
  const retire = useTaxAction(taxApi.retireVersion);
  if (q.isError) return <LoadError title="Could not load tax rules" error={q.error} onRetry={() => q.refetch()} />;
  const codes = (q.data ?? []).filter((c) => !type || c.tax_type === type);
  const waiting = (q.data ?? []).reduce((n, c) => n + c.pending, 0);

  return (
    <>
      <TaxPageHeader title="Rules & Codes" description="Each tax code has dated versions. Only approved versions calculate; an approved version is never edited, a change is a new version from a date.">
        <Button variant="secondary" onClick={() => setPreview(true)}><Calculator aria-hidden />Try a calculation</Button>
        {can.create && <Button variant="secondary" onClick={() => setTemplates(true)}>Add from Pesaa templates</Button>}
        {can.create && <Button onClick={() => setForm({})}><Plus aria-hidden />New tax code</Button>}
      </TaxPageHeader>
      {waiting > 0 && <div className="rounded-lg border border-(--warning)/40 bg-(--warning)/10 px-4 py-3 text-sm">
        <strong>{waiting} rule version(s) wait for review.</strong> Statutory rules (withholding, PAYE, RSSB, excise, corporate income tax) calculate nothing until a qualified reviewer is named and the rule is approved.</div>}
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Tax"><Select value={type} onChange={(e) => setType(e.target.value)}><option value="">All taxes</option>{TAX_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
      </div>
      {!q.data ? <Skeleton className="h-64" /> : !codes.length ? <Panel title="No tax codes"><Empty>No codes for this tax yet.</Empty></Panel> : (
        <TableWrap className={TAX_TABLE}>
          <table>
            <thead><tr><th><span className="sr-only">Expand</span></th><th>Code</th><th>Name</th><th>Tax</th><th>In force today</th><th>From</th><th>Waiting</th><th>Active</th></tr></thead>
            <tbody>{codes.map((c) => (
              <CodeRows key={c.id} code={c} open={open === c.id} onToggle={() => setOpen(open === c.id ? null : c.id)} can={can}
                onAddVersion={() => setForm({ code: c })} onApprove={(v) => setApproving({ v, code: c })}
                onSubmit={(v) => void runAction(() => submit.mutateAsync(v.id), "Sent for review")}
                onRetire={(v) => void runAction(() => retire.mutateAsync({ id: v.id }), "Version ended")} />))}</tbody>
          </table>
        </TableWrap>)}
      {form && <RuleForm code={form.code} onClose={() => setForm(null)} />}
      {approving && <ApproveForm {...approving} onClose={() => setApproving(null)} />}
      {templates && <Templates onClose={() => setTemplates(false)} />}
      {preview && <Preview codes={q.data ?? []} onClose={() => setPreview(false)} />}
    </>
  );
}

function CodeRows({ code: c, open, onToggle, can, onAddVersion, onApprove, onSubmit, onRetire }: {
  code: TaxCode; open: boolean; onToggle: () => void; can: { create: boolean; update: boolean; approve: boolean };
  onAddVersion: () => void; onApprove: (v: RuleVersion) => void; onSubmit: (v: RuleVersion) => void; onRetire: (v: RuleVersion) => void;
}) {
  return (
    <>
      <tr className="cursor-pointer" onClick={onToggle}>
        <td><button type="button" aria-expanded={open} aria-label={`Versions of ${c.code}`} onClick={(e) => { e.stopPropagation(); onToggle(); }}>{open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button></td>
        <td className="font-mono text-xs font-semibold">{c.code}</td><td>{c.name}{c.statutory && <span className="ml-2"><Badge tone="neutral">Statutory</Badge></span>}</td>
        <td>{TAX_TYPES.find((t) => t.value === c.tax_type)?.label}{c.treatment ? ` · ${c.treatment.replace(/_/g, " ")}` : ""}</td>
        <td>{c.current ? method(c.current) : <span className="text-(--warning)">None approved</span>}</td><td className="whitespace-nowrap">{c.current ? since(c.current.effective_from) : "—"}</td>
        <td>{c.pending ? <Badge tone="warning">{c.pending}</Badge> : "—"}</td><td>{c.is_active ? "Yes" : "No"}</td>
      </tr>
      {open && (
        <tr><td colSpan={8} className="bg-surface/50">
          <div className="space-y-2 py-2">
            {c.description && <p className="text-xs text-muted">{c.description}</p>}
            <table>
              <thead><tr><th>Version</th><th>Rate</th><th>From</th><th>Until</th><th>Status</th><th>Reviewed by</th><th><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>{c.versions.map((v) => (
                <tr key={v.id}><td>v{v.version}</td><td>{method(v)}{v.compound ? " · compound" : ""}</td><td className="whitespace-nowrap">{since(v.effective_from)}</td><td className="whitespace-nowrap">{shortDate(v.effective_to)}</td>
                  <td><StatusBadge status={v.status} /></td><td className="max-w-64 truncate text-xs" title={v.review_reference ?? undefined}>{v.review_reference ?? "—"}</td>
                  <td className="whitespace-nowrap text-right">
                    {v.status === "draft" && can.update && <Button size="sm" variant="secondary" onClick={() => onSubmit(v)}>Send for review</Button>}
                    {(v.status === "draft" || v.status === "pending_review") && can.approve && <Button size="sm" onClick={() => onApprove(v)}>Approve</Button>}
                    {v.status === "approved" && !v.effective_to && can.approve && <Button size="sm" variant="ghost" onClick={() => onRetire(v)}>End today</Button>}
                  </td></tr>))}</tbody>
            </table>
            {can.create && <Button size="sm" variant="secondary" onClick={onAddVersion}><Plus aria-hidden />New version from a date</Button>}
          </div>
        </td></tr>)}
    </>
  );
}

function RuleForm({ code, onClose }: { code?: TaxCode; onClose: () => void }) {
  const [f, setF] = useState({ tax_type: (code?.tax_type ?? "withholding") as TaxType, code: "", name: "", treatment: "", method: "percentage", rate: "", effective_from: todayISO(), effective_to: "", notes: "", compound: false });
  const [bands, setBands] = useState<Band[]>([{ upto: "", rate: "0" }, { upto: "", rate: "" }]);
  const [error, setError] = useState<string | null>(null);
  const create = useTaxAction(taxApi.createCode);
  const addVersion = useTaxAction(taxApi.addVersion);
  const busy = create.isPending || addVersion.isPending;
  const rule = { method: f.method, rate: f.method === "brackets" ? null : f.rate || null, compound: f.compound, effective_from: f.effective_from, effective_to: f.effective_to || null, notes: f.notes || null,
    brackets: f.method === "brackets" ? bands.map((b, i) => ({ upto: i === bands.length - 1 ? null : b.upto || null, rate: b.rate || "0" })) : null };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      if (code) await addVersion.mutateAsync({ codeId: code.id, ...rule });
      else await create.mutateAsync({ ...rule, tax_type: f.tax_type, code: f.code, name: f.name, treatment: f.tax_type === "vat" ? f.treatment || null : null });
      onClose();
    } catch (err) { setError(errorText(err)); }
  };
  return (
    <Drawer open onClose={onClose} side="center" size="wide" title={code ? `New version of ${code.code}` : "New tax code"}
      description={code ? "It applies from its start date; the version before it ends the day before once this one is approved." : "Statutory taxes start as pending review and calculate nothing until approved."}
      footer={<form onSubmit={submit}><FormFooter submitLabel={code ? "Add version" : "Create code"} busy={busy} onCancel={onClose} disabled={busy} /></form>}>
      <div className="grid gap-4 p-5 sm:grid-cols-2">
        <div className="sm:col-span-2"><ErrorNote error={error} /></div>
        {!code && <>
          <Field label="Tax" required><Select value={f.tax_type} onChange={(e) => setF({ ...f, tax_type: e.target.value as TaxType })}>{TAX_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
          <Field label="Code" required hint="Letters, digits, - and _"><Input value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} maxLength={30} /></Field>
          <Field label="Name" required className="sm:col-span-2"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} maxLength={160} /></Field>
          {f.tax_type === "vat" && <Field label="VAT treatment" required><Select value={f.treatment} onChange={(e) => setF({ ...f, treatment: e.target.value })}>
            <option value="">Choose…</option><option value="standard">Standard-rated</option><option value="zero_rated">Zero-rated</option><option value="exempt">Exempt</option><option value="out_of_scope">Out of scope</option></Select></Field>}
        </>}
        <Field label="How it is calculated" required><Select value={f.method} onChange={(e) => setF({ ...f, method: e.target.value })}>
          <option value="percentage">Percentage of the amount</option><option value="brackets">Progressive bands</option><option value="fixed">Fixed amount per unit</option></Select></Field>
        {f.method !== "brackets" && <Field label={f.method === "fixed" ? "Amount per unit" : "Rate (%)"} required><Input type="number" min={0} step="0.0001" value={f.rate} onChange={(e) => setF({ ...f, rate: e.target.value })} /></Field>}
        <Field label="Applies from" required><Input type="date" value={f.effective_from} onChange={(e) => setF({ ...f, effective_from: e.target.value })} /></Field>
        <Field label="Applies until" hint="Leave empty if open-ended"><Input type="date" value={f.effective_to} onChange={(e) => setF({ ...f, effective_to: e.target.value })} /></Field>
        {f.method === "brackets" && (
          <div className="space-y-2 sm:col-span-2">
            <p className="text-[13px] font-medium">Bands (each rate applies only to the part of the amount inside its band)</p>
            {bands.map((b, i) => (
              <div key={i} className="flex items-end gap-2">
                <Field label={i === bands.length - 1 ? "Above the previous band" : "Up to"}><Input type="number" min={0} value={i === bands.length - 1 ? "" : b.upto} disabled={i === bands.length - 1} placeholder={i === bands.length - 1 ? "No limit" : ""}
                  onChange={(e) => setBands(bands.map((x, j) => (j === i ? { ...x, upto: e.target.value } : x)))} /></Field>
                <Field label="Rate (%)"><Input type="number" min={0} max={100} step="0.01" value={b.rate} onChange={(e) => setBands(bands.map((x, j) => (j === i ? { ...x, rate: e.target.value } : x)))} /></Field>
                {bands.length > 1 && <Button variant="ghost" size="sm" aria-label="Remove band" onClick={() => setBands(bands.filter((_, j) => j !== i))}><Trash2 aria-hidden /></Button>}
              </div>))}
            <Button size="sm" variant="secondary" onClick={() => setBands([...bands.slice(0, -1), { upto: "", rate: "" }, bands[bands.length - 1]])}><Plus aria-hidden />Add band</Button>
          </div>)}
        <Field label="Notes (source of the figure, law, notice)" className="sm:col-span-2"><Textarea rows={2} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} maxLength={2000} /></Field>
      </div>
    </Drawer>
  );
}

function ApproveForm({ v, code, onClose }: { v: RuleVersion; code: TaxCode; onClose: () => void }) {
  const [reference, setReference] = useState(v.review_reference ?? "");
  const [error, setError] = useState<string | null>(null);
  const approve = useTaxAction(taxApi.approveVersion);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try { await approve.mutateAsync({ id: v.id, review_reference: reference.trim() || undefined }); onClose(); } catch (err) { setError(errorText(err)); }
  };
  return (
    <Drawer open onClose={onClose} side="center" size="lg" title={`Approve ${code.code} v${v.version}`} description={`${method(v)} from ${shortDate(v.effective_from)}. From that date every new document uses it.`}
      footer={<form onSubmit={submit}><FormFooter submitLabel="Approve" busy={approve.isPending} onCancel={onClose} disabled={approve.isPending || (code.statutory && reference.trim().length < 5)} /></form>}>
      <div className="space-y-4 p-5">
        <ErrorNote error={error} />
        <Field label="Reviewed by" required={code.statutory} hint="Name, qualification and date of the person who checked this rule against the law">
          <Textarea rows={3} value={reference} onChange={(e) => setReference(e.target.value)} maxLength={2000} /></Field>
        {v.notes && <p className="text-xs text-muted">{v.notes}</p>}
      </div>
    </Drawer>
  );
}

function Templates({ onClose }: { onClose: () => void }) {
  const q = useTaxTemplates();
  const apply = useTaxAction(taxApi.applyTemplate);
  return (
    <Drawer open onClose={onClose} side="center" size="wide" title="Pesaa tax templates" description="Templates for your jurisdiction. Adding one creates your own copy, pending review: nothing calculates until you approve it.">
      <div className="p-5">
        {!q.data ? <Skeleton className="h-40" /> : !q.data.length ? <Empty>No templates for your jurisdiction yet.</Empty> : (
          <TableWrap className={TAX_TABLE}>
            <table>
              <thead><tr><th>Code</th><th>Name</th><th>Rate</th><th>Status</th><th>Source</th><th><span className="sr-only">Add</span></th></tr></thead>
              <tbody>{q.data.map((t) => (
                <tr key={t.id}><td className="font-mono text-xs">{t.code}</td><td>{t.name}</td><td>{t.method === "brackets" ? `${t.brackets?.length ?? 0} bands` : rateLabel(t.rate)}</td>
                  <td><StatusBadge status={t.status} /></td><td className="max-w-64 text-xs text-muted">{t.source ?? "—"}</td>
                  <td><Button size="sm" variant="secondary" loading={apply.isPending && apply.variables === t.id} onClick={() => void runAction(() => apply.mutateAsync(t.id), `${t.code} added, pending review`)}>Add</Button></td></tr>))}</tbody>
            </table>
          </TableWrap>)}
      </div>
    </Drawer>
  );
}

function Preview({ codes, onClose }: { codes: TaxCode[]; onClose: () => void }) {
  const money = useTaxMoney();
  const [f, setF] = useState({ amount: "100000", code: codes.find((c) => c.current)?.code ?? "", second: "", on: todayISO(), mode: "exclusive" as "inclusive" | "exclusive" });
  const run = useTaxAction(taxApi.preview);
  const r = run.data;
  return (
    <Drawer open onClose={onClose} side="center" size="xl" title="Try a calculation" description="What the rules in force on a date would charge. Nothing is recorded.">
      <form className="grid gap-4 p-5 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run.mutate({ amount: f.amount, codes: [f.code, f.second].filter(Boolean), on: f.on, mode: f.mode }); }}>
        <Field label="Amount"><Input type="number" min={0} step="0.01" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
        <Field label="The amount is"><Select value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value as "inclusive" | "exclusive" })}><option value="exclusive">Before tax</option><option value="inclusive">Tax included</option></Select></Field>
        <Field label="Tax code"><Select value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })}>{codes.map((c) => <option key={c.id} value={c.code}>{c.code} · {c.name}</option>)}</Select></Field>
        <Field label="Second code (optional)"><Select value={f.second} onChange={(e) => setF({ ...f, second: e.target.value })}><option value="">None</option>{codes.map((c) => <option key={c.id} value={c.code}>{c.code}</option>)}</Select></Field>
        <Field label="On"><Input type="date" value={f.on} onChange={(e) => setF({ ...f, on: e.target.value })} /></Field>
        <div className="flex items-end"><Button type="submit" loading={run.isPending}>Calculate</Button></div>
        {run.error && <div className="sm:col-span-2"><ErrorNote error={errorText(run.error)} /></div>}
        {r && <div className="space-y-1 rounded-lg border border-border p-3 text-sm sm:col-span-2">
          {r.taxes.map((t) => <p key={t.code} className="flex justify-between"><span>{t.code} at {rateLabel(t.rate)} on {money(t.base)}</span><span className="font-semibold tabular-nums">{money(t.tax)}</span></p>)}
          <p className="flex justify-between border-t border-border pt-1"><span>Before tax</span><span className="tabular-nums">{money(r.base)}</span></p>
          <p className="flex justify-between"><span>Tax</span><span className="tabular-nums">{money(r.tax)}</span></p>
          <p className="flex justify-between font-semibold"><span>Total</span><span className="tabular-nums">{money(r.gross)}</span></p>
          {r.not_in_force.length > 0 && <p className="text-xs text-(--warning)">No approved version in force that day for {r.not_in_force.join(", ")}: not applied.</p>}
        </div>}
      </form>
    </Drawer>
  );
}
