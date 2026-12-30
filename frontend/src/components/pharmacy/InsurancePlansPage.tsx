"use client";

import { useState } from "react";
import { Plus, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Textarea } from "@/components/ui/Form";
import { FormErrorSummary, MoneyField } from "@/components/ui/FormKit";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useCreatePharmacyInsurancePlan, usePharmacyInsurancePlans, useUpdatePharmacyInsurancePlan } from "@/lib/api/hooks";
import type { ApiInsurancePlan } from "@/lib/api";
import { useAppConfig } from "@/lib/appConfig";
import { ProviderPicker } from "./Pickers";
import { useCan } from "@/lib/can";
import { useSubmit } from "@/lib/useSubmit";
import { DrawerFooter, InsuranceToolbar, activeParam, dateLabel, moneyLabel, percentLabel, type ActiveFilter, PageError, StatusBadge } from "./InsuranceShared";

type PlanForm = { provider_id: string; provider_label: string; name: string; code: string; default_insurer_percent: string; maximum_insurer_amount: string; valid_from: string; valid_until: string; notes: string; is_active: boolean };
const emptyForm: PlanForm = { provider_id: "", provider_label: "", name: "", code: "", default_insurer_percent: "", maximum_insurer_amount: "", valid_from: "", valid_until: "", notes: "", is_active: true };

function fromPlan(plan: ApiInsurancePlan): PlanForm {
  return { provider_id: plan.provider_id, provider_label: plan.provider_name, name: plan.name, code: plan.code, default_insurer_percent: String(plan.default_insurer_percent), maximum_insurer_amount: plan.maximum_insurer_amount == null ? "" : String(plan.maximum_insurer_amount), valid_from: plan.valid_from ?? "", valid_until: plan.valid_until ?? "", notes: plan.notes ?? "", is_active: plan.is_active };
}

