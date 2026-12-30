"use client";

import { useState } from "react";
import { ListChecks, Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormErrorSummary, MoneyField } from "@/components/ui/FormKit";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useCategories, useCreatePharmacyInsuranceRule, usePharmacyInsuranceRules, useUpdatePharmacyInsuranceRule } from "@/lib/api/hooks";
import type { ApiInsuranceRule } from "@/lib/api";
import { useAppConfig } from "@/lib/appConfig";
import { PlanPicker, ProductPicker } from "./Pickers";
import { useCan } from "@/lib/can";
import { useSubmit } from "@/lib/useSubmit";
import { DrawerFooter, InsuranceToolbar, activeParam, dateLabel, moneyLabel, percentLabel, type ActiveFilter, PageError, StatusBadge } from "./InsuranceShared";

type RuleForm = { plan_id: string; plan_label: string; target_label: string; scope: "all" | "product" | "category"; target_id: string; insurer_percent: string; maximum_insurer_amount: string; valid_from: string; valid_until: string; notes: string; is_active: boolean };
const emptyForm: RuleForm = { plan_id: "", plan_label: "", target_label: "", scope: "all", target_id: "", insurer_percent: "", maximum_insurer_amount: "", valid_from: "", valid_until: "", notes: "", is_active: true };

function fromRule(rule: ApiInsuranceRule): RuleForm {
  return { plan_id: rule.plan_id, plan_label: `${rule.plan_name} · ${rule.provider_name}`, target_label: rule.product_name ?? "", scope: rule.product_id ? "product" : rule.category_id ? "category" : "all", target_id: rule.product_id ?? rule.category_id ?? "", insurer_percent: String(rule.insurer_percent), maximum_insurer_amount: rule.maximum_insurer_amount == null ? "" : String(rule.maximum_insurer_amount), valid_from: rule.valid_from ?? "", valid_until: rule.valid_until ?? "", notes: rule.notes ?? "", is_active: rule.is_active };
}

