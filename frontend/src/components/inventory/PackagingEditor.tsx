"use client";
import { useState } from "react";
import { Archive, Pencil, Plus, RotateCcw, Trash2 } from "lucide-react";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { toast } from "@/lib/feedback";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Form";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import { useAppConfig } from "@/lib/appConfig";
import { fmtMoney } from "@/lib/config";
import { useUnits } from "@/lib/api/hooks";
import { type Package, type PackageInput, usePackageMutation, useProductPackaging } from "@/lib/api/inventoryManagement";

/** Package prices are prices: owners, admins and people allowed to change prices (the server checks the same rule). */
export function useCanPrice() {
  const { user, hasPermission } = useAuth();
  const role = (user?.role ?? "").toLowerCase();
  return !!user?.isSuperuser || role === "admin" || role === "owner" || role === "owner/ceo" || hasPermission("pricing:update");
}

type Draft = { name: string; unit_id: string; units_per_package: string; barcode: string; retail_price: string; wholesale_price: string; wholesale_min_qty: string; is_purchase_default: boolean; can_sell: boolean; can_purchase: boolean };
const EMPTY: Draft = { name: "", unit_id: "", units_per_package: "", barcode: "", retail_price: "", wholesale_price: "", wholesale_min_qty: "", is_purchase_default: false, can_sell: true, can_purchase: true };
const toDraft = (p: Package): Draft => ({
  name: p.name, unit_id: p.unit_id ?? "", units_per_package: String(p.units_per_package), barcode: p.barcode ?? "",
  retail_price: p.retail_price == null ? "" : String(p.retail_price), wholesale_price: p.wholesale_price == null ? "" : String(p.wholesale_price),
  wholesale_min_qty: p.wholesale_min_qty == null ? "" : String(p.wholesale_min_qty), is_purchase_default: p.is_purchase_default, can_sell: p.can_sell, can_purchase: p.can_purchase,
});
const num = (v: string) => (v.trim() === "" ? null : Number(v));

/**
 * A product's base unit and its packages (1 Carton = 6 Pieces): what each holds, its barcode and its own retail and wholesale price.
 * Stock is always kept in the base unit; a package only converts. A package already used on a sale or purchase keeps its size,
 * so history never changes: archive it and add a new one instead.
 */
