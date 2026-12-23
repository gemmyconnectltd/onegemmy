"use client";
import Link from "next/link";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useShortSales } from "@/lib/api/saleOptions";

/** The short-stock report: refills and exchanges sold while a material showed short (allowed by "Allow refills when stock shows short"),
 *  and the materials whose stock is now below zero, so someone counts them and records what was really used. */
export function ShortStockReport() {
  const q = useShortSales();
  const data = q.data;
  const qty = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 3 });
  return (
    <section className="space-y-3 rounded-xl border border-border bg-card p-4 sm:p-5" aria-labelledby="short-stock-title">
      <div>
        <h2 id="short-stock-title" className="text-sm font-semibold text-foreground">Short-stock report</h2>
        <p className="mt-0.5 text-sm text-muted">Refills and exchanges sold while a material showed short, and materials now below zero. Count them and
          correct the stock so the books match what is on the floor.</p>
      </div>
      {!data || (data.lines.length === 0 && data.negative_stock.length === 0)
        ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty title="Nothing sold short"
            hint="Sales made while a material showed short appear here." rows={2} />
        : <>
          {data.negative_stock.length > 0 && <TableScroll mobileLayout="cards" label="Materials below zero">
            <table className="w-full text-sm">
              <thead className="bg-surface text-left text-xs text-muted"><tr>
                <th className="px-3 py-2 font-medium">Material below zero</th><th className="px-3 py-2 font-medium">SKU</th>
                <th className="px-3 py-2 text-right font-medium">Stock</th></tr></thead>
              <tbody className="divide-y divide-border">{data.negative_stock.map((m) => (
                <tr key={m.product_id}><td className="px-3 py-2 font-medium">{m.name}</td><td className="px-3 py-2 text-muted">{m.sku ?? ""}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-(--error)">{qty(m.stock)}</td></tr>))}</tbody>
            </table>
          </TableScroll>}
          {data.lines.length > 0 && <TableScroll mobileLayout="cards" label="Sales made short">
            <table className="w-full text-sm">
              <thead className="bg-surface text-left text-xs text-muted"><tr>
                <th className="px-3 py-2 font-medium">Sale</th><th className="px-3 py-2 font-medium">Item</th>
                <th className="px-3 py-2 text-right font-medium">Qty</th><th className="px-3 py-2 font-medium">Short</th></tr></thead>
              <tbody className="divide-y divide-border">{data.lines.map((l, i) => (
                <tr key={`${l.order_id}-${i}`}>
                  <td className="px-3 py-2"><Link className="font-mono text-accent hover:underline" href={`/sales/orders/${l.order_id}`}>{l.order_number}</Link>
                    <span className="block text-[11px] text-muted">{l.ordered_at ? new Date(l.ordered_at).toLocaleString() : ""}{l.status === "Cancelled" ? " · voided" : ""}</span></td>
                  <td className="px-3 py-2">{l.product_name}{l.option_name ? ` · ${l.option_name}` : ""}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{qty(l.quantity)}</td>
                  <td className="px-3 py-2 text-xs">{l.short.map((s) => <span key={s.name} className="block">{s.name}: {qty(s.short_by)} short
                    <span className="text-muted"> ({qty(s.on_hand)} on hand, {qty(s.needed)} needed)</span></span>)}</td>
                </tr>))}</tbody>
            </table>
          </TableScroll>}
        </>}
    </section>
  );
}
