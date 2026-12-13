/** How a line's quantity reads everywhere (sales, receipts, purchases, receiving, movements): as it was sold or bought.
 *  A package line: "1 Bundle (30 kg)"; a loose line: "30 kg" (or "30" without a unit). Stock always counts base units. */
export function lineQuantity(line: {
  quantity: number | string;
  package_quantity?: number | string | null;
  unit_name?: string | null;
  units_per_package?: number | string | null;
}, baseUnit?: string | null): string {
  const n = (v: number | string) => Number(v).toLocaleString(undefined, { maximumFractionDigits: 3 });
  const base = (v: number | string) => `${n(v)}${baseUnit ? ` ${baseUnit}` : ""}`;
  if (line.unit_name && line.package_quantity != null && Number(line.package_quantity) > 0) {
    const size = line.units_per_package != null ? Number(line.units_per_package) : null;
    const inBase = size ? Number(line.package_quantity) * size : Number(line.quantity);
    return `${n(line.package_quantity)} ${line.unit_name} (${base(inBase)})`;
  }
  return base(line.quantity);
}

/** A purchase quantity in the unit it was ordered in: "3 Carton (18)" for 3 cartons of 6, or "18" loose. */
export function purchaseQuantity(quantity: number | string, line: { unit_name?: string | null; stock_factor?: number | string | null }): string {
  const n = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 3 });
  const qty = Number(quantity);
  const factor = line.stock_factor == null ? 1 : Number(line.stock_factor);
  if (!line.unit_name) return n(qty);
  return factor && factor !== 1 ? `${n(qty)} ${line.unit_name} (${n(qty * factor)})` : `${n(qty)} ${line.unit_name}`;
}
