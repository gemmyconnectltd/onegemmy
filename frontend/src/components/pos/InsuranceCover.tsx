"use client";

import { useState } from "react";
import { Plus, ShieldPlus } from "lucide-react";
import { CardForm } from "@/components/insurance/CardForm";
import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Form";
import { useInsuranceCards, type InsuranceCard } from "@/lib/api/insurance";
import { useAuth } from "@/lib/auth";

/** The insurer's share of a sale, rounded as the server rounds it (to the cent). */
export const insurerShare = (total: number, card: InsuranceCard | null) =>
  card ? Math.round(total * card.effective_coverage_percent) / 100 : 0;

/** At the till: bill part of the sale to the patient's insurance card. The patient then pays only the co-pay. */
export function InsuranceCover({ customerId, customerName, total, card, onCard, money }: {
  customerId: string | null; customerName: string; total: number; card: InsuranceCard | null; onCard: (card: InsuranceCard | null) => void;
  money: (amount: number) => string;
}) {
  const { hasPermission } = useAuth();
  const cards = useInsuranceCards({ customer_id: customerId ?? undefined }, !!customerId);
  const [adding, setAdding] = useState(false);
  const usable = (cards.data ?? []).filter((c) => c.is_active && !c.expired);
  const insured = insurerShare(total, card);
  if (!customerId) {
    return <p className="mb-2 flex items-center gap-1.5 text-xs text-muted"><ShieldPlus size={13} aria-hidden />Choose the patient to bill their insurance.</p>;
  }
  return (
    <div className="mb-2 rounded-lg border border-border px-3 py-2">
      <div className="flex items-center gap-2">
        <ShieldPlus size={15} className="shrink-0 text-primary" aria-hidden />
        <Select aria-label="Insurance card" className="h-8 min-w-0 flex-1 text-sm" value={card?.id ?? ""} disabled={cards.isLoading}
          onChange={(e) => onCard(usable.find((c) => c.id === e.target.value) ?? null)}>
          <option value="">{cards.isLoading ? "Loading cards…" : usable.length ? "No insurance (patient pays all)" : "No insurance card"}</option>
          {usable.map((c) => <option key={c.id} value={c.id}>{c.provider_name} · {c.member_number} · {c.effective_coverage_percent}%</option>)}
        </Select>
        {hasPermission("insurance:create") && <Button type="button" size="sm" variant="outline" onClick={() => setAdding(true)} aria-label="Add an insurance card"><Plus size={14} aria-hidden /></Button>}
      </div>
      {cards.isError && <p className="mt-1 text-xs text-(--danger)">Couldn&apos;t load the insurance cards. <button type="button" className="underline" onClick={() => void cards.refetch()}>Try again</button></p>}
      {card && (
        <dl className="mt-2 space-y-0.5 text-xs">
          <div className="flex justify-between"><dt className="text-muted">{card.provider_name} pays ({card.effective_coverage_percent}%)</dt><dd className="tabular-nums">{money(insured)}</dd></div>
          <div className="flex justify-between font-semibold"><dt>Patient pays (co-pay)</dt><dd className="tabular-nums">{money(Math.round((total - insured) * 100) / 100)}</dd></div>
        </dl>
      )}
      {adding && <CardForm card={null} patient={{ id: customerId, name: customerName }} onClose={() => setAdding(false)} onSaved={(saved) => onCard(saved)} />}
    </div>
  );
}
