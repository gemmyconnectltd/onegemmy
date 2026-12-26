"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Form";
import { useMyBranches, useOpeningStock, useProductPrices } from "@/lib/api/hooks";
import { toast } from "@/lib/feedback";

type Row = { branch: string; unit: string; qty: string };

/** Opening stock per branch, counted in any of the product's units: "3 Carton" in Kigali is 18 Piece in Kigali only.
 *  Stock is always kept in the base unit; each line is booked in that branch as "Opening stock". */
export function OpeningStockPanel({ productId }: { productId: string }) {
  const branches = useMyBranches().data?.items ?? [];
  const units = useProductPrices(productId).data?.lines ?? [];
  const add = useOpeningStock();
  const [rows, setRows] = useState<Row[]>([{ branch: "", unit: "", qty: "" }]);
  const [problem, setProblem] = useState<string | null>(null);
  const base = units[0]?.base_unit ?? "units";
  const sizeOf = (unit: string) => units.find((u) => (u.packaging_id ?? "") === unit)?.units_per_package ?? 1;
  const filled = rows.filter((r) => r.branch && Number(r.qty) > 0);

  const submit = async () => {
    setProblem(null);
    try {
      await add.mutateAsync({ id: productId, entries: filled.map((r) => ({ branch_id: r.branch, packaging_id: r.unit || null, quantity: Number(r.qty) })) });
      setRows([{ branch: "", unit: "", qty: "" }]);
      toast("Opening stock added", "success");
    } catch (cause) {
      setProblem(apiErrorMessage(cause, "The opening stock wasn't added. Please try again."));
    }
  };

  return (
    <div className="space-y-2">
      {rows.map((r, i) => {
        const set = (patch: Partial<Row>) => setRows((all) => all.map((x, j) => (j === i ? { ...x, ...patch } : x)));
        const total = Number(r.qty) > 0 ? Number(r.qty) * sizeOf(r.unit) : 0;
        return (
          <div key={i} className="grid grid-cols-2 items-center gap-2 sm:grid-cols-[minmax(0,1fr)_9rem_7rem_minmax(0,8rem)_auto]">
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
        );
      })}
      {problem && <p role="alert" className="text-sm text-red-700">{problem}</p>}
      <div className="flex flex-wrap justify-between gap-2">
        <Button variant="ghost" size="sm" onClick={() => setRows((all) => [...all, { branch: "", unit: "", qty: "" }])}><Plus size={14} aria-hidden />Another branch</Button>
        <Button size="sm" onClick={() => void submit()} disabled={!filled.length} loading={add.isPending}>Add opening stock</Button>
      </div>
    </div>
  );
}
