"use client";

import { useState } from "react";
import { ShieldPlus } from "lucide-react";
import { CardForm } from "@/components/insurance/CardForm";
import { percent } from "@/components/insurance/shared";
import { Select } from "@/components/ui/Form";
import { useCustomerCards, type Preview } from "@/lib/api/insurance";
import { apiErrorMessage } from "@/lib/api/errors";
import { useCan } from "@/lib/can";

/** Who pays for this sale. It always starts at "No insurance": using a card is the cashier's choice, sale by sale. */
export function SaleInsurance({ customerId, customerName, value, onChange, preview, checking, error, onRetry, money, disabled }: {
  customerId: string; customerName: string; value: string | null; onChange: (cardId: string | null) => void;
  preview?: Preview; checking: boolean; error?: unknown; onRetry: () => void; money: (v: number) => string; disabled?: boolean;
}) {
  const can = useCan();
  const cards = useCustomerCards(customerId);
  const [adding, setAdding] = useState(false);
  const canAdd = can("insurance", "create");
  const list = cards.data ?? [];
  if (cards.isLoading || (!list.length && !canAdd && !cards.isError)) return null;
  const covered = preview?.lines.filter((l) => Number(l.insurer_amount) > 0).length ?? 0;
  return (
    <section aria-label="Insurance for this sale" className="my-2 space-y-1.5 rounded-xl border border-border bg-surface p-2.5">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor="pos-insurance" className="flex items-center gap-1.5 text-xs font-semibold"><ShieldPlus size={14} className="text-primary" aria-hidden />Insurance</label>
        {canAdd && <button type="button" disabled={disabled} onClick={() => setAdding(true)} className="text-xs font-semibold text-accent hover:underline focus-visible:outline-2 focus-visible:outline-accent">Add card</button>}
      </div>
      {cards.isError ? <p role="alert" className="text-xs text-red-600">{apiErrorMessage(cards.error, "The insurance cards could not be loaded.")} <button type="button" className="font-semibold underline" onClick={() => void cards.refetch()}>Try again</button></p>
        : list.length > 0 && <Select id="pos-insurance" value={value ?? ""} disabled={disabled} onChange={(e) => onChange(e.target.value || null)}>
            <option value="">No insurance: customer pays 100%</option>
            {list.map((c) => <option key={c.id} value={c.id} disabled={!!c.unusable_reason}>{[c.provider_name, c.plan_name, c.member_number].filter(Boolean).join(" · ")}{c.unusable_reason ? ` (${c.unusable_reason})` : ""}</option>)}
          </Select>}
      {value && (error ? <p role="alert" className="text-xs text-red-600">{apiErrorMessage(error, "The insurer's share could not be calculated.")} <button type="button" className="font-semibold underline" onClick={onRetry}>Try again</button></p>
        : checking || !preview ? <p role="status" className="text-xs text-muted">Calculating the insurer&apos;s share…</p>
        : <details className="text-xs text-muted">
            <summary className="cursor-pointer">{Number(preview.insurer_amount) > 0 ? <>Insurer pays <strong className="text-foreground">{money(Number(preview.insurer_amount))}</strong> on {covered} of {preview.lines.length} item{preview.lines.length === 1 ? "" : "s"}</> : "This insurance covers none of these items: the customer pays 100%."}{preview.sale_capped && " (limit per sale reached)"}</summary>
            <ul className="mt-1.5 space-y-1">{preview.lines.map((l, i) => <li key={i} className="flex justify-between gap-3"><span className="min-w-0 truncate">{l.product_name} · {percent(l.percent)}{l.capped ? " (limit)" : ""}</span><span className="shrink-0 tabular-nums">{money(Number(l.insurer_amount))}</span></li>)}</ul>
          </details>)}
      {adding && <CardForm card={null} patient={{ id: customerId, name: customerName }} onClose={() => setAdding(false)} onSaved={(card) => { if (!card.unusable_reason) onChange(card.id); }} />}
    </section>
  );
}