export function PackagingEditor({ productId }: { productId: string }) {
  const { currencySymbol } = useAppConfig();
  const { hasPermission, user } = useAuth();
  // Deleting is for owners and administrators (the server enforces the same rule).
  const canDelete = !!user && (user.isSuperuser || ["owner", "admin"].includes((user.role ?? "").toLowerCase()));
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const canEdit = hasPermission("items:update");
  const canPrice = useCanPrice();
  const q = useProductPackaging(productId, true);
  const units = useUnits();
  const save = usePackageMutation();
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [problem, setProblem] = useState<string | null>(null);
  const data = q.data;
  const base = data?.base_unit || "unit";
  const money = (n: number) => fmtMoney(n, currencySymbol);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const editingPack = data?.packages.find((p) => p.id === editing);

  const open = (p?: Package) => { setProblem(null); setEditing(p ? p.id : "new"); setDraft(p ? toDraft(p) : EMPTY); };
  const submit = async () => {
    setProblem(null);
    const size = Number(draft.units_per_package);
    if (!draft.name.trim()) return setProblem("Give the package a name, such as Carton or Box.");
    if (!(size > 0)) return setProblem(`Say how many ${base} one package holds.`);
    const body: Partial<PackageInput> = {
      name: draft.name.trim(), unit_id: draft.unit_id || null, barcode: draft.barcode.trim() || null,
      is_purchase_default: draft.is_purchase_default, can_sell: draft.can_sell, can_purchase: draft.can_purchase,
      ...(editingPack?.locked ? {} : { units_per_package: size }),
      ...(canPrice ? { retail_price: num(draft.retail_price), wholesale_price: num(draft.wholesale_price), wholesale_min_qty: num(draft.wholesale_min_qty) } : {}),
    };
    try {
      await save.mutateAsync({ productId, id: editing === "new" ? undefined : editing ?? undefined, data: body });
      setEditing(null);
    } catch (e) { setProblem((e as { detail?: string })?.detail ?? (e as Error).message); }
  };
  const archive = async (p: Package, restore: boolean) => {
    setProblem(null);
    try { await save.mutateAsync({ productId, id: p.id, archive: !restore, restore }); }
    catch (e) { setProblem((e as { detail?: string })?.detail ?? (e as Error).message); }
  };

  const remove = (p: Package) => confirm({
    title: `Delete ${p.name}?`,
    message: p.used_on > 0
      ? `${p.name} is on ${p.used_on} past document${p.used_on === 1 ? "" : "s"}, so it can't be erased: it will be archived instead (hidden from new sales and purchases; those records keep it).`
      : `${p.name} and its prices are removed. Stock is not affected: it is kept in ${data?.base_unit ?? "base units"}.`,
    confirmLabel: p.used_on > 0 ? "Archive it" : "Delete package", danger: true,
    onConfirm: async () => {
      setProblem(null);
      try {
        const done = await save.mutateAsync({ productId, id: p.id, remove: true }) as { outcome?: string };
        toast(done?.outcome === "archived" ? `${p.name} archived: it is used on past records` : `${p.name} deleted`, "success");
      } catch (e) { setProblem((e as { detail?: string })?.detail ?? (e as Error).message); }
    },
  });

  if (q.isLoading || q.error || !data) return <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={!data} title="Product not found" />;
  const sizeNow = Number(draft.units_per_package) || 0;
  return (
    <div className="space-y-4">
      {confirmDialog}
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-border bg-surface px-3 py-2"><p className="text-xs text-muted">Base unit (stock is kept in it)</p><p className="font-semibold">{data.base_unit ?? "Not set"}</p></div>
        <div className="rounded-lg border border-border bg-surface px-3 py-2"><p className="text-xs text-muted">Unit price</p><p className="font-semibold tabular-nums">{money(data.price)} <span className="text-xs font-normal text-muted">per {base}</span></p></div>
        <div className="rounded-lg border border-border bg-surface px-3 py-2"><p className="text-xs text-muted">In stock</p><p className="font-semibold tabular-nums">{data.stock.toLocaleString()} {base}</p>{data.stock_display && <p className="text-xs text-muted">{data.stock_display}</p>}</div>
      </div>
      {!data.base_unit && <p className="text-xs text-muted">Set the product&apos;s unit (for example Piece) on the product form, so packages read clearly.</p>}
      {problem && <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/5 px-3 py-2 text-sm text-red-700">{problem}</p>}

      {data.packages.length === 0 && editing === null ? (
        <div className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-sm text-muted">
          <p>Sold and bought by the {base} only.</p>
          {canEdit && <Button className="mt-3" size="sm" onClick={() => open()}><Plus size={14} aria-hidden /> Add a package</Button>}
        </div>
      ) : (
        <div className="rounded-lg border border-border">
          <TableScroll mobileLayout="cards" label="Packages">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="text-xs text-muted"><tr><th className="px-3 py-2 font-medium">Package</th><th className="px-3 py-2 text-right font-medium">Holds</th><th className="px-3 py-2 text-right font-medium">Retail price</th><th className="px-3 py-2 text-right font-medium">Wholesale</th><th className="px-3 py-2 font-medium">Barcode</th><th className="px-3 py-2 font-medium">Used for</th><th className="px-3 py-2" /></tr></thead>
              <tbody className="divide-y divide-border">{data.packages.map((p) => {
                const derived = Math.round(data.price * p.units_per_package * 100) / 100;
                return (
                  <tr key={p.id} className={p.is_active ? "" : "opacity-60"}>
                    <td className="px-3 py-2 font-medium">{p.name}{p.is_purchase_default && <span className="ml-1.5 rounded-full bg-accent/10 px-1.5 py-px text-[10px] font-semibold text-accent">Buying default</span>}{!p.is_active && <span className="ml-1.5 rounded-full bg-surface px-1.5 py-px text-[10px] font-semibold text-muted">Archived</span>}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{p.units_per_package.toLocaleString()} {base}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{p.retail_price != null ? money(p.retail_price) : <span className="text-muted" title={`${p.units_per_package} × ${money(data.price)}`}>{money(derived)} <span className="text-[11px]">(from unit price)</span></span>}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{p.wholesale_price != null ? <>{money(p.wholesale_price)}{p.wholesale_min_qty ? <span className="block text-[11px] text-muted">from {p.wholesale_min_qty} {p.name}</span> : null}</> : <span className="text-muted">Retail price</span>}</td>
                    <td className="px-3 py-2 font-mono text-xs">{p.barcode ?? <span className="text-muted">—</span>}</td>
                    <td className="px-3 py-2 text-xs text-muted">{[p.can_sell && "Selling", p.can_purchase && "Buying"].filter(Boolean).join(" · ") || "Neither"}{p.used_on > 0 && <span className="block">On {p.used_on} document{p.used_on === 1 ? "" : "s"}</span>}</td>
                    <td className="px-3 py-2 text-right">{canEdit && <div className="flex justify-end gap-1">
                      {p.is_active && <Button size="sm" variant="ghost" aria-label={`Edit ${p.name}`} onClick={() => open(p)}><Pencil size={13} aria-hidden /></Button>}
                      <Button size="sm" variant="ghost" disabled={save.isPending} aria-label={p.is_active ? `Archive ${p.name}` : `Restore ${p.name}`} onClick={() => void archive(p, !p.is_active)}>{p.is_active ? <Archive size={13} aria-hidden /> : <RotateCcw size={13} aria-hidden />}</Button>
                      {canDelete && <Button size="sm" variant="ghost" disabled={save.isPending} aria-label={`Delete ${p.name}`} title="Delete" onClick={() => remove(p)}><Trash2 size={13} aria-hidden className="text-(--error)" /></Button>}
                    </div>}</td>
                  </tr>);
              })}</tbody>
            </table>
          </TableScroll>
          {canEdit && editing === null && <div className="border-t border-border px-3 py-2"><Button size="sm" variant="outline" onClick={() => open()}><Plus size={14} aria-hidden /> Add a package</Button></div>}
        </div>
      )}

      {editing !== null && (
        <section aria-label={editing === "new" ? "New package" : "Edit package"} className="space-y-3 rounded-lg border border-border p-4">
          <h3 className="text-sm font-semibold">{editing === "new" ? "New package" : `Edit ${editingPack?.name ?? "package"}`}</h3>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Name" required><Input value={draft.name} onChange={(e) => set("name", e.target.value)} placeholder="Carton" maxLength={60} /></Field>
            <Field label={`Holds (${base})`} required hint={editingPack?.locked ? "Already used on sales or purchases: archive it and add a new one to change the size." : undefined}>
              <Input type="number" inputMode="decimal" min={0} step="any" value={draft.units_per_package} disabled={editingPack?.locked} onChange={(e) => set("units_per_package", e.target.value)} placeholder="6" />
            </Field>
            <Field label="Package unit" hint="Optional: from your units of measure">
              <Select value={draft.unit_id} onChange={(e) => set("unit_id", e.target.value)}><option value="">—</option>{(units.data?.items ?? []).map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</Select>
            </Field>
            <Field label="Barcode" hint="Scanning it at the till adds one package"><Input value={draft.barcode} onChange={(e) => set("barcode", e.target.value)} className="font-mono" maxLength={64} /></Field>
            {canPrice ? <>
              <Field label="Retail price per package" hint={sizeNow > 0 ? `Empty: ${sizeNow} × ${money(data.price)} = ${money(Math.round(data.price * sizeNow * 100) / 100)}` : "Empty: its units at the unit price"}>
                <Input type="number" inputMode="decimal" min={0} step="any" value={draft.retail_price} onChange={(e) => set("retail_price", e.target.value)} />
              </Field>
              <Field label="Wholesale price per package" hint="Empty: sells at its retail price"><Input type="number" inputMode="decimal" min={0} step="any" value={draft.wholesale_price} onChange={(e) => set("wholesale_price", e.target.value)} /></Field>
              <Field label="Wholesale minimum (packages)"><Input type="number" inputMode="numeric" min={0} step="1" value={draft.wholesale_min_qty} onChange={(e) => set("wholesale_min_qty", e.target.value)} /></Field>
            </> : <p className="text-xs text-muted sm:col-span-2">Prices can be changed only by someone allowed to change prices.</p>}
          </div>
          <div className="flex flex-wrap gap-4 text-sm">
            <label className="flex items-center gap-2"><input type="checkbox" className="size-4 accent-(--primary)" checked={draft.can_sell} onChange={(e) => set("can_sell", e.target.checked)} /> Sold in this package</label>
            <label className="flex items-center gap-2"><input type="checkbox" className="size-4 accent-(--primary)" checked={draft.can_purchase} onChange={(e) => set("can_purchase", e.target.checked)} /> Bought in this package</label>
            <label className="flex items-center gap-2"><input type="checkbox" className="size-4 accent-(--primary)" checked={draft.is_purchase_default} onChange={(e) => set("is_purchase_default", e.target.checked)} /> Default when buying</label>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setEditing(null)} disabled={save.isPending}>Cancel</Button>
            <Button onClick={() => void submit()} disabled={save.isPending}>{save.isPending ? "Saving…" : "Save package"}</Button>
          </div>
        </section>
      )}
    </div>
  );
}
