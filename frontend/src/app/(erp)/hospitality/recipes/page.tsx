"use client";

import { useMemo, useState } from "react";
import { Coins, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { ProductSearch, type PickedProduct } from "@/components/hospitality/ProductSearch";
import { Badge, HospitalityHeader, money } from "@/components/hospitality/shared";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
import { StatCard } from "@/components/ui/StatCard";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import {
  WASTE_REASONS, addDays, dayRange, hospitalityApi, todayISO, useHospitalityRefresh, useRecipes, useWastage,
  type RecipeRow, type WasteReason,
} from "@/lib/api/hospitality";
import { useAuth } from "@/lib/auth";
import { fmtDateTime } from "@/lib/date";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

type Tab = "recipes" | "waste";

/** What each dish and drink costs to make against its price, the recipes behind dishes made to order, and what was wasted. */
export default function RecipesPage() {
  const [tab, setTab] = useState<Tab>("recipes");
  return (
    <>
      <HospitalityHeader title="Recipes & waste" description="What each dish costs to make against its price, and the stock lost to spills, mistakes and returns." />
      <div role="tablist" aria-label="Recipes and waste" className="mb-4 flex gap-1 overflow-x-auto border-b border-border">
        {([["recipes", "Recipes & margins"], ["waste", "Wastage"]] as const).map(([key, label]) => (
          <button key={key} role="tab" type="button" aria-selected={tab === key} onClick={() => setTab(key)}
            className={cn("-mb-px shrink-0 border-b-2 px-3 py-2 text-[13.5px] font-semibold", tab === key ? "border-[var(--primary)] text-[var(--primary)]" : "border-transparent text-muted hover:text-foreground")}>{label}</button>
        ))}
      </div>
      {tab === "recipes" ? <RecipesTab /> : <WasteTab />}
    </>
  );
}

function RecipesTab() {
  const recipes = useRecipes();
  const { hasPermission } = useAuth();
  const can = hasPermission("hospitality:approve");
  const [term, setTerm] = useState("");
  const [show, setShow] = useState<"all" | "made" | "bought" | "low">("all");
  const [editing, setEditing] = useState<RecipeRow | null>(null);
  const all = useMemo(() => recipes.data?.items ?? [], [recipes.data]);
  const rows = useMemo(() => all.filter((r) => (!term.trim() || r.name.toLowerCase().includes(term.trim().toLowerCase()))
    && (show === "all" || (show === "made" && r.made_to_order) || (show === "bought" && !r.made_to_order) || (show === "low" && r.margin_percent !== null && r.margin_percent < 60))), [all, term, show]);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] flex-1 sm:max-w-xs">
          <Search size={15} className="pointer-events-none absolute left-3 top-2.5 text-muted" aria-hidden />
          <Input className="pl-9" placeholder="Search the menu" aria-label="Search the menu" value={term} onChange={(e) => setTerm(e.target.value)} />
        </div>
        <Select aria-label="Show" value={show} onChange={(e) => setShow(e.target.value as typeof show)} className="w-auto">
          <option value="all">Everything</option><option value="made">Made to order (with a recipe)</option>
          <option value="bought">Sold as bought</option><option value="low">Margin under 60%</option>
        </Select>
      </div>
      <p className="text-[13px] text-muted">A dish with a recipe takes its ingredients from stock when its bill is paid. Drinks and other items sold as bought use their own stock and cost.</p>
      <TableState loading={recipes.isLoading} error={recipes.error} onRetry={() => void recipes.refetch()} empty={!recipes.isLoading && all.length === 0}
        filtered={all.length > 0 && rows.length === 0} onClearFilters={() => { setTerm(""); setShow("all"); }} title="No menu items yet" hint="Add dishes and drinks as products in Inventory." />
      {rows.length > 0 && (
        <TableWrap>
          <table>
            <thead><tr><th>Item</th><th className="text-right">Price</th><th className="text-right">Cost to make</th><th className="text-right">Margin</th><th>Recipe</th>{can && <th className="text-right"><span className="sr-only">Actions</span></th>}</tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.product_id}>
                <td className="font-semibold">{r.name}</td>
                <td className="text-right tabular-nums">{money(r.price)}</td>
                <td className="text-right tabular-nums">{money(r.cost)}</td>
                <td className="text-right tabular-nums">
                  <span className={cn(r.margin < 0 && "text-[var(--danger,#dc2626)]")}>{money(r.margin)}</span>
                  {r.margin_percent !== null && <span className="ml-1.5 text-[12px] text-muted">{r.margin_percent}%</span>}
                </td>
                <td>{r.made_to_order ? <Badge tone="success">{r.recipe.length} ingredient{r.recipe.length === 1 ? "" : "s"}</Badge> : <Badge tone="neutral">Sold as bought</Badge>}</td>
                {can && <td className="text-right"><Button variant="ghost" size="sm" onClick={() => setEditing(r)} aria-label={`${r.made_to_order ? "Edit" : "Add"} the recipe of ${r.name}`}>{r.made_to_order ? <Pencil aria-hidden /> : <Plus aria-hidden />}{r.made_to_order ? "Edit" : "Add recipe"}</Button></td>}
              </tr>
            ))}</tbody>
          </table>
        </TableWrap>
      )}
      {editing && <RecipeDialog row={editing} onClose={() => setEditing(null)} />}
    </div>
  );
}

