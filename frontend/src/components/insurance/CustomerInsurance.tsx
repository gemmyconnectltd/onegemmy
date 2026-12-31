"use client";

import { useState } from "react";
import { Plus, ShieldPlus } from "lucide-react";
import { CardForm } from "@/components/insurance/CardForm";
import { Badge, day, percent } from "@/components/insurance/shared";
import { Button } from "@/components/ui/Button";
import { LoadError } from "@/components/ui/LoadState";
import { useCustomerCards, type InsuranceCard } from "@/lib/api/insurance";
import { useCan } from "@/lib/can";
import { useInsuranceOn } from "@/lib/insurance";

/** A customer's insurance cards, on their profile and in their details. Most customers have none, and pay 100% themselves. */
export function CustomerInsurancePanel({ customerId, customerName }: { customerId: string; customerName: string }) {
  const on = useInsuranceOn();
  const can = useCan();
  const cards = useCustomerCards(customerId, on);
  const [open, setOpen] = useState<InsuranceCard | "new" | null>(null);
  if (!on) return null;
  return (
    <section aria-label="Insurance" className="rounded-xl border border-border bg-card p-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="pesaa-card-title flex items-center gap-2"><ShieldPlus size={15} className="text-primary" aria-hidden />Insurance</h2>
        {can("insurance", "create") && <Button size="sm" variant="outline" onClick={() => setOpen("new")}><Plus size={14} aria-hidden />Add card</Button>}
      </div>
      {cards.isError ? <div className="mt-3"><LoadError error={cards.error} onRetry={() => void cards.refetch()} /></div>
        : cards.isLoading ? <p className="mt-2 text-xs text-muted">Loading…</p>
        : !cards.data?.length ? <p className="mt-2 text-xs text-muted">No insurance. This customer pays 100% of their purchases.</p>
        : <ul className="mt-3 divide-y divide-border">
            {cards.data.map((card) => (
              <li key={card.id} className="flex items-start justify-between gap-3 py-2.5 text-sm first:pt-0 last:pb-0">
                <div className="min-w-0">
                  <p className="font-medium">{[card.provider_name, card.plan_name].filter(Boolean).join(" · ")}</p>
                  <p className="text-xs text-muted">Card <span className="font-mono">{card.member_number}</span> · Insurer pays {percent(card.effective_coverage_percent)} by default{card.expires_on ? ` · Until ${day(card.expires_on)}` : ""}</p>
                  <p className="mt-1 flex flex-wrap gap-1.5">
                    {card.is_primary && card.is_active && <Badge tone="neutral">Main card</Badge>}
                    {card.unusable_reason ? <span className="pesaa-badge pesaa-badge-warning whitespace-normal">{card.unusable_reason}</span> : <Badge tone="success">Can be used</Badge>}
                  </p>
                </div>
                {can("insurance", "update") && <Button size="sm" variant="outline" onClick={() => setOpen(card)}>Edit</Button>}
              </li>
            ))}
          </ul>}
      {open && <CardForm card={open === "new" ? null : open} patient={{ id: customerId, name: customerName }} onClose={() => setOpen(null)} />}
    </section>
  );
}
