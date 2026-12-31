"use client";

import { useState } from "react";
import { Search } from "lucide-react";
import { Input } from "@/components/ui/Form";
import { useProducts } from "@/lib/api/hooks";
import { money } from "./shared";

export interface PickedProduct { id: string; name: string; cost: number; unit: string | null; stock: number }

/** Search the catalogue (ingredients, drinks, dishes) and pick one. */
export function ProductSearch({ onPick, exclude = [], label = "Find an item", autoFocus = false }: {
  onPick: (p: PickedProduct) => void; exclude?: string[]; label?: string; autoFocus?: boolean;
}) {
  const [term, setTerm] = useState("");
  const products = useProducts(1, 8, term.trim() || undefined, true, { enabled: term.trim().length >= 2 });
  const rows = ((products.data as { items?: { id: string; name: string; cost?: number | null; stock?: number | null; unit?: { name: string } | null }[] } | undefined)?.items ?? [])
    .filter((p) => !exclude.includes(p.id));
  return (
    <div className="relative">
      <label className="sr-only" htmlFor="product-search">{label}</label>
      <Search size={15} className="pointer-events-none absolute left-3 top-2.5 text-muted" aria-hidden />
      <Input id="product-search" autoFocus={autoFocus} className="pl-9" placeholder={`${label} (type 2 letters)`} value={term} onChange={(e) => setTerm(e.target.value)} autoComplete="off" />
      {term.trim().length >= 2 && (
        <ul role="listbox" aria-label="Matching items" className="absolute z-20 mt-1 max-h-64 w-full overflow-y-auto rounded-lg border border-border bg-card py-1 shadow-lg">
          {products.isLoading && <li className="px-3 py-2 text-[13px] text-muted">Searching…</li>}
          {!products.isLoading && rows.length === 0 && <li className="px-3 py-2 text-[13px] text-muted">Nothing matches “{term.trim()}”.</li>}
          {rows.map((p) => (
            <li key={p.id} role="option" aria-selected={false}>
              <button type="button" className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-[13.5px] hover:bg-surface focus-visible:bg-surface focus-visible:outline-none"
                onClick={() => { onPick({ id: p.id, name: p.name, cost: Number(p.cost ?? 0), unit: p.unit?.name ?? null, stock: Number(p.stock ?? 0) }); setTerm(""); }}>
                <span className="min-w-0 truncate font-medium">{p.name}</span>
                <span className="shrink-0 text-[12px] text-muted">{money(Number(p.cost ?? 0))}{p.unit?.name ? ` / ${p.unit.name}` : ""}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