export function InsurancePlansPage() {
  const can = useCan();
  const canAdd = can("pharmacy", "create");
  const canEdit = can("pharmacy", "update");
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [active, setActive] = useState<ActiveFilter>("all");
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<ApiInsurancePlan | null>(null);
  const [form, setForm] = useState<PlanForm>(emptyForm);
  const query = usePharmacyInsurancePlans(page, search, activeParam(active));
  const { currency } = useAppConfig();
  const create = useCreatePharmacyInsurancePlan();
  const update = useUpdatePharmacyInsurancePlan();
  const submit = useSubmit(
    async () => {
      if (!form.provider_id) throw new Error("Choose the insurance provider.");
      const body = { provider_id: form.provider_id, name: form.name, code: form.code, default_insurer_percent: Number(form.default_insurer_percent), maximum_insurer_amount: form.maximum_insurer_amount ? Number(form.maximum_insurer_amount) : null, valid_from: form.valid_from || null, valid_until: form.valid_until || null, notes: form.notes || null, is_active: form.is_active };
      return editing ? update.mutateAsync({ id: editing.id, data: body }) : create.mutateAsync(body);
    },
    { success: editing ? "Plan updated" : "Plan added", onSuccess: () => { setOpen(false); setEditing(null); setForm(emptyForm); } },
  );
  const setField = <K extends keyof PlanForm>(key: K, value: PlanForm[K]) => setForm((current) => ({ ...current, [key]: value }));
  const openNew = () => { submit.reset(); setEditing(null); setForm(emptyForm); setOpen(true); };
  const openEdit = (plan: ApiInsurancePlan) => { submit.reset(); setEditing(plan); setForm(fromPlan(plan)); setOpen(true); };
  const insurerPercent = Number(form.default_insurer_percent);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3"><div><h1 className="pesaa-page-title">Insurance plans</h1><p className="mt-0.5 text-sm text-muted">Set the default insurer share and validity for each plan.</p></div>{canAdd && <Button onClick={openNew}><Plus size={15} aria-hidden />Add plan</Button>}</header>
      <InsuranceToolbar search={search} onSearch={(value) => { setSearch(value); setPage(1); }} active={active} onActiveChange={(value) => { setActive(value); setPage(1); }} action={<span className="hidden items-center gap-2 text-xs text-muted sm:flex"><ShieldCheck size={15} aria-hidden />{query.data?.total ?? 0} plans</span>} placeholder="Search plan, provider or code" />
      {query.isError && !query.data && <PageError error={query.error} fallback="Insurance plans could not be loaded." />}
      {!query.isError && (query.data?.items.length || query.isLoading) ? <section className="overflow-hidden rounded-xl border border-border bg-card"><TableScroll label="Insurance plans"><table className="w-full min-w-[900px] text-left text-sm"><thead className="border-b border-border bg-surface text-xs font-semibold text-muted"><tr><th className="px-4 py-3">Plan</th><th className="px-4 py-3">Provider</th><th className="px-4 py-3 text-right">Insurer covers</th><th className="px-4 py-3 text-right">Members</th><th className="px-4 py-3">Validity</th><th className="px-4 py-3">Status</th>{canEdit && <th className="px-4 py-3 text-right">Action</th>}</tr></thead><tbody className="divide-y divide-border">{query.data?.items.map((plan) => <tr key={plan.id} className="hover:bg-surface"><td className="px-4 py-3"><p className="font-medium">{plan.name}</p><p className="font-mono text-xs text-muted">{plan.code}</p></td><td className="px-4 py-3 text-muted">{plan.provider_name}</td><td className="px-4 py-3 text-right font-semibold tabular-nums text-accent">{percentLabel(plan.default_insurer_percent)}<span className="block text-xs font-normal text-muted">Patient pays {percentLabel(100 - Number(plan.default_insurer_percent))}</span>{plan.maximum_insurer_amount != null && <span className="block text-xs font-normal text-muted">Up to {moneyLabel(plan.maximum_insurer_amount, currency)} per sale</span>}</td><td className="px-4 py-3 text-right tabular-nums">{plan.member_count}</td><td className="px-4 py-3 text-muted">{plan.valid_from || plan.valid_until ? `${dateLabel(plan.valid_from)} – ${dateLabel(plan.valid_until)}` : "No date limit"}</td><td className="px-4 py-3"><StatusBadge active={plan.is_active} /></td>{canEdit && <td className="px-4 py-3 text-right"><Button size="sm" variant="outline" onClick={() => openEdit(plan)}>Edit</Button></td>}</tr>)}</tbody></table></TableScroll>{query.data && <Pagination page={query.data.page} pageSize={query.data.page_size} total={query.data.total} onPageChange={setPage} itemLabel="plans" />}</section> : <TableState loading={query.isLoading} error={query.isError ? query.error : undefined} onRetry={() => void query.refetch()} empty title="No insurance plans yet" hint="Add a provider first, then create its first plan." action={canAdd ? <Button size="sm" onClick={openNew}>Add plan</Button> : undefined} filtered={!!search || active !== "all"} onClearFilters={() => { setSearch(""); setActive("all"); setPage(1); }} />}
      <Drawer open={open} onClose={() => setOpen(false)} title={editing ? "Edit insurance plan" : "Add insurance plan"} description="The insurer percentage is the default share covered under this plan." size="lg" footer={<DrawerFooter formId="insurance-plan-form" onCancel={() => setOpen(false)} busy={submit.busy} submitLabel={editing ? "Save plan" : "Add plan"} />}>
        <form id="insurance-plan-form" className="space-y-4 p-5" onSubmit={(event) => { event.preventDefault(); void submit.submit(); }}>
          <FormErrorSummary error={submit.error} />
          <FieldErrors errors={submit.fieldErrors}><div className="grid gap-4 sm:grid-cols-2"><Field label="Provider" name="provider_id" required><ProviderPicker required value={form.provider_id} selectedLabel={form.provider_label} onPick={(id, label) => setForm((current) => ({ ...current, provider_id: id, provider_label: label }))} /></Field><Field label="Plan name" name="name" required><Input name="name" value={form.name} onChange={(event) => setField("name", event.target.value)} required /></Field><Field label="Plan code" name="code" required><Input name="code" value={form.code} onChange={(event) => setField("code", event.target.value)} required /></Field><Field label="Insurer covers (%)" name="default_insurer_percent" required hint={Number.isFinite(insurerPercent) ? `Patient pays ${Math.max(0, 100 - insurerPercent)}% by default` : "Enter a value between 0 and 100"}><Input name="default_insurer_percent" type="number" min="0" max="100" step="0.01" inputMode="decimal" value={form.default_insurer_percent} onChange={(event) => setField("default_insurer_percent", event.target.value)} required /></Field><MoneyField label="Most the insurer pays per sale" currency={currency} hint="Optional. Leave empty for no limit." value={form.maximum_insurer_amount} onChange={(value) => setField("maximum_insurer_amount", value)} /><Field label="Status" name="is_active"><label className="flex h-10 items-center gap-2 rounded-lg border border-border px-3 text-sm"><Input type="checkbox" name="is_active" className="h-4 w-4" checked={form.is_active} onChange={(event) => setField("is_active", event.target.checked)} />Available for new patient coverages</label></Field><Field label="Valid from" name="valid_from"><Input name="valid_from" type="date" value={form.valid_from} onChange={(event) => setField("valid_from", event.target.value)} /></Field><Field label="Valid until" name="valid_until"><Input name="valid_until" type="date" value={form.valid_until} onChange={(event) => setField("valid_until", event.target.value)} /></Field><Field label="Notes" name="notes" className="sm:col-span-2"><Textarea name="notes" rows={4} value={form.notes} onChange={(event) => setField("notes", event.target.value)} /></Field></div></FieldErrors>
        </form>
      </Drawer>
    </div>
  );
}
