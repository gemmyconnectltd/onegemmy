"use client";

import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Field, Input } from "@/components/ui/Form";
import { SHORT_EXPIRY_DAYS, batchTotal, daysLeft, newBatch, type BatchDraft } from "@/lib/batches";

/** The batches of one medicine being received: batch number and expiry date, with a quantity each once there is more than one.
 *  `prefix` is the request field they fill, so a message about one of them appears under it (inside `<FieldErrors>`). */
export function BatchLines({ name, rows, onChange, received, unit, prefix = "batches", problem }: {
  name: string; rows: BatchDraft[]; onChange: (rows: BatchDraft[]) => void; received: string | number; unit?: string | null; prefix?: string;
  /** What is wrong with the batches together (they don't add up). */
  problem?: string;
}) {
  const set = (key: string, patch: Partial<BatchDraft>) => onChange(rows.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  const several = rows.length > 1;
  const total = batchTotal(rows), expected = Number(received) || 0;
  return (
    <div role="group" aria-label={`Batches of ${name}`} className="space-y-3">
      {rows.map((r, i) => {
        const days = daysLeft(r.expiry);
        const field = `${prefix}.${i}`;
        return (
          <div key={r.key} className={`grid grid-cols-2 items-start gap-3 ${several ? "sm:grid-cols-[minmax(0,1fr)_10.5rem_7rem_2.25rem]" : "sm:grid-cols-[minmax(0,1fr)_10.5rem]"}`}>
            <Field label="Batch number" required name={`${field}.batch_number`} className="col-span-2 sm:col-span-1">
              <Input value={r.number} maxLength={100} autoComplete="off" placeholder="As printed on the box" className="font-mono" onChange={(e) => set(r.key, { number: e.target.value })} />
            </Field>
            <div className="min-w-0">
              <Field label="Expiry date" required name={`${field}.expiry_date`}>
                <Input type="date" value={r.expiry} onChange={(e) => set(r.key, { expiry: e.target.value })} />
              </Field>
              {days !== null && days >= 0 && days <= SHORT_EXPIRY_DAYS && (
                <p role="status" className="mt-1 text-xs font-medium text-(--warning)">{days === 0 ? "Expires today" : `Expires in ${days} day${days === 1 ? "" : "s"}`}</p>
              )}
            </div>
            {several && (
              <>
                <Field label={unit ? `Quantity (${unit})` : "Quantity"} required name={`${field}.quantity`}>
                  <Input type="number" min="0" step="any" inputMode="decimal" value={r.quantity} placeholder="0" className="font-mono" onChange={(e) => set(r.key, { quantity: e.target.value })} />
                </Field>
                <Button type="button" variant="ghost" size="sm" className="col-span-2 justify-self-end sm:col-span-1 sm:mt-6" aria-label={`Remove batch ${i + 1} of ${name}`}
                  onClick={() => onChange(rows.filter((x) => x.key !== r.key))}><Trash2 size={14} aria-hidden /></Button>
              </>
            )}
          </div>
        );
      })}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button type="button" variant="outline" size="sm"
          // The first batch held everything until now: its quantity becomes a figure to correct.
          onClick={() => onChange([...(several ? rows : rows.map((r) => ({ ...r, quantity: r.quantity || (expected ? String(expected) : "") }))), newBatch()])}>
          <Plus size={14} aria-hidden />Add batch
        </Button>
        {several && <p className={`text-xs tabular-nums ${total === expected ? "text-muted" : "font-medium text-(--error)"}`}>{total.toLocaleString()} of {expected.toLocaleString()} {unit ?? ""} in batches</p>}
      </div>
      {problem && <p role="alert" className="text-xs text-(--error)">{problem}</p>}
    </div>
  );
}

/** Only the month and year on the box: said once per form, not under every date. */
export const MONTH_ONLY_HINT = "If the box shows only a month and year, use the last day of that month.";
