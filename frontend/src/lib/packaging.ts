/** Units & packaging: one stock balance in the base unit, shown with its equivalent in whole packages. Display only: Pesaa does not
 *  track sealed packages separately, so "19 Box + 59 pcs" is how 1,199 pieces divide into boxes of 60, not a count of sealed boxes. */

export interface Packaging {
  /** Base units in one package (Product.conversion_factor). 1 = no package. */
  size: number;
  /** The package unit's name, e.g. "Box" (Product.purchase_unit). */
  pack: string | null;
  /** The base unit's short name, e.g. "pcs" (abbreviation, else name). */
  base: string;
}

interface UnitLike { name: string; abbreviation?: string | null }
interface ProductLike { conversion_factor?: number | null; unit?: UnitLike | null; purchase_unit?: UnitLike | null }

export function packagingOf(p: ProductLike): Packaging {
  const size = Number(p.conversion_factor ?? 1) || 1;
  return { size, pack: size !== 1 && p.purchase_unit ? p.purchase_unit.name : null, base: p.unit?.abbreviation || p.unit?.name || "units" };
}

/** Whole packages and what is left over in base units. Negative stock is not broken down. */
export function packBreakdown(qty: number, size: number): { packs: number; loose: number } | null {
  if (!(size > 1) || !(qty >= size)) return null;
  const packs = Math.floor(Math.round(qty * 1000) / Math.round(size * 1000));
  const loose = Math.round((qty - packs * size) * 1000) / 1000;
  return { packs, loose };
}

const n = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 3 });

/** "1,199 pcs (19 Box + 59 pcs)"; "1,200 pcs (20 Box)"; "59 pcs". Without a package: "1,199". */
export function formatPackStock(qty: number, pk: Packaging): string {
  if (!pk.pack) return n(qty);
  const total = `${n(qty)} ${pk.base}`;
  const b = packBreakdown(qty, pk.size);
  if (!b) return total;
  return `${total} (${n(b.packs)} ${pk.pack}${b.loose ? ` + ${n(b.loose)} ${pk.base}` : ""})`;
}
