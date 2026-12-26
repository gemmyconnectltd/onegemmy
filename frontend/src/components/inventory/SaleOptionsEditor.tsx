"use client";
import { apiErrorMessage } from "@/lib/api/errors";
import { useState } from "react";
import { Archive, Pencil, Plus, RotateCcw, Trash2, X } from "lucide-react";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { toast } from "@/lib/feedback";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Form";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import { useAppConfig } from "@/lib/appConfig";
import { fmtMoney } from "@/lib/config";
import { useMfgTerms } from "@/lib/manufacturing/terms";
import { useProducts } from "@/lib/api/hooks";
import { type SaleOption, type SaleOptionKind, useProductSaleOptions, useSaleOptionMutation } from "@/lib/api/saleOptions";

type Line = { material_id: string; name: string; quantity: string };
type Draft = { name: string; kind: SaleOptionKind; price: string; materials: Line[] };
const EMPTY: Draft = { name: "", kind: "refill", price: "", materials: [] };
const errorText = (e: unknown) => apiErrorMessage(e, "Something went wrong");

/** One material line: a searchable stock item and how many go with each unit sold (taken from the sale's stock). */
function MaterialPicker({ line, index, onChange, onRemove }: { line: Line; index: number; onChange: (l: Line) => void; onRemove: () => void }) {
  const [query, setQuery] = useState("");
  const products = useProducts(1, 20, query.trim() || undefined, true);
  const items = (products.data?.items ?? []).filter((p) => !p.has_variants && p.item_type !== "service" && p.item_type !== "returnable_asset");
  return (
    <div className="grid items-end gap-2 sm:grid-cols-[1fr_8rem_auto]">
      <SearchSelect label={`Material ${index + 1}`} required value={line.material_id} selectedLabel={line.name} query={query} onQueryChange={setQuery}
        loading={products.isLoading} error={products.error} onRetry={() => void products.refetch()} placeholder="Water, cap, seal, label…"
        items={items.map((p) => ({ id: p.id, label: p.name, hint: [p.sku, p.item_type?.replace("_", " "), `${p.stock.toLocaleString()} in stock`].filter(Boolean).join(" · ") }))}
        onSelect={(id) => { const p = items.find((x) => x.id === id); if (p) onChange({ ...line, material_id: p.id, name: p.name }); }} />
      <Field label="Per unit sold" required>
        <Input type="number" inputMode="decimal" min={0} step="any" value={line.quantity} onChange={(e) => onChange({ ...line, quantity: e.target.value })} />
      </Field>
      <Button variant="ghost" size="sm" className="mb-1" aria-label={`Remove material ${index + 1}`} onClick={onRemove}><X size={14} aria-hidden /></Button>
    </div>
  );
}

/**
 * Manufacturing Sales Configurations: one manufactured product sold several ways (a Refill when the customer brings the container, or with a
 * New container), each with its own price and the packaging taken from stock with every unit sold. The product's stock, cost and tax stay one.
 * Changes apply to sales from now on; past sales keep what they were sold with.
 */