interface Line { product_id: string; name: string; quantity: string; unit: string | null; unit_cost: number }

function RecipeDialog({ row, onClose }: { row: RecipeRow; onClose: () => void }) {
  const refresh = useHospitalityRefresh();
  const [lines, setLines] = useState<Line[]>(row.recipe.map((l) => ({ product_id: l.product_id, name: l.name, quantity: String(l.quantity), unit: l.unit, unit_cost: l.unit_cost })));
  const [instructions, setInstructions] = useState(row.instructions ?? "");
  const [tried, setTried] = useState(false);
  const save = useSubmit(() => hospitalityApi.saveRecipe(row.product_id, {
    lines: lines.map((l) => ({ product_id: l.product_id, quantity: Number(l.quantity) })), instructions: instructions.trim() || null,
  }), { success: `Recipe of ${row.name} saved.`, onSuccess: () => { refresh(); onClose(); } });
  const bad = (q: string) => !(Number(q) > 0);
  const problems = [
    lines.length === 0 ? "Add at least one ingredient." : null,
    lines.some((l) => bad(l.quantity)) ? "Each ingredient needs a quantity above zero." : null,
  ].filter((p): p is string => !!p);
  const cost = lines.reduce((sum, l) => sum + (Number(l.quantity) || 0) * l.unit_cost, 0);
  const add = (p: PickedProduct) => setLines((ls) => [...ls, { product_id: p.id, name: p.name, quantity: "1", unit: p.unit, unit_cost: p.cost }]);
  return (
    <Drawer open side="center" size="lg" onClose={() => !save.busy && onClose()} title={`Recipe: ${row.name}`}
      description="What one portion takes. Saving makes a new version; the dish then takes these ingredients from stock whenever its bill is paid.">
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!problems.length) void save.submit(); }}>
        <FormErrorSummary errors={tried ? problems : []} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="space-y-4">
            <ProductSearch label="Add an ingredient" onPick={add} exclude={[row.product_id, ...lines.map((l) => l.product_id)]} autoFocus={!lines.length} />
            {lines.length > 0 ? (
              <ul className="divide-y divide-border rounded-lg border border-border">
                {lines.map((l, i) => (
                  <li key={l.product_id} className="flex flex-wrap items-center gap-3 px-3 py-2">
                    <span className="min-w-0 flex-1 truncate text-[13.5px] font-medium">{l.name}</span>
                    <label className="flex items-center gap-1.5 text-[13px] text-muted">
                      <span className="sr-only">Quantity of {l.name}</span>
                      <Input inputMode="decimal" className={cn("w-24 text-right", tried && bad(l.quantity) && "border-[var(--danger,#dc2626)]")} value={l.quantity}
                        aria-invalid={tried && bad(l.quantity)} onChange={(e) => setLines((ls) => ls.map((x, j) => (j === i ? { ...x, quantity: e.target.value } : x)))} />
                      {l.unit ?? "units"}
                    </label>
                    <span className="w-24 text-right text-[13px] tabular-nums text-muted">{money((Number(l.quantity) || 0) * l.unit_cost)}</span>
                    <Button type="button" variant="ghost" size="sm" aria-label={`Remove ${l.name}`} onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}><Trash2 aria-hidden /></Button>
                  </li>
                ))}
              </ul>
            ) : <p className="rounded-lg border border-dashed border-border px-4 py-5 text-center text-[13px] text-muted">Search above to add the first ingredient, e.g. chicken 0.15 kg.</p>}
            <div className="grid gap-3 rounded-lg bg-surface px-4 py-3 sm:grid-cols-3">
              <div><p className="text-[12px] text-muted">Cost to make</p><p className="text-lg font-extrabold tracking-tight">{money(cost)}</p></div>
              <div><p className="text-[12px] text-muted">Price</p><p className="text-lg font-extrabold tracking-tight">{money(row.price)}</p></div>
              <div><p className="text-[12px] text-muted">Margin</p><p className="text-lg font-extrabold tracking-tight">{money(row.price - cost)}{row.price > 0 && <span className="ml-1.5 text-[12px] font-medium text-muted">{Math.round(((row.price - cost) / row.price) * 1000) / 10}%</span>}</p></div>
            </div>
            <Field label="How to make it" name="instructions" hint="Optional: steps, plating, cooking time.">
              <Textarea rows={3} maxLength={5000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
            </Field>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel="Save recipe" />
      </form>
    </Drawer>
  );
}

