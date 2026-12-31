"use client";
import { apiErrorMessage, fieldErrorsOf } from "@/lib/api/errors";

import { useState } from "react";
import { PackagePlus, SlidersHorizontal, XCircle } from "lucide-react";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea, FormFooter } from "@/components/ui/Form";
import { batchProblems, newBatch, toBatchInput, useBatchExpiryOn, type BatchInput } from "@/lib/batches";
import { BatchLines, MONTH_ONLY_HINT } from "./BatchLines";
import { Button } from "@/components/ui/Button";
import { SelectWithOther } from "@/components/ui/SelectWithOther";
import { TableScroll } from "@/components/ui/TableScroll";
import { useAuth } from "@/lib/auth";
import { useProductStockByBranch } from "@/lib/api/hooks";

export type RestockMode = "restock" | "adjust";

export interface RestockValues {
  mode: RestockMode;
  qty: number;
  reason: string;
  notes: string;
  newStock?: number;
  /** With warehouses: the branch warehouse the count or delivery is for. */
  warehouseId?: string;
  /** Counting several warehouses at once (an admin on "All branches"): only the ones whose count changed. */
  counts?: { warehouseId: string; label: string; qty: number }[];
  /** Pharmacies: the batches of this delivery. */
  batches?: BatchInput[];
}

/** Sends a stock change: one call, or one per counted warehouse. Stops at the first refusal and says how many were saved. */
export async function applyStockChange(run: (data: { qty: number; mode: string; reason?: string; notes?: string; warehouse_id?: string; batches?: BatchInput[] }) => Promise<unknown>, v: RestockValues) {
  if (!v.counts) return run({ qty: v.qty, mode: v.mode, reason: v.reason, notes: v.notes, warehouse_id: v.warehouseId, ...(v.batches ? { batches: v.batches } : {}) });
  let saved = 0;
  for (const c of v.counts) {
    try {
      await run({ qty: c.qty, mode: "adjust", reason: v.reason, notes: v.notes, warehouse_id: c.warehouseId });
      saved += 1;
    } catch (err) {
      const detail = apiErrorMessage(err, "it was refused");
      throw { detail: `${saved} of ${v.counts.length} saved. ${c.label}: ${detail}` };
    }
  }
}

export interface StockPlace { id: string; label: string; onHand?: number; branchId: string | null; branchName: string; warehouseName: string }

/** Where a stock change may go. Branches are isolated: in a branch, only that branch's own warehouses, including the shared warehouse
 *  it sells from (a branch user can only ever select their own); on "All branches", every branch's and the shared warehouses, labelled. `uses` is false for a business without
 *  warehouses, which keeps one company-wide figure. */
export function useStockPlaces(productId: string | undefined, enabled: boolean) {
  const { activeBranchId } = useAuth();
  const q = useProductStockByBranch(productId, { enabled: enabled && !!productId });
  const uses = !!q.data?.uses_warehouses;
  const places: StockPlace[] = uses ? (q.data?.items ?? [])
    .filter((row) => row.editable && (row.shared ? !activeBranchId : !activeBranchId || row.branch_id === activeBranchId))
    .flatMap((row) => row.warehouses.filter((w) => w.active !== false)
      .map((w) => ({ id: w.id, label: activeBranchId ? w.name : `${row.name} · ${w.name}`, onHand: w.on_hand, branchId: row.branch_id, branchName: row.name, warehouseName: w.name }))) : [];
  // The whole business's stock of this product (every branch this person may see) and how many branches that covers.
  const total = uses ? Number(q.data?.total_on_hand ?? 0) : 0;
  const branchCount = uses ? (q.data?.items ?? []).filter((row) => !row.shared).length : 0;
  return { loading: !!productId && q.isLoading, uses, places, total, branchCount };
}

interface RestockDrawerProps {
  open: boolean;
  /** Lets the form offer the branch's warehouses and show what each holds. */
  productId?: string;
  onClose: () => void;
  productName: string;
  currentStock: number;
  onSubmit: (values: RestockValues) => Promise<void>;
  color?: string;
  initialMode?: RestockMode;
  /** Opened from a branch's figure: its warehouses come first. */
  focusBranchId?: string | null;
  /** The product comes in with a batch number and expiry date (pharmacies). */
  tracksExpiry?: boolean;
}

const RESTOCK_REASONS = ["Purchase from supplier", "Return from customer", "Found in warehouse", "Other"];
const ADJUST_REASONS  = ["Damaged goods", "Theft / loss", "Miscounted", "Expired", "Other"];

