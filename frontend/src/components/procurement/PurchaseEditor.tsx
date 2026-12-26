"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Plus, Trash2 } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { useAppConfig } from "@/lib/appConfig";
import { formatMoney } from "@/lib/money";
import { purchaseLineMinor, scaled } from "@/lib/purchaseAmounts";
import { useMyBranch, useCreatePurchaseOrder, useUpdatePurchaseOrder, useAttachPurchaseFile, useProducts, useProduct, useSuppliers } from "@/lib/api/hooks";
import type { ApiProduct, PurchaseOrder } from "@/lib/api";
import { Drawer } from "@/components/ui/Drawer";
import { Button } from "@/components/ui/Button";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { fieldErrorsOf } from "@/lib/api/errors";
import { TableScroll } from "@/components/ui/TableScroll";
import { PageLoader } from "@/components/ui/PageLoader";
import { AccountPicker, FinancialError } from "@/components/accounting/FinancialShared";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { FileDropzone, FormErrorSummary } from "@/components/ui/FormKit";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { useDebouncedValue } from "@/lib/useDebouncedValue";

type Row = { isService: boolean; expenseAccount: string; taxRate: 0 | 18; id: string; product: ApiProduct | null; productId: string; name: string; sku: string | null; variantId: string; cost: string; quantity: string; updateCost: boolean; updatePrice: boolean; sellingPrice: string;
  /** What the line is bought in: "" the product's default purchase package, "base" loose base units, or a package id. */
  unit: string };
const newRow = (id: string): Row => ({isService: false, expenseAccount: "", taxRate: 18, id, product: null, productId: "", name: "", sku: null, variantId: "", cost: "", quantity: "1", updateCost: false, updatePrice: false, sellingPrice: "", unit: ""});

