"use client";

import { useState } from "react";
import { ArrowRight, Building2, X } from "lucide-react";
import type { IndustryModulesOverview } from "@/lib/api/admin";
import { apiErrorMessage } from "@/lib/api/client";
import { useIndustryMovePreview, useMoveIndustry, useTenants } from "@/lib/api/hooks";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { SearchBox } from "@/components/ui/DataTable";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Select } from "@/components/ui/Form";
import { PageLoader } from "@/components/ui/PageLoader";

type Picked = { id: string; name: string; slug: string };

/** Move one business to another industry (and kind), and switch its modules to suit if wanted. */
export function MoveBusiness({ open, onClose, data, onDone }: { open: boolean; onClose: () => void; data: IndustryModulesOverview; onDone: (text: string) => void }) {
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<Picked | null>(null);
  const [industry, setIndustry] = useState("");
  const [kind, setKind] = useState("");
  const [updateModules, setUpdateModules] = useState(true);
  const [error, setError] = useState("");
  const search = useTenants(1, 8, { enabled: open && !picked && q.trim().length >= 2 }, { q: q.trim() });
  const kinds = data.industries.find((i) => i.value === industry)?.kinds ?? [];
  const chosenKind = kinds.length === 1 ? kinds[0].value : kind;
  const ready = !!picked && !!industry && !!chosenKind;
  const now = useIndustryMovePreview(picked?.id, "", "", { enabled: !!picked });
  const preview = useIndustryMovePreview(picked?.id, industry, chosenKind, { enabled: ready });
  const move = useMoveIndustry();
  const name = (key: string) => [...data.modules, ...data.pos_addons].find((m) => m.key === key)?.name ?? key;
  const label = (value: string | null | undefined) => data.industries.find((i) => i.value === value)?.label.replace(/\s*\(.*\)$/, "") ?? value ?? "No industry";
  const kindLabel = (value: string | null | undefined) => data.industries.flatMap((i) => i.kinds).find((k) => k.value === value)?.label;
  const current = now.data?.tenant;
  const sameAsNow = !!current && current.industry === industry && current.business_kind === chosenKind;

  const reset = () => { setQ(""); setPicked(null); setIndustry(""); setKind(""); setUpdateModules(true); setError(""); };
  const close = () => { reset(); onClose(); };

  const submit = () => {
    if (!ready || move.isPending) return;
    setError("");
    move.mutate({ tenantId: picked.id, data: { industry, business_kind: chosenKind, update_modules: updateModules } }, {
      onSuccess: (r) => { onDone(r.message ?? `${picked.name} moved to ${label(industry)}.`); close(); },
      onError: (cause) => setError(apiErrorMessage(cause, "The business couldn't be moved.")),
    });
  };

  const change = preview.data?.change;
  return <Drawer open={open} onClose={close} side="center" size="lg" title="Move a business to another industry"
    description="Its industry and kind of business change. Its data stays as it is."
    dirty={!!picked}
    footer={<div className="flex items-center justify-end gap-2">
      <Button variant="ghost" onClick={close}>Cancel</Button>
      <Button onClick={submit} disabled={!ready || sameAsNow || move.isPending}>{move.isPending ? "Moving…" : "Move business"}</Button>
    </div>}>
    <div className="space-y-4 px-5 py-4">
      {error && <p role="alert" className="pesaa-badge-error rounded-lg px-3 py-2 text-sm">{error}</p>}

      {!picked ? <div className="space-y-3">
        <SearchBox value={q} onChange={setQ} placeholder="Search a business by name" />
        {q.trim().length < 2 ? <p className="text-[13px] text-muted">Type at least two letters of its name.</p>
          : search.isLoading ? <PageLoader variant="compact" />
          : search.isError ? <p role="alert" className="text-sm text-red-600">{apiErrorMessage(search.error, "Could not search businesses.")}</p>
          : (search.data?.items ?? []).length === 0 ? <p className="text-[13px] text-muted">No business matches.</p>
          : <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border">{(search.data?.items ?? []).map((t) => <li key={t.id}>
              <button type="button" onClick={() => setPicked({ id: t.id, name: t.name, slug: t.slug })} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-surface/50">
                <Building2 size={16} aria-hidden className="flex-shrink-0 text-muted" />
                <span className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold">{t.name}</span><span className="block truncate font-mono text-[11px] text-muted">{t.slug}</span></span>
              </button>
            </li>)}</ul>}
      </div> : <>
        <div className="flex items-center justify-between gap-3 rounded-xl border border-border px-4 py-3">
          <div className="min-w-0">
            <p className="truncate text-sm font-bold">{picked.name}</p>
            <p className="text-[12px] text-muted">{current
              ? <>Now in <span className="font-semibold text-foreground">{label(current.industry)}</span>{kindLabel(current.business_kind) && ` · ${kindLabel(current.business_kind)}`}</>
              : <span className="font-mono text-[11px]">{picked.slug}</span>}</p>
          </div>
          <Button variant="ghost" size="sm" onClick={reset}><X size={13} aria-hidden /> Change</Button>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="New industry" required>
            <Select value={industry} onChange={(e) => { setIndustry(e.target.value); setKind(""); }}>
              <option value="">Choose an industry</option>
              {data.industries.map((i) => <option key={i.value} value={i.value} disabled={i.value === current?.industry && i.kinds.length === 1}>{label(i.value)}</option>)}
            </Select>
          </Field>
          {kinds.length > 1 && <Field label="Kind of business" required>
            <Select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">Choose the kind</option>
              {kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
            </Select>
          </Field>}
        </div>

        <label className="flex items-start gap-2 text-[13px]">
          <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[var(--primary)]" checked={updateModules} onChange={(e) => setUpdateModules(e.target.checked)} />
          <span>Switch its modules to suit the new industry<span className="block text-[12px] text-muted">Modules it has data in stay on, and switches its owner changed are kept.</span></span>
        </label>

        {ready && <div className="rounded-xl border border-border px-4 py-3">
          <p className="flex items-center gap-2 text-[13px] font-semibold">
            {label(current?.industry)} <ArrowRight size={13} aria-hidden className="text-muted" /> {label(industry)}{kindLabel(chosenKind) && ` · ${kindLabel(chosenKind)}`}
          </p>
          {preview.isFetching && !change ? <p className="mt-2 text-[13px] text-muted">Working out the module changes…</p>
            : preview.isError ? <p role="alert" className="mt-2 text-sm text-red-600">{apiErrorMessage(preview.error, "Could not work out the module changes.")}</p>
            : sameAsNow ? <p className="mt-2 text-[13px] text-muted">The business is already in this industry and kind.</p>
            : !updateModules ? <p className="mt-2 text-[13px] text-muted">Its modules stay as they are.</p>
            : !change ? <p className="mt-2 text-[13px] text-muted">Its modules already suit the new industry.</p>
            : <dl className="mt-2 space-y-1.5 text-[13px]">
                {change.on.length > 0 && <div className="flex flex-wrap items-center gap-1"><dt className="w-24 text-muted">Switch on</dt>{change.on.map((k) => <Badge key={k} tone="green">{name(k)}</Badge>)}</div>}
                {change.off.length > 0 && <div className="flex flex-wrap items-center gap-1"><dt className="w-24 text-muted">Switch off</dt>{change.off.map((k) => <Badge key={k} tone="slate">{name(k)}</Badge>)}</div>}
                {change.kept_data.length > 0 && <div className="flex flex-wrap gap-1"><dt className="w-24 text-muted">Kept on</dt><dd>{change.kept_data.map(name).join(", ")} (has data)</dd></div>}
                {change.kept_own.length > 0 && <div className="flex flex-wrap gap-1"><dt className="w-24 text-muted">Kept</dt><dd>{change.kept_own.map(name).join(", ")} (set by the business)</dd></div>}
              </dl>}
        </div>}
      </>}
    </div>
  </Drawer>;
}
