"use client";

import { useState } from "react";
import { PackagePlus, SlidersHorizontal, XCircle } from "lucide-react";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, Textarea, FormFooter } from "@/components/ui/Form";
import { Button } from "@/components/ui/Button";
import { SelectWithOther } from "@/components/ui/SelectWithOther";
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
}

export interface StockPlace { id: string; label: string; onHand?: number }

/** Where a stock change may go. Branches are isolated: in a branch, only that branch's own warehouses (a branch user can only ever
 *  select their own); on "All branches", every branch's, labelled with the branch. `uses` is false for a business without
 *  warehouses, which keeps one company-wide figure. */
export function useStockPlaces(productId: string | undefined, enabled: boolean) {
  const { activeBranchId } = useAuth();
  const q = useProductStockByBranch(productId, { enabled: enabled && !!productId });
  const uses = !!q.data?.uses_warehouses;
  const places: StockPlace[] = uses ? (q.data?.items ?? [])
    .filter((row) => !row.shared && row.editable && (!activeBranchId || row.branch_id === activeBranchId))
    .flatMap((row) => row.warehouses.filter((w) => w.active !== false)
      .map((w) => ({ id: w.id, label: activeBranchId ? w.name : `${row.name} · ${w.name}`, onHand: w.on_hand }))) : [];
  return { loading: !!productId && q.isLoading, uses, places };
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
}

const RESTOCK_REASONS = ["Purchase from supplier", "Return from customer", "Found in warehouse", "Other"];
const ADJUST_REASONS  = ["Damaged goods", "Theft / loss", "Miscounted", "Expired", "Other"];

export function RestockDrawer({ open, onClose, productId, productName, currentStock, onSubmit, color, initialMode = "restock" }: RestockDrawerProps) {
  const [mode, setMode]         = useState<RestockMode>(initialMode);
  const [qty, setQty]           = useState("");
  const [reason, setReason]     = useState(initialMode === "adjust" ? ADJUST_REASONS[0] : RESTOCK_REASONS[0]);
  const [notes, setNotes]       = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError]       = useState<string | null>(null);
  const { uses, places, loading } = useStockPlaces(productId, open);
  const [placeId, setPlaceId] = useState("");
  const chosen = placeId || (places.length === 1 ? places[0].id : "");
  const place = places.find((p) => p.id === chosen);
  // With warehouses the count is for one warehouse of the branch; without, the business keeps one company-wide figure.
  const current = uses ? (place?.onHand ?? 0) : currentStock;
  const scope = uses ? (place ? `in ${place.label}` : "") : "";

  const qtyNum   = Number(qty);
  const newStock = mode === "restock" ? current + qtyNum : qtyNum;
  const diff     = newStock - current;
  const valid    = qty.trim() !== "" && qtyNum >= 0 && (mode === "restock" ? qtyNum > 0 : true) && (!uses || !!place);

  const reset = () => {
    setQty(""); setNotes(""); setError(null);
    setMode(initialMode); setReason(initialMode === "adjust" ? ADJUST_REASONS[0] : RESTOCK_REASONS[0]);
  };

  const handleClose = () => { reset(); onClose(); };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!valid || submitting) return;
    setError(null);
    setSubmitting(true);
    try {
      await onSubmit({ mode, qty: qtyNum, reason, notes, newStock, warehouseId: uses ? place?.id : undefined });
      reset();
      onClose();
    } catch (err: unknown) {
      if (err instanceof TypeError) {
        setError("Cannot reach the server. Check your connection.");
      } else {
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
      size="md"
      footer={
        <form onSubmit={handleSubmit}>
          <FormFooter
            submitLabel={mode === "restock" ? "Add Stock" : "Apply Adjustment"} busy={submitting} busyLabel="Saving…"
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

        {/* Which warehouse of the branch: asked only when the branch has more than one */}
        {uses && places.length > 1 && (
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
        {qty && valid && (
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