/** prefillProductId: start a new order with this product on the first line (the reorder link of Inventory Reports → stock alerts). */
export function PurchaseEditor({ initial, onClose, onSaved, page = false, prefillProductId }: { initial?: PurchaseOrder; onClose: () => void; onSaved: (purchase: PurchaseOrder) => void; page?: boolean; prefillProductId?: string }) {
  const { currency, vatEnabled } = useAppConfig();
  const { hasPermission, activeBranchId, user } = useAuth();
  const canPrice = hasPermission("pricing:update");
  const code = initial?.currency_code || currency;
  const money = (value: string | number, ccy = code) => formatMoney(Number(value), ccy, {showCode: true});
  const [supplier, setSupplier] = useState(initial?.supplier_id || "");
  const [supplierSearch, setSupplierSearch] = useState("");
  const [supplierPage, setSupplierPage] = useState(1);
  const suppliers = useSuppliers(supplierPage, 25, useDebouncedValue(supplierSearch));
  const [expected, setExpected] = useState(initial?.expected_date || "");
  const [orderDate, setOrderDate] = useState(initial?.order_date || initial?.created_at?.slice(0, 10) || "");
  const [terms, setTerms] = useState(initial?.payment_terms_days == null ? "" : String(initial.payment_terms_days));
  const [supplierRef, setSupplierRef] = useState(initial?.supplier_reference || "");
  const [instructions, setInstructions] = useState(initial?.delivery_instructions || "");
  const [notes, setNotes] = useState(initial?.notes || "");
  const [dirty, setDirty] = useState(false);
  const [rows, setRows] = useState<Row[]>(() => initial ? initial.items.map(item => ({isService: !!item.is_service, expenseAccount: item.expense_account_id || "", taxRate: Number(item.tax_rate ?? 18) === 0 ? 0 : 18, id: item.id, product: null, productId: item.product_id || "", name: item.product_name, sku: item.sku, variantId: item.variant_id || "", cost: String(item.unit_cost), quantity: String(item.quantity), updateCost: !!item.update_catalog_cost, updatePrice: item.selling_price != null, sellingPrice: item.selling_price != null ? String(item.selling_price) : "",
    unit: item.packaging_id ? String(item.packaging_id) : item.stock_factor != null && Number(item.stock_factor) === 1 ? "base" : ""})) : [newRow("first")]);
  const prefill = useProduct(!initial ? prefillProductId : undefined);
  useEffect(() => {
    const value = prefill.data;
    if (!value) return;
    queueMicrotask(() => setRows(previous => previous.length === 1 && !previous[0].productId
      ? [{...previous[0], product: value, productId: value.id, name: value.name, sku: value.sku, cost: (Number(purchaseLineMinor(String(value.cost), String(value.conversion_factor || 1)) || BigInt(0)) / 100).toFixed(2), sellingPrice: String(value.price)}]
      : previous));
  }, [prefill.data]);
  const branchId = initial?.branch_id || activeBranchId || undefined;
  const branch = useMyBranch(branchId, {enabled: !!branchId});
  const create = useCreatePurchaseOrder(), update = useUpdatePurchaseOrder();
  const attach = useAttachPurchaseFile();
  const [files, setFiles] = useState<File[]>([]);
  const [savingFiles, setSavingFiles] = useState(false);
  const busy = create.isPending || update.isPending || savingFiles;
  const submitting = useRef(false);
  const clientReference = useRef("");
  const [error, setError] = useState<unknown>(null);
  const { confirm, dialog } = useConfirmDialog();
  const subtotal = rows.reduce((sum, row) => sum + (purchaseLineMinor(row.cost, row.quantity) ?? BigInt(0)), BigInt(0));
  const total = subtotal - (scaled(String(initial?.discount || 0), 2) || BigInt(0)) + (scaled(String(initial?.tax || 0), 2) || BigInt(0));
  useEffect(() => { if (!initial) queueMicrotask(() => { const today = new Date(); setOrderDate(`${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`); }); }, [initial]);
  useEffect(() => { if (!dirty) return; const warn = (event: BeforeUnloadEvent) => {event.preventDefault(); event.returnValue = "";}; window.addEventListener("beforeunload", warn); return () => window.removeEventListener("beforeunload", warn); }, [dirty]);
  const taxable = rows.reduce((sum, row) => sum + (vatEnabled && row.taxRate === 18 ? purchaseLineMinor(row.cost, row.quantity) || BigInt(0) : BigInt(0)), BigInt(0));
  const discountMinor = scaled(String(initial?.discount || 0), 2) || BigInt(0);
  const denominator = subtotal * BigInt(118);
  const numerator = taxable * (subtotal - discountMinor) * BigInt(18);
  const includedVat = denominator > BigInt(0) ? (numerator + denominator / BigInt(2)) / denominator : BigInt(0);
  function change(id: string, patch: Partial<Row>) { setDirty(true); setRows(previous => previous.map(row => row.id === id ? {...row, ...patch} : row)); }
  function leave() { if (busy) return; if (dirty) confirm({title: "Discard unsaved purchase?", message: "Your changes have not been saved.", confirmLabel: "Discard changes", danger: true, onConfirm: onClose}); else onClose(); }
  async function submit(status: "Draft" | "PendingApproval") {
    if (submitting.current) return;
    setError(null);
    if (!orderDate || (expected && expected < orderDate) || (status !== "Draft" && !supplier)) {setError({detail: "Enter a valid order date, delivery date and supplier before submitting."}); return;}
    for (const row of rows) {
      if ((row.isService ? !row.expenseAccount : !row.productId) || !row.name || purchaseLineMinor(row.cost, row.quantity) === null || (row.product?.has_variants && !row.variantId) || (row.updatePrice && scaled(row.sellingPrice, 2) === null)) {setError({detail: "Choose a product and variant, positive quantity and valid prices for every item."}); return;}
    }
    submitting.current = true;
    if (!clientReference.current) clientReference.current = crypto.randomUUID();
    try {
      const data = {supplier_id: supplier || null, branch_id: initial?.branch_id || activeBranchId || null, order_date: orderDate, payment_terms_days: terms === "" ? null : Number(terms), supplier_reference: supplierRef.trim() || null, delivery_instructions: instructions.trim() || null, expected_date: expected || null, notes: notes.trim() || null, status, client_reference: clientReference.current, currency_code: code, items: rows.map(row => ({is_service: row.isService, expense_account_id: row.isService ? row.expenseAccount : null, tax_rate: vatEnabled ? row.taxRate : 0 as 0 | 18, product_id: row.productId || null, variant_id: row.variantId || null, product_name: row.name, sku: row.sku, unit_cost: row.cost, quantity: row.quantity, update_catalog_cost: row.updateCost, selling_price: row.updatePrice ? row.sellingPrice : null,
        packaging_id: !row.isService && row.unit && row.unit !== "base" ? row.unit : null, base_unit: !row.isService && row.unit === "base"}))};
      const result = initial ? await update.mutateAsync({id: initial.id, data}) : await create.mutateAsync(data);
      setSavingFiles(true);
      for (const file of files) await attach.mutateAsync({id: result.data.id, file});
      setFiles([]); setSavingFiles(false);
      setDirty(false); onSaved(result.data);
    } catch (cause) {setError(cause);} finally {submitting.current = false; setSavingFiles(false);}
  }
  const content = <form onSubmit={event => {event.preventDefault(); void submit("Draft");}} onChange={() => setDirty(true)} className="space-y-5">
    {dialog}
    {page && <header className="flex flex-wrap items-start justify-between gap-3"><div><nav aria-label="Breadcrumb" className="mb-1 flex flex-wrap items-center gap-1 text-xs text-muted"><Link href="/procurement" className="hover:text-foreground">Purchases</Link><span aria-hidden>›</span><Link href="/procurement/orders" className="hover:text-foreground">Purchase Orders</Link><span aria-hidden>›</span><span className="font-medium text-foreground">{initial ? initial.reference : "New Purchase Order"}</span></nav><h1 className="pesaa-page-title">{initial ? `Edit ${initial.reference}` : "New Purchase Order"}</h1><p className="mt-1 text-sm text-muted">Create a purchase order to restock inventory or buy services.</p></div><Button variant="outline" onClick={leave}>Back to Purchases</Button></header>}
    {error ? <FormErrorSummary error={error} /> : null}
    <FieldErrors errors={fieldErrorsOf(error)}>
    <fieldset disabled={busy} className="grid min-w-0 gap-5 xl:grid-cols-3">
      <div className="min-w-0 space-y-5 xl:col-span-2">
        <section className="space-y-3 rounded-xl border border-border bg-card p-4"><h2 className="pesaa-card-title">Purchase information</h2>
          <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2">
            <Field label="Supplier" required name="supplier_id"><SearchSelect label="Supplier" required value={supplier} selectedLabel={suppliers.data?.items.find(item => item.id === supplier)?.name || (supplier ? initial?.supplier?.name || "Selected supplier" : "")} query={supplierSearch} onQueryChange={value => {setSupplierSearch(value); setSupplierPage(1);}} loading={suppliers.isFetching} error={suppliers.isError ? suppliers.error : undefined} onRetry={() => void suppliers.refetch()} items={(suppliers.data?.items || []).map(item => ({id: item.id, label: item.name, hint: [item.phone, item.email].filter(Boolean).join(" · ") || undefined}))} onSelect={id => {setSupplier(id); setDirty(true);}} placeholder="Search supplier by name…" emptyText={suppliers.error ? "Suppliers could not be loaded" : "No supplier matches. Add one, then search again."} footer={<Link className="text-accent hover:underline" href="/procurement/suppliers" target="_blank" rel="noopener noreferrer">Add or view suppliers ↗</Link>} /></Field>
            <Field label="Order date" required name="order_date"><Input type="date" required value={orderDate} onChange={event => setOrderDate(event.target.value)} /></Field>
            <Field label="Expected delivery" name="expected_date"><Input type="date" min={orderDate || undefined} value={expected} onChange={event => setExpected(event.target.value)} /></Field>
            <Field label="Purchase order number"><Input readOnly value={initial?.reference || "Assigned securely when saved"} /></Field>
            <Field label="Receiving branch" hint="Use the branch selector in the top bar to change your authorized working branch. Inventory balances are held across the business."><Input readOnly value={branch.data?.name || user?.branchName || (branchId ? "Loading…" : "Main branch (assigned by server)")} /></Field>
            <Field label="Payment terms" name="payment_terms_days"><Select value={terms} onChange={event => setTerms(event.target.value)}><option value="">Not specified</option><option value="0">Due on receipt</option><option value="7">Net 7</option><option value="15">Net 15</option><option value="30">Net 30</option>{terms && !["0", "7", "15", "30"].includes(terms) && <option value={terms}>Net {terms}</option>}</Select></Field>
            <Field label="Supplier reference" name="supplier_reference"><Input maxLength={100} value={supplierRef} onChange={event => setSupplierRef(event.target.value)} /></Field>
          </div>
        </section>
        <section className="min-w-0 rounded-xl border border-border bg-card"><div className="flex items-center justify-between p-4"><h2 className="pesaa-card-title">Purchase items</h2><Button variant="outline" size="sm" disabled={rows.length >= 200} onClick={() => {setDirty(true); setRows(previous => [...previous, newRow(crypto.randomUUID())]);}}><Plus size={14} />Add item</Button></div>
          <TableScroll mobileLayout="cards" label="Purchase items"><table className="w-full min-w-[900px] table-fixed text-left text-sm"><colgroup><col /><col className="w-28" /><col className="w-40" /><col className="w-32" /><col className="w-36" /><col className="w-32" /><col className="w-12" /></colgroup><thead><tr><th className="px-3 py-2.5 whitespace-nowrap">Product / variant</th><th className="px-3 py-2.5 whitespace-nowrap">SKU</th><th className="px-3 py-2.5 whitespace-nowrap text-right">Qty and unit</th><th className="px-3 py-2.5 whitespace-nowrap text-right">Cost per unit</th><th className="px-3 py-2.5 whitespace-nowrap">Tax</th><th className="px-3 py-2.5 whitespace-nowrap text-right">Line total</th><th className="px-3 py-2.5"><span className="sr-only">Remove</span></th></tr></thead><tbody className="divide-y divide-border">{rows.map((row, index) => <PurchaseRow key={row.id} row={row} index={index} currency={code} catalogCurrency={currency} money={money} canPrice={canPrice} vatEnabled={vatEnabled} onChange={patch => change(row.id, patch)} onRemove={rows.length > 1 ? () => {setDirty(true); setRows(previous => previous.filter(item => item.id !== row.id));} : undefined} />)}</tbody></table></TableScroll>
          <p className="p-4 text-xs text-muted">Costs are VAT-inclusive. Catalog price changes apply only when received. Service lines post to their selected expense account and never increase stock.</p>
        </section>
        <section className="space-y-4 rounded-xl border border-border bg-card p-4"><h2 className="pesaa-card-title">Notes and attachments</h2><div className="grid gap-3 sm:grid-cols-2"><Field label="Purchase notes"><Textarea rows={3} maxLength={5000} placeholder="e.g. Reorder for Q4 stock, urgent delivery…" value={notes} onChange={event => setNotes(event.target.value)} /></Field><Field label="Delivery instructions"><Textarea rows={3} maxLength={2000} placeholder="e.g. Deliver to main store, before 5 PM…" value={instructions} onChange={event => setInstructions(event.target.value)} /></Field></div><FileDropzone label="Attachments" files={files} onChange={setFiles} hint="PDF, PNG or JPEG. Up to 10 files, 5 MB each. Files upload after the order is saved." /></section>
      </div>
      <aside className="h-fit space-y-3 rounded-xl border border-border bg-card p-4 xl:sticky xl:top-16"><h2 className="pesaa-card-title">Order summary</h2><div className="flex justify-between text-sm"><span>Items subtotal (inclusive)</span><span>{money(Number(subtotal) / 100)}</span></div>{!!initial?.discount && <div className="flex justify-between text-sm"><span>Discount</span><span>{money(initial.discount)}</span></div>}{!!initial?.tax && <div className="flex justify-between text-sm"><span>Existing additional tax</span><span>{money(initial.tax)}</span></div>}<div className="flex justify-between text-sm"><span>Net of included VAT</span><span>{money(Number(subtotal - discountMinor - includedVat) / 100)}</span></div><div className="flex justify-between text-sm"><span>Included VAT</span><span>{money(Number(includedVat) / 100)}</span></div><div className="flex items-baseline justify-between border-t border-border pt-3"><span className="font-semibold">Grand total</span><span className="text-lg font-bold tabular-nums text-accent">{money(Number(total) / 100)}</span></div><p className="text-xs text-muted">Currency: {code}. A purchase order reserves no stock and records no payment. Bills are posted when deliveries are confirmed.</p><Button type="submit" variant="outline" className="w-full" disabled={busy}>{busy ? "Saving…" : initial ? "Save changes" : "Save as Draft"}</Button>{!initial && <Button className="w-full" disabled={busy} onClick={() => void submit("PendingApproval")}>Create Purchase Order</Button>}<Button variant="ghost" className="w-full" onClick={leave}>Cancel</Button></aside>
    </fieldset>
    </FieldErrors>
  </form>;
  return page ? content : <Drawer open title={initial ? "Edit Purchase" : "New Purchase"} size="xl" onClose={leave}><div className="p-5">{content}</div></Drawer>;
}

