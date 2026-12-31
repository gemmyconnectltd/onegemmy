"use client";

import { useState } from "react";
import { CheckCheck, Database, Power, PowerOff, UserCog } from "lucide-react";
import type { IndustryModulesChange, IndustryModulesPreview } from "@/lib/api/admin";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { DataCard, Pagination, SearchBox, thClass } from "@/components/ui/DataTable";
import { Drawer } from "@/components/ui/Drawer";
import { Select } from "@/components/ui/Form";
import { cn } from "@/lib/utils";

const PAGE = 25;
const plural = (n: number) => `${n.toLocaleString()} business${n === 1 ? "" : "es"}`;

type Show = "all" | "ticked" | "unticked";

/**
 * The businesses a rule change would affect, in a large centred window. Every one of them is updated unless "Selected
 * businesses" is picked; then tick any number of them (all are ticked to start), find them by name, narrow by industry.
 */
export function UpdateBusinesses({ preview, title, description, pending, onClose, onUpdate, name, industryLabel, kindLabel }: {
  preview: IndustryModulesPreview;
  title: string;
  description: string;
  pending: boolean;
  onClose: () => void;
  /** `null` means every business in the list. */
  onUpdate: (tenantIds: string[] | null) => void;
  name: (key: string) => string;
  industryLabel: (value: string | null) => string;
  kindLabel: (value: string | null) => string | undefined;
}) {
  const [mode, setMode] = useState<"all" | "choose">("all");  // every business, unless Pesaa chooses
  const [skipped, setSkipped] = useState<Set<string>>(new Set());
  const [search, setSearch] = useState("");
  const [industry, setIndustry] = useState("");
  const [show, setShow] = useState<Show>("all");
  const [page, setPage] = useState(1);

  const changes = preview.changes;
  const choosing = mode === "choose";
  const ticked = (c: IndustryModulesChange) => !choosing || !skipped.has(c.tenant_id);
  const chosen = changes.filter(ticked);
  const industries = [...new Set(changes.map((c) => c.industry ?? ""))];
  const term = search.trim().toLowerCase();
  const shown = changes.filter((c) =>
    (!term || `${c.name} ${c.slug}`.toLowerCase().includes(term))
    && (!industry || (c.industry ?? "") === industry)
    && (!choosing || show === "all" || (show === "ticked") === ticked(c)));
  const pages = Math.max(1, Math.ceil(shown.length / PAGE));
  const current = Math.min(page, pages);
  const rows = shown.slice((current - 1) * PAGE, current * PAGE);
  const allShownTicked = shown.length > 0 && shown.every(ticked);
  const someShownTicked = shown.some(ticked);

  const filter = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(1); };
  const toggleOne = (id: string) => { if (!choosing) return; const next = new Set(skipped); if (next.has(id)) next.delete(id); else next.add(id); setSkipped(next); };
  const tickShown = (on: boolean) => { const next = new Set(skipped); for (const c of shown) if (on) next.delete(c.tenant_id); else next.add(c.tenant_id); setSkipped(next); };

  // What the ticked businesses would get, module by module.
  const count = (pick: (c: IndustryModulesChange) => string[]) => {
    const out = new Map<string, number>();
    for (const c of chosen) for (const k of pick(c)) out.set(k, (out.get(k) ?? 0) + 1);
    return [...out.entries()].sort((a, b) => b[1] - a[1]);
  };
  const turningOn = count((c) => c.on);
  const turningOff = count((c) => c.off);

  const footer = <div className="flex flex-wrap items-center justify-between gap-3">
    <p className="text-[13px] text-muted" aria-live="polite">
      <span className="font-semibold text-foreground">{chosen.length.toLocaleString()}</span> of {plural(changes.length)} ticked
    </p>
    <div className="flex gap-2">
      <Button variant="ghost" onClick={onClose} disabled={pending}>Not now</Button>
      <Button onClick={() => onUpdate(chosen.length === changes.length ? null : chosen.map((c) => c.tenant_id))} disabled={pending || !chosen.length}>
        <CheckCheck size={14} aria-hidden /> {pending ? "Updating…" : `Update ${plural(chosen.length)}`}
      </Button>
    </div>
  </div>;

  return <Drawer open onClose={onClose} side="center" size="wide" title={title} description={description} footer={footer}>
    <div className="space-y-4 p-5">
      <div className="grid gap-3 sm:grid-cols-2">
        <Summary icon={<Power size={14} aria-hidden />} label="Switched on" empty="Nothing switched on" items={turningOn} name={name} tone="green" />
        <Summary icon={<PowerOff size={14} aria-hidden />} label="Switched off" empty="Nothing switched off" items={turningOff} name={name} tone="slate" />
      </div>
      <p className="flex items-start gap-2 rounded-lg bg-surface px-3 py-2 text-[12.5px] text-muted">
        <Database size={14} className="mt-0.5 shrink-0" aria-hidden />
        A module a business has data in is never switched off, and every change is recorded in the audit log.
      </p>

      <div role="radiogroup" aria-label="Which businesses to update" className="grid gap-2 sm:grid-cols-2">
        {([["all", `All ${plural(changes.length)}`, "Every business listed below gets the change."],
           ["choose", "Selected businesses", "Tick as many as you want: all are ticked to start; untick the ones to leave as they are."]] as const).map(([value, label, help]) =>
          <label key={value} className={cn("flex cursor-pointer items-start gap-2.5 rounded-xl border px-3 py-2.5 transition-colors", mode === value ? "border-[var(--primary)] bg-[var(--primary)]/5" : "border-border hover:bg-surface")}>
            <input type="radio" name="update-mode" value={value} checked={mode === value} onChange={() => { setMode(value); setShow("all"); setPage(1); }} className="mt-0.5 h-4 w-4 accent-[var(--primary)]" />
            <span><span className="block text-[13px] font-semibold text-foreground">{label}</span><span className="block text-[12px] text-muted">{help}</span></span>
          </label>)}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <SearchBox value={search} onChange={filter(setSearch)} placeholder="Find a business by name" />
        {industries.length > 1 && <Select aria-label="Industry" className="w-auto" value={industry} onChange={(e) => filter(setIndustry)(e.target.value)}>
          <option value="">Every industry</option>
          {industries.map((i) => <option key={i} value={i}>{industryLabel(i || null)} ({changes.filter((c) => (c.industry ?? "") === i).length})</option>)}
        </Select>}
        {choosing && <div role="group" aria-label="Show" className="inline-flex rounded-lg border border-border p-0.5">
          {(["all", "ticked", "unticked"] as const).map((s) => <button key={s} type="button" aria-pressed={show === s} onClick={() => filter(setShow)(s)}
            className={cn("min-h-8 rounded-md px-3 text-[12.5px] font-semibold capitalize transition-colors", show === s ? "bg-[var(--primary)] text-white" : "text-muted hover:text-foreground")}>{s}</button>)}
        </div>}
      </div>

      <DataCard label="Businesses to update">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead><tr className="border-b border-border">
            <th className={cn(thClass, "w-10")}>
              <input type="checkbox" aria-label="Tick every business shown" className="h-4 w-4 accent-[var(--primary)]" disabled={!choosing || !shown.length}
                checked={allShownTicked} ref={(el) => { if (el) el.indeterminate = someShownTicked && !allShownTicked; }} onChange={(e) => tickShown(e.target.checked)} />
            </th>
            <th className={thClass}>Business</th><th className={thClass}>Industry</th><th className={thClass}>Switch on</th><th className={thClass}>Switch off</th><th className={thClass}>Kept as is</th>
          </tr></thead>
          <tbody className="divide-y divide-border">
            {!rows.length && <tr><td colSpan={6} className="px-4 py-8 text-center text-[13px] text-muted">No business matches these filters.</td></tr>}
            {rows.map((c) => {
              const on = ticked(c);
              return <tr key={c.tenant_id} onClick={() => toggleOne(c.tenant_id)} className={cn("transition-colors", choosing && "cursor-pointer hover:bg-surface", !on && "opacity-55")}>
                <td className="px-4 py-2.5" onClick={(e) => e.stopPropagation()}>
                  <input type="checkbox" aria-label={`Update ${c.name}`} className="h-4 w-4 accent-[var(--primary)]" checked={on} disabled={!choosing} onChange={() => toggleOne(c.tenant_id)} />
                </td>
                <td className="px-4 py-2.5"><p className="font-semibold">{c.name}</p><p className="font-mono text-[11px] text-muted">{c.slug}</p></td>
                <td className="px-4 py-2.5 text-[13px]">{industryLabel(c.industry)}{kindLabel(c.business_kind) && <span className="block text-[12px] text-muted">{kindLabel(c.business_kind)}</span>}</td>
                <td className="px-4 py-2.5"><div className="flex flex-wrap gap-1">{c.on.map((k) => <Badge key={k} tone="green">{name(k)}</Badge>)}{!c.on.length && <span className="text-muted">-</span>}</div></td>
                <td className="px-4 py-2.5"><div className="flex flex-wrap gap-1">{c.off.map((k) => <Badge key={k} tone="slate">{name(k)}</Badge>)}{!c.off.length && <span className="text-muted">-</span>}</div></td>
                <td className="px-4 py-2.5 text-[12px] text-muted">
                  {c.kept_data.length > 0 && <p className="flex items-center gap-1"><Database size={12} aria-hidden /> Has data: {c.kept_data.map(name).join(", ")}</p>}
                  {c.kept_own.length > 0 && <p className="flex items-center gap-1"><UserCog size={12} aria-hidden /> Set by the business: {c.kept_own.map(name).join(", ")}</p>}
                  {!c.kept_data.length && !c.kept_own.length && "-"}
                </td>
              </tr>;
            })}
          </tbody>
        </table>
      </DataCard>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Pagination page={current} pageSize={PAGE} total={shown.length} onPage={setPage} noun="business" />
        {choosing && shown.length > 0 && <div className="flex gap-3 text-[12.5px] font-semibold">
          <button type="button" className="text-[var(--primary)] hover:underline disabled:opacity-40 disabled:no-underline" disabled={allShownTicked} onClick={() => tickShown(true)}>Tick {shown.length === changes.length ? "all" : "these"}</button>
          <button type="button" className="text-muted hover:text-foreground hover:underline disabled:opacity-40 disabled:no-underline" disabled={!someShownTicked} onClick={() => tickShown(false)}>Untick {shown.length === changes.length ? "all" : "these"}</button>
        </div>}
      </div>
    </div>
  </Drawer>;
}

function Summary({ icon, label, empty, items, name, tone }: { icon: React.ReactNode; label: string; empty: string; items: [string, number][]; name: (k: string) => string; tone: "green" | "slate" }) {
  return <div className="rounded-xl border border-border p-3">
    <p className="mb-2 flex items-center gap-1.5 text-[12px] font-semibold text-muted">{icon}{label}</p>
    {items.length
      ? <div className="flex flex-wrap gap-1.5">{items.map(([k, n]) => <Badge key={k} tone={tone}>{name(k)} · {plural(n)}</Badge>)}</div>
      : <p className="text-[13px] text-muted">{empty}</p>}
  </div>;
}
