"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { Fragment, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Menu } from "@base-ui/react/menu";
import { ChevronDown, ChevronRight, Eye, EyeOff, History, Layers, MoreHorizontal, RotateCcw, Search, SlidersHorizontal, Store, Tag } from "lucide-react";
import { BranchPriceDetailDrawer } from "@/components/inventory/BranchPriceDetailDrawer";
import { BranchPriceHistory } from "@/components/inventory/BranchPriceHistory";
import { BulkPriceDrawer } from "@/components/inventory/BulkPriceDrawer";
import { ProductAvatar } from "@/components/inventory/ProductAvatar";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { Toggle } from "@/components/ui/Toggle";
import { useWholesaleEnabled } from "@/lib/wholesale";
import { useBranchPrices, useBranchPricingStatus, useBulkBranchPrices, useCategories, useUpdateBranchPrices, useUpdateVariantBranches } from "@/lib/api/hooks";
import type { ApiBranchPriceRow, BranchPriceShow, BranchSettingInput, VariantBranchInput } from "@/lib/api";
import { useAppConfig } from "@/lib/appConfig";
import { fmtMoney } from "@/lib/config";
import { askConfirm, toast } from "@/lib/feedback";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { cn } from "@/lib/utils";

type Cell = { is_available: boolean; price: string; wholesale: string };
/** An edited cell remembers what it was, so edits survive paging, search and filters until saved or discarded. */
type Edit = Cell & { product_id: string; variant_id: string | null; branch_id: string; was: { is_available: boolean; price: number | null; wholesale: number | null } };
type Saved = { branch_id: string; is_available: boolean; price: number | null; wholesale_price?: number | null };
type Branch = { id: string; name: string; is_main: boolean; editable: boolean };
const key = (productId: string, variantId: string | null, branchId: string) => `${variantId ?? productId}:${branchId}`;
const SHOW: [BranchPriceShow, string][] = [["all", "All products"], ["differences", "With custom prices or hidden"], ["hidden", "Not sold somewhere"]];
const priceOf = (s: string) => (s.trim() === "" ? null : Number(s));  // empty = inherit, never zero

/** One branch cell: its price (empty inherits the default, shown faintly), whether it sells it, and which of the three
 *  states it is in (Inherited, Custom with a reset, Unavailable). */
function PriceCell({ cell, fallback, wholesaleFallback, label, locked, dirty, onChange }: {
  cell: Cell; fallback: number; wholesaleFallback?: number | null; label: string; locked: boolean; dirty: boolean; onChange: (patch: Partial<Cell>) => void;
}) {
  const custom = cell.is_available && cell.price.trim() !== "" && priceOf(cell.price) !== fallback;
  const customW = cell.wholesale.trim() !== "" && priceOf(cell.wholesale) !== (wholesaleFallback ?? null);
  const wholesaleOn = useWholesaleEnabled();
  return (
    <div className="min-w-[168px]">
      <div className="flex items-center gap-2">
        <Input type="number" min={0} step="any" inputMode="decimal" aria-label={`Price ${label}`} placeholder={String(fallback)} value={cell.price}
          className={cn("h-9 w-28 text-right tabular-nums", custom && "border-accent/50 font-semibold", dirty && "ring-1 ring-accent/40")}
          disabled={locked || !cell.is_available} onChange={(e) => onChange({ price: e.target.value })} />
        <Toggle checked={cell.is_available} onChange={(on) => onChange({ is_available: on })} disabled={locked} size="sm" label={`Sell ${label}`} />
      </div>
      {wholesaleOn && <div className="mt-1 flex items-center gap-1.5">
        <span className="w-6 text-[10px] font-semibold uppercase text-muted" title="Wholesale price">Whl</span>
        <Input type="number" min={0} step="any" inputMode="decimal" aria-label={`Wholesale price ${label}`} placeholder={wholesaleFallback != null ? String(wholesaleFallback) : "None"} value={cell.wholesale}
          className={cn("h-8 w-[5.5rem] text-right text-xs tabular-nums", customW && "border-accent/50 font-semibold")}
          disabled={locked || !cell.is_available} onChange={(e) => onChange({ wholesale: e.target.value })} />
        {customW && !locked && <button type="button" onClick={() => onChange({ wholesale: "" })} className="text-muted hover:text-accent" title="Back to the default wholesale price"><RotateCcw size={11} aria-hidden /></button>}
      </div>}
      <p className="mt-1 flex items-center gap-1.5 text-[11px]">
        {!cell.is_available ? <span className="pesaa-badge pesaa-badge-neutral">Unavailable</span>
          : custom ? <><span className="pesaa-badge pesaa-badge-success">Custom</span>
            {!locked && <button type="button" onClick={() => onChange({ price: "" })} className="inline-flex items-center gap-0.5 text-muted hover:text-accent" title="Back to the default price"><RotateCcw size={11} aria-hidden />Reset</button>}</>
          : <span className="text-muted">Inherited</span>}
      </p>
    </div>
  );
}