/** Buy by the package (3 Cartons of 6 = 18 pieces) or in loose base units. The cost follows the unit picked; stock receives
 *  quantity × the package size, which is frozen on the order line. */
function PurchaseUnit({product, row, currency, catalogCurrency, onChange, index}: {product: ApiProduct; row: Row; currency: string; catalogCurrency: string; onChange: (patch: Partial<Row>) => void; index: number}) {
  const packages = (product.packages ?? []).filter(item => item.can_purchase);
  const base = product.unit?.name || "unit";
  const fallback = packages.find(item => item.is_purchase_default);
  if (!packages.length) return <p className="text-right text-[11px] text-muted">per {base}</p>;
  const size = (unit: string) => unit === "base" ? 1 : (packages.find(item => item.id === unit) ?? fallback)?.units_per_package ?? Number(product.conversion_factor || 1);
  const choose = (unit: string) => onChange({unit, cost: currency === catalogCurrency ? (Number(product.cost || 0) * size(unit)).toFixed(2) : row.cost});
  const factor = size(row.unit);
  const qty = Number(row.quantity || 0);
  return <>
    <Select aria-label={`Unit ${index + 1}`} className="text-xs" value={row.unit} onChange={event => choose(event.target.value)}>
      {fallback && <option value="">{fallback.name} of {fallback.units_per_package}</option>}
      {packages.filter(item => item.id !== fallback?.id).map(item => <option key={item.id} value={item.id}>{item.name} of {item.units_per_package}</option>)}
      <option value="base">{base} (loose)</option>
    </Select>
    {factor !== 1 && qty > 0 && <p className="text-right text-[11px] text-muted">= {Number((qty * factor).toFixed(3)).toLocaleString()} {base}</p>}
  </>;
}

