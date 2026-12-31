"use client";

import { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { Badge, InsuranceHeader, SetupFilter, activeParam, money, percent, validity, type ActiveFilter } from "@/components/insurance/shared";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary, MoneyField } from "@/components/ui/FormKit";
import { Pagination } from "@/components/ui/Pagination";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { Toggle } from "@/components/ui/Toggle";
import { useAppConfig } from "@/lib/appConfig";
import { useAuth } from "@/lib/auth";
import { insuranceApi, useInsuranceRefresh, useInsurers, usePlans, type Plan, type PlanInput } from "@/lib/api/insurance";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { useSubmit } from "@/lib/useSubmit";

/** The plans an insurer sells, each with its own share and limit. Optional: an insurer without plans uses its own share. */
export default function PlansPage() {
  const { hasPermission } = useAuth();
  const canManage = hasPermission("insurance:approve");
  const [q, setQ] = useState("");
  const [provider, setProvider] = useState("");
  const [active, setActive] = useState<ActiveFilter>("all");
  const [page, setPage] = useState(1);
  const list = usePlans({ q: useDebouncedValue(q.trim()) || undefined, provider_id: provider || undefined, active: activeParam(active) }, page);
  const [editing, setEditing] = useState<Plan | "new" | null>(null);
  const rows = list.data?.items ?? [];
  const add = canManage ? <Button onClick={() => setEditing("new")}><Plus aria-hidden />Add a plan</Button> : undefined;
  return (
    <>
      <InsuranceHeader title="Insurance plans" description="For insurers that sell different covers: each plan has its own share, limit and dates. Insurers without plans don&apos;t need any.">{add}</InsuranceHeader>
      <SetupFilter q={q} onQ={(v) => { setQ(v); setPage(1); }} placeholder="Plan, code or insurer" provider={provider} onProvider={(v) => { setProvider(v); setPage(1); }} active={active} onActive={(v) => { setActive(v); setPage(1); }} />
      <TableState loading={list.isLoading} error={list.error} onRetry={() => void list.refetch()} empty={!list.isLoading && rows.length === 0}
        filtered={!!(q || provider || active !== "all")} onClearFilters={() => { setQ(""); setProvider(""); setActive("all"); setPage(1); }} title="No plans yet" hint="Only needed when an insurer has several covers, for example Standard and Premium." />
      {rows.length > 0 && (
        <TableWrap>
          <table>
            <thead><tr className="text-left"><th>Plan</th><th>Insurer</th><th className="text-right">Insurer pays</th><th className="text-right">Cards</th><th className="text-right">Rules</th><th>Valid</th><th>Status</th>{canManage && <th className="text-right"><span className="sr-only">Actions</span></th>}</tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><span className="font-medium">{r.name}</span>{r.code && <span className="ml-1.5 text-xs text-muted">{r.code}</span>}</td>
                  <td>{r.provider_name}</td>
                  <td className="text-right tabular-nums">{percent(r.coverage_percent)}{r.maximum_amount != null && <span className="block text-xs text-muted">Up to {money(r.maximum_amount)} a sale</span>}</td>
                  <td className="text-right tabular-nums">{r.cards}</td>
                  <td className="text-right tabular-nums">{r.rules}</td>
                  <td>{validity(r.valid_from, r.valid_until)}</td>
                  <td>{r.is_active ? <Badge tone="success">Active</Badge> : <Badge tone="neutral">Switched off</Badge>}</td>
                  {canManage && <td className="text-right"><Button size="sm" variant="ghost" aria-label={`Edit ${r.name}`} onClick={() => setEditing(r)}><Pencil size={14} aria-hidden /></Button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}
      {list.data && <Pagination className="mt-3" page={page} pageSize={list.data.page_size} total={list.data.total} onPageChange={setPage} itemLabel="plans" />}
      {editing && <PlanForm plan={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function PlanForm({ plan, onClose }: { plan: Plan | null; onClose: () => void }) {
  const refresh = useInsuranceRefresh();
  const insurers = useInsurers();
  const { currency } = useAppConfig();
  const [values, setValues] = useState({
    provider: plan?.provider_id ?? "", name: plan?.name ?? "", code: plan?.code ?? "", coverage: plan ? String(plan.coverage_percent) : "", maximum: plan?.maximum_amount != null ? String(plan.maximum_amount) : "",
    from: plan?.valid_from ?? "", until: plan?.valid_until ?? "", notes: plan?.notes ?? "", active: plan?.is_active ?? true,
  });
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof values>) => setValues((v) => ({ ...v, ...patch }));
  const problems: Record<string, string> = {};
  if (!values.provider) problems.provider_id = "Select the insurer.";
  if (values.name.trim().length < 2) problems.name = "Enter the plan's name.";
  const save = useSubmit((body: PlanInput) => (plan ? insuranceApi.updatePlan(plan.id, body) : insuranceApi.addPlan(body)), {
    success: plan ? "Plan updated." : "Plan added.",
    onSuccess: () => { void refresh(); onClose(); },
  });
  if (!values.coverage.trim() || !(Number(values.coverage) >= 0 && Number(values.coverage) <= 100)) problems.coverage_percent = "Enter a share between 0 and 100%.";
  if (values.from && values.until && values.until < values.from) problems.valid_until = "The end date must be on or after the start date.";
  const shown = tried ? problems : {} as typeof problems;
  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTried(true);
    if (Object.keys(problems).length) return;
    void save.submit({ ...(plan ? {} : { provider_id: values.provider }), name: values.name.trim(), code: values.code.trim() || null,
      coverage_percent: Number(values.coverage), maximum_amount: values.maximum.trim() ? Number(values.maximum) : null, valid_from: values.from || null, valid_until: values.until || null,
      notes: values.notes.trim() || null, is_active: values.active });
  }
  return (
    <Drawer open side="center" size="lg" onClose={() => !save.busy && onClose()} title={plan ? `Edit ${plan.name}` : "Add a plan"}
      description="The plan's share and limit replace the insurer's for its cards. New sales use a change at once; past claims keep theirs.">
      <form onSubmit={submit} noValidate className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={Object.values(shown)} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-2">
            <Field label="Insurer" required name="provider_id" error={shown.provider_id}>
              <Select value={values.provider} disabled={!!plan} onChange={(e) => set({ provider: e.target.value })}>
                <option value="">Select…</option>
                {(insurers.data ?? []).filter((p) => p.is_active || p.id === values.provider).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            </Field>
            <Field label="Plan name" required name="name" error={shown.name}><Input maxLength={150} value={values.name} onChange={(e) => set({ name: e.target.value })} placeholder="Standard" /></Field>
            <Field label="Short code" name="code" hint="Optional."><Input maxLength={50} value={values.code} onChange={(e) => set({ code: e.target.value })} /></Field>
            <Field label="Share the insurer pays (%)" required name="coverage_percent" error={shown.coverage_percent}
              hint={problems.coverage_percent ? undefined : `The patient pays ${percent(100 - Number(values.coverage))}.`}>
              <Input inputMode="decimal" value={values.coverage} onChange={(e) => set({ coverage: e.target.value })} /></Field>
            <MoneyField label="Most the insurer pays for one sale" currency={currency} hint="Optional. Empty: no limit." value={values.maximum} onChange={(maximum) => set({ maximum })} />
            <Field label="Valid from" name="valid_from"><Input type="date" value={values.from} onChange={(e) => set({ from: e.target.value })} /></Field>
            <Field label="Valid until" name="valid_until" error={shown.valid_until}><Input type="date" min={values.from || undefined} value={values.until} onChange={(e) => set({ until: e.target.value })} /></Field>
            <Field label="Notes" name="notes" className="sm:col-span-2"><Textarea rows={2} maxLength={2000} value={values.notes} onChange={(e) => set({ notes: e.target.value })} /></Field>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5 sm:col-span-2">
              <span><span className="block text-sm font-medium">Active</span><span className="block text-xs text-muted">A switched-off plan&apos;s cards can&apos;t be used at the till.</span></span>
              <Toggle checked={values.active} onChange={(active) => set({ active })} label="Active" />
            </div>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={plan ? "Save changes" : "Add plan"} />
      </form>
    </Drawer>
  );
}
