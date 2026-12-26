"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { useMemo, useState } from "react";
import { Info } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Form";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { Toggle } from "@/components/ui/Toggle";
import { useUpdateVariantBranches, useVariantBranches } from "@/lib/api/hooks";
import type { ApiVariantBranches, VariantBranchInput } from "@/lib/api";
import { useCanSeeCost } from "@/lib/costVisibility";
import { useWholesaleEnabled } from "@/lib/wholesale";
import { askConfirm, toast } from "@/lib/feedback";
import { cn } from "@/lib/utils";

type Cell = { is_available: boolean; price: string; wholesale: string };
type Edit = Cell & { variant_id: string; branch_id: string; was: { is_available: boolean; price: number | null; wholesale: number | null } };
const key = (variantId: string, branchId: string) => `${variantId}:${branchId}`;

/**
 * A product's variants in every branch, side by side: what is shared by all branches (the variant, its SKU, its own price and
 * cost) on the left, what each branch does with it (its price there, whether it sells it, its stock there) in the branch
 * columns. Pick one branch to look at just that branch. Changes are saved together after a confirmation that names the
 * branches affected; other branches stay as they are. Stock is shown, never edited here (it moves through stock transactions).
 */
export function VariantBranchMatrix({ productId, fmt }: { productId: string; fmt: (n: number) => string }) {
  const q = useVariantBranches(productId);
  const save = useUpdateVariantBranches();
  const seeCost = useCanSeeCost();
  const wholesaleOn = useWholesaleEnabled();
  const [edits, setEdits] = useState<Record<string, Edit>>({});
  const [only, setOnly] = useState("");
  const [problem, setProblem] = useState("");
  const data = q.data;

  const cellOf = (v: ApiVariantBranches["variants"][number], branchId: string): Cell => {
    const e = edits[key(v.id, branchId)];
    if (e) return e;
    const c = v.branches.find((b) => b.branch_id === branchId);
    return { is_available: c?.is_available ?? true, price: c?.price == null ? "" : String(c.price), wholesale: c?.wholesale_price == null ? "" : String(c.wholesale_price) };
  };
  const changes = useMemo(() => Object.values(edits).flatMap((e): VariantBranchInput[] => {
    const price = e.price.trim() === "" ? null : Number(e.price);
    const wholesale = e.wholesale.trim() === "" ? null : Number(e.wholesale);
    // Only a changed wholesale price is sent, so a retail edit never clears it.
    return e.is_available !== e.was.is_available || price !== e.was.price || wholesale !== e.was.wholesale
      ? [{ variant_id: e.variant_id, branch_id: e.branch_id, is_available: e.is_available, price, ...(wholesale !== e.was.wholesale ? { wholesale_price: wholesale } : {}) }] : [];
  }), [edits]);
  if (q.isLoading || q.error || !data) return <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} />;
  if (!data.variants.length) return <TableState empty title="No variants yet" hint="Add variants first; then set where each one is sold and at what price." />;

  const branches = data.branches.filter((b) => !only || b.id === only);
  const branchName = (id: string) => data.branches.find((b) => b.id === id)?.name ?? "a branch";
  const variantOf = (id: string) => data.variants.find((v) => v.id === id);
  const errors = changes.flatMap((c) => {
    if (c.price == null) return [];
    const v = variantOf(c.variant_id);
    const where = `${v?.label ?? "This variant"} in ${branchName(c.branch_id)}`;
    if (!Number.isFinite(c.price) || c.price <= 0) return [`The price of ${where} must be more than ${fmt(0)}.`];
    if (v?.cost != null && c.price < v.cost) return [`The price of ${where} (${fmt(c.price)}) is below cost (${fmt(v.cost)}).`];
    return [];
  });
  const edit = (v: ApiVariantBranches["variants"][number], branchId: string, patch: Partial<Cell>) => {
    setProblem("");
    const c = v.branches.find((b) => b.branch_id === branchId);
    setEdits((all) => ({ ...all, [key(v.id, branchId)]: {
      ...cellOf(v, branchId), ...patch, variant_id: v.id, branch_id: branchId,
      was: all[key(v.id, branchId)]?.was ?? { is_available: c?.is_available ?? true, price: c?.price ?? null, wholesale: c?.wholesale_price ?? null },
    } }));
  };
  const affected = [...new Set(changes.map((c) => branchName(c.branch_id)))];
  const submit = async () => {
    const ok = await askConfirm({
      title: `Save ${changes.length} ${changes.length === 1 ? "change" : "changes"}?`,
      message: `This changes ${affected.join(", ")}. The other branches and the variants' own prices stay as they are. The tills use it from the next sale.`,
      confirmLabel: "Save",
    });
    if (!ok) return;
    try {
      await save.mutateAsync({ id: productId, changes });
      setEdits({});
      toast(`Saved for ${affected.join(", ")}`);
    } catch (e) {
      setProblem(apiErrorMessage(e, "The changes could not be saved."));
    }
  };

  return (
    <section aria-label="Variants by branch" className="min-w-0 overflow-hidden rounded-xl border border-border bg-card">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-4 py-3">
        <div className="min-w-0">
          <h2 className="pesaa-card-title text-foreground">Variants by branch</h2>
          <p className="mt-0.5 text-xs text-muted">Where each variant is sold and at what price. An empty price sells at the variant&apos;s own price.</p>
        </div>
        {data.branches.length > 1 && <Select aria-label="Branch" className="w-full sm:w-56" value={only} onChange={(e) => setOnly(e.target.value)}>
          <option value="">Compare all branches</option>
          {data.branches.map((b) => <option key={b.id} value={b.id}>{b.name}{b.is_main ? " · Main" : ""}</option>)}
        </Select>}
      </header>
      <p className="flex items-start gap-2 border-b border-border bg-surface/50 px-4 py-2 text-xs text-muted">
        <Info size={14} className="mt-0.5 shrink-0" aria-hidden />
        <span><span className="font-semibold text-foreground">Shared by every branch:</span> the variant, its SKU and its own price{seeCost ? " and cost" : ""} (change them in Variants).{" "}
          <span className="font-semibold text-foreground">Per branch:</span> its price there, whether it is sold there{data.branch_stock ? " and the stock there (moved only by stock transactions)" : ""}.</span>
      </p>

      <TableScroll label="Variants by branch">
        <table className="w-full text-sm" style={{ minWidth: 300 + branches.length * 200 }}>
          <thead><tr>
            <th scope="col" className="sticky left-0 z-10 bg-card text-left">Variant</th>
            <th scope="col" className="text-right">Own price</th>
            {branches.map((b) => <th key={b.id} scope="col" className="min-w-[190px] text-left">
              <span className="block truncate">{b.name}</span>
              <span className="block text-[11px] font-normal normal-case text-muted">
                {b.product_hidden ? "Whole product hidden here" : [b.is_main ? "Main" : "", !b.editable ? "View only" : ""].filter(Boolean).join(" · ") || " "}
              </span>
            </th>)}
          </tr></thead>
          <tbody>{data.variants.map((v) => (
            <tr key={v.id} className={v.is_active ? "" : "opacity-60"}>
              <td className="sticky left-0 z-10 bg-card">
                <p className="font-semibold text-foreground">{v.label}{!v.is_active && <span className="ml-2 pesaa-badge pesaa-badge-neutral">Inactive</span>}</p>
                <p className="font-mono text-xs text-muted">{v.sku ?? "No SKU"}{!data.branch_stock ? ` · ${v.stock.toLocaleString()} in stock` : ""}</p>
              </td>
              <td className="text-right tabular-nums"><span className="font-semibold">{fmt(v.price)}</span>{wholesaleOn && v.wholesale_price != null && <span className="block text-xs text-muted">Wholesale {fmt(v.wholesale_price)}</span>}{seeCost && v.cost != null && <span className="block text-xs text-muted">Cost {fmt(v.cost)}</span>}</td>
              {branches.map((b) => {
                const c = cellOf(v, b.id);
                const e = edits[key(v.id, b.id)];
                const dirty = !!e && (e.is_available !== e.was.is_available || (e.price.trim() === "" ? null : Number(e.price)) !== e.was.price
                  || (e.wholesale.trim() === "" ? null : Number(e.wholesale)) !== e.was.wholesale);
                const stock = v.branches.find((x) => x.branch_id === b.id)?.stock;
                const locked = !b.editable || b.product_hidden;
                const own = c.price.trim() !== "" && Number(c.price) !== v.price;
                return (
                  <td key={b.id} className={cn(!c.is_available || b.product_hidden ? "bg-surface/60" : "")}>
                    <div className="flex items-center gap-2">
                      <Input type="number" min={0} step="any" inputMode="decimal" aria-label={`${v.label} price in ${b.name}`} placeholder={String(v.price)}
                        className={cn("h-9 w-28 text-right tabular-nums", dirty && "border-accent ring-1 ring-accent/30")} value={c.price}
                        disabled={locked || !c.is_available} onChange={(ev) => edit(v, b.id, { price: ev.target.value })} />
                      <Toggle checked={c.is_available && !b.product_hidden} onChange={(on) => edit(v, b.id, { is_available: on })} disabled={locked} size="sm"
                        label={`Sell ${v.label} in ${b.name}`} />
                    </div>
                    {wholesaleOn && <div className="mt-1 flex items-center gap-1.5">
                      <span className="w-6 text-[10px] font-semibold uppercase text-muted" title="Wholesale price">Whl</span>
                      <Input type="number" min={0} step="any" inputMode="decimal" aria-label={`${v.label} wholesale price in ${b.name}`} placeholder={v.wholesale_price != null ? String(v.wholesale_price) : "None"}
                        className="h-8 w-[5.5rem] text-right text-xs tabular-nums" value={c.wholesale} disabled={locked || !c.is_available} onChange={(ev) => edit(v, b.id, { wholesale: ev.target.value })} />
                    </div>}
                    <p className="mt-1 text-[11px] text-muted">
                      {b.product_hidden ? "Hidden with the product" : !c.is_available ? "Not sold here" : own ? <span className="font-semibold text-accent">Branch price</span> : "Own price"}
                      {stock != null && <> · <span className={cn("tabular-nums", stock <= 0 && "text-(--warning)")}>{stock.toLocaleString()} in stock</span></>}
                    </p>
                  </td>
                );
              })}
            </tr>
          ))}</tbody>
        </table>
      </TableScroll>

      {(changes.length > 0 || problem) && (
        <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-border px-4 py-3">
          <p role={problem || errors.length ? "alert" : undefined} className={cn("mr-auto text-sm", problem || errors.length ? "text-(--error)" : "text-muted")}>
            {problem || errors[0] || `${changes.length} unsaved ${changes.length === 1 ? "change" : "changes"} · ${affected.join(", ")}`}</p>
          <Button variant="secondary" disabled={save.isPending} onClick={() => { setEdits({}); setProblem(""); }}>Discard</Button>
          <Button disabled={!changes.length || errors.length > 0} loading={save.isPending} onClick={() => void submit()}>Save changes</Button>
        </footer>
      )}
    </section>
  );
}
