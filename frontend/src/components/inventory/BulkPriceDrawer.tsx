"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select } from "@/components/ui/Form";
import { TableScroll } from "@/components/ui/TableScroll";
import { useBulkBranchPrices } from "@/lib/api/hooks";
import type { BulkPriceAction, BulkPriceResult } from "@/lib/api";
import { toast } from "@/lib/feedback";
import { useWholesaleEnabled } from "@/lib/wholesale";
import { cn } from "@/lib/utils";

const ACTIONS: { value: BulkPriceAction; label: string; unit?: "money" | "%" }[] = [
  { value: "set", label: "Set a price", unit: "money" },
  { value: "increase_pct", label: "Increase by %", unit: "%" },
  { value: "decrease_pct", label: "Decrease by %", unit: "%" },
  { value: "increase_amount", label: "Increase by an amount", unit: "money" },
  { value: "decrease_amount", label: "Decrease by an amount", unit: "money" },
  { value: "reset", label: "Back to the default price" },
  { value: "available", label: "Sell in these branches" },
  { value: "unavailable", label: "Stop selling in these branches" },
];

/**
 * Bulk change for the picked products and variants: choose the branches and what to do, preview every price that changes
 * (before → after, and any that can't), then save it all at once. Nothing is saved by the preview, and nothing at all if one
 * change can't be made. Products with variants change all their variants unless some variants were picked.
 */
