"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { EyeOff, Search, Store, Tag } from "lucide-react";
import Link from "next/link";
import { useAppConfig } from "@/lib/appConfig";
import { fmtMoney } from "@/lib/config";
import { useBranchPrices, useBranchPricingStatus, useUpdateBranchPrices } from "@/lib/api/hooks";
import type { ApiBranchPriceRow, BranchSettingInput } from "@/lib/api";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { Toggle } from "@/components/ui/Toggle";

type Cell = { is_available: boolean; price: string };
/** An edited cell remembers what it was, so edits survive paging, search and filters until saved or discarded. */
type Edit = Cell & { product_id: string; branch_id: string; was: { is_available: boolean; price: number | null } };
const key = (productId: string, branchId: string) => `${productId}:${branchId}`;

/** Every product × every branch on one screen: where it is sold and at what price. Only reachable for businesses with
 *  branch prices switched on (menu feature "branch_pricing"; the API refuses everyone else). */
export default function BranchPricesPage() {
  const router = useRouter();
  const { currencySymbol } = useAppConfig();
  const fmt = (n: number) => fmtMoney(n, currencySymbol);
  // Off, or no permission to manage branch prices: nothing to do here (the API refuses it too).
  const status = useBranchPricingStatus();
  const allowed = status.data?.enabled && status.data.can_manage;
  useEffect(() => { if (status.data && !allowed) router.replace("/inventory"); }, [status.data, allowed, router]);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [search, setSearch] = useState("");
  const term = useDebouncedValue(search.trim());
  // Every branch side by side and every product, unfiltered (only the search narrows the list).
  const q = useBranchPrices(page, pageSize, term || undefined, "all", undefined, { enabled: !!allowed });
  const save = useUpdateBranchPrices();
  const [edits, setEdits] = useState<Record<string, Edit>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const data = q.data;
  const branches = data?.summary.branches ?? [];
  const canEdit = branches.some((b) => b.editable);

  const cellOf = (row: ApiBranchPriceRow, branchId: string): Cell => {
    const edited = edits[key(row.id, branchId)];
    if (edited) return edited;
    const s = row.branches.find((b) => b.branch_id === branchId);
    return { is_available: s?.is_available ?? true, price: s?.price == null ? "" : String(s.price) };
  };
  const changes = useMemo(() => Object.values(edits).flatMap((e): (BranchSettingInput & { product_id: string })[] => {
    const price = e.price.trim() === "" ? null : Number(e.price);
    return e.is_available !== e.was.is_available || price !== e.was.price
      ? [{ product_id: e.product_id, branch_id: e.branch_id, is_available: e.is_available, price }] : [];
  }), [edits]);
  // Caught here so the message says what to fix; the server checks the same rules (above zero, not below cost).
  const problems = changes.flatMap((c) => {
    if (c.price == null) return [];
    const row = data?.items.find((r) => r.id === c.product_id);
    const branch = branches.find((b) => b.id === c.branch_id)?.name ?? "this branch";
    if (!Number.isFinite(c.price) || c.price <= 0) return [`Price for ${branch} must be more than ${fmt(0)}.`];
    if (row && c.price < row.cost) return [`Price for ${branch} (${fmt(c.price)}) is below cost (${fmt(row.cost)}).`];
    return [];
  });
  const invalid = problems.length > 0;
  const edit = (row: ApiBranchPriceRow, branchId: string, patch: Partial<Cell>) => {
    setSaved(null);
    const s = row.branches.find((b) => b.branch_id === branchId);
    setEdits((all) => ({ ...all, [key(row.id, branchId)]: {
      ...cellOf(row, branchId), ...patch, product_id: row.id, branch_id: branchId,
      was: all[key(row.id, branchId)]?.was ?? { is_available: s?.is_available ?? true, price: s?.price ?? null },
    } }));
  };
  const submit = async () => {
    setProblem(null);
    try {
      const r = await save.mutateAsync(changes);
      setEdits({});
      setSaved(r.data.changed);
    } catch (e) {
      setProblem((e as { detail?: string })?.detail ?? "The prices could not be saved.");
    }
  };

  if (status.isLoading || !allowed) return <TableState loading={status.isLoading} error={status.error} onRetry={() => void status.refetch()} />;
  return (
    <div className="space-y-5">
      <div className="flex items-start justify-between gap-3 pesaa-responsive-toolbar">
        <div>
          <h1 className="pesaa-page-title text-foreground">Branch prices</h1>
          <p className="mt-0.5 text-sm text-muted">Every product in every branch: set a branch&apos;s own price, or switch it off to stop selling it there. An empty price sells at the default.</p>
        </div>
      </div>

      {data && <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <StatCard label="Same price everywhere" value={(data.summary.products - data.summary.with_own_price).toLocaleString()} hint={`of ${data.summary.products} products`} icon={Tag} />
        <StatCard label="Own price in a branch" value={data.summary.with_own_price.toLocaleString()} hint="products" icon={Store} />
        <StatCard label="Not sold in a branch" value={data.summary.hidden_somewhere.toLocaleString()} hint="products" icon={EyeOff} tone={data.summary.hidden_somewhere ? "warning" : "default"} />
      </div>}

      <div className="min-w-0 overflow-hidden rounded-xl border border-border bg-card shadow-sm">
        <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
          <div className="relative w-full sm:max-w-sm">
            <Search size={14} aria-hidden className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
            <Input aria-label="Search products" placeholder="Product name, SKU or barcode" className="pl-9" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
          </div>
          {branches.length > 0 && <p className="text-xs text-muted sm:ml-auto">{branches.length} {branches.length === 1 ? "branch" : "branches"}{branches.length > 3 ? " · scroll sideways for more" : ""}</p>}
        </div>

        {q.isLoading || q.error || !data ? <div className="p-4"><TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} /></div>
          : !data.items.length || !branches.length ? <div className="p-4"><TableState empty filtered={!!term} onClearFilters={() => { setSearch(""); setPage(1); }} title="No products yet" hint="Add products in Inventory → Products first." /></div>
          : <>
            <TableScroll label="Prices in every branch" mobileLayout="cards">
              <table className="w-full text-sm" style={{ minWidth: 320 + branches.length * 190 }}>
                <thead><tr>
                  <th scope="col" className="sticky left-0 z-10 bg-card text-left">Product</th>
                  <th scope="col" className="text-right">Default price</th>
                  {branches.map((x) => <th key={x.id} scope="col" className="min-w-[180px] text-left">
                    <span className="block truncate">{x.name}</span>
                    <span className="block text-[11px] font-normal normal-case text-muted">{x.is_main ? "Main" : ""}{x.is_main && !x.editable ? " · " : ""}{!x.editable ? "View only" : ""}</span>
                  </th>)}
                </tr></thead>
                <tbody>{data.items.map((row) => (
                  <tr key={row.id}>
                    <td data-label="Product" className="sticky left-0 z-10 bg-card"><Link href={`/inventory/products/${row.id}`} className="font-semibold text-accent hover:underline">{row.name}</Link><p className="font-mono text-xs text-muted">{row.sku ?? "No SKU"}</p></td>
                    <td data-label="Default price" className="text-right tabular-nums text-muted">{fmt(row.default_price)}</td>
                    {branches.map((x) => {
                      const c = cellOf(row, x.id);
                      const e = edits[key(row.id, x.id)];
                      const dirty = !!e && (e.is_available !== e.was.is_available || (e.price.trim() === "" ? null : Number(e.price)) !== e.was.price);
                      return (
                        <td key={x.id} data-label={x.name} className={c.is_available ? "" : "bg-surface/60"}>
                          <div className="flex items-center gap-2">
                            {row.has_variants ? <Link href={`/inventory/products/${row.id}?tab=branches`} className="flex-1 text-xs font-semibold text-accent hover:underline">Set per variant →</Link>
                              : <Input type="number" min={0} step="any" inputMode="decimal" aria-label={`${row.name} price in ${x.name}`}
                                  className={`h-9 w-28 text-right tabular-nums ${dirty ? "border-accent ring-1 ring-accent/30" : ""}`} placeholder={String(row.default_price)} value={c.price}
                                  disabled={!x.editable || !c.is_available} onChange={(ev) => edit(row, x.id, { price: ev.target.value })} />}
                            <Toggle checked={c.is_available} onChange={(on) => edit(row, x.id, { is_available: on })} disabled={!x.editable} size="sm" label={`Sell ${row.name} in ${x.name}`} />
                          </div>
                        </td>
                      );
                    })}
                  </tr>
                ))}</tbody>
              </table>
            </TableScroll>
            <Pagination page={page} pageSize={pageSize} total={data.total} itemLabel="products"
              onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1); }} />
          </>}
      </div>

      {canEdit && (changes.length > 0 || problem || saved != null) && (
        <div className="sticky bottom-3 z-10 flex flex-wrap items-center justify-end gap-2 rounded-xl border border-border bg-card px-4 py-3 shadow-sm">
          {problem ? <p role="alert" className="mr-auto text-sm text-destructive">{problem}</p>
            : invalid ? <p role="alert" className="mr-auto text-sm text-destructive">{problems[0]}</p>
            : changes.length ? <p className="mr-auto text-sm text-muted">{changes.length} unsaved {changes.length === 1 ? "change" : "changes"}</p>
            : <p role="status" className="mr-auto text-sm text-muted">{saved} {saved === 1 ? "change" : "changes"} saved.</p>}
          <Button variant="secondary" disabled={!changes.length || save.isPending} onClick={() => { setEdits({}); setProblem(null); }}>Discard</Button>
          <Button disabled={!changes.length || invalid} loading={save.isPending} onClick={() => void submit()}>Save changes</Button>
        </div>
      )}
    </div>
  );
}
