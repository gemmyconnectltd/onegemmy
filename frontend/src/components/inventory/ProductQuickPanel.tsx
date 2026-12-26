"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { formatPackStock, packagingOf } from "@/lib/packaging";
import { useState, type ReactNode } from "react";
import Link from "next/link";
import { ArrowLeftRight, ArrowRight, X } from "lucide-react";
import { useCan } from "@/lib/can";
import { useCanChangeCost, useCanSeeCost } from "@/lib/costVisibility";
import type { ApiProduct } from "@/lib/api";
import { useBranchPricingStatus, useClassifyProductVat, useProductBranches, useProductStockByBranch, useProductVatSummary, useStockMovements, useUpdateProduct, useUpdateProductBranches, useVatRate } from "@/lib/api/hooks";
import { PRODUCT_VAT_OPTIONS, type ProductVatTreatment } from "@/lib/api/inventory";
import { MOVEMENT_LABEL } from "@/lib/api";
import { fmtDateTime } from "@/lib/date";
import type { ApiBranchSetting } from "@/lib/api";
import { Button, buttonVariants } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Form";
import { Toggle } from "@/components/ui/Toggle";
import { ProductAvatar } from "@/components/inventory/ProductAvatar";
import { StockPill } from "@/components/inventory/BranchStock";
import { useWholesaleEnabled } from "@/lib/wholesale";

type Draft = { name: string; price: string; cost: string; min_stock: string; unit_id: string; wholesale_price: string; wholesale_min_qty: string };
const draftOf = (p: ApiProduct): Draft => ({ name: p.name, price: String(p.price), cost: String(p.cost), min_stock: String(p.min_stock ?? 0), unit_id: p.unit_id ?? "",
  wholesale_price: p.wholesale_price != null ? String(p.wholesale_price) : "", wholesale_min_qty: p.wholesale_min_qty != null ? String(p.wholesale_min_qty) : "" });
/** The attribute names a product's variants use ("Size", "Colour"…). */
const attributeNames = (p: ApiProduct) => Array.from(new Set((p.variants ?? []).flatMap((v) => Object.keys(v.attributes ?? {}))));

/** The product picked in the Products list, beside it (like a sale in Sales History): what it is, where its stock is, and the
 *  everyday fields to change on the spot. Everything else is one click away: "Edit all fields" opens the full form, "Open
 *  details" the product page, and the menu holds every existing action. Key it by product id so a new pick starts clean. */
const VAT: Record<string, string> = { standard: "Standard-rated", zero_rated: "Zero-rated", exempt: "Exempt", out_of_scope: "Out of scope" };
const TABS = ["Overview", "Stock", "Pricing & tax", "Variants", "Movements"] as const;

/** In stock / low / out by the product's reorder level, the same rule as the stock pages. */
function stockStatus(stock: number, min: number): [string, string] {
  return stock <= 0 ? ["Out of stock", "pesaa-badge-error"] : stock <= min ? ["Low stock", "pesaa-badge-warning"] : ["In stock", "pesaa-badge-success"];
}

/** The product picked in the Products list, beside it: picture, name, SKU and stock status, then tabs. Overview: the key prices,
 *  margin, VAT, category, reorder level and stock by branch. Stock: each branch's stock (and branch prices where used). Pricing:
 *  change the everyday fields on the spot. Movements: the product's latest stock movements. "View full details" opens the product
 *  page; the menu keeps every existing action. Key it by product id so a new pick starts clean. */