function PurchaseRow({row, index, currency, catalogCurrency, money, canPrice, vatEnabled, onChange, onRemove}: {row: Row; index: number; currency: string; catalogCurrency: string; money: (value: string | number, code?: string) => string; canPrice: boolean; vatEnabled: boolean; onChange: (patch: Partial<Row>) => void; onRemove?: () => void}) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const products = useProducts(page, 25, useDebouncedValue(search), true);
  const selected = useProduct(row.productId || undefined, {enabled: !row.product && !!row.productId});
  const product = row.product || selected.data;
  const variant = product?.variants.find(item => item.id === row.variantId);
  const catalogCost = variant?.cost ?? product?.cost;
  const catalogPrice = variant?.price ?? product?.price;
  const total = purchaseLineMinor(row.cost, row.quantity);
  function pick(id: string) {
    const value = products.data?.items.find(item => item.id === id);
    if (value) onChange({product: value, productId: value.id, name: value.name, sku: value.sku, variantId: "", cost: currency === catalogCurrency ? (Number(purchaseLineMinor(String(value.cost), String(value.conversion_factor || 1)) || BigInt(0)) / 100).toFixed(2) : "", sellingPrice: String(value.price)});
  }
  return <tr className="align-top">
    <td className="space-y-2 px-3 py-3">
      <Select aria-label={`Item type ${index + 1}`} className="w-auto max-w-full" value={row.isService ? "service" : "product"} onChange={event => onChange({isService: event.target.value === "service", product: null, productId: "", variantId: "", name: "", sku: null, updateCost: false, updatePrice: false})}><option value="product">Inventory product</option><option value="service">Service</option></Select>
      {row.isService ? <><Input aria-label={`Service description ${index + 1}`} required maxLength={255} placeholder="Describe service…" value={row.name} onChange={event => onChange({name: event.target.value})} /><AccountPicker label={`Expense account ${index + 1}`} type="Expense" optional={false} required value={row.expenseAccount} onChange={value => onChange({expenseAccount: value})} /></> : <>
      <SearchSelect label={`Product ${index + 1}`} required value={row.productId} selectedLabel={row.name} query={search} onQueryChange={value => {setSearch(value); setPage(1);}} loading={products.isFetching} error={products.isError ? products.error : undefined} onRetry={() => void products.refetch()}
        items={(products.data?.items || []).map(item => ({id: item.id, label: item.name, hint: item.sku || undefined}))} onSelect={pick} placeholder="Search name, SKU or barcode…" emptyText={products.error ? "Products could not be loaded" : "No product matches"}
        footer={(products.data?.total || 0) > 25 ? <span className="text-muted">Showing the first 25 of {products.data!.total}. Keep typing to narrow the list.</span> : undefined} />
      {product?.has_variants && <Select required aria-label={`Variant ${index + 1}`} value={row.variantId} onChange={event => {const value = product.variants.find(item => item.id === event.target.value); if(value) onChange({variantId: value.id, sku: value.sku, cost: currency === catalogCurrency ? (Number(purchaseLineMinor(String(value.cost), String(product.conversion_factor || 1)) || BigInt(0)) / 100).toFixed(2) : "", sellingPrice: String(value.price)});}}><option value="">Choose variant</option>{product.variants.filter(item => item.is_active || item.id === row.variantId).map(item => <option key={item.id} value={item.id}>{Object.values(item.attributes).join(" / ")}</option>)}</Select>}
      {products.isLoading && <PageLoader variant="compact" />}<FinancialError error={products.error || selected.error} />
      {canPrice && <details className="text-xs"><summary className="cursor-pointer text-accent">Catalog price options</summary><div className="space-y-2 py-2"><p className="text-muted">Current cost: {catalogCost == null ? "—" : money(catalogCost, catalogCurrency)}. Price: {catalogPrice == null ? "—" : money(catalogPrice, catalogCurrency)}.</p><label className="flex gap-2"><input type="checkbox" checked={row.updateCost} onChange={event => onChange({updateCost: event.target.checked})} />Update catalog cost on receipt</label><label className="flex gap-2"><input type="checkbox" checked={row.updatePrice} onChange={event => onChange({updatePrice: event.target.checked, sellingPrice: row.sellingPrice || String(catalogPrice ?? "")})} />Update selling price on receipt</label>{row.updatePrice && <Input aria-label={`Selling price ${index + 1}`} value={row.sellingPrice} onChange={event => onChange({sellingPrice: event.target.value})} />}</div></details>}
      </>}
    </td>
    <td className="px-3 py-3 text-xs text-muted whitespace-nowrap break-keep">{row.sku || "—"}</td>
    <td className="space-y-1.5 px-3 py-3"><Input aria-label={`Quantity ${index + 1}`} className="text-right tabular-nums" inputMode="decimal" required value={row.quantity} onChange={event => onChange({quantity: event.target.value})} />
      {!row.isService && product && !product.has_variants && <PurchaseUnit product={product} row={row} currency={currency} catalogCurrency={catalogCurrency} onChange={onChange} index={index} />}</td>
    <td className="px-3 py-3"><Input aria-label={`Unit cost ${index + 1}`} className="text-right tabular-nums" inputMode="decimal" required value={row.cost} onChange={event => onChange({cost: event.target.value})} /></td>
    <td className="px-3 py-3"><Select aria-label={`Tax ${index + 1}`} disabled={!vatEnabled} value={vatEnabled ? row.taxRate : 0} onChange={event => onChange({taxRate: Number(event.target.value) as 0 | 18})}><option value={18}>VAT 18% included</option><option value={0}>Exempt / no VAT</option></Select></td>
    <td className="whitespace-nowrap px-3 py-3 text-right font-semibold tabular-nums">{total === null ? "—" : money(Number(total) / 100, currency)}</td>
    <td className="px-3 py-3">{onRemove && <Button size="sm" variant="ghost" aria-label={`Remove item ${index + 1}`} onClick={onRemove}><Trash2 size={14} /></Button>}</td>
  </tr>;
}
