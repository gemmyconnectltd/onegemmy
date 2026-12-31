"use client";

import { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { Badge, InsuranceHeader, SetupFilter, activeParam, money, percent, validity, type ActiveFilter } from "@/components/insurance/shared";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary, MoneyField } from "@/components/ui/FormKit";
import { Pagination } from "@/components/ui/Pagination";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { Toggle } from "@/components/ui/Toggle";
import { useAppConfig } from "@/lib/appConfig";
import { useAuth } from "@/lib/auth";
import { useCategories, useProducts } from "@/lib/api/hooks";
import { insuranceApi, useInsuranceRefresh, useInsurers, usePlans, useRules, type Rule, type RuleInput } from "@/lib/api/insurance";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { useSubmit } from "@/lib/useSubmit";

const target = (r: Rule) => r.product_name ?? r.category_name ?? "Every product";

/** Exceptions to the default share: a product, a category or everything, for one plan or every card of the insurer. */
export default function RulesPage() {
  const { hasPermission } = useAuth();
  const canManage = hasPermission("insurance:approve");
  const [q, setQ] = useState("");
  const [provider, setProvider] = useState("");
  const [active, setActive] = useState<ActiveFilter>("all");
  const [page, setPage] = useState(1);
  const list = useRules({ q: useDebouncedValue(q.trim()) || undefined, provider_id: provider || undefined, active: activeParam(active) }, page);
  const [editing, setEditing] = useState<Rule | "new" | null>(null);
  const rows = list.data?.items ?? [];
  const add = canManage ? <Button onClick={() => setEditing("new")}><Plus aria-hidden />Add a rule</Button> : undefined;
  return (
    <>
      <InsuranceHeader title="Coverage rules" description="Exceptions to an insurer&apos;s or plan&apos;s share. The closest rule wins: product, then category, then everything.">{add}</InsuranceHeader>
      <SetupFilter q={q} onQ={(v) => { setQ(v); setPage(1); }} placeholder="Insurer, plan, product or category" provider={provider} onProvider={(v) => { setProvider(v); setPage(1); }} active={active} onActive={(v) => { setActive(v); setPage(1); }} />
      <TableState loading={list.isLoading} error={list.error} onRetry={() => void list.refetch()} empty={!list.isLoading && rows.length === 0}
        filtered={!!(q || provider || active !== "all")} onClearFilters={() => { setQ(""); setProvider(""); setActive("all"); setPage(1); }} title="No coverage rules yet" hint="Without rules the share on the card, its plan or its insurer applies to every item." />
      {rows.length > 0 && (
        <TableWrap>
          <table>
            <thead><tr className="text-left"><th>Applies to</th><th>Insurer</th><th className="text-right">Insurer pays</th><th>Valid</th><th>Status</th>{canManage && <th className="text-right"><span className="sr-only">Actions</span></th>}</tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><span className="font-medium">{target(r)}</span>{(r.product_id || r.category_id) && <span className="block text-xs text-muted">{r.product_id ? "Product" : "Category"}</span>}</td>
                  <td>{r.provider_name}<span className="block text-xs text-muted">{r.plan_name ?? "Every card"}</span></td>
                  <td className="text-right tabular-nums">{percent(r.coverage_percent)}{r.maximum_amount != null && <span className="block text-xs text-muted">Up to {money(r.maximum_amount)} an item line</span>}</td>
                  <td>{validity(r.valid_from, r.valid_until)}</td>
                  <td>{r.is_active ? <Badge tone="success">Active</Badge> : <Badge tone="neutral">Switched off</Badge>}</td>
                  {canManage && <td className="text-right"><Button size="sm" variant="ghost" aria-label={`Edit the rule for ${target(r)}`} onClick={() => setEditing(r)}><Pencil size={14} aria-hidden /></Button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}
      {list.data && <Pagination className="mt-3" page={page} pageSize={list.data.page_size} total={list.data.total} onPageChange={setPage} itemLabel="rules" />}
      {editing && <RuleForm rule={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

type Scope = "all" | "product" | "category";

function RuleForm({ rule, onClose }: { rule: Rule | null; onClose: () => void }) {
  const refresh = useInsuranceRefresh();
  const insurers = useInsurers();
  const categories = useCategories();
  const { currency } = useAppConfig();
  const [search, setSearch] = useState("");
  const products = useProducts(1, 20, useDebouncedValue(search) || undefined, true);
  const [values, setValues] = useState({
    provider: rule?.provider_id ?? "", plan: rule?.plan_id ?? "", scope: (rule?.product_id ? "product" : rule?.category_id ? "category" : "all") as Scope,
    product: rule?.product_id ?? "", productName: rule?.product_name ?? "", category: rule?.category_id ?? "",
    coverage: rule ? String(rule.coverage_percent) : "", maximum: rule?.maximum_amount != null ? String(rule.maximum_amount) : "",
    from: rule?.valid_from ?? "", until: rule?.valid_until ?? "", notes: rule?.notes ?? "", active: rule?.is_active ?? true,
  });
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof values>) => setValues((v) => ({ ...v, ...patch }));
  const problems: Record<string, string> = {};
  const plans = usePlans({ provider_id: values.provider || undefined }, 1, 200, !!values.provider);
  const options = (plans.data?.items ?? []).filter((p) => p.provider_id === values.provider && (p.is_active || p.id === values.plan));
  if (!values.provider) problems.provider_id = "Select the insurer.";
  if (values.scope === "product" && !values.product) problems.product_id = "Select the product.";
  if (values.scope === "category" && !values.category) problems.category_id = "Select the category.";
  const save = useSubmit((body: RuleInput) => (rule ? insuranceApi.updateRule(rule.id, body) : insuranceApi.addRule(body)), {
    success: rule ? "Coverage rule updated." : "Coverage rule added.",
    onSuccess: () => { void refresh(); onClose(); },
  });
  if (!values.coverage.trim() || !(Number(values.coverage) >= 0 && Number(values.coverage) <= 100)) problems.coverage_percent = "Enter a share between 0 and 100%.";
  if (values.from && values.until && values.until < values.from) problems.valid_until = "The end date must be on or after the start date.";
  const shown = tried ? problems : {} as typeof problems;
  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTried(true);
    if (Object.keys(problems).length) return;
    void save.submit({ provider_id: values.provider, plan_id: values.plan || null, product_id: values.scope === "product" ? values.product : null, category_id: values.scope === "category" ? values.category : null,
      coverage_percent: Number(values.coverage), maximum_amount: values.maximum.trim() ? Number(values.maximum) : null, valid_from: values.from || null, valid_until: values.until || null,
      notes: values.notes.trim() || null, is_active: values.active });
  }
  return (
    <Drawer open side="center" size="lg" onClose={() => !save.busy && onClose()} title={rule ? "Edit coverage rule" : "Add a coverage rule"}
      description="For these items the rule replaces the share of the card, plan or insurer.">
      <form onSubmit={submit} noValidate className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={Object.values(shown)} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-2">
            <Field label="Insurer" required name="provider_id" error={shown.provider_id}>
              <Select value={values.provider} onChange={(e) => set({ provider: e.target.value, plan: "" })}>
                <option value="">Select…</option>
                {(insurers.data ?? []).filter((p) => p.is_active || p.id === values.provider).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            </Field>
            <Field label="Cards" name="plan_id">
              <Select value={values.plan} disabled={!values.provider} onChange={(e) => set({ plan: e.target.value })}>
                <option value="">Every card of this insurer</option>
                {options.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            </Field>
            <Field label="Applies to" required>
              <Select value={values.scope} onChange={(e) => set({ scope: e.target.value as Scope })}>
                <option value="all">Every product</option><option value="product">One product</option><option value="category">One category</option>
              </Select>
            </Field>
            {values.scope === "product" && (
              <Field label="Product" required name="product_id" error={shown.product_id}>
                <SearchSelect label="Product" value={values.product} selectedLabel={values.productName} query={search} onQueryChange={setSearch}
                  items={(products.data?.items ?? []).map((p) => ({ id: p.id, label: p.name, hint: p.sku ?? undefined }))} loading={products.isFetching}
                  error={products.isError ? products.error : undefined} onRetry={() => void products.refetch()}
                  onSelect={(id) => set({ product: id, productName: products.data?.items.find((p) => p.id === id)?.name ?? "" })} placeholder="Search by name or SKU" emptyText="No products match" />
              </Field>
            )}
            {values.scope === "category" && (
              <Field label="Category" required name="category_id" error={shown.category_id}>
                <Select value={values.category} onChange={(e) => set({ category: e.target.value })}>
                  <option value="">Select…</option>
                  {categories.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </Select>
              </Field>
            )}
            <Field label="Share the insurer pays (%)" required name="coverage_percent" error={shown.coverage_percent}
              hint={problems.coverage_percent ? undefined : `The patient pays ${percent(100 - Number(values.coverage))}.`}>
              <Input inputMode="decimal" value={values.coverage} onChange={(e) => set({ coverage: e.target.value })} /></Field>
            <MoneyField label="Most the insurer pays for one item line" currency={currency} hint="Optional. Empty: no limit." value={values.maximum} onChange={(maximum) => set({ maximum })} />
            <Field label="Valid from" name="valid_from"><Input type="date" value={values.from} onChange={(e) => set({ from: e.target.value })} /></Field>
            <Field label="Valid until" name="valid_until" error={shown.valid_until}><Input type="date" min={values.from || undefined} value={values.until} onChange={(e) => set({ until: e.target.value })} /></Field>
            <Field label="Notes" name="notes" className="sm:col-span-2"><Textarea rows={2} maxLength={2000} value={values.notes} onChange={(e) => set({ notes: e.target.value })} /></Field>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5 sm:col-span-2">
              <span><span className="block text-sm font-medium">Active</span><span className="block text-xs text-muted">A switched-off rule is ignored at the till.</span></span>
              <Toggle checked={values.active} onChange={(active) => set({ active })} label="Active" />
            </div>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={rule ? "Save changes" : "Add rule"} />
      </form>
    </Drawer>
  );
}