function WasteTab() {
  const [days, setDays] = useState(7);
  const period = dayRange(addDays(todayISO(), -(days - 1)), days);
  const waste = useWastage(period);
  const [adding, setAdding] = useState(false);
  const rows = waste.data?.items ?? [];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => setAdding(true)}><Plus aria-hidden />Record waste</Button>
        <Select aria-label="Period" value={String(days)} onChange={(e) => setDays(Number(e.target.value))} className="w-auto">
          <option value="1">Today</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option>
        </Select>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <StatCard label="Value wasted" value={money(waste.data?.total_value ?? 0)} icon={Coins} tone={(waste.data?.total_value ?? 0) > 0 ? "warning" : "default"} loading={waste.isLoading} hint="At cost, posted only" />
        <StatCard label="Records" value={rows.length} icon={Trash2} loading={waste.isLoading} />
      </div>
      <TableState loading={waste.isLoading} error={waste.error} onRetry={() => void waste.refetch()} empty={!waste.isLoading && rows.length === 0}
        title="No waste recorded" hint="Record spills, burnt dishes and food sent back so stock stays right." />
      {rows.length > 0 && (
        <TableWrap>
          <table>
            <thead><tr><th>When</th><th>Item</th><th className="text-right">Quantity</th><th>Why</th><th className="text-right">Value</th><th>Status</th><th>By</th></tr></thead>
            <tbody>{rows.map((w) => (
              <tr key={w.id}>
                <td className="whitespace-nowrap text-[13px]">{fmtDateTime(w.created_at)}</td>
                <td><span className="font-semibold">{w.product}</span>{w.note && <span className="block text-[12px] text-muted">{w.note}</span>}</td>
                <td className="text-right tabular-nums">{w.package_quantity ?? w.quantity}{w.unit ? ` ${w.unit}` : ""}</td>
                <td>{w.reason_label}</td>
                <td className="text-right tabular-nums">{w.value !== null ? money(w.value) : "—"}</td>
                <td>{w.status === "posted" ? <Badge tone="success">Recorded</Badge> : w.status === "pending" ? <Badge tone="warning">Awaiting approval</Badge> : <Badge tone="neutral">{w.status}</Badge>}</td>
                <td className="text-[13px] text-muted">{w.by ?? "—"}</td>
              </tr>
            ))}</tbody>
          </table>
        </TableWrap>
      )}
      {adding && <WasteDialog onClose={() => setAdding(false)} />}
    </div>
  );
}

function WasteDialog({ onClose, preset }: { onClose: () => void; preset?: PickedProduct }) {
  const refresh = useHospitalityRefresh();
  const [item, setItem] = useState<PickedProduct | null>(preset ?? null);
  const [v, setV] = useState({ quantity: "1", reason: "spillage" as WasteReason, note: "" });
  const [tried, setTried] = useState(false);
  const save = useSubmit(() => hospitalityApi.addWaste({ product_id: item!.id, quantity: Number(v.quantity), reason: v.reason, note: v.note.trim() || null }), {
    success: (r) => (r.adjustments.some((a) => a.status === "pending") ? "Waste sent to a manager for approval." : "Waste recorded."),
    onSuccess: () => { refresh(); onClose(); },
  });
  const problems = { item: !item ? "Choose what was wasted." : null, quantity: !(Number(v.quantity) > 0) ? "Enter a quantity above zero." : null };
  const list = tried ? Object.values(problems).filter((p): p is string => !!p) : [];
  return (
    <Drawer open side="center" size="md" onClose={() => !save.busy && onClose()} title="Record waste"
      description="Takes it out of stock as a stock adjustment. A dish made to order takes its recipe's ingredients.">
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!Object.values(problems).some(Boolean)) void save.submit(); }}>
        <FormErrorSummary errors={list} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-2">
            <Field label="What was wasted" name="product_id" required error={tried ? problems.item : null} className="sm:col-span-2">
              {item ? (
                <div className="flex items-center justify-between rounded-lg border border-border px-3 py-2">
                  <span className="text-[13.5px] font-semibold">{item.name}</span>
                  <Button type="button" variant="ghost" size="sm" onClick={() => setItem(null)}>Change</Button>
                </div>
              ) : <ProductSearch onPick={setItem} autoFocus />}
            </Field>
            <Field label={`Quantity${item?.unit ? ` (${item.unit})` : ""}`} name="quantity" required error={tried ? problems.quantity : null}>
              <Input inputMode="decimal" value={v.quantity} onChange={(e) => setV({ ...v, quantity: e.target.value })} />
            </Field>
            <Field label="Why" name="reason" required>
              <Select value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value as WasteReason })}>{WASTE_REASONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}</Select>
            </Field>
            <Field label="Note" name="note" className="sm:col-span-2" hint="Optional, e.g. which table or who.">
              <Input maxLength={300} value={v.note} onChange={(e) => setV({ ...v, note: e.target.value })} />
            </Field>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel="Record waste" />
      </form>
    </Drawer>
  );
}
