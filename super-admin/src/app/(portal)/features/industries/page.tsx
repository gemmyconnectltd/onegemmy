"use client";

import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRightLeft, Check, ChevronRight, Eye, Lock, Plus, RotateCcw, Save, Undo2, Wand2 } from "lucide-react";
import { MoveBusiness } from "./MoveBusiness";
import type { IndustryModule, IndustryModulesOverview, IndustryModulesPreview } from "@/lib/api/admin";
import { adminApi } from "@/lib/api";
import { apiErrorMessage } from "@/lib/api/client";
import { useApplyIndustryModules, useIndustryModules, useSaveIndustryModules } from "@/lib/api/hooks";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { DataCard, thClass } from "@/components/ui/DataTable";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { Field, Select } from "@/components/ui/Form";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { cn } from "@/lib/utils";

type Draft = { industries: Record<string, string[]>; kinds: Record<string, string[]> };
type Notice = { ok: boolean; text: string } | null;

const failed = apiErrorMessage;

function toDraft(data: IndustryModulesOverview): Draft {
  const kinds: Record<string, string[]> = {};
  for (const i of data.industries) for (const k of i.kinds) if (k.modules) kinds[k.value] = k.modules;
  return { industries: Object.fromEntries(data.industries.map((i) => [i.value, i.modules])), kinds };
}

/** Ticking a module also ticks what it needs; unticking one unticks what relies on it. */
function toggle(current: string[], key: string, modules: IndustryModule[]): string[] {
  const set = new Set(current);
  const needs = (k: string): string[] => modules.find((m) => m.key === k)?.needs ?? [];
  if (set.has(key)) {
    const drop = (k: string) => { set.delete(k); modules.filter((m) => m.needs.includes(k) && set.has(m.key)).forEach((m) => drop(m.key)); };
    drop(key);
  } else {
    const add = (k: string) => { set.add(k); needs(k).forEach((n) => !set.has(n) && add(n)); };
    add(key);
  }
  return [...set].sort();
}

const same = (a: Draft, b: Draft) => JSON.stringify(a) === JSON.stringify(b);

/** One module as a switchable chip: filled green when on. */
function Chip({ module, on, disabled, onToggle, label, needs }: { module: IndustryModule; on: boolean; disabled?: boolean; onToggle: () => void; label: string; needs?: string }) {
  return <button type="button" aria-pressed={on} aria-label={`${label}: ${module.name}`} disabled={disabled} onClick={onToggle}
    title={needs ? `Needs ${needs}` : undefined}
    className={cn("inline-flex min-h-7 items-center gap-1 rounded-full border px-2.5 text-[12px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--primary)]/40",
      on ? "border-transparent bg-[var(--primary)] text-white" : "border-border bg-card text-muted hover:border-[var(--primary)]/50 hover:text-foreground",
      disabled && "cursor-default opacity-60")}>
    {on ? <Check size={12} aria-hidden /> : <Plus size={12} aria-hidden />}{module.name}
  </button>;
}