/** Branch prices: every product (and each variant) in every branch, its price there and whether it sells it. Edit in place,
 *  change many at once, open a product for its details and history. Only for businesses with branch prices switched on
 *  (menu feature "branch_pricing"); the API refuses everyone else. */
export default function BranchPricesPage() {
  const router = useRouter();
  const { currencySymbol } = useAppConfig();
  const fmt = (n: number) => fmtMoney(n, currencySymbol);
  const status = useBranchPricingStatus();
  const wholesaleOn = useWholesaleEnabled();
  const allowed = status.data?.enabled && status.data.can_manage;
  useEffect(() => { if (status.data && !allowed) router.replace("/inventory"); }, [status.data, allowed, router]);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [search, setSearch] = useState("");
  const [show, setShow] = useState<BranchPriceShow>("all");
  const [categoryId, setCategoryId] = useState("");
  const categories = useCategories().data?.items ?? [];
  const term = useDebouncedValue(search.trim());
  const q = useBranchPrices(page, pageSize, term || undefined, show, categoryId || undefined, { enabled: !!allowed });
  const saveProducts = useUpdateBranchPrices();
  const saveVariants = useUpdateVariantBranches();
  const bulkReset = useBulkBranchPrices();
  const [edits, setEdits] = useState<Record<string, Edit>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [pickedProducts, setPickedProducts] = useState<Set<string>>(new Set());
  const [pickedVariants, setPickedVariants] = useState<Set<string>>(new Set());
  const [detail, setDetail] = useState<ApiBranchPriceRow | null>(null);
  const [bulkOpen, setBulkOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const data = q.data;
  const branches: Branch[] = data?.summary.branches ?? [];
  const rows = data?.items ?? [];

  const changes = useMemo(() => Object.values(edits).filter((e) => e.is_available !== e.was.is_available || priceOf(e.price) !== e.was.price || priceOf(e.wholesale) !== e.was.wholesale), [edits]);
  if (status.isLoading || !allowed) return <TableState loading={status.isLoading} error={status.error} onRetry={() => void status.refetch()} />;

  const savedCell = (cells: Saved[], branchId: string) => cells.find((c) => c.branch_id === branchId);
  const cellOf = (productId: string, variantId: string | null, cells: Saved[], branchId: string): Cell => {
    const e = edits[key(productId, variantId, branchId)];
    if (e) return e;
    const s = savedCell(cells, branchId);
    return { is_available: s?.is_available ?? true, price: s?.price == null ? "" : String(s.price), wholesale: s?.wholesale_price == null ? "" : String(s.wholesale_price) };
  };
  const edit = (productId: string, variantId: string | null, cells: Saved[], branchId: string, patch: Partial<Cell>) => {
    setProblem(null);
    const s = savedCell(cells, branchId);
    setEdits((all) => {
      const k = key(productId, variantId, branchId);
      return { ...all, [k]: { ...cellOf(productId, variantId, cells, branchId), ...patch, product_id: productId, variant_id: variantId, branch_id: branchId,
        was: all[k]?.was ?? { is_available: s?.is_available ?? true, price: s?.price ?? null, wholesale: s?.wholesale_price ?? null } } };
    });
  };
  const isDirty = (k: string) => { const e = edits[k]; return !!e && (e.is_available !== e.was.is_available || priceOf(e.price) !== e.was.price || priceOf(e.wholesale) !== e.was.wholesale); };
  const branchName = (id: string) => branches.find((b) => b.id === id)?.name ?? "a branch";
  const affected = [...new Set(changes.map((c) => branchName(c.branch_id)))];
  const invalid = changes.find((c) => [priceOf(c.price), priceOf(c.wholesale)].some((p) => p != null && (!Number.isFinite(p) || p <= 0)));
  // Only what changed is sent: a retail edit never clears a branch's wholesale price, nor the other way round.
  const wholesalePart = (c: Edit) => (priceOf(c.wholesale) !== c.was.wholesale ? { wholesale_price: priceOf(c.wholesale) } : {});

  const submit = async () => {
    const ok = await askConfirm({ title: `Save ${changes.length} ${changes.length === 1 ? "change" : "changes"}?`,
      message: `This changes ${affected.join(", ")}. Other branches stay as they are. The tills use the new prices from the next sale.`, confirmLabel: "Save" });
    if (!ok) return;
    setProblem(null);
    try {
      const simple = changes.filter((c) => !c.variant_id).map((c): BranchSettingInput & { product_id: string } => ({ product_id: c.product_id, branch_id: c.branch_id, is_available: c.is_available, price: priceOf(c.price), ...wholesalePart(c) }));
      if (simple.length) await saveProducts.mutateAsync(simple);
      const byProduct = new Map<string, VariantBranchInput[]>();
      for (const c of changes.filter((x) => x.variant_id)) byProduct.set(c.product_id, [...(byProduct.get(c.product_id) ?? []), { variant_id: c.variant_id!, branch_id: c.branch_id, is_available: c.is_available, price: priceOf(c.price), ...wholesalePart(c) }]);
      for (const [id, list] of byProduct) await saveVariants.mutateAsync({ id, changes: list });
      setEdits({});
      toast(`Saved for ${affected.join(", ")}`);
    } catch (e) {
      setProblem(apiErrorMessage(e, "The prices could not be saved."));
    }
  };
  const resetRow = async (row: ApiBranchPriceRow) => {
    const editable = branches.filter((b) => b.editable).map((b) => b.id);
    const ok = await askConfirm({ title: `Reset ${row.name}?`, confirmLabel: "Reset",
      message: `Every branch you manage (${branches.filter((b) => b.editable).map((b) => b.name).join(", ")}) goes back to the default price${row.has_variants ? " for each variant" : ""}. Availability stays as it is.` });
    if (!ok) return;
    try {
      const r = (await bulkReset.mutateAsync({ product_ids: [row.id], variant_ids: [], branch_ids: editable, action: "reset", value: null, preview: false })).data;
      toast(r.changes ? `${row.name}: ${r.changes} ${r.changes === 1 ? "price" : "prices"} back to default` : `${row.name} already uses the default everywhere`);
    } catch (e) { toast(apiErrorMessage(e, "Could not reset"), "error"); }
  };
  const toggle = (set: Set<string>, id: string, on: boolean) => { const next = new Set(set); if (on) next.add(id); else next.delete(id); return next; };
  const picked = pickedProducts.size + pickedVariants.size;
  const allOnPage = rows.length > 0 && rows.every((r) => pickedProducts.has(r.id));
  const filtered = !!term || show !== "all" || !!categoryId;
  const clearFilters = () => { setSearch(""); setShow("all"); setCategoryId(""); setPage(1); };

  return (
    <div className="min-w-0 space-y-4 md:space-y-5">
      <header className="flex flex-wrap items-start justify-between gap-3 pesaa-responsive-toolbar">
        <div className="min-w-0">
          <h1 className="pesaa-page-title text-foreground">Branch prices</h1>
          <p className="mt-0.5 text-sm text-muted">Every product and variant in every branch. Leave a price empty to inherit the default; switch a branch off to stop selling it there.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => setHistoryOpen(true)}><History size={15} aria-hidden />Price history</Button>
          <Button onClick={() => setBulkOpen(true)} disabled={!picked}><SlidersHorizontal size={15} aria-hidden />Bulk change{picked ? ` (${picked})` : ""}</Button>
        </div>
      </header>

      {data && <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Products" value={data.summary.products.toLocaleString()} icon={Tag} hint="Active in the catalogue" />
        <StatCard label="With a custom price" value={data.summary.with_own_price.toLocaleString()} icon={Store} hint="In at least one branch" />
        <StatCard label="Not sold somewhere" value={data.summary.hidden_somewhere.toLocaleString()} icon={EyeOff} tone={data.summary.hidden_somewhere ? "warning" : "default"} hint="Hidden in at least one branch" />
        <StatCard label="Branches" value={branches.length.toLocaleString()} icon={Layers} hint={`${branches.filter((b) => b.editable).length} you can change`} />
      </div>}

      <div className="min-w-0 overflow-hidden rounded-xl border border-border bg-card">
        <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
          <div className="relative w-full sm:max-w-xs">
            <Search size={14} aria-hidden className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
            <Input aria-label="Search products" placeholder="Product name, SKU or barcode" className="pl-9" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
          </div>
          <Select aria-label="Category" className="w-full sm:w-48" value={categoryId} onChange={(e) => { setCategoryId(e.target.value); setPage(1); }}>
            <option value="">All categories</option>{categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>
          <Select aria-label="Show" className="w-full sm:w-56" value={show} onChange={(e) => { setShow(e.target.value as BranchPriceShow); setPage(1); }}>
            {SHOW.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </Select>
          <p className="flex flex-wrap items-center gap-2 text-[11px] text-muted sm:ml-auto">
            <span className="text-muted">Inherited</span><span className="pesaa-badge pesaa-badge-success">Custom</span><span className="pesaa-badge pesaa-badge-neutral">Unavailable</span>
          </p>
        </div>
        {picked > 0 && <div className="flex flex-wrap items-center gap-2 border-b border-border bg-accent/5 px-4 py-2 text-sm">
          <span className="font-semibold">{picked} selected</span>
          <Button size="sm" onClick={() => setBulkOpen(true)}>Bulk change</Button>
          <Button size="sm" variant="ghost" onClick={() => { setPickedProducts(new Set()); setPickedVariants(new Set()); }}>Clear</Button>
        </div>}

        {q.isLoading || q.error || !data ? <div className="p-4"><TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} /></div>
          : !rows.length || !branches.length ? <div className="p-4"><TableState empty filtered={filtered} onClearFilters={clearFilters} title="No products yet" hint="Add products in Inventory → Products first." /></div>
          : <>
            <TableScroll label="Prices in every branch">
              <table className="w-full text-sm" style={{ minWidth: 520 + branches.length * 190 }}>
                <thead><tr>
                  <th scope="col" className="w-10"><input type="checkbox" aria-label="Select every product on this page" checked={allOnPage}
                    onChange={(e) => setPickedProducts((s) => { const next = new Set(s); rows.forEach((r) => (e.target.checked ? next.add(r.id) : next.delete(r.id))); return next; })} /></th>
                  <th scope="col" className="sticky left-0 z-10 bg-card text-left">Product</th>
                  <th scope="col" className="text-left">Category</th>
                  <th scope="col" className="text-right">Default{wholesaleOn && <span className="block text-[11px] font-normal normal-case text-muted">Retail · wholesale</span>}</th>
                  {branches.map((b) => <th key={b.id} scope="col" className="text-left">
                    <span className="block truncate">{b.name}</span>
                    <span className="block text-[11px] font-normal normal-case text-muted">{[b.is_main ? "Main" : "", !b.editable ? "View only" : ""].filter(Boolean).join(" · ") || " "}</span>
                  </th>)}
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr></thead>
                <tbody>{rows.map((row) => {
                  const open = expanded.has(row.id);
                  return (
                    <Fragment key={row.id}>
                      <tr className="align-top">
                        <td><input type="checkbox" aria-label={`Select ${row.name}`} checked={pickedProducts.has(row.id)} onChange={(e) => setPickedProducts((s) => toggle(s, row.id, e.target.checked))} /></td>
                        <td className="sticky left-0 z-10 bg-card">
                          <div className="flex items-start gap-2.5">
                            {row.has_variants ? <button type="button" aria-expanded={open} aria-label={`${open ? "Hide" : "Show"} variants of ${row.name}`}
                              onClick={() => setExpanded((s) => toggle(s, row.id, !open))} className="mt-2 flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted hover:bg-surface hover:text-foreground">
                              {open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button> : <span className="w-6 shrink-0" />}
                            <ProductAvatar name={row.name} imageUrl={row.image_url} size={36} />
                            <div className="min-w-0">
                              <button type="button" onClick={() => setDetail(row)} className="block max-w-[220px] truncate text-left font-semibold text-accent hover:underline">{row.name}</button>
                              <p className="font-mono text-xs text-muted">{row.sku ?? "No SKU"}{row.has_variants ? ` · ${row.variants.length} variants` : ""}</p>
                            </div>
                          </div>
                        </td>
                        <td className="text-muted">{row.category ?? "—"}</td>
                        <td className="text-right tabular-nums">{row.has_variants ? <span className="text-xs text-muted">Per variant</span> : <>{fmt(row.default_price)}{wholesaleOn && row.default_wholesale_price != null && <span className="block text-xs text-muted">{fmt(row.default_wholesale_price)}</span>}</>}</td>
                        {branches.map((b) => {
                          const c = cellOf(row.id, null, row.branches, b.id);
                          if (!row.has_variants) return <td key={b.id}><PriceCell cell={c} fallback={row.default_price} wholesaleFallback={row.default_wholesale_price} label={`${row.name} in ${b.name}`} locked={!b.editable}
                            dirty={isDirty(key(row.id, null, b.id))} onChange={(patch) => edit(row.id, null, row.branches, b.id, patch)} /></td>;
                          const own = row.variants.filter((v) => v.branches.find((x) => x.branch_id === b.id)?.price != null).length;
                          return <td key={b.id}>
                            <div className="flex items-center gap-2">
                              <button type="button" onClick={() => setExpanded((s) => toggle(s, row.id, true))} className="min-w-0 flex-1 text-left text-xs text-muted hover:text-accent">
                                {c.is_available ? (own ? <span className="font-semibold text-accent">{own} custom</span> : "Inherited") : "Unavailable"}</button>
                              <Toggle checked={c.is_available} onChange={(on) => edit(row.id, null, row.branches, b.id, { is_available: on })} disabled={!b.editable} size="sm" label={`Sell ${row.name} in ${b.name}`} />
                            </div>
                          </td>;
                        })}
                        <td className="text-right">
                          <Menu.Root modal={false}>
                            <Menu.Trigger aria-label={`Actions for ${row.name}`} className="flex h-9 w-9 items-center justify-center rounded-lg border border-border text-muted hover:text-accent data-popup-open:text-accent"><MoreHorizontal size={17} /></Menu.Trigger>
                            <Menu.Portal><Menu.Positioner align="end" sideOffset={6} className="z-50"><Menu.Popup className="w-56 rounded-xl border border-border bg-card py-1.5 text-sm shadow-lg outline-none">
                              <Menu.Item className="flex min-h-10 cursor-pointer items-center gap-2.5 px-3 data-highlighted:bg-surface" onClick={() => setDetail(row)}><Eye size={16} />Details and history</Menu.Item>
                              {row.has_variants && <Menu.Item className="flex min-h-10 cursor-pointer items-center gap-2.5 px-3 data-highlighted:bg-surface" onClick={() => setExpanded((s) => toggle(s, row.id, !open))}><Layers size={16} />{open ? "Hide variants" : "Show variants"}</Menu.Item>}
                              <Menu.Item className="flex min-h-10 cursor-pointer items-center gap-2.5 px-3 data-highlighted:bg-surface" onClick={() => void resetRow(row)}><RotateCcw size={16} />Reset to default everywhere</Menu.Item>
                              <Menu.LinkItem render={<Link href={`/inventory/products/${row.id}`} />} className="flex min-h-10 items-center gap-2.5 px-3 data-highlighted:bg-surface"><Tag size={16} />Open the product</Menu.LinkItem>
                            </Menu.Popup></Menu.Positioner></Menu.Portal>
                          </Menu.Root>
                        </td>
                      </tr>
                      {open && row.variants.map((v) => (
                        <tr key={v.id} className={cn("bg-surface/40 align-top", !v.is_active && "opacity-60")}>
                          <td><input type="checkbox" aria-label={`Select ${row.name} ${v.label}`} checked={pickedVariants.has(v.id)} onChange={(e) => setPickedVariants((s) => toggle(s, v.id, e.target.checked))} /></td>
                          <td className="sticky left-0 z-10 bg-surface">
                            <div className="pl-[4.25rem]">
                              <p className="font-medium text-foreground">{v.label}{!v.is_active && <span className="ml-2 pesaa-badge pesaa-badge-neutral">Inactive</span>}</p>
                              <p className="font-mono text-xs text-muted">{v.sku ?? "No SKU"}{v.barcode ? ` · ${v.barcode}` : ""}</p>
                            </div>
                          </td>
                          <td className="text-xs text-muted">{Object.entries(v.attributes).filter(([, x]) => x).map(([k, x]) => `${k}: ${x}`).join(" · ") || "—"}</td>
                          <td className="text-right tabular-nums">{fmt(v.price)}{wholesaleOn && v.wholesale_price != null && <span className="block text-xs text-muted">{fmt(v.wholesale_price)}</span>}</td>
                          {branches.map((b) => {
                            const productOff = !cellOf(row.id, null, row.branches, b.id).is_available;
                            if (productOff) return <td key={b.id}><span className="pesaa-badge pesaa-badge-neutral">Unavailable</span><span className="mt-1 block text-[11px] text-muted">Product hidden here</span></td>;
                            return <td key={b.id}><PriceCell cell={cellOf(row.id, v.id, v.branches, b.id)} fallback={v.price} wholesaleFallback={v.wholesale_price} label={`${row.name} ${v.label} in ${b.name}`} locked={!b.editable}
                              dirty={isDirty(key(row.id, v.id, b.id))} onChange={(patch) => edit(row.id, v.id, v.branches, b.id, patch)} /></td>;
                          })}
                          <td />
                        </tr>
                      ))}
                    </Fragment>
                  );
                })}</tbody>
              </table>
            </TableScroll>
            <Pagination page={page} pageSize={pageSize} total={data.total} itemLabel="products" onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1); }} />
          </>}
      </div>

      {(changes.length > 0 || problem) && (
        <div className="sticky bottom-3 z-20 flex flex-wrap items-center justify-end gap-2 rounded-xl border border-border bg-card px-4 py-3 shadow-sm">
          <p role={problem || invalid ? "alert" : undefined} className={cn("mr-auto text-sm", problem || invalid ? "text-(--error)" : "text-muted")}>
            {problem ?? (invalid ? `A price in ${branchName(invalid.branch_id)} must be more than ${fmt(0)}. Leave it empty to inherit the default.` : `${changes.length} unsaved ${changes.length === 1 ? "change" : "changes"} · ${affected.join(", ")}`)}</p>
          <Button variant="secondary" disabled={saveProducts.isPending || saveVariants.isPending} onClick={() => { setEdits({}); setProblem(null); }}>Discard</Button>
          <Button disabled={!changes.length || !!invalid} loading={saveProducts.isPending || saveVariants.isPending} onClick={() => void submit()}>Save changes</Button>
        </div>
      )}

      <BranchPriceDetailDrawer key={detail?.id ?? "none"} row={detail} onClose={() => setDetail(null)} fmt={fmt} />
      {bulkOpen && <BulkPriceDrawer open onClose={() => setBulkOpen(false)} productIds={[...pickedProducts]} variantIds={[...pickedVariants]} branches={branches} fmt={fmt}
        onSaved={() => { setPickedProducts(new Set()); setPickedVariants(new Set()); setEdits({}); }} />}
      <Drawer open={historyOpen} onClose={() => setHistoryOpen(false)} size="wide" title="Price history" description="Every branch price and availability change, newest first.">
        <div className="p-4 sm:p-5">{historyOpen && <BranchPriceHistory fmt={fmt} />}</div>
      </Drawer>
    </div>
  );
}
