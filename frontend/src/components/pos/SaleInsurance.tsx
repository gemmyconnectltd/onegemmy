"use client";

import { useState } from "react";
import { CardForm } from "@/components/insurance/CardForm";
import { InsurerTile } from "@/components/insurance/InsurerTile";
import { day, percent } from "@/components/insurance/shared";
import { Select } from "@/components/ui/Form";
import { useCustomerCards, useInsurers, usePlans, type Insurer, type Preview } from "@/lib/api/insurance";
import { apiErrorMessage } from "@/lib/api/errors";
import { useCan } from "@/lib/can";

const retryClass = "font-semibold underline";

/** Who pays for this sale: every insurer the business works with, always in view. It starts at "No insurance": using a card is the
 *  cashier's choice, sale by sale. Picking an insurer uses the customer's card with it, or opens the form to add one. */
export function SaleInsurance({ customerId, customerName, value, onChange, preview, checking, error, onRetry, onNeedCustomer, disabled }: {
  customerId: string | null; customerName: string; value: string | null; onChange: (cardId: string | null) => void;
  preview?: Preview; checking: boolean; error?: unknown; onRetry: () => void; onNeedCustomer: () => void; disabled?: boolean;
}) {
  const can = useCan();
  const canAdd = can("insurance", "create");
  const insurers = useInsurers(true);
  const plans = usePlans({ active: true }, 1, 200, (insurers.data ?? []).some((p) => p.plans > 0));
  const cards = useCustomerCards(customerId);
  /** The card form: for one insurer, or for any ("any"). */
  const [adding, setAdding] = useState<Insurer | "any" | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const list = cards.data ?? [];
  const usable = (providerId: string) => list.filter((c) => c.provider_id === providerId && !c.unusable_reason).sort((a, b) => Number(b.is_primary) - Number(a.is_primary));
  const chosen = list.find((c) => c.id === value);
  const alternatives = chosen ? usable(chosen.provider_id) : [];

  /** The share on the tile: the customer's own card, else the range over the insurer's plans, else its default. */
  const share = (p: Insurer) => {
    const card = chosen?.provider_id === p.id ? chosen : usable(p.id)[0];
    if (card) return percent(card.effective_coverage_percent);
    const shares = p.plans ? (plans.data?.items ?? []).filter((x) => x.provider_id === p.id).map((x) => Number(x.coverage_percent)) : [];
    if (!shares.length) return percent(p.coverage_percent);
    const low = Math.min(...shares), high = Math.max(...shares);
    return low === high ? percent(low) : `${low}–${percent(high)}`;
  };

  const pick = (p: Insurer) => {
    setNotice(null);
    if (!customerId) { setNotice(`Choose the customer first, then ${p.name}.`); onNeedCustomer(); return; }
    const card = usable(p.id)[0];
    if (card) { onChange(card.id); return; }
    const refused = list.find((c) => c.provider_id === p.id)?.unusable_reason;
    if (refused) { setNotice(`${customerName}'s ${p.name} card can't be used: ${refused}`); return; }
    if (canAdd) setAdding(p);
    else setNotice(`${customerName} has no ${p.name} card. Ask someone who can add insurance cards.`);
  };

  return (
    <section aria-label="Insurance for this sale" className="mb-3 space-y-2 border-b border-border pb-3 not-first:pt-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-foreground">Insurance</h3>
        {canAdd && customerId && <button type="button" disabled={disabled} onClick={() => { setNotice(null); setAdding("any"); }} className="text-xs font-semibold text-accent hover:underline focus-visible:outline-2 focus-visible:outline-accent">+ Add card</button>}
      </div>
      {insurers.isError ? <p role="alert" className="text-xs text-red-600">{apiErrorMessage(insurers.error, "The insurers could not be loaded.")} <button type="button" className={retryClass} onClick={() => void insurers.refetch()}>Try again</button></p>
        : insurers.isLoading ? <p role="status" className="text-xs text-muted">Loading insurers…</p>
        : <div role="group" aria-label="Insurer" className="grid grid-cols-3 gap-2">
            {(insurers.data ?? []).map((p) => <InsurerTile key={p.id} id={p.id} name={p.name} note={share(p)} selected={chosen?.provider_id === p.id} disabled={disabled || (!!customerId && cards.isLoading)} onSelect={() => pick(p)} />)}
            <InsurerTile id={null} name="No insurance" note="Pays all" selected={!value} disabled={disabled} onSelect={() => { setNotice(null); onChange(null); }} />
          </div>}
      {cards.isError && <p role="alert" className="text-xs text-red-600">{apiErrorMessage(cards.error, "The customer's insurance cards could not be loaded.")} <button type="button" className={retryClass} onClick={() => void cards.refetch()}>Try again</button></p>}
      {notice && <p role="status" className="text-xs font-medium text-amber-700 dark:text-amber-300">{notice}</p>}
      {chosen && (alternatives.length > 1
        ? <Select aria-label={`${chosen.provider_name} card`} value={chosen.id} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
            {alternatives.map((c) => <option key={c.id} value={c.id}>{[c.plan_name, c.member_number].filter(Boolean).join(" · ")}</option>)}
          </Select>
        : <p className="text-xs text-muted">Card <span className="font-mono">{chosen.member_number}</span>{chosen.plan_name ? ` · ${chosen.plan_name}` : ""}{chosen.expires_on ? ` · until ${day(chosen.expires_on)}` : ""}</p>)}
      {value && (error ? <p role="alert" className="text-xs text-red-600">{apiErrorMessage(error, "The insurer's share could not be calculated.")} <button type="button" className={retryClass} onClick={onRetry}>Try again</button></p>
        : checking ? <p role="status" className="text-xs text-muted">Calculating the insurer&apos;s share…</p>
        : preview?.sale_capped ? <p className="text-xs text-muted">The insurer&apos;s limit for one sale is reached.</p> : null)}
      {adding && customerId && <CardForm card={null} insurer={adding === "any" ? undefined : adding} patient={{ id: customerId, name: customerName }} onClose={() => setAdding(null)}
        onSaved={(card) => { if (card.unusable_reason) setNotice(`The card is saved but can't be used: ${card.unusable_reason}`); else onChange(card.id); }} />}
    </section>
  );
}