export default function ModulesByIndustryPage() {
  const query = useIndustryModules();
  const qc = useQueryClient();
  const save = useSaveIndustryModules();
  const apply = useApplyIndustryModules();
  const { confirm, dialog } = useConfirmDialog();
  const [edits, setDraft] = useState<Draft | null>(null);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [notice, setNotice] = useState<Notice>(null);
  const [scope, setScope] = useState("");
  const [override, setOverride] = useState(false);
  const [result, setPreview] = useState<(IndustryModulesPreview & { key: string }) | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [moving, setMoving] = useState(false);

  const saved = useMemo(() => (query.data ? toDraft(query.data) : null), [query.data]);
  const draft = edits ?? saved;
  const dirty = !!edits && !!saved && !same(edits, saved);
  const preview = result && result.key === `${scope}|${override}` ? result : null;

  if (query.isLoading) return <PageLoader />;
  if (query.isError || !query.data || !draft) return <ErrorState message={failed(query.error, "Could not load modules by industry.")} onRetry={() => void query.refetch()} />;
  const data = query.data;
  const name = (key: string) => data.modules.find((m) => m.key === key)?.name ?? key;
  const industryLabel = (value: string | null) => data.industries.find((i) => i.value === value)?.label.replace(/\s*\(.*\)$/, "") ?? value ?? "No industry";
  const kindLabel = (value: string | null) => data.industries.flatMap((i) => i.kinds).find((k) => k.value === value)?.label;

  const setIndustry = (industry: string, key: string) =>
    setDraft({ ...draft, industries: { ...draft.industries, [industry]: toggle(draft.industries[industry] ?? [], key, data.modules) } });
  const setKind = (kind: string, modules: string[] | null) => {
    const kinds = { ...draft.kinds };
    if (modules) kinds[kind] = modules; else delete kinds[kind];
    setDraft({ ...draft, kinds });
  };

  const onSave = () => {
    if (save.isPending) return;
    setNotice(null);
    save.mutate(draft, {
      onSuccess: (r) => { qc.setQueryData(["admin", "industry-modules"], r); setDraft(null); setPreview(null); setNotice({ ok: true, text: "Saved. New rules apply to existing businesses once you update them below." }); },
      onError: (cause) => setNotice({ ok: false, text: failed(cause, "The rules couldn't be saved.") }),
    });
  };

  const onPreview = async () => {
    if (previewing) return;
    setPreviewing(true);
    setNotice(null);
    try { setPreview({ ...(await adminApi.previewIndustryModules(scope, override)).data, key: `${scope}|${override}` }); }
    catch (cause) { setNotice({ ok: false, text: failed(cause, "Could not work out the changes.") }); }
    finally { setPreviewing(false); }
  };

  const onApply = () => {
    if (!preview?.changes.length || apply.isPending) return;
    const n = preview.changes.length;
    confirm({
      title: `Update ${n} business${n === 1 ? "" : "es"}?`,
      message: "Their modules will be switched on and off as shown. Modules with data stay on, and every change is recorded in the audit log.",
      confirmLabel: "Update modules",
      onConfirm: () => apply.mutate({ industry: scope || null, override }, {
        onSuccess: (r) => { setPreview(null); setNotice({ ok: true, text: r.message ?? `Modules updated for ${r.data.changed} businesses.` }); },
        onError: (cause) => setNotice({ ok: false, text: failed(cause, "The businesses couldn't be updated.") }),
      }),
    });
  };

  const totalBusinesses = data.industries.reduce((n, i) => n + i.businesses, 0);
  const customKinds = Object.keys(draft.kinds).length;


  return <div className="space-y-6">
    {dialog}
    <MoveBusiness open={moving} onClose={() => setMoving(false)} data={data} onDone={(text) => { setPreview(null); setNotice({ ok: true, text }); }} />
    <PageHeader title="Modules by industry"
      subtitle="Choose the modules each kind of business starts with. The plan still decides what a business may use."
      actions={<Button variant="outline" size="sm" onClick={() => setMoving(true)}><ArrowRightLeft size={14} aria-hidden /> Move a business</Button>} />

    {notice && <p role={notice.ok ? "status" : "alert"} className={`rounded-lg px-3 py-2 text-sm ${notice.ok ? "pesaa-badge-success" : "pesaa-badge-error"}`}>{notice.text}</p>}

    <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {[
        ["Industries", data.industries.length],
        ["Businesses", totalBusinesses],
        ["Modules you can set", data.modules.length],
        ["Kinds customised", customKinds],
      ].map(([label, value]) => <div key={label} className="rounded-xl border border-border bg-card px-4 py-3">
        <dt className="text-[12px] text-muted">{label}</dt><dd className="text-lg sm:text-xl font-extrabold tracking-tight tabular-nums">{value}</dd>
      </div>)}
    </dl>

    <section aria-labelledby="rules-heading" className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 id="rules-heading" className="text-[15px] font-bold text-foreground"><span className="mr-2 inline-flex h-6 w-6 items-center justify-center rounded-full bg-[var(--primary)]/10 text-[12px] text-[var(--primary)]">1</span>Modules for each industry</h2>
          <p className="mt-1 text-[13px] text-muted">Click a module to switch it on or off. Open an industry to give one kind of business its own set.</p>
        </div>
        <p className="flex flex-wrap items-center gap-1.5 text-[12px] text-muted"><Lock size={12} aria-hidden /> Always on: {data.core.map((c) => c.name).join(" · ")}</p>
      </div>

      <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-card">
        {data.industries.map((i) => {
          const mods = draft.industries[i.value] ?? [];
          const isOpen = !!open[i.value];
          const custom = i.kinds.filter((k) => draft.kinds[k.value]).length;
          const changed = saved && JSON.stringify(saved.industries[i.value]) !== JSON.stringify(mods);
          return <li key={i.value}>
            <div className="grid gap-3 px-4 py-3.5 lg:grid-cols-[200px_1fr] lg:items-center">
              <div className="flex items-start gap-2">
                <button type="button" onClick={() => setOpen({ ...open, [i.value]: !isOpen })} aria-expanded={isOpen}
                  aria-label={`${isOpen ? "Hide" : "Show"} kinds of ${industryLabel(i.value)}`}
                  className="mt-0.5 flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-md text-muted hover:bg-surface hover:text-foreground">
                  <ChevronRight size={15} aria-hidden className={cn("transition-transform", isOpen && "rotate-90")} />
                </button>
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-1.5 text-sm font-bold text-foreground">
                    {industryLabel(i.value)}{changed && <span className="h-1.5 w-1.5 rounded-full bg-[var(--warning)]" title="Not saved yet" />}
                  </p>
                  <p className="text-[12px] text-muted">
                    {i.businesses} business{i.businesses === 1 ? "" : "es"} · {i.kinds.length} kind{i.kinds.length === 1 ? "" : "s"}{custom > 0 && <> · <span className="whitespace-nowrap font-semibold text-[var(--primary)]">{custom} custom</span></>}
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap gap-1">
                {data.modules.map((m) => <Chip key={m.key} module={m} on={mods.includes(m.key)} label={industryLabel(i.value)} needs={m.needs.map(name).join(", ")} onToggle={() => setIndustry(i.value, m.key)} />)}
              </div>
            </div>
            {isOpen && <ul className="divide-y divide-border border-t border-border bg-surface/40">
              {i.kinds.map((k) => {
                const own = draft.kinds[k.value];
                return <li key={k.value} className="grid gap-2 py-3 pl-12 pr-4 lg:grid-cols-[168px_1fr] lg:items-center">
                  <div className="min-w-0">
                    <p className="text-[13px] font-semibold text-foreground">{k.label}</p>
                    <p className="text-[12px] text-muted">{k.businesses} business{k.businesses === 1 ? "" : "es"} · {own
                      ? <button type="button" className="inline-flex items-center gap-1 font-semibold text-muted underline-offset-2 hover:text-foreground hover:underline" onClick={() => setKind(k.value, null)}><RotateCcw size={11} aria-hidden /> Use industry&apos;s</button>
                      : <button type="button" className="inline-flex items-center gap-1 font-semibold text-[var(--primary)] underline-offset-2 hover:underline" onClick={() => setKind(k.value, mods)}><Wand2 size={11} aria-hidden /> Customise</button>}</p>
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {own ? data.modules.map((m) => <Chip key={m.key} module={m} on={own.includes(m.key)} label={k.label} needs={m.needs.map(name).join(", ")} onToggle={() => setKind(k.value, toggle(own, m.key, data.modules))} />)
                      : <p className="text-[12.5px] text-muted">Same as {industryLabel(i.value)}: {mods.length ? mods.map(name).join(", ") : "no extra modules"}</p>}
                  </div>
                </li>;
              })}
            </ul>}
          </li>;
        })}
      </ul>
    </section>

    <section aria-labelledby="apply-heading" className="space-y-4 rounded-xl border border-border bg-card p-4 sm:p-5">
      <div>
        <h2 id="apply-heading" className="text-[15px] font-bold text-foreground"><span className="mr-2 inline-flex h-6 w-6 items-center justify-center rounded-full bg-[var(--primary)]/10 text-[12px] text-[var(--primary)]">2</span>Update existing businesses</h2>
        <p className="mt-1 text-[13px] text-muted">Saved rules reach businesses that already exist only when you update them. Preview first: nothing changes until you confirm, and a module a business has data in is never switched off.</p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Businesses" className="w-full sm:w-64">
          <Select value={scope} onChange={(e) => setScope(e.target.value)}>
            <option value="">Every industry ({totalBusinesses})</option>
            {data.industries.map((i) => <option key={i.value} value={i.value}>{industryLabel(i.value)} ({i.businesses})</option>)}
          </Select>
        </Field>
        <label className="flex min-h-10 items-center gap-2 text-[13px]">
          <input type="checkbox" className="h-4 w-4 accent-[var(--primary)]" checked={override} onChange={(e) => setOverride(e.target.checked)} />
          Also replace switches a business changed itself
        </label>
        <Button variant="outline" onClick={() => void onPreview()} disabled={previewing || dirty}>
          <Eye size={14} aria-hidden /> {previewing ? "Checking…" : "Preview changes"}
        </Button>
      </div>
      {dirty && <p className="text-[12.5px] text-[var(--warning)]">Save your rule changes first, then preview.</p>}

      {preview && (preview.changes.length === 0
        ? <EmptyState title="Nothing to change" description={`All ${preview.businesses} businesses already match the rules.`} />
        : <>
          <DataCard label="Changes">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead><tr className="border-b border-border">
                <th className={thClass}>Business</th><th className={thClass}>Industry</th><th className={thClass}>Switch on</th><th className={thClass}>Switch off</th><th className={thClass}>Kept as is</th>
              </tr></thead>
              <tbody className="divide-y divide-border">
                {preview.changes.map((c) => <tr key={c.tenant_id}>
                  <td className="px-4 py-2.5"><p className="font-semibold">{c.name}</p><p className="font-mono text-[11px] text-muted">{c.slug}</p></td>
                  <td className="px-4 py-2.5 text-[13px]">{industryLabel(c.industry)}{kindLabel(c.business_kind) && <span className="block text-[12px] text-muted">{kindLabel(c.business_kind)}</span>}</td>
                  <td className="px-4 py-2.5"><div className="flex flex-wrap gap-1">{c.on.map((k) => <Badge key={k} tone="green">{name(k)}</Badge>)}{!c.on.length && <span className="text-muted">-</span>}</div></td>
                  <td className="px-4 py-2.5"><div className="flex flex-wrap gap-1">{c.off.map((k) => <Badge key={k} tone="slate">{name(k)}</Badge>)}{!c.off.length && <span className="text-muted">-</span>}</div></td>
                  <td className="px-4 py-2.5 text-[12px] text-muted">
                    {c.kept_data.length > 0 && <p>Has data: {c.kept_data.map(name).join(", ")}</p>}
                    {c.kept_own.length > 0 && <p>Set by the business: {c.kept_own.map(name).join(", ")}</p>}
                    {!c.kept_data.length && !c.kept_own.length && "-"}
                  </td>
                </tr>)}
              </tbody>
            </table>
          </DataCard>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[13px] text-muted">{preview.changes.length} of {preview.businesses} businesses will change.</p>
            <Button onClick={onApply} disabled={apply.isPending}>{apply.isPending ? "Updating…" : `Update ${preview.changes.length} business${preview.changes.length === 1 ? "" : "es"}`}</Button>
          </div>
        </>)}
    </section>

    {dirty && <div role="region" aria-label="Unsaved changes" className="sticky bottom-3 z-30 rounded-xl border border-border bg-card shadow-lg">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
        <p className="text-[13px] font-semibold text-foreground">You have unsaved changes to the rules.</p>
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="sm" disabled={save.isPending} onClick={() => setDraft(null)}><Undo2 size={14} aria-hidden /> Discard</Button>
          <Button size="sm" disabled={save.isPending} onClick={onSave}><Save size={14} aria-hidden /> {save.isPending ? "Saving…" : "Save changes"}</Button>
        </div>
      </div>
    </div>}
  </div>;
}
