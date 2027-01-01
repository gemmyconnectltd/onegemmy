import type { InsuranceCard } from "@/lib/api/insurance";

type Card = Pick<InsuranceCard, "id" | "unusable_reason"> & Partial<Pick<InsuranceCard, "replaced_at">>;

/** What the cashier chose for this sale: a card, "No insurance" (null), or nothing yet (undefined). */
export type InsuranceChoice = string | null | undefined;

export const usableCards = <T extends Card>(cards: T[] | undefined): T[] => (cards ?? []).filter((c) => !c.unusable_reason);

/** The card the sale uses: the cashier's choice (unless that card was replaced since), else the customer's card when they have exactly one that can be used. */
export function cardForSale(choice: InsuranceChoice, cards: Card[] | undefined): string | null {
  if (choice !== undefined && !(cards ?? []).some((c) => c.id === choice && c.replaced_at)) return choice;
  const usable = usableCards(cards);
  return usable.length === 1 ? usable[0].id : null;
}