export function SaleOptionsEditor({ productId }: { productId: string }) {
  const containerWord = useMfgTerms().lower("container");
  const { currencySymbol } = useAppConfig();
  const { hasPermission, user } = useAuth();
  const role = (user?.role ?? "").toLowerCase();
  const isAdmin = !!user?.isSuperuser || role === "owner" || role === "admin" || role === "owner/ceo";
  const canEdit = isAdmin || hasPermission("items:update") || hasPermission("bom:update");
  const canDelete = !!user && (user.isSuperuser || ["owner", "admin"].includes(role));
  const { confirm, dialog } = useConfirmDialog();
  const q = useProductSaleOptions(productId);
  const save = useSaleOptionMutation();
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [problem, setProblem] = useState<string | null>(null);
  const money = (n: number) => fmtMoney(n, currencySymbol);
  const data = q.data;

  const open = (o?: SaleOption) => {
    setProblem(null);
    setEditing(o ? o.id : "new");
    setDraft(o ? { name: o.name, kind: o.kind, price: String(o.price), materials: o.materials.filter((m) => !m.comes_back).map((m) => ({ material_id: m.material_id, name: m.name, quantity: String(m.quantity) })) } : EMPTY);
  };
  const setLine = (i: number, l: Line) => setDraft((d) => ({ ...d, materials: d.materials.map((x, j) => (j === i ? l : x)) }));
  const submit = async () => {
    setProblem(null);
    if (!draft.name.trim()) return setProblem("Name the option, for example 20 L Refill.");
    if (draft.price.trim() === "" || !(Number(draft.price) >= 0)) return setProblem("Give the option its selling price.");
    if (draft.materials.some((m) => !m.material_id || !(Number(m.quantity) > 0))) return setProblem("Choose each material and how many go with each unit sold.");
    try {
      await save.mutateAsync({ productId, id: editing === "new" ? undefined : editing ?? undefined, data: {
        name: draft.name.trim(), kind: draft.kind, price: Number(draft.price), materials: draft.materials.map((m) => ({ material_id: m.material_id, quantity: Number(m.quantity) })) } });
      setEditing(null);
    } catch (e) { setProblem(errorText(e)); }
  };
  const toggle = async (o: SaleOption) => {
    setProblem(null);
    try { await save.mutateAsync({ productId, id: o.id, data: { is_active: !o.is_active } }); } catch (e) { setProblem(errorText(e)); }
  };
  const remove = (o: SaleOption) => confirm({
    title: `Delete ${o.name}?`,
    message: "If it was ever sold it is archived instead (switched off; its past sales keep it). Otherwise it is removed. The product and its stock are not affected.",
    confirmLabel: "Delete option", danger: true,
    onConfirm: async () => {
      setProblem(null);
      try {
        const done = await save.mutateAsync({ productId, id: o.id, remove: true });
        toast(done?.outcome === "archived" ? `${o.name} archived: it is on past sales` : `${o.name} deleted`, "success");
      } catch (e) { setProblem(errorText(e)); }
    },
  });

  if (q.isLoading || q.error || !data) return <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={!data} title="Product not found" />;
  return (
    <div className="space-y-4">
      {dialog}
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-lg border border-border bg-surface px-3 py-2">
          <p className="text-xs text-muted">{data.product_name}: cost of one unit</p>
          <p className="font-semibold tabular-nums">{money(data.cost.unit_cost)} {data.cost.estimated && <span className="pesaa-badge pesaa-badge-warning ml-1">Blended</span>}</p>
          <p className="text-xs text-muted">{data.cost.note}</p>
        </div>
        <div className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-muted">
          <p className="font-medium text-foreground">How it sells</p>
          <p><strong>Refill</strong> and <strong>Exchange</strong> sell only what goes into the {containerWord}: list the water, chlorine, cap, seal
            and label. {data.product_name} itself never leaves stock, so they cost only those materials. In an Exchange the customer&apos;s empty
            {" "}{containerWord} waits in Containers › Awaiting inspection.</p>
          <p className="mt-1"><strong>New</strong> takes one {data.product_name} from stock (at the cost on the left), plus any materials listed.</p>
        </div>
      </div>
      {problem && <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/5 px-3 py-2 text-sm text-red-700">{problem}</p>}

      {data.items.length === 0 && editing === null ? (
        <div className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-sm text-muted">
          <p>Sold one way, at its own price. Add options to sell it as a Refill and with a New container.</p>
          {canEdit && <Button className="mt-3" size="sm" onClick={() => open()}><Plus size={14} aria-hidden /> Add a sale option</Button>}
        </div>
      ) : (
        <div className="rounded-lg border border-border">
          <TableScroll mobileLayout="cards" label="Sale options">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="text-xs text-muted"><tr>
                <th className="px-3 py-2 font-medium">Option</th><th className="px-3 py-2 font-medium">Materials per unit</th>
                <th className="px-3 py-2 text-right font-medium">Price</th><th className="px-3 py-2 text-right font-medium">Cost</th>
                <th className="px-3 py-2 text-right font-medium">Margin</th><th className="px-3 py-2" />
              </tr></thead>
              <tbody className="divide-y divide-border">{data.items.map((o) => (
                <tr key={o.id} className={o.is_active ? "" : "opacity-60"}>
                  <td className="px-3 py-2"><p className="font-medium">{o.name}</p>
                    <span className={`pesaa-badge ${o.kind === "new_container" ? "pesaa-badge-neutral" : "pesaa-badge-success"}`}>{o.kind_label}</span>
                    {!o.is_active && <span className="pesaa-badge pesaa-badge-neutral ml-1">Archived</span>}</td>
                  <td className="px-3 py-2 text-xs">{o.materials.length ? o.materials.map((m) => <span key={m.id} className="block">{m.comes_back && <span className="pesaa-badge pesaa-badge-warning mr-1" title="An empty bottle no longer comes back on a material line: edit the option, choose Exchange and remove this line">Not used: remove</span>}{m.quantity.toLocaleString()} × {m.name} <span className="text-muted">({money(m.cost)})</span></span>)
                    : <span className="text-muted">Nothing besides the product</span>}</td>
                  <td className="px-3 py-2 text-right font-semibold tabular-nums">{money(o.price)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{money(o.cost)}
                    <span className="block text-[11px] text-muted">{o.contents_only ? "Contents only" : `${money(o.product_cost)} product + ${money(o.materials_cost)} materials`}</span>
                    {o.cost_estimated && <span className="pesaa-badge pesaa-badge-warning mt-0.5" title={o.cost_note}>Blended cost</span>}</td>
                  <td className={`px-3 py-2 text-right tabular-nums ${o.margin < 0 ? "text-(--error)" : ""}`}>{money(o.margin)}{o.margin_pct != null && <span className="block text-[11px] text-muted">{o.margin_pct}%</span>}</td>
                  <td className="px-3 py-2 text-right">{canEdit && <div className="flex justify-end gap-1">
                    {o.is_active && <Button size="sm" variant="ghost" aria-label={`Edit ${o.name}`} onClick={() => open(o)}><Pencil size={13} aria-hidden /></Button>}
                    <Button size="sm" variant="ghost" disabled={save.isPending} aria-label={o.is_active ? `Switch off ${o.name}` : `Switch on ${o.name}`} onClick={() => void toggle(o)}>
                      {o.is_active ? <Archive size={13} aria-hidden /> : <RotateCcw size={13} aria-hidden />}</Button>
                    {canDelete && <Button size="sm" variant="ghost" disabled={save.isPending} aria-label={`Delete ${o.name}`} onClick={() => remove(o)}><Trash2 size={13} aria-hidden className="text-(--error)" /></Button>}
                  </div>}</td>
                </tr>))}</tbody>
            </table>
          </TableScroll>
          {data.items.some((o) => o.cost_estimated) && (
            <p className="border-t border-border px-3 py-2 text-xs text-amber-700 dark:text-amber-300">{data.cost.note}</p>
          )}
          {canEdit && editing === null && <div className="border-t border-border px-3 py-2"><Button size="sm" variant="outline" onClick={() => open()}><Plus size={14} aria-hidden /> Add a sale option</Button></div>}
        </div>
      )}

      {editing !== null && (
        <section aria-label={editing === "new" ? "New sale option" : "Edit sale option"} className="space-y-3 rounded-lg border border-border p-4">
          <h3 className="text-sm font-semibold">{editing === "new" ? "New sale option" : "Edit sale option"}</h3>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Name" required><Input value={draft.name} maxLength={120} placeholder="20 L Refill" onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))} /></Field>
            <Field label="Type" required>
              <Select value={draft.kind} onChange={(e) => setDraft((d) => ({ ...d, kind: e.target.value as SaleOptionKind }))}>
                <option value="refill">Refill: fill the customer&apos;s own {containerWord}</option>
                <option value="exchange">Exchange: the customer&apos;s empty {containerWord} for a full one</option>
                <option value="new_container">New: the {containerWord} is sold too</option>
              </Select>
            </Field>
            <Field label="Selling price" required hint="VAT follows the product's tax setting">
              <Input type="number" inputMode="decimal" min={0} step="any" value={draft.price} onChange={(e) => setDraft((d) => ({ ...d, price: e.target.value }))} />
            </Field>
          </div>
          <div className="space-y-2">
            <p className="text-sm font-medium">{draft.kind === "new_container" ? "Materials taken with each unit" : `What goes into the ${containerWord} (each unit)`}</p>
            {draft.materials.length === 0 && <p className="text-xs text-muted">{draft.kind === "new_container"
              ? "None: only the product (its stock already includes the container). Add a cap or seal if each one takes them."
              : "Add the water (in its unit, for example 18.9 litres), chlorine, cap, seal and label: the option costs exactly these."}</p>}
            {draft.materials.map((m, i) => (
              <MaterialPicker key={i} line={m} index={i} onChange={(l) => setLine(i, l)} onRemove={() => setDraft((d) => ({ ...d, materials: d.materials.filter((_, j) => j !== i) }))} />
            ))}
            <Button size="sm" variant="outline" onClick={() => setDraft((d) => ({ ...d, materials: [...d.materials, { material_id: "", name: "", quantity: "1" }] }))}><Plus size={14} aria-hidden /> Add a material</Button>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setEditing(null)} disabled={save.isPending}>Cancel</Button>
            <Button onClick={() => void submit()} disabled={save.isPending}>{save.isPending ? "Saving…" : "Save option"}</Button>
          </div>
        </section>
      )}
    </div>
  );
}