export function CoverageRulesPage() {
  const can = useCan();
  const canAdd = can("pharmacy", "create");
  const canEdit = can("pharmacy", "update");
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [active, setActive] = useState<ActiveFilter>("all");
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<ApiInsuranceRule | null>(null);
  const [form, setForm] = useState<RuleForm>(emptyForm);
  const query = usePharmacyInsuranceRules(page, search, activeParam(active));
  const { currency } = useAppConfig();
  const categories = useCategories({ enabled: open });
  const create = useCreatePharmacyInsuranceRule();
  const update = useUpdatePharmacyInsuranceRule();
  const submit = useSubmit(
    async () => {
      if (!form.plan_id) throw new Error("Choose the insurance plan.");
      if (form.scope !== "all" && !form.target_id) throw new Error(`Choose the ${form.scope} this rule is for.`);
      const body = { plan_id: form.plan_id, product_id: form.scope === "product" ? form.target_id : null, category_id: form.scope === "category" ? form.target_id : null, insurer_percent: Number(form.insurer_percent), maximum_insurer_amount: form.maximum_insurer_amount ? Number(form.maximum_insurer_amount) : null, valid_from: form.valid_from || null, valid_until: form.valid_until || null, notes: form.notes || null, is_active: form.is_active };
      return editing ? update.mutateAsync({ id: editing.id, data: body }) : create.mutateAsync(body);
    },
    { success: editing ? "Coverage rule updated" : "Coverage rule added", onSuccess: () => { setOpen(false); setEditing(null); setForm(emptyForm); } },
  );
  const setField = <K extends keyof RuleForm>(key: K, value: RuleForm[K]) => setForm((current) => ({ ...current, [key]: value }));
  const openNew = () => { submit.reset(); setEditing(null); setForm(emptyForm); setOpen(true); };
  const openEdit = (rule: ApiInsuranceRule) => { submit.reset(); setEditing(rule); setForm(fromRule(rule)); setOpen(true); };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3"><div><h1 className="pesaa-page-title">Coverage rules</h1><p className="mt-0.5 text-sm text-muted">Override a plan&apos;s default percentage. The most specific rule wins: product, then category, then every product, then the plan.</p></div>{canAdd && <Button onClick={openNew}><Plus size={15} aria-hidden />Add coverage rule</Button>}</header>
      <InsuranceToolbar search={search} onSearch={(value) => { setSearch(value); setPage(1); }} active={active} onActiveChange={(value) => { setActive(value); setPage(1); }} action={<span className="hidden items-center gap-2 text-xs text-muted sm:flex"><ListChecks size={15} aria-hidden />{query.data?.total ?? 0} rules</span>} placeholder="Search plan or rule notes" />
      {query.isError && !query.data && <PageError error={query.error} fallback="Coverage rules could not be loaded." />}
      {!query.isError && (query.data?.items.length || query.isLoading) ? <section className="overflow-hidden rounded-xl border border-border bg-card"><TableScroll label="Insurance coverage rules"><table className="w-full min-w-[980px] text-left text-sm"><thead className="border-b border-border bg-surface text-xs font-semibold text-muted"><tr><th className="px-4 py-3">Plan</th><th className="px-4 py-3">Scope</th><th className="px-4 py-3 text-right">Insurer covers</th><th className="px-4 py-3">Validity</th><th className="px-4 py-3">Status</th>{canEdit && <th className="px-4 py-3 text-right">Action</th>}</tr></thead><tbody className="divide-y divide-border">{query.data?.items.map((rule) => <tr key={rule.id} className="hover:bg-surface"><td className="px-4 py-3"><p className="font-medium">{rule.plan_name}</p><p className="text-xs text-muted">{rule.provider_name}</p></td><td className="px-4 py-3"><p>{rule.scope}</p><p className="text-xs text-muted">{rule.product_name ?? rule.category_name ?? "Every product"}</p></td><td className="px-4 py-3 text-right font-semibold tabular-nums text-accent">{percentLabel(rule.insurer_percent)}{rule.maximum_insurer_amount != null && <span className="block text-xs font-normal text-muted">Up to {moneyLabel(rule.maximum_insurer_amount, currency)}</span>}</td><td className="px-4 py-3 text-muted">{rule.valid_from || rule.valid_until ? `${dateLabel(rule.valid_from)} – ${dateLabel(rule.valid_until)}` : "No date limit"}</td><td className="px-4 py-3"><StatusBadge active={rule.is_active} /></td>{canEdit && <td className="px-4 py-3 text-right"><Button size="sm" variant="outline" onClick={() => openEdit(rule)}>Edit</Button></td>}</tr>)}</tbody></table></TableScroll>{query.data && <Pagination page={query.data.page} pageSize={query.data.page_size} total={query.data.total} onPageChange={setPage} itemLabel="rules" />}</section> : <TableState loading={query.isLoading} error={query.isError ? query.error : undefined} onRetry={() => void query.refetch()} empty title="No coverage rules yet" hint="The plan default will apply until you add a product or category override." action={canAdd ? <Button size="sm" onClick={openNew}>Add coverage rule</Button> : undefined} filtered={!!search || active !== "all"} onClearFilters={() => { setSearch(""); setActive("all"); setPage(1); }} />}
      <Drawer open={open} onClose={() => setOpen(false)} title={editing ? "Edit coverage rule" : "Add coverage rule"} description="A product or category rule overrides the plan default. Leave scope as Every product for a plan-wide rule." size="lg" footer={<DrawerFooter formId="coverage-rule-form" onCancel={() => setOpen(false)} busy={submit.busy} submitLabel={editing ? "Save rule" : "Add rule"} />}>
        <form id="coverage-rule-form" className="space-y-4 p-5" onSubmit={(event) => { event.preventDefault(); void submit.submit(); }}>
          <FormErrorSummary error={submit.error} />
          <FieldErrors errors={submit.fieldErrors}><div className="grid gap-4 sm:grid-cols-2"><Field label="Insurance plan" name="plan_id" required><PlanPicker required value={form.plan_id} selectedLabel={form.plan_label} onPick={(id, label) => setForm((current) => ({ ...current, plan_id: id, plan_label: label }))} /></Field><Field label="Rule scope" name="scope" required><Select name="scope" value={form.scope} onChange={(event) => { const scope = event.target.value as RuleForm["scope"]; setForm((current) => ({ ...current, scope, target_id: "", target_label: "" })); }}><option value="all">Every product</option><option value="product">One product</option><option value="category">One category</option></Select></Field>{form.scope === "product" && <Field label="Product" name="product_id" required><ProductPicker required value={form.target_id} selectedLabel={form.target_label} onPick={(id, label) => setForm((current) => ({ ...current, target_id: id, target_label: label }))} /></Field>}{form.scope === "category" && <Field label="Category" name="category_id" required><Select name="category_id" value={form.target_id} onChange={(event) => setField("target_id", event.target.value)} required><option value="">Choose category</option>{categories.data?.items.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}</Select></Field>}<Field label="Insurer covers (%)" name="insurer_percent" required hint="Patient responsibility is the remainder"><Input name="insurer_percent" type="number" min="0" max="100" step="0.01" value={form.insurer_percent} onChange={(event) => setField("insurer_percent", event.target.value)} required /></Field><MoneyField label="Most the insurer pays per item line" currency={currency} hint="Optional. Leave empty for no limit." value={form.maximum_insurer_amount} onChange={(value) => setField("maximum_insurer_amount", value)} /><Field label="Valid from" name="valid_from"><Input name="valid_from" type="date" value={form.valid_from} onChange={(event) => setField("valid_from", event.target.value)} /></Field><Field label="Valid until" name="valid_until"><Input name="valid_until" type="date" value={form.valid_until} onChange={(event) => setField("valid_until", event.target.value)} /></Field><Field label="Status" name="is_active"><label className="flex h-10 items-center gap-2 rounded-lg border border-border px-3 text-sm"><Input type="checkbox" name="is_active" className="h-4 w-4" checked={form.is_active} onChange={(event) => setField("is_active", event.target.checked)} />Active rule</label></Field><Field label="Notes" name="notes" className="sm:col-span-2"><Textarea name="notes" rows={4} value={form.notes} onChange={(event) => setField("notes", event.target.value)} /></Field></div></FieldErrors>
        </form>
      </Drawer>
    </div>
  );
}