export function ProductQuickPanel({ product: p, fmt, canEdit, onClose, onEditAll, actions, stockLabel, onVariants }: {
  product: ApiProduct; fmt: (n: number) => string; canEdit: boolean; onClose: () => void; onEditAll: () => void; actions: ReactNode; stockLabel: string;
  /** Opens the existing variants editor for this product. */
  onVariants?: () => void;
}) {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Overview");
  const can = useCan();
  const wholesaleOn = useWholesaleEnabled();
  const seeCost = useCanSeeCost();
  const total = p.has_variants && p.variants?.length ? p.variants.reduce((n, v) => n + v.stock, 0) : p.stock;
  const [statusLabel, statusClass] = stockStatus(total, p.min_stock ?? 0);
  const margin = p.price > 0 ? Math.round(((p.price - p.cost) / p.price) * 1000) / 10 : null;

  return (
    <section aria-label={`Product ${p.name}`} className="flex min-w-0 flex-col rounded-xl border border-border bg-card">
      <header className="flex items-start gap-3 px-4 pt-4">
        <ProductAvatar name={p.name} imageUrl={p.image_url} size={72} className="shrink-0 rounded-xl" />
        <div className="min-w-0 flex-1">
          <h2 className="truncate pesaa-card-title text-foreground" title={p.name}>{p.name}</h2>
          <p className="mt-0.5 font-mono text-xs text-muted">{p.sku || "No SKU"}</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <span className={`pesaa-badge ${statusClass}`}><span className="size-1.5 rounded-full bg-current" aria-hidden />{statusLabel}</span>
            {!p.is_active && <span className="pesaa-badge pesaa-badge-neutral">Inactive</span>}
            {p.has_variants && <span className="pesaa-badge pesaa-badge-neutral">{p.variants?.length ?? 0} variants</span>}
          </div>
        </div>
        <button type="button" onClick={onClose} aria-label="Close product details" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-muted hover:bg-surface hover:text-foreground focus-visible:outline-2 focus-visible:outline-accent"><X size={18} /></button>
      </header>

      <div role="tablist" aria-label="Product" className="mt-4 flex gap-1 overflow-x-auto border-b border-border px-4">
        {TABS.filter((t) => t !== "Variants" || p.has_variants || !!onVariants).map((t) => (
          <button key={t} type="button" role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
            className={`-mb-px min-h-11 shrink-0 border-b-2 px-3 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-accent ${tab === t ? "border-(--primary) text-accent" : "border-transparent text-muted hover:text-foreground"}`}>{t}</button>
        ))}
      </div>

      <div role="tabpanel" aria-label={tab} className="space-y-4 px-4 py-4 text-sm">
        {tab === "Overview" && <>
          <dl className="divide-y divide-border rounded-lg border border-border">
            {([
              ...(seeCost ? [["Cost price", <span key="c" className="tabular-nums">{fmt(p.cost)}</span>]] : []),
              ["Retail price", <span key="p" className="font-semibold tabular-nums">{fmt(p.price)}</span>],
              ...(wholesaleOn ? [["Wholesale price", p.wholesale_price != null ? <span key="w" className="font-semibold tabular-nums">{fmt(p.wholesale_price)}{p.wholesale_min_qty ? <span className="font-normal text-muted"> · min {p.wholesale_min_qty}</span> : null}</span> : <span key="w" className="text-muted">Not sold at wholesale</span>]] : []),
              ...(seeCost ? [["Margin", margin == null ? "—" : <span key="m" className={`font-semibold tabular-nums ${margin < 0 ? "text-(--error)" : "text-(--success)"}`}>{margin}%</span>]] : []),
              ["VAT", p.vat_treatment ? <span key="v" className="pesaa-badge pesaa-badge-neutral">{VAT[p.vat_treatment] ?? p.vat_treatment}</span> : <span key="v" className="pesaa-badge pesaa-badge-warning">Not reviewed</span>],
              ["Category", p.category?.name ? <span key="k" className="pesaa-badge pesaa-badge-neutral">{p.category.name}</span> : "—"],
              ["On hand", <button key="s" type="button" onClick={() => setTab("Stock")} className="font-semibold tabular-nums text-accent hover:underline" title="See stock per branch">{packagingOf(p).pack ? formatPackStock(total, packagingOf(p)) : `${total.toLocaleString()} ${p.unit?.abbreviation || "units"}`}</button>],
              ["Reorder level", `${(p.min_stock ?? 0).toLocaleString()} ${p.unit?.abbreviation || "units"}`],
            ] as [string, ReactNode][]).map(([k, v]) => (
              <div key={k} className="flex items-center justify-between gap-3 px-3 py-2.5"><dt className="text-muted">{k}</dt><dd className="text-right text-foreground">{v}</dd></div>
            ))}
          </dl>
          <dl className="divide-y divide-border rounded-lg border border-border">
            {([
              ["Unit", p.unit ? `${p.unit.name}${p.unit.abbreviation ? ` (${p.unit.abbreviation})` : ""}` : "—"],
              ...(packagingOf(p).pack ? [["Packaging", `1 ${packagingOf(p).pack} = ${Number(p.conversion_factor).toLocaleString()} ${p.unit?.name ?? "units"}`] as [string, ReactNode]] : []),
              ["Type", p.has_variants ? `With variants (${p.variants?.length ?? 0})` : p.tracks_serials ? "Serial numbers" : "Simple product"],
              ["Brand", p.brand?.name ?? "—"],
              ["Supplier", p.supplier?.name ?? "—"],
              ["Barcode", p.barcode ? <span key="b" className="font-mono text-xs">{p.barcode}</span> : "—"],
              ...(p.has_variants ? [["Attributes", <span key="a" className="flex flex-wrap justify-end gap-1">{attributeNames(p).map((a) => <span key={a} className="pesaa-badge pesaa-badge-neutral">{a}</span>)}</span>] as [string, ReactNode]] : []),
            ] as [string, ReactNode][]).map(([k, v]) => (
              <div key={k} className="flex items-center justify-between gap-3 px-3 py-2.5"><dt className="text-muted">{k}</dt><dd className="min-w-0 truncate text-right text-foreground">{v}</dd></div>
            ))}
          </dl>
        </>}
        {tab === "Stock" && <>
          <Branches product={p} fmt={fmt} total={total} stockLabel={stockLabel} mode="stock" />
          {can("stock", "create") && <Link href={`/inventory/transfers?create=1&product=${p.id}`} className={`${buttonVariants({ variant: "secondary" })} w-full`}><ArrowLeftRight size={15} aria-hidden /> Move to another branch</Link>}
        </>}
        {tab === "Pricing & tax" && <><QuickEdit product={p} fmt={fmt} canEdit={canEdit} /><Branches product={p} fmt={fmt} mode="prices" /><TaxSection product={p} /></>}
        {tab === "Variants" && <Variants product={p} fmt={fmt} onVariants={onVariants} />}
        {tab === "Movements" && <Movements productId={p.id} />}
      </div>

      <footer className="mt-auto space-y-2 border-t border-border px-4 py-3">
        <div className="flex items-center gap-2">
          {canEdit && <Button variant="secondary" onClick={onEditAll}>Edit all fields</Button>}
          <span className="ml-auto">{actions}</span>
        </div>
        <Link href={`/inventory/products/${p.id}`} className={`${buttonVariants({ variant: "default" })} w-full`}>View full details <ArrowRight size={15} aria-hidden /></Link>
      </footer>
    </section>
  );
}