export function BulkPriceDrawer({ open, onClose, productIds, variantIds, branches, fmt, onSaved }: {
  open: boolean; onClose: () => void; productIds: string[]; variantIds: string[];
  branches: { id: string; name: string; is_main: boolean; editable: boolean }[]; fmt: (n: number) => string; onSaved: () => void;
}) {
  const run = useBulkBranchPrices();
  const editable = branches.filter((b) => b.editable);
  const [picked, setPicked] = useState<string[]>(() => editable.map((b) => b.id));
  const [action, setAction] = useState<BulkPriceAction>("set");
  const wholesaleOn = useWholesaleEnabled();  // the wholesale price list only where Pesaa switched wholesale on
  const [channel, setChannel] = useState<"retail" | "wholesale">("retail");
  const [value, setValue] = useState("");
  const [preview, setPreview] = useState<BulkPriceResult | null>(null);
  const [problem, setProblem] = useState("");
  const unit = ACTIONS.find((a) => a.value === action)?.unit;
  const amount = value.trim() === "" ? null : Number(value);
  const ready = picked.length > 0 && (!unit || (amount != null && Number.isFinite(amount) && amount >= 0 && !(action === "decrease_pct" && amount >= 100)));
  const body = (save: boolean) => ({ channel, product_ids: productIds, variant_ids: variantIds, branch_ids: picked, action, value: unit ? amount : null, preview: !save });
  const reset = () => { setPreview(null); setProblem(""); };
  const doPreview = async () => {
    setProblem("");
    try { setPreview((await run.mutateAsync(body(false))).data); }
    catch (e) { setProblem(apiErrorMessage(e, "The preview could not be made.")); }
  };
  const save = async () => {
    setProblem("");
    try {
      const r = (await run.mutateAsync(body(true))).data;
      toast(`${r.changes} ${r.changes === 1 ? "price" : "prices"} changed in ${r.branches.join(", ")}`);
      onSaved();
      onClose();
    } catch (e) { setProblem(apiErrorMessage(e, "Nothing was saved.")); }
  };
  const show = (side: { price: number; sold: boolean; own: boolean }) => (!side.sold ? "Not sold" : `${fmt(side.price)}${side.own ? "" : " (default)"}`);
  const count = productIds.length + variantIds.length;

  return (
    <Drawer open={open} onClose={onClose} size="wide" title="Bulk change"
      description={`${count} ${count === 1 ? "item" : "items"} picked. Only the branches you tick change; the others stay as they are.`}
      footer={<div className="flex flex-wrap items-center justify-end gap-2">
        {problem && <p role="alert" className="mr-auto text-sm text-(--error)">{problem}</p>}
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        {preview && preview.changes > 0
          ? <Button onClick={() => void save()} loading={run.isPending} disabled={preview.errors > 0}>Save {preview.changes} {preview.changes === 1 ? "change" : "changes"}</Button>
          : <Button onClick={() => void doPreview()} loading={run.isPending} disabled={!ready}>Preview</Button>}
      </div>}>
      <div className="space-y-5 p-4 sm:p-5">
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold text-foreground">Branches</legend>
          <div className="flex flex-wrap gap-2">
            {branches.map((b) => (
              <label key={b.id} className={cn("inline-flex min-h-10 items-center gap-2 rounded-lg border px-3 text-sm", picked.includes(b.id) ? "border-accent bg-accent/5" : "border-border", !b.editable && "opacity-50")}>
                <input type="checkbox" disabled={!b.editable} checked={picked.includes(b.id)}
                  onChange={(e) => { reset(); setPicked((all) => e.target.checked ? [...all, b.id] : all.filter((x) => x !== b.id)); }} />
                {b.name}{b.is_main ? " · Main" : ""}{!b.editable ? " · view only" : ""}
              </label>
            ))}
          </div>
        </fieldset>
        <div className={cn("grid gap-3", wholesaleOn ? "sm:grid-cols-3" : "sm:grid-cols-2")}>
          {wholesaleOn && <Field label="Price list"><Select value={channel} onChange={(e) => { reset(); setChannel(e.target.value as "retail" | "wholesale"); }}>
            <option value="retail">Retail prices</option><option value="wholesale">Wholesale prices</option></Select></Field>}
          <Field label="Change"><Select value={action} onChange={(e) => { reset(); setAction(e.target.value as BulkPriceAction); }}>{ACTIONS.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}</Select></Field>
          {unit && <Field label={unit === "%" ? "Percentage" : "Amount"}><Input type="number" min={0} step="any" inputMode="decimal" className="text-right tabular-nums" value={value}
            onChange={(e) => { reset(); setValue(e.target.value); }} placeholder={unit === "%" ? "e.g. 10" : "e.g. 2500"} /></Field>}
        </div>

        {preview && (preview.changes === 0
          ? <p className="rounded-lg bg-surface px-3 py-2 text-sm text-muted">Nothing would change: the picked branches already have these prices.</p>
          : <section className="space-y-2" aria-label="Preview">
            <p className="text-sm"><span className="font-semibold">{preview.changes} {preview.changes === 1 ? "price" : "prices"}</span> in {preview.products} {preview.products === 1 ? "product" : "products"} · {preview.branches.join(", ")}
              {preview.errors > 0 && <span className="ml-1 font-semibold text-(--error)">· {preview.errors} can&apos;t be changed: fix or untick them first</span>}</p>
            <div className="overflow-hidden rounded-xl border border-border">
              <TableScroll label="Preview">
                <table className="w-full min-w-[560px] text-sm">
                  <thead><tr><th className="text-left">Product</th><th className="text-left">Branch</th><th className="text-right">Now</th><th className="text-right">After</th></tr></thead>
                  <tbody>{preview.rows.map((r, i) => (
                    <tr key={i} className={r.error ? "bg-(--error)/5" : undefined}>
                      <td><span className="font-medium">{r.product}</span>{r.variant && <span className="text-muted"> · {r.variant}</span>}{r.error && <span className="block text-xs font-semibold text-(--error)">{r.error}</span>}</td>
                      <td>{r.branch}</td>
                      <td className="text-right tabular-nums text-muted">{show(r.before)}</td>
                      <td className="text-right font-semibold tabular-nums">{show(r.after)}</td>
                    </tr>))}</tbody>
                </table>
              </TableScroll>
            </div>
          </section>)}
      </div>
    </Drawer>
  );
}