export function RestockDrawer({ open, onClose, productId, productName, currentStock, onSubmit, color, initialMode = "restock", focusBranchId, tracksExpiry }: RestockDrawerProps) {
  const [mode, setMode]         = useState<RestockMode>(initialMode);
  const [qty, setQty]           = useState("");
  const [reason, setReason]     = useState(initialMode === "adjust" ? ADJUST_REASONS[0] : RESTOCK_REASONS[0]);
  const [notes, setNotes]       = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError]       = useState<string | null>(null);
  const [batches, setBatches]   = useState(() => [newBatch()]);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const byBatch = useBatchExpiryOn() && !!tracksExpiry && mode === "restock";
  const { uses, places: offered, loading } = useStockPlaces(productId, open);
  const places = focusBranchId ? [...offered.filter((p) => p.branchId === focusBranchId), ...offered.filter((p) => p.branchId !== focusBranchId)] : offered;
  // Several warehouses on offer (an admin on "All branches", or a branch with more than one): count them all in one go.
  const many = mode === "adjust" && uses && places.length > 1;
  const [counts, setCounts] = useState<Record<string, string>>({});
  const changes = places.filter((p) => (counts[p.id] ?? "").trim() !== "" && Number(counts[p.id]) !== (p.onHand ?? 0));
  const countsValid = changes.length > 0 && Object.values(counts).every((v) => v.trim() === "" || Number(v) >= 0);
  const [placeId, setPlaceId] = useState("");
  const chosen = placeId || (places.length === 1 ? places[0].id : "");
  const place = places.find((p) => p.id === chosen);
  // With warehouses the count is for one warehouse of the branch; without, the business keeps one company-wide figure.
  const current = uses ? (place?.onHand ?? 0) : currentStock;
  const scope = uses ? (place ? `in ${place.label}` : "") : "";

  const qtyNum   = Number(qty);
  const newStock = mode === "restock" ? current + qtyNum : qtyNum;
  const diff     = newStock - current;
  const valid    = many ? countsValid : qty.trim() !== "" && qtyNum >= 0 && (mode === "restock" ? qtyNum > 0 : true) && (!uses || !!place);

  const reset = () => {
    setQty(""); setNotes(""); setError(null); setCounts({}); setBatches([newBatch()]); setFieldErrors({});
    setMode(initialMode); setReason(initialMode === "adjust" ? ADJUST_REASONS[0] : RESTOCK_REASONS[0]);
  };

  const handleClose = () => { reset(); onClose(); };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!valid || submitting) return;
    const missing = byBatch ? batchProblems(batches, qty) : {};
    setFieldErrors(missing);
    if (Object.keys(missing).length) { setError(missing.batches ?? "Complete the batch number and expiry date."); return; }
    setError(null);
    setSubmitting(true);
    try {
      await onSubmit(many
        ? { mode, qty: 0, reason, notes, counts: changes.map((p) => ({ warehouseId: p.id, label: p.label, qty: Number(counts[p.id]) })) }
        : { mode, qty: qtyNum, reason, notes, newStock, warehouseId: uses ? place?.id : undefined, ...(byBatch ? { batches: toBatchInput(batches, qty) } : {}) });
      reset();
      onClose();
    } catch (err: unknown) {
      if (err instanceof TypeError) {
        setError("Cannot reach the server. Check your connection.");
      } else {
        setFieldErrors(fieldErrorsOf(err));
        const detail = (err as { detail?: string })?.detail;
        setError(detail || "Something went wrong. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Drawer
      open={open}
      onClose={handleClose}
      title={mode === "restock" ? "Restock Product" : "Adjust Stock"}
      description={productName}
      side="center"
      size={many ? "xl" : "md"}
      footer={
        <form onSubmit={handleSubmit}>
          <FormFooter
            submitLabel={mode === "restock" ? "Add Stock" : many && changes.length ? `Save ${changes.length} count${changes.length === 1 ? "" : "s"}` : "Apply Adjustment"} busy={submitting} busyLabel="Saving…"
            onCancel={handleClose}
            disabled={!valid || submitting}
            color={color}
          />
        </form>
      }
    >
      <div className="p-5 space-y-5">

        {/* Error banner */}
        {error && (
          <div className="flex items-start gap-2.5 px-3.5 py-3 bg-red-50 border border-red-200 rounded-lg">
            <XCircle size={15} className="text-red-500 flex-shrink-0 mt-0.5" />
            <p className="text-sm text-red-700 font-medium">{error}</p>
          </div>
        )}

        {/* Mode toggle */}
        <div className="flex gap-2">
          {([
            { key: "restock", label: "Restock", icon: PackagePlus },
            { key: "adjust",  label: "Adjust",  icon: SlidersHorizontal },
          ] as const).map(({ key, label, icon: Icon }) => (
            <Button
              key={key}
              type="button"
              variant={mode === key ? "primary" : "secondary"}
              color={mode === key ? color : undefined}
              onClick={() => {
                setMode(key);
                setReason(key === "restock" ? RESTOCK_REASONS[0] : ADJUST_REASONS[0]);
                setQty("");
                setError(null);
              }}
              className="flex-1 rounded-lg py-2.5 text-sm"
            >
              <Icon size={14} /> {label}
            </Button>
          ))}
        </div>

        {/* Counting several warehouses: every one on offer with its count now, a box for the new count and the change */}
        {many && (
          <div className="rounded-lg border border-border">
            <TableScroll label="Stock counts">
              <table className="w-full text-left text-sm">
                <thead className="text-xs text-muted"><tr>
                  <th scope="col" className="px-3 py-2 font-medium">Warehouse</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Now</th>
                  <th scope="col" className="w-32 px-3 py-2 font-medium">New count</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Change</th>
                </tr></thead>
                <tbody className="divide-y divide-border">{places.map((p, i) => {
                  const typed = (counts[p.id] ?? "").trim();
                  const change = typed === "" ? null : Number(typed) - (p.onHand ?? 0);
                  return (
                    <tr key={p.id} className={focusBranchId && p.branchId === focusBranchId ? "bg-accent/5" : undefined}>
                      <td className="px-3 py-2 text-foreground">{p.label}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-muted">{(p.onHand ?? 0).toLocaleString()}</td>
                      <td className="px-3 py-1.5">
                        <Input type="number" min="0" inputMode="decimal" aria-label={`New count for ${p.label}`} value={counts[p.id] ?? ""} placeholder={String(p.onHand ?? 0)}
                          autoFocus={i === 0} className="font-mono" onChange={(e) => { setCounts({ ...counts, [p.id]: e.target.value }); setError(null); }} />
                      </td>
                      <td className={`px-3 py-2 text-right tabular-nums ${change == null || change === 0 ? "text-muted" : change > 0 ? "text-accent" : "text-(--error)"}`}>
                        {change == null || change === 0 ? "—" : `${change > 0 ? "+" : ""}${change.toLocaleString()}`}
                      </td>
                    </tr>);
                })}</tbody>
              </table>
            </TableScroll>
            <p className="border-t border-border px-3 py-2 text-xs text-muted">Fill in only the warehouses you counted. Each one is saved as its own adjustment, with the reason below.</p>
          </div>
        )}

        {/* Which warehouse of the branch: asked only when the branch has more than one */}
        {!many && uses && places.length > 1 && (
          <Field label="Warehouse" required>
            <Select value={chosen} onChange={(e) => { setPlaceId(e.target.value); setError(null); }}>
              <option value="">Choose a warehouse…</option>
              {places.map((p) => <option key={p.id} value={p.id}>{p.label}{p.onHand != null ? ` (${p.onHand} in stock)` : ""}</option>)}
            </Select>
          </Field>
        )}
        {uses && !loading && places.length === 0 && (
          <p role="alert" className="rounded-lg border border-(--warning)/30 bg-(--warning)/10 px-3 py-2 text-sm text-foreground">This branch has no warehouse of its own yet. Add one under Inventory › Warehouses first.</p>
        )}

        {/* Current stock info */}
        {!many && <>
        <div className="bg-surface rounded-lg px-4 py-3 flex items-center justify-between gap-3">
          <span className="text-xs text-muted font-medium">Current stock {scope}</span>
          <span className="text-sm font-bold text-foreground tabular-nums">{uses && !place ? "—" : `${current} units`}</span>
        </div>

        {/* Qty input */}
        <Field
          label={mode === "restock" ? "Quantity to add" : `New stock count ${scope}`}
          required
          hint={
            mode === "restock"
              ? `New total will be ${qty ? newStock : "—"} units`
              : qty
              ? `${diff >= 0 ? "+" : ""}${diff} units (${diff >= 0 ? "increase" : "decrease"})`
              : undefined
          }
        >
          <Input
            type="number"
            min={mode === "restock" ? "1" : "0"}
            value={qty}
            onChange={(e) => { setQty(e.target.value); setError(null); }}
            placeholder={mode === "restock" ? "e.g. 50" : `e.g. ${current}`}
            autoFocus
            className="font-mono"
          />
        </Field>
        </>}

        {byBatch && (
          <FieldErrors errors={fieldErrors}>
            <BatchLines name={productName} rows={batches} received={qty} problem={fieldErrors.batches} onChange={(rows) => { setBatches(rows); setFieldErrors({}); setError(null); }} />
            <p className="text-xs text-muted">{MONTH_ONLY_HINT}</p>
          </FieldErrors>
        )}

        {/* Reason */}
        <Field label="Reason">
          <SelectWithOther
            key={mode}
            options={mode === "restock" ? RESTOCK_REASONS : ADJUST_REASONS}
            value={reason}
            onChange={setReason}
            placeholder="e.g. Vendor sample"
          />
        </Field>

        {/* Notes */}
        <Field label="Notes (optional)">
          <Textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Any additional details..."
            rows={3}
          />
        </Field>

        {/* Preview */}
        {!many && qty && valid && (
          <div className={`rounded-lg px-4 py-3 border ${
            mode === "restock" || diff >= 0
              ? "bg-emerald-50 border-emerald-200"
              : "bg-amber-50 border-amber-200"
          }`}>
            <p className="text-xs font-semibold text-foreground/70 mb-1">Stock after this action</p>
            <p className={`text-xl font-extrabold tabular-nums ${
              mode === "restock" || diff >= 0 ? "text-emerald-700" : "text-amber-700"
            }`}>
              {newStock} <span className="text-sm font-medium">units</span>
            </p>
          </div>
        )}
      </div>
    </Drawer>
  );
}
