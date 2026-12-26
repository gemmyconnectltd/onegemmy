"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Form";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useProductPrices, useSavePrices } from "@/lib/api/hooks";
import type { PriceChangeInput } from "@/lib/api/prices";
import { toast } from "@/lib/feedback";
import { useWholesaleEnabled } from "@/lib/wholesale";
import { cn } from "@/lib/utils";

type Mode = "retail" | "wholesale";
const SOURCE: Record<string, string> = { branch: "Branch price", default: "Default", derived: "From base units" };

/** One product's selling prices: rows are its base unit and each package, columns the business default and each branch.
 *  An empty branch cell follows the default; an empty package cell is its base units × size. Saved together (all or nothing);
 *  cells this person may not change are read-only. At wholesale, each default price has its minimum under it.
 *
 *  `onPending` (inside the product form): no Save button here; the changes, or what's wrong with them, go to the form, which saves
 *  them with its own Save Changes, so a product has one place for its prices and one button. */
export function BranchPriceGrid({ productId, onPending, retailOnly, baseInForm }: { productId: string; onPending?: (changes: PriceChangeInput[], problem: string | null) => void;
  /** The product form keeps wholesale as one simple price and "starts from" quantity, so its grid shows retail only. */
  retailOnly?: boolean;
  /** The product form has its own "Retail price per Piece" box: the base unit's default price is not repeated here. */
  baseInForm?: boolean }) {
  const wholesaleOn = useWholesaleEnabled() && !retailOnly;
  const q = useProductPrices(productId);
  const save = useSavePrices();
  const [mode, setMode] = useState<Mode>("retail");
  const [edits, setEdits] = useState<Record<string, { change: Omit<PriceChangeInput, "amount">; value: string; min?: string }>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const data = q.data;
  // What the edits come to: the changes to save, or why they can't be saved.
  const collect = (): { body: PriceChangeInput[]; problem: string | null } => {
    const body: PriceChangeInput[] = [];
    for (const { change, value, min } of Object.values(edits)) {
      const amount = value.trim() === "" ? null : Number(value);
      if (amount != null && !(amount > 0)) return { body: [], problem: "A price must be more than zero, or empty to follow the default." };
      const minimum = min === undefined ? change.wholesale_min_qty ?? null : min.trim() === "" ? null : Number(min);
      if (minimum != null && !(minimum > 0)) return { body: [], problem: "A wholesale minimum must be more than zero, or empty for no minimum." };
      body.push({ ...change, amount, ...(change.mode === "wholesale" ? { wholesale_min_qty: minimum } : {}) });
    }
    return { body, problem: null };
  };
  useEffect(() => {
    if (!onPending) return;
    const { body, problem } = collect();
    onPending(body, problem);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [edits]);
  if (q.isLoading || q.error || !data) return <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} />;
  const pending = Object.values(edits);
  // With the base price in the form and no branch prices, the base-unit line has nothing left to set here.
  const lines = baseInForm && data.columns.length === 1 ? data.lines.filter((l) => l.packaging_id) : data.lines;
  if (!lines.length) return <p className="text-xs text-muted">No packages. Add one (e.g. Carton) in Packaging &amp; Units to give it its own price.</p>;

  const submit = async () => {
    setProblem(null);
    const { body, problem: wrong } = collect();
    if (wrong) return setProblem(wrong);
    try {
      const done = await save.mutateAsync(body);
      setEdits({});
      toast(done.message, "success");
    } catch (cause) {
      setProblem(apiErrorMessage(cause, "The prices weren't saved. Please try again."));
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted">Leave a branch empty to use the default. A package without a price sells as its base units × size.</p>
        {wholesaleOn && <div role="tablist" aria-label="Price type" className="inline-flex rounded-lg border border-border p-0.5">
          {(["retail", "wholesale"] as Mode[]).map((m) => <button key={m} role="tab" type="button" aria-selected={mode === m} onClick={() => setMode(m)}
            className={cn("rounded-md px-3 py-1 text-xs font-semibold", mode === m ? "bg-accent text-white" : "text-muted hover:text-foreground")}>{m === "retail" ? "Retail" : "Wholesale"}</button>)}
        </div>}
      </div>
      {!data.branch_pricing && <p className="text-xs text-muted">Branch prices are off for this business: only the default prices apply.</p>}
      <TableScroll label="Prices per branch">
        <table className="w-full text-sm" style={{ minWidth: 260 + data.columns.length * 150 }}>
          <thead><tr>
            <th scope="col" className="text-left">Sold as</th>
            {data.columns.map((c) => <th key={c.id ?? "default"} scope="col" className="text-left">{c.name}{!c.editable && <span className="block text-[11px] font-normal normal-case text-muted">View only</span>}</th>)}
          </tr></thead>
          <tbody>{lines.map((line) => (
            <tr key={line.packaging_id ?? "unit"}>
              <td>
                <span className="font-medium text-foreground">{line.unit_name}</span>
                {line.packaging_id && <span className="block text-xs text-muted">{line.units_per_package} {line.base_unit} per package</span>}
              </td>
              {data.columns.map((c) => {
                const column = c.id ?? "default";
                const cell = line.cells[column][mode];
                const k = `${line.packaging_id ?? "unit"}:${column}:${mode}`;
                const value = edits[k]?.value ?? (cell.own == null ? "" : String(cell.own));
                const change = { product_id: productId, packaging_id: line.packaging_id, branch_id: c.id, mode, wholesale_min_qty: mode === "wholesale" ? cell.min : null };
                // With a package size, wholesale is sold by the package: the base-unit line has no wholesale price.
                const byPackageOnly = mode === "wholesale" && !line.packaging_id && data.loose_wholesale === false;
                if (byPackageOnly) return <td key={column}><span className="block w-28 text-xs text-muted">By the package only</span></td>;
                if (baseInForm && !line.packaging_id && c.id == null && mode === "retail")
                  return <td key={column}><span className="block w-28 text-xs text-muted">Set above</span></td>;
                const showMin = mode === "wholesale" && c.id == null;  // the minimum belongs to the default wholesale price
                const minValue = edits[k]?.min ?? (cell.min == null ? "" : String(cell.min));
                return <td key={column}>
                  <Input aria-label={`${line.unit_name} ${mode} price, ${c.name}`} inputMode="decimal" disabled={!c.editable}
                    className={cn("h-8 w-28 text-right tabular-nums", edits[k] && "border-accent")} placeholder={cell.amount == null ? "—" : String(cell.amount)} value={value}
                    onChange={(e) => { setProblem(null); setEdits((all) => ({ ...all, [k]: { ...all[k], value: e.target.value.replace(/[^\d.]/g, ""), change } })); }} />
                  {cell.own == null && cell.source && <span className="mt-0.5 block text-[11px] text-muted">{SOURCE[cell.source]}</span>}
                  {showMin && <label className="mt-1 flex items-center gap-1 text-[11px] text-muted">From
                    <Input aria-label={`${line.unit_name} wholesale minimum`} inputMode="decimal" disabled={!c.editable} placeholder="Any"
                      className={cn("h-7 w-16 text-right tabular-nums", edits[k]?.min !== undefined && "border-accent")} value={minValue}
                      onChange={(e) => { setProblem(null); setEdits((all) => ({ ...all, [k]: { value: all[k]?.value ?? (cell.own == null ? "" : String(cell.own)),
                        change, min: e.target.value.replace(/[^\d.]/g, "") } })); }} />{line.unit_name}</label>}
                </td>;
              })}
            </tr>
          ))}</tbody>
        </table>
      </TableScroll>
      {problem && <p role="alert" className="text-sm text-red-700">{problem}</p>}
      {!onPending && <div className="flex justify-end gap-2">
        {pending.length > 0 && <Button variant="ghost" onClick={() => setEdits({})}>Discard</Button>}
        <Button onClick={() => void submit()} disabled={!pending.length} loading={save.isPending}>Save prices{pending.length ? ` (${pending.length})` : ""}</Button>
      </div>}
    </div>
  );
}