/** Pricing tab: selling price and cost changed on the spot, with the margin as you type. Name, unit and reorder level are in "Edit all fields". */
function QuickEdit({ product: p, fmt, canEdit }: { product: ApiProduct; fmt: (n: number) => string; canEdit: boolean }) {
  const update = useUpdateProduct();
  const [draft, setDraft] = useState<Draft>(() => draftOf(p));
  const seeCost = useCanSeeCost();  // without it the cost is neither shown nor changed here
  const changeCost = useCanChangeCost();  // "Change cost prices": only then is it a box to edit
  const wholesaleOn = useWholesaleEnabled();
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  const num = (s: string) => (s.trim() === "" ? NaN : Number(s));
  const changes: Record<string, string | number | null> = {};
  if (!p.has_variants && num(draft.price) !== p.price) changes.price = num(draft.price);
  // Wholesale: empty = not sold at wholesale (the minimum goes with it).
  const wholesale = draft.wholesale_price.trim() === "" ? null : Number(draft.wholesale_price);
  const wholesaleMin = wholesale == null || draft.wholesale_min_qty.trim() === "" ? null : Number(draft.wholesale_min_qty);
  if (!p.has_variants && wholesale !== (p.wholesale_price ?? null)) changes.wholesale_price = wholesale;
  if (!p.has_variants && wholesaleMin !== (p.wholesale_min_qty ?? null)) changes.wholesale_min_qty = wholesaleMin;
  if (changeCost && num(draft.cost) !== p.cost) changes.cost = num(draft.cost);
  const price = p.has_variants ? p.price : num(draft.price), cost = seeCost ? num(draft.cost) : NaN;
  const problem = Object.values(changes).some((v) => typeof v === "number" && (!Number.isFinite(v) || v < 0)) ? "Prices and levels must be 0 or more."
    : Number.isFinite(price) && Number.isFinite(cost) && price > 0 && cost > price ? `The price (${fmt(price)}) is below the cost (${fmt(cost)}).` : "";
  const dirty = Object.keys(changes).length > 0;
  const margin = Number.isFinite(price) && price > 0 && Number.isFinite(cost) ? Math.round(((price - cost) / price) * 1000) / 10 : null;
  const profit = Number.isFinite(price) && Number.isFinite(cost) ? price - cost : null;
  const set = (k: keyof Draft) => (e: { target: { value: string } }) => { setSaved(false); setDraft((d) => ({ ...d, [k]: e.target.value })); };
  const save = async () => {
    if (!dirty || problem) return;
    setError("");
    try { await update.mutateAsync({ id: p.id, data: changes as never }); setSaved(true); }
    catch (e) { setError(apiErrorMessage(e, "The changes could not be saved.")); }
  };

  if (!canEdit) return <dl className="divide-y divide-border rounded-lg border border-border">
    <div className="flex justify-between px-3 py-2.5"><dt className="text-muted">Retail price</dt><dd className="font-semibold tabular-nums">{fmt(p.price)}</dd></div>
    {seeCost && <div className="flex justify-between px-3 py-2.5"><dt className="text-muted">Cost price</dt><dd className="tabular-nums">{fmt(p.cost)}</dd></div>}
  </dl>;
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <fieldset className="space-y-3 rounded-lg border border-border p-3">
        <legend className="px-1 text-sm font-semibold text-foreground">Price</legend>
        <div className="grid grid-cols-2 gap-3">
          {p.has_variants ? <div className="col-span-2 rounded-lg bg-surface px-3 py-2 text-xs text-muted">Each variant has its own price. Change them in the Variants tab.</div>
            : <Field label="Retail price"><Input type="number" min={0} step="any" inputMode="decimal" className="text-right tabular-nums" value={draft.price} onChange={set("price")} /></Field>}
          {changeCost ? <Field label="Cost price"><Input type="number" min={0} step="any" inputMode="decimal" className="text-right tabular-nums" value={draft.cost} onChange={set("cost")} /></Field>
            : seeCost && <div><p className="text-xs font-medium text-muted">Cost price</p><p className="mt-2 text-sm tabular-nums">{fmt(p.cost)}</p></div>}
        </div>
        {wholesaleOn && !p.has_variants && <div className="grid grid-cols-2 gap-3">
          <Field label="Wholesale price" hint="Empty = not sold at wholesale"><Input type="number" min={0} step="any" inputMode="decimal" className="text-right tabular-nums" value={draft.wholesale_price} placeholder="—" onChange={set("wholesale_price")} /></Field>
          <Field label="Wholesale minimum" hint="Least quantity at that price"><Input type="number" min={0} step="any" inputMode="decimal" className="text-right tabular-nums" value={draft.wholesale_min_qty} placeholder="No minimum" disabled={!draft.wholesale_price.trim()} onChange={set("wholesale_min_qty")} /></Field>
        </div>}
        {margin !== null && profit !== null && <p className="flex justify-between rounded-lg bg-surface px-3 py-2 text-xs">
          <span className="text-muted">Profit per {p.unit?.abbreviation || "unit"}</span>
          <span className={`font-semibold tabular-nums ${profit < 0 ? "text-(--error)" : "text-(--success)"}`}>{fmt(profit)} · {margin}% margin</span>
        </p>}
      </fieldset>
      {(problem && dirty) || error ? <p role="alert" className="text-xs text-(--error)">{error || problem}</p> : saved && !dirty ? <p role="status" className="text-xs text-accent">Saved.</p> : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!dirty || !!problem} loading={update.isPending}>Save changes</Button>
        {dirty && <Button type="button" variant="secondary" onClick={() => { setDraft(draftOf(p)); setError(""); }}>Undo</Button>}
      </div>
    </form>
  );
}

