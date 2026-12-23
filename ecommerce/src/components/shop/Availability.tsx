/** Stock shown to customers: a few left is worth saying, an exact large count is not. */
export function Availability({ available, purchasable }: { available: number | null; purchasable: boolean }) {
  if (!purchasable) return <span className="pesaa-badge pesaa-badge-neutral">{available === 0 ? "Out of stock" : "Unavailable"}</span>;
  if (available != null && available <= 5) return <span className="pesaa-badge pesaa-badge-warning">Only {available} left</span>;
  return <span className="pesaa-badge pesaa-badge-success">In stock</span>;
}
