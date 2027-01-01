import type { TillLot } from "@/lib/api/lots";

interface Line { product_id?: string | null; variant_id?: string | null; qty: number; units_per_package?: number | null; sale_option_id?: string | null }
export interface BatchTake { number: string; expires: string | null; daysLeft: number | null; take: number }

/** Which batches each cart line takes, as the server will: the batch that expires first, then the next. Two lines of one medicine share
 *  its batches. Stock with no batch recorded goes last and is not named. */
export function batchesForCart(cart: Line[], lots: TillLot[]): BatchTake[][] {
  const left = lots.map((l) => l.remaining);
  return cart.map((line) => {
    if (!line.product_id || line.sale_option_id) return [];
    let want = line.qty * (line.units_per_package || 1);
    const takes: BatchTake[] = [];
    lots.forEach((lot, i) => {
      if (lot.product_id !== line.product_id || (lot.variant_id ?? null) !== (line.variant_id ?? null)) return;
      const take = Math.round(Math.min(want, left[i]) * 1000) / 1000;
      if (take <= 0) return;
      left[i] -= take; want -= take;
      takes.push({ number: lot.batch_number, expires: lot.expiry_date, daysLeft: lot.days_left, take });
    });
    return takes;
  });
}