/** VAT: what the product is sold under today and, for people allowed to classify VAT, changing it right here (the same service
 *  as "Set VAT treatment" on the list). Only new sales use the new treatment; recorded sales keep theirs. */
function TaxSection({ product: p }: { product: ApiProduct }) {
  const summary = useProductVatSummary();
  const rate = useVatRate();
  const classify = useClassifyProductVat();
  const canClassify = !!summary.data?.can_classify;
  const [treatment, setTreatment] = useState<ProductVatTreatment>(p.vat_treatment ?? "standard");
  const [taxCode, setTaxCode] = useState(p.tax_code ?? "");
  const [reason, setReason] = useState(p.vat_reason ?? "");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const option = PRODUCT_VAT_OPTIONS.find((o) => o.value === treatment);
  const needsReason = treatment !== "standard";
  const dirty = treatment !== (p.vat_treatment ?? null) || taxCode.trim() !== (p.tax_code ?? "") || reason.trim() !== (p.vat_reason ?? "");
  const current = p.vat_treatment ? PRODUCT_VAT_OPTIONS.find((o) => o.value === p.vat_treatment)?.label : null;
  const save = async () => {
    setError("");
    try { await classify.mutateAsync({ product_ids: [p.id], vat_treatment: treatment, tax_code: taxCode.trim() || null, vat_reason: reason.trim() || null }); setSaved(true); }
    catch (e) { setError(apiErrorMessage(e, "Could not change the VAT treatment.")); }
  };
  return (
    <fieldset className="space-y-3 rounded-lg border border-border p-3">
      <legend className="px-1 text-sm font-semibold text-foreground">Tax (VAT)</legend>
      <p className="flex items-center justify-between gap-2 text-sm">
        <span className="text-muted">Sold as</span>
        {current ? <span className="pesaa-badge pesaa-badge-neutral">{current}{p.vat_treatment === "standard" && rate.data?.rate ? ` · ${rate.data.rate}%` : ""}</span>
          : <span className="pesaa-badge pesaa-badge-warning">Not reviewed · standard rate for now</span>}
      </p>
      {!canClassify ? <p className="text-xs text-muted">Only people allowed to classify VAT can change this. Ask your accountant or the owner.</p> : <>
        <Field label="VAT treatment" hint={option?.hint}>
          <Select value={treatment} onChange={(e) => { setSaved(false); setTreatment(e.target.value as ProductVatTreatment); }}>
            {PRODUCT_VAT_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </Select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Tax code"><Input value={taxCode} maxLength={30} placeholder="e.g. EBM code" onChange={(e) => { setSaved(false); setTaxCode(e.target.value); }} /></Field>
          <Field label={needsReason ? "Reason" : "Reason (optional)"} required={needsReason}><Input value={reason} maxLength={255} placeholder={needsReason ? "Legal basis" : ""} onChange={(e) => { setSaved(false); setReason(e.target.value); }} /></Field>
        </div>
        <p className="text-xs text-muted">Only new sales use the new treatment. Sales already recorded keep the VAT they were sold with.</p>
        {error ? <p role="alert" className="text-xs text-(--error)">{error}</p> : saved && !dirty ? <p role="status" className="text-xs text-accent">VAT treatment saved.</p> : null}
        <Button type="button" variant="secondary" disabled={!dirty || (needsReason && !reason.trim())} loading={classify.isPending} onClick={() => void save()}>Save VAT</Button>
      </>}
    </fieldset>
  );
}

/** Variants tab: every variant with its attributes, SKU, price and stock; the existing editor changes them. */
function Variants({ product: p, fmt, onVariants }: { product: ApiProduct; fmt: (n: number) => string; onVariants?: () => void }) {
  const variants = (p.variants ?? []).filter((v) => v.is_active);
  return (
    <div className="space-y-3">
      {!variants.length ? <p className="text-muted">This product has no variants. Add sizes, colours or other options to sell it in several versions.</p> : (
        <ul className="divide-y divide-border rounded-lg border border-border">
          {variants.map((v) => {
            const [label, cls] = stockStatus(v.stock, v.min_stock ?? 0);
            return (
              <li key={v.id} className="space-y-1.5 px-3 py-2.5">
                <div className="flex flex-wrap gap-1">{Object.entries(v.attributes ?? {}).map(([k, val]) => <span key={k} className="pesaa-badge pesaa-badge-neutral">{k}: {val}</span>)}
                  {!Object.keys(v.attributes ?? {}).length && <span className="pesaa-badge pesaa-badge-neutral">Default</span>}</div>
                <div className="flex items-center justify-between gap-3 text-xs">
                  <span className="font-mono text-muted">{v.sku || "No SKU"}</span>
                  <span className="flex items-center gap-2"><span className="font-semibold tabular-nums text-foreground">{fmt(v.price)}</span><span className={`pesaa-badge ${cls}`}>{v.stock.toLocaleString()} · {label}</span></span>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {onVariants && <Button variant="secondary" onClick={onVariants}>{variants.length ? "Edit variants" : "Add variants"}</Button>}
    </div>
  );
}

/** Movements tab: the product's latest stock movements, newest first, with a link to all of them. */
function Movements({ productId }: { productId: string }) {
  const q = useStockMovements(1, { product_id: productId });
  const rows = (q.data?.items ?? []).slice(0, 8);
  if (q.isLoading) return <p className="text-xs text-muted">Loading…</p>;
  if (q.isError) return <p className="text-xs text-muted">Movements are recorded once stock is tracked per branch.</p>;
  return (
    <div className="space-y-2">
      {!rows.length ? <p className="text-muted">No stock movements for this product yet.</p> : (
        <ul className="divide-y divide-border rounded-lg border border-border">
          {rows.map((m) => (
            <li key={m.id} className="flex items-center justify-between gap-3 px-3 py-2.5">
              <span className="min-w-0"><span className="block truncate font-medium">{MOVEMENT_LABEL[m.movement_type] ?? m.movement_type}</span><span className="block truncate text-xs text-muted">{m.warehouse ?? "—"} · {fmtDateTime(m.created_at)}</span></span>
              <span className={`shrink-0 font-semibold tabular-nums ${m.quantity < 0 ? "text-(--error)" : "text-(--success)"}`}>{m.quantity > 0 ? "+" : ""}{Number(m.quantity).toLocaleString()}</span>
            </li>
          ))}
        </ul>
      )}
      <Link href="/inventory/movements" className="inline-flex min-h-11 items-center text-sm font-medium text-accent hover:underline md:min-h-0">All movements →</Link>
    </div>
  );
}

type BranchDraft = Record<string, { is_available: boolean; price: string; wholesale: string }>;
const fromRow = (r: ApiBranchSetting) => ({ is_available: r.is_available, price: r.price == null ? "" : String(r.price), wholesale: r.wholesale_price == null ? "" : String(r.wholesale_price) });

/** Every branch on one list: its stock (and warehouse), and, when the business uses branch prices, the price it sells at and
 *  whether it sells the product at all, changed right on the row and saved together. Empty price = the default. When branch
 *  prices are off, the owner is told where to switch them on. */
/** `mode`: "stock" lists each branch's stock (Stock tab); "prices" lists each branch's price and whether it sells the product (Pricing & tax tab). */
function Branches({ product: p, fmt, total, stockLabel, mode }: { product: ApiProduct; fmt: (n: number) => string; total?: number; stockLabel?: string; mode: "stock" | "prices" }) {
  const stock = useProductStockByBranch(p.id, { enabled: mode === "stock" });
  const status = useBranchPricingStatus();
  const pricingOn = !!status.data?.enabled && !!status.data.can_manage;
  const wholesaleOn = useWholesaleEnabled();
  const prices = useProductBranches(p.id, { enabled: pricingOn && mode === "prices" });
  const save = useUpdateProductBranches();
  const [draft, setDraft] = useState<BranchDraft>({});
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  const stockRows = mode === "stock" && stock.data?.uses_warehouses ? stock.data.items : [];
  const priceRows = pricingOn && mode === "prices" ? prices.data?.branches ?? [] : [];
  // One row per branch: stock rows first (with the shared warehouses), then branches that only have a price setting.
  const rows = [
    ...stockRows.map((r) => ({ key: r.branch_id ?? "shared", name: r.name, sub: r.warehouses.map((w) => w.name).join(", ") || "No warehouse", stock: r, price: priceRows.find((x) => x.branch_id === r.branch_id) })),
    ...priceRows.filter((x) => !stockRows.some((r) => r.branch_id === x.branch_id)).map((x) => ({ key: x.branch_id, name: x.branch_name, sub: x.is_main ? "Main branch" : "", stock: undefined, price: x })),
  ];

  const changes = priceRows.flatMap((r) => {
    const d = draft[r.branch_id];
    if (!d) return [];
    const price = d.price.trim() === "" ? null : Number(d.price);
    const wholesale = d.wholesale.trim() === "" ? null : Number(d.wholesale);
    const wholesaleChanged = wholesale !== (r.wholesale_price ?? null);
    return d.is_available !== r.is_available || price !== r.price || wholesaleChanged
      ? [{ branch_id: r.branch_id, is_available: d.is_available, price, ...(wholesaleChanged ? { wholesale_price: wholesale } : {}) }] : [];
  });
  const cost = prices.data?.cost ?? p.cost;
  const problem = changes.map((c) => {
    if (c.price == null) return "";
    const name = priceRows.find((b) => b.branch_id === c.branch_id)?.branch_name ?? "this branch";
    if (!Number.isFinite(c.price) || c.price <= 0) return `The price in ${name} must be more than ${fmt(0)}.`;
    return c.price < cost ? `The price in ${name} (${fmt(c.price)}) is below cost (${fmt(cost)}).` : "";
  }).find(Boolean) ?? "";
  const set = (r: ApiBranchSetting, patch: Partial<BranchDraft[string]>) => { setSaved(false); setDraft((d) => ({ ...d, [r.branch_id]: { ...(d[r.branch_id] ?? fromRow(r)), ...patch } })); };
  const submit = async () => {
    setError("");
    try { await save.mutateAsync({ id: p.id, branches: changes }); setDraft({}); setSaved(true); }
    catch (e) { setError(apiErrorMessage(e, "The branch changes could not be saved.")); }
  };
  const defaultPrice = prices.data?.default_price ?? p.price;
  // Pricing & tax: nothing to show for people who neither manage branch prices nor may switch them on.
  if (mode === "prices" && !pricingOn && !(status.data && !status.data.enabled && status.data.can_toggle)) return null;
  // Variants are priced per branch one by one, on the product's own page (variants × branches).
  if (mode === "prices" && pricingOn && p.has_variants) return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-border p-3">
      <div className="min-w-0"><h3 className="text-sm font-semibold text-foreground">Branch prices</h3><p className="text-xs text-muted">Each variant has its own price and availability per branch.</p></div>
      <Link href={`/inventory/products/${p.id}?tab=branches`} className="shrink-0 text-sm font-semibold text-accent hover:underline">Set per variant →</Link>
    </div>
  );

  return (
    <div className={mode === "prices" ? "rounded-xl border border-border p-3" : undefined}>
      {mode === "stock" ? <div className="flex items-baseline justify-between gap-2"><h3 className="text-xs font-semibold text-muted">{stockLabel}</h3><span className="text-lg font-semibold tabular-nums">{formatPackStock(total ?? 0, packagingOf(p))}</span></div>
        : <h3 className="text-sm font-semibold text-foreground">Branch prices</h3>}
      {rows.length > 0 && <ul className={`divide-y divide-border rounded-lg border border-border ${mode === "prices" ? "mt-1.5" : "mt-2"}`}>
        {rows.map((r) => {
          const ps = r.price;
          const d = ps ? draft[ps.branch_id] ?? fromRow(ps) : null;
          if (mode === "prices" && ps && d) return <li key={r.key} className={`flex items-center gap-2 px-3 py-1.5 ${!d.is_available ? "bg-surface/60" : ""}`}>
            <span className="min-w-0 flex-1 truncate text-sm font-medium" title={ps.branch_name}>{ps.branch_name}</span>
            {p.has_variants ? <span className="text-xs text-muted">Variant prices</span>
              : <Input type="number" min={0} step="any" inputMode="decimal" aria-label={`Price in ${ps.branch_name}`} placeholder={String(defaultPrice)}
                  className="h-8 w-24 shrink-0 px-2 text-right text-sm tabular-nums" value={d.price} disabled={!ps.editable || !d.is_available} onChange={(e) => set(ps, { price: e.target.value })} />}
            <Toggle checked={d.is_available} onChange={(on) => set(ps, { is_available: on })} disabled={!ps.editable} size="sm" label={`${d.is_available ? "Sold" : "Not sold"} in ${ps.branch_name}`} />
            {wholesaleOn && !p.has_variants && prices.data && <Input type="number" min={0} step="any" inputMode="decimal" aria-label={`Wholesale price in ${ps.branch_name}`}
              placeholder={prices.data.default_wholesale_price != null ? `${prices.data.default_wholesale_price} whl` : "Whl"} title="Wholesale price in this branch (empty = the product's)" className="h-8 w-24 shrink-0 px-2 text-right text-sm tabular-nums"
              value={d.wholesale} disabled={!ps.editable || !d.is_available} onChange={(e) => set(ps, { wholesale: e.target.value })} />}
          </li>;
          return <li key={r.key} className={`space-y-2 px-3 py-2.5 ${d && !d.is_available ? "bg-surface/60" : ""}`}>
            <div className="flex items-center justify-between gap-2">
              <span className="min-w-0"><span className="block truncate font-medium">{r.name}</span>{r.sub && <span className="block truncate text-xs text-muted">{r.sub}</span>}</span>
              {r.stock && <span className="inline-flex shrink-0 items-center gap-2"><StockPill status={r.stock.status} /><span className="font-semibold tabular-nums">{formatPackStock(r.stock.on_hand, packagingOf(p))}</span></span>}
            </div>
            {ps && d && <div className="flex items-center gap-2">
              {p.has_variants ? <span className="flex-1 text-xs text-muted">Variant prices</span>
                : <Input type="number" min={0} step="any" inputMode="decimal" aria-label={`Price in ${ps.branch_name}`} placeholder={`${defaultPrice} (default)`}
                    className="min-w-0 flex-1 text-right tabular-nums" value={d.price} disabled={!ps.editable || !d.is_available} onChange={(e) => set(ps, { price: e.target.value })} />}
              <label className="inline-flex shrink-0 items-center gap-1.5 text-xs text-muted">
                <Toggle checked={d.is_available} onChange={(on) => set(ps, { is_available: on })} disabled={!ps.editable} size="sm" label={`Sell in ${ps.branch_name}`} />
                {d.is_available ? "Sold here" : "Hidden"}
              </label>
            </div>}
          </li>;
        })}
      </ul>}
      {mode === "stock" ? null : pricingOn ? <>
        {(problem && changes.length) || error ? <p role="alert" className="mt-2 text-xs text-red-600">{error || problem}</p>
          : saved && !changes.length ? <p role="status" className="mt-2 text-xs text-accent">Saved. The tills use it from the next sale.</p>
          : <p className="mt-2 text-xs text-muted">Empty = default ({fmt(defaultPrice)}). Switch off to stop selling it there.</p>}
        {changes.length > 0 && <div className="mt-2 flex flex-wrap gap-2">
          <Button onClick={() => void submit()} disabled={!!problem} loading={save.isPending}>Save {changes.length} branch change{changes.length === 1 ? "" : "s"}</Button>
          <Button variant="secondary" onClick={() => { setDraft({}); setError(""); }}>Undo</Button>
        </div>}
      </> : status.data && !status.data.enabled && status.data.can_toggle ? <p className="mt-2 text-xs text-muted">
        To give a branch its own price or stop selling this there, <Link href="/settings/sales-pricing" className="font-medium text-accent hover:underline">switch on branch prices</Link>.
      </p> : null}
    </div>
  );
}
