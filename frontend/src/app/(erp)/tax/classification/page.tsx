"use client";

import Link from "next/link";
import { useState } from "react";
import { Tags } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { Pagination } from "@/components/ui/Pagination";
import { StatCard } from "@/components/ui/StatCard";
import { TableWrap } from "@/components/ui/Table";
import { VatClassifyDrawer } from "@/components/inventory/VatClassifyDrawer";
import { Badge, Empty, TaxPageHeader, shortDate, TAX_TABLE } from "@/components/tax/shared";
import { useProductVatSummary, useProducts } from "@/lib/api/hooks";
import { PRODUCT_VAT_OPTIONS } from "@/lib/api/inventory";

const LABEL: Record<string, string> = Object.fromEntries(PRODUCT_VAT_OPTIONS.map((o) => [o.value, o.label]));
const CARDS: [string, string][] = [["not_reviewed", "Not reviewed"], ["standard", "Standard-rated"], ["zero_rated", "Zero-rated"], ["exempt", "Exempt"], ["out_of_scope", "Out of scope"]];

/** Product Classification: the VAT treatment each product sells with (the same classification as Inventory → Products; sales
 *  already recorded keep the VAT they were sold with). */
export default function TaxClassificationPage() {
  const [vat, setVat] = useState("not_reviewed");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [selected, setSelected] = useState<string[]>([]);
  const [classifying, setClassifying] = useState(false);
  const summary = useProductVatSummary();
  const q = useProducts(page, pageSize, search || undefined, true, undefined, undefined, undefined, vat || undefined);
  const counts = summary.data?.counts ?? {};
  const canClassify = summary.data?.can_classify ?? false;
  const items = q.data?.items ?? [];
  const toggle = (id: string) => setSelected(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);
  if (q.isError) return <LoadError title="Could not load products" error={q.error} onRetry={() => q.refetch()} />;
  return (
    <>
      <TaxPageHeader title="Product Classification" description="The VAT treatment each product sells with. Products not reviewed are priced as standard-rated, as before.">
        {canClassify && <Button disabled={!selected.length} onClick={() => setClassifying(true)}><Tags aria-hidden />Set VAT treatment{selected.length ? ` (${selected.length})` : ""}</Button>}
      </TaxPageHeader>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {CARDS.map(([key, label]) => (
          <StatCard key={key} label={label} icon={Tags} tone={key === "not_reviewed" && (counts[key] ?? 0) > 0 ? "warning" : "default"} loading={!summary.data} value={String(counts[key] ?? 0)} />))}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="VAT treatment"><Select value={vat} onChange={(e) => { setVat(e.target.value); setPage(1); setSelected([]); }}>
          <option value="">All products</option><option value="not_reviewed">Not reviewed</option>{PRODUCT_VAT_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</Select></Field>
        <Field label="Search"><Input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Name, SKU or barcode" /></Field>
      </div>
      {!q.data ? <Skeleton className="h-64" /> : !items.length ? <Empty>No products match.</Empty> : (
        <TableWrap className={TAX_TABLE}>
          <table>
            <thead><tr>{canClassify && <th><input type="checkbox" aria-label="Select all on this page" checked={items.every((p) => selected.includes(p.id))}
              onChange={(e) => setSelected(e.target.checked ? [...new Set([...selected, ...items.map((p) => p.id)])] : selected.filter((id) => !items.some((p) => p.id === id)))} /></th>}
              <th>Product</th><th>SKU</th><th>VAT treatment</th><th>Tax code</th><th>Reason</th><th>Reviewed</th></tr></thead>
            <tbody>{items.map((p) => (
              <tr key={p.id}>{canClassify && <td><input type="checkbox" aria-label={`Select ${p.name}`} checked={selected.includes(p.id)} onChange={() => toggle(p.id)} /></td>}
                <td><Link href={`/inventory/products?product=${p.id}`} className="font-medium text-accent hover:underline">{p.name}</Link></td><td className="font-mono text-xs">{p.sku ?? "—"}</td>
                <td>{p.vat_treatment ? LABEL[p.vat_treatment] : <Badge tone="warning">Not reviewed</Badge>}</td><td className="font-mono text-xs">{p.tax_code ?? "—"}</td>
                <td className="max-w-64 truncate text-xs text-muted">{p.vat_reason ?? "—"}</td><td>{shortDate(p.vat_reviewed_at)}</td></tr>))}</tbody>
          </table>
          <Pagination page={page} pageSize={pageSize} total={q.data.total} onPageChange={setPage} onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} itemLabel="products" />
        </TableWrap>)}
      {classifying && <VatClassifyDrawer productIds={selected} onClose={() => setClassifying(false)} onDone={() => { setClassifying(false); setSelected([]); }} />}
    </>
  );
}
