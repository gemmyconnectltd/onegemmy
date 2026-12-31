"use client";
import { apiErrorMessage, fieldErrorsOf } from "@/lib/api/errors";
import { batchProblems, newBatch, toBatchInput, useBatchExpiryOn, type BatchDraft } from "@/lib/batches";
import { BatchLines, MONTH_ONLY_HINT } from "./BatchLines";

import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { FieldErrors, Input, Select } from "@/components/ui/Form";
import { useMyBranches, useOpeningStock, useProductPrices } from "@/lib/api/hooks";
import { toast } from "@/lib/feedback";

type Row = { branch: string; unit: string; qty: string; batches: BatchDraft[] };
const newRow = (): Row => ({ branch: "", unit: "", qty: "", batches: [newBatch()] });

/** Opening stock per branch, counted in any of the product's units: "3 Carton" in Kigali is 18 Piece in Kigali only.
 *  Stock is always kept in the base unit; each line is booked in that branch as "Opening stock". */
export function OpeningStockPanel({ productId, name = "this product", tracksExpiry }: { productId: string; name?: string; tracksExpiry?: boolean }) {
  const branches = useMyBranches().data?.items ?? [];
  const units = useProductPrices(productId).data?.lines ?? [];
  const add = useOpeningStock();
  const [rows, setRows] = useState<Row[]>(() => [newRow()]);
  const byBatch = useBatchExpiryOn() && !!tracksExpiry;
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const base = units[0]?.base_unit ?? "units";
  const sizeOf = (unit: string) => units.find((u) => (u.packaging_id ?? "") === unit)?.units_per_package ?? 1;
  const filled = rows.filter((r) => r.branch && Number(r.qty) > 0);

  const submit = async () => {
    setProblem(null);
    const missing = byBatch ? Object.assign({}, ...filled.map((r, i) => batchProblems(r.batches, r.qty, `entries.${i}.batches`))) as Record<string, string> : {};
    setErrors(missing);
    if (Object.keys(missing).length) return setProblem("Complete the batch number and expiry date.");
    try {
      await add.mutateAsync({ id: productId, entries: filled.map((r) => ({ branch_id: r.branch, packaging_id: r.unit || null, quantity: Number(r.qty), ...(byBatch ? { batches: toBatchInput(r.batches, r.qty) } : {}) })) });
      setRows([newRow()]);
      toast("Opening stock added", "success");
    } catch (cause) {
      setErrors(fieldErrorsOf(cause));
      setProblem(apiErrorMessage(cause, "The opening stock wasn't added. Please try again."));
    }
  };

  return (
    <FieldErrors errors={errors}><div className="space-y-2">
      {rows.map((r, i) => {
        const prefix = `entries.${filled.indexOf(r)}.batches`;
        const set = (patch: Partial<Row>) => { setErrors({}); setRows((all) => all.map((x, j) => (j === i ? { ...x, ...patch } : x))); };
        const total = Number(r.qty) > 0 ? Number(r.qty) * sizeOf(r.unit) : 0;
        return (
          <div key={i} className="space-y-3"><div className="grid grid-cols-2 items-center gap-2 sm:grid-cols-[minmax(0,1fr)_9rem_7rem_minmax(0,8rem)_auto]">
            <Select aria-label="Branch" value={r.branch} onChange={(e) => set({ branch: e.target.value })}>
              <option value="">Branch…</option>{branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </Select>
            <Select aria-label="Counted in" value={r.unit} onChange={(e) => set({ unit: e.target.value })}>
              {units.map((u) => <option key={u.packaging_id ?? ""} value={u.packaging_id ?? ""}>{u.unit_name}</option>)}
            </Select>
            <Input aria-label="Quantity" type="number" min="0" step="any" value={r.qty} onChange={(e) => set({ qty: e.target.value })} placeholder="0" className="font-mono" />
            <span className="text-xs text-muted">{total > 0 ? `= ${Number(total.toFixed(3)).toLocaleString()} ${base}` : ""}</span>
            <Button variant="ghost" size="sm" aria-label="Remove this line" disabled={rows.length === 1} onClick={() => setRows((all) => all.filter((_, j) => j !== i))}><Trash2 size={14} aria-hidden /></Button>
          </div>
          {byBatch && r.branch && Number(r.qty) > 0 && (
            <div className="rounded-lg border border-border bg-surface/40 p-3">
              <BatchLines name={name} rows={r.batches} received={r.qty} unit={units.find((u) => (u.packaging_id ?? "") === r.unit)?.unit_name} prefix={prefix} problem={errors[prefix]} onChange={(batches) => set({ batches })} />
              <p className="mt-2 text-xs text-muted">{MONTH_ONLY_HINT}</p>
            </div>
          )}
          </div>
        );
      })}
      {problem && <p role="alert" className="text-sm text-red-700">{problem}</p>}
      <div className="flex flex-wrap justify-between gap-2">
        <Button variant="ghost" size="sm" onClick={() => setRows((all) => [...all, newRow()])}><Plus size={14} aria-hidden />Another branch</Button>
        <Button size="sm" onClick={() => void submit()} disabled={!filled.length} loading={add.isPending}>Add opening stock</Button>
      </div>
    </div></FieldErrors>
  );
}
