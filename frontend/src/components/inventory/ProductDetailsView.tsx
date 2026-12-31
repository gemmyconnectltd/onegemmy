"use client";

import { useState, type ReactNode } from "react";
import { useCanSeeCost } from "@/lib/costVisibility";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Copy, Edit2, MoreHorizontal, PackagePlus } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { useCan } from "@/lib/can";
import { useAppConfig } from "@/lib/appConfig";
import { fmtMoney } from "@/lib/config";
import { ProductGallery } from "@/components/inventory/ProductGallery";
import { useBranchPricingStatus, useMyBranch, useMyEntitlements, useProductDetails, useProductStockByBranch, useSetProductBranchStock, useUpdateProduct, useRestockProduct, useUploadProductImage, useVatRate, useWarehouses } from "@/lib/api/hooks";
import { ProductStockByBranch } from "./ProductStockByBranch";
import { PRODUCT_VAT_OPTIONS } from "@/lib/api/inventory";
import { ProductAvatar } from "./ProductAvatar";
import { ProductFormDrawer, saveFormStock, type ProductFormValues } from "./ProductFormDrawer";
import { RestockDrawer, applyStockChange } from "./RestockDrawer";
import { ProductActivityView } from "./ProductActivity";
import { ProductBranchPrices } from "./ProductBranchPrices";
import { VariantBranchMatrix } from "./VariantBranchMatrix";
import { VariantsDrawer } from "./VariantsDrawer";
import { PageLoader } from "@/components/ui/PageLoader";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Button } from "@/components/ui/Button";
import { useBatchExpiryOn } from "@/lib/batches";
import { useProductLots } from "@/lib/api/lots";
import { fmtDate } from "@/lib/date";
import { Pill, qty } from "./batchParts";
import { ProductBatches } from "./ProductBatches";

const GREEN_HOVER = "hover:border-primary hover:bg-primary hover:text-primary-foreground";  // the medicine page's three actions

export function ProductDetailsView({id, initialTab}: {id: string; initialTab?: string}) {
  const query = useProductDetails(id);
  // The tab is for people who manage branch prices, while the business has them switched on.
  const branchStatus = useBranchPricingStatus({ enabled: useMyEntitlements().data?.features?.branch_pricing === true });
  const branchPricing = !!branchStatus.data?.enabled && !!branchStatus.data.can_manage;
  const {user, activeBranchId} = useAuth();
  // Reset per-context activity state when switching workspace or identity.
  const contextKey = `${user?.id}:${activeBranchId}:${id}`;
  const {currencySymbol, vatEnabled} = useAppConfig();
  const vatRate = useVatRate();
  const can = useCan();
  const {confirm, dialog} = useConfirmDialog();
  const router = useRouter();
  const [tab, setTab] = useState(initialTab);
  const warehousesOn = !!useWarehouses().data?.enabled;  // each branch keeps its own stock: show it per branch
  const batchExpiry = useBatchExpiryOn();
  const [editing, setEditing] = useState(false);
  const [restocking, setRestocking] = useState(false);
  const [variants, setVariants] = useState(false);
  const [copied, setCopied] = useState(false);
  const update = useUpdateProduct(); const restock = useRestockProduct(); const upload = useUploadProductImage();
  const data = query.data; const p = data?.product;
  const byBatch = batchExpiry && !!p?.tracks_expiry && can("stock","read");  // a pharmacy's medicine: its page leads with batches and expiry
  const lots = useProductLots(id, byBatch).data;
  const branch = useMyBranch(activeBranchId || undefined, { enabled: !!activeBranchId && byBatch }).data?.name;
  const restricted = user?.branchIds != null || user?.branchId != null;
  // Branches are isolated: a branch user adjusts and restocks only their own branch's warehouses, and their minimum is their
  // branch's reorder level. Without warehouses the business keeps one company-wide figure that only company-wide people change.
  const canAdjust = can("stock","create") && (!restricted || warehousesOn);
  const ownBranch = restricted && warehousesOn ? activeBranchId ?? user?.branchId ?? null : null;
  const setBranchStock = useSetProductBranchStock();
  const branchLevels = useProductStockByBranch(id, { enabled: !!ownBranch && editing });
  const ownLevel = branchLevels.data?.items.find((r) => r.branch_id === ownBranch)?.reorder_level;
  const fmt = (value: number) => fmtMoney(value, currencySymbol);
  const seeCost = useCanSeeCost();  // cost price and margin: owners, administrators and "See cost prices"
  if (query.isLoading) return <PageLoader variant="page" />;
  const errorInfo = query.error as {status?:number; detail?:string; message?:string} | null;
  if (query.error || !p || !data) return <div className="space-y-4 rounded-xl border border-border bg-card p-6" role="alert"><h1 className="pesaa-page-title">{errorInfo?.status===404?"Product not found":errorInfo?.status===403?"Access denied":"Product unavailable"}</h1><p>{errorInfo?.detail || errorInfo?.message || "This product was not found or you do not have access."}</p><Button variant="secondary" onClick={()=>void query.refetch()}>Try again</Button><Link className="ml-4 text-accent" href="/inventory/products">Back to products</Link></div>;
  const initial: ProductFormValues = {name:p.name,sku:p.sku??"",barcode:p.barcode??"",subcategory:p.subcategory??"",category:p.category?.name??"",category_id:p.category_id??"",brand:p.brand?.name??"",brand_id:p.brand_id??"",unit:p.unit?.name??"",unit_id:p.unit_id??"",tracksSerials:!!p.tracks_serials,tracksExpiry:!!p.tracks_expiry,price:p.price,cost:p.cost,stock:p.stock,minStock:p.min_stock,wholesalePrice:p.wholesale_price??null,wholesaleMinQty:p.wholesale_min_qty??null,image_url:p.image_url,vatTreatment:p.vat_treatment??"",taxCode:p.tax_code??"",vatReason:p.vat_reason??""};
  const tabs: string[][] = byBatch ? [["overview","Overview"],["batches","Batches"],["history","Inventory history"],...(data.modules.includes("sales") ? [["sales","Sales history"]] : []),...(data.modules.includes("procurement") ? [["purchases","Purchase history"]] : []),["branches","Pricing"],["activity","Activity log"],...(p.tracks_serials ? [["serials","Serials"]] : []),...(warehousesOn ? [["by-branch","Stock by branch"]] : [])]
    : [["overview","Overview"],["stock","Stock"],["history","History"],...(data.modules.includes("sales") ? [["sales","Sales"]] : []),...(data.modules.includes("procurement") ? [["purchases","Purchases"]] : []),["transfers","Transfers"],["adjustments","Adjustments"],...(p.tracks_serials ? [["serials","Serials"]] : []),...(warehousesOn ? [["by-branch","Stock by branch"]] : []),...(branchPricing ? [["branches","Branches & prices"]] : [])];
  const activeTab = tabs.find(([key])=>key===tab)?.[0] ?? (tab===undefined && byBatch ? "batches" : "overview");
  const details: [string, string | number | null | undefined][] = [["Description",p.description],["SKU",p.sku],["Barcode",p.barcode],["Category",p.category?.name],["Subcategory",p.subcategory],["Brand",p.brand?.name],["Unit",p.unit?.name],["Product type",p.has_variants?"With variants":p.sale_by_weight?"Sold by weight":"Standard"],["Supplier",p.supplier?.name],["Selling price",fmt(p.price)],...(seeCost ? [["Cost price",fmt(p.cost)] as [string, string]] : []),["VAT treatment",!vatEnabled ? "Business not VAT-registered: no VAT charged" : p.vat_treatment ? `${PRODUCT_VAT_OPTIONS.find(o=>o.value===p.vat_treatment)?.label ?? p.vat_treatment}${p.vat_treatment==="standard" && vatRate.data?.rate ? ` (${vatRate.data.rate}%)` : ""}` : "Not reviewed (standard rate applies)"],...(byBatch && data.total_sold!=null ? [["Total sold",`${data.total_sold} units`] as [string, string]] : []),["Tax code",p.tax_code],["VAT reason",p.vat_reason],["Pricing mode",vatEnabled ? (vatRate.data?.mode === "exclusive" ? "VAT added to selling price" : "Selling price includes VAT") : null],["VAT reviewed",p.vat_reviewed_at ? new Date(p.vat_reviewed_at).toLocaleString() : null],["Status",p.is_active?"Active":"Inactive"],["Created",p.created_at?new Date(p.created_at).toLocaleString():null],["Updated",p.updated_at?new Date(p.updated_at).toLocaleString():null]];
  const pricing = [...details.filter(([label])=>["Selling price","Cost price","VAT treatment","Pricing mode"].includes(label)),...(p.wholesale_price!=null ? [["Wholesale price",`${fmt(p.wholesale_price)}${p.wholesale_min_qty ? ` from ${p.wholesale_min_qty}` : ""}`] as [string, string]] : [])];
  const unitName = p.unit?.abbreviation||p.unit?.name;
  const medicine: [string, ReactNode, ReactNode][] = [[branch?`On hand, ${branch}`:"On hand",lots?qty(lots.on_hand,unitName):"—",null],["Sellable",lots?qty(lots.sellable,unitName):"—",lots&&lots.expired>0?`${qty(lots.expired)} expired`:null],["Selling price",fmt(p.price),null],
    ...(seeCost ? [["Margin",p.price>0?<span className={p.price>p.cost?"text-(--success)":"text-(--error)"}>{(((p.price-p.cost)/p.price)*100).toFixed(1)}%</span>:"Not available",null] as [string, ReactNode, ReactNode]] : []),
    ["Nearest expiry",lots?.nearest_expiry?<span className={(lots.nearest_days??99)<=30?"text-(--error)":(lots.nearest_days??99)<=90?"text-(--warning)":""}>{fmtDate(lots.nearest_expiry)}</span>:"—",null]];
  const toggleActive = () => confirm({title:p.is_active?"Deactivate product":"Activate product",message:p.is_active?"This product will be unavailable for new sales. Existing transactions and history remain available.":"Make this product available for new sales?",confirmLabel:p.is_active?"Deactivate":"Activate",onConfirm:async()=>{await update.mutateAsync({id,data:{is_active:!p.is_active}});}});
  return <div className={`min-w-0 ${byBatch?"-mt-2 space-y-4 sm:-mt-4":"space-y-6"}`}>
    {dialog}
    {!byBatch && <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-2 text-sm text-muted"><Link href="/inventory">Inventory</Link><span>/</span><Link href="/inventory/products">Products</Link><span>/</span><span className="break-words text-foreground">{p.name}</span></nav>}
    {!byBatch && <div className="flex flex-wrap items-center justify-between gap-3"><Button variant="ghost" onClick={()=>router.back()}><ArrowLeft size={16}/> Back</Button><div className="flex flex-wrap gap-2">{can("items","update") && <Button onClick={()=>setEditing(true)}><Edit2 size={16}/> Edit product</Button>}<details className="relative"><summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-lg border border-border bg-card px-3 text-sm"><MoreHorizontal size={18}/> More actions</summary><div className="absolute right-0 z-10 mt-2 w-56 space-y-2 rounded-xl border border-border bg-card p-3 shadow-lg">{can("items","update") && <Button variant="ghost" onClick={toggleActive}>{p.is_active?"Deactivate product":"Activate product"}</Button>}{canAdjust && <Button variant="ghost" onClick={()=>p.has_variants?setVariants(true):setRestocking(true)}><PackagePlus size={16}/> Adjust / restock</Button>}<Link className="flex min-h-11 items-center text-sm text-accent" href="/inventory/transfers">Stock transfers</Link>{p.has_variants && <Button variant="ghost" onClick={()=>setVariants(true)}>View variants</Button>}</div></details></div></div>}
    {byBatch ? <div><Link href="/inventory/products" className="inline-flex min-h-8 items-center gap-1 text-xs font-semibold text-accent hover:underline"><ArrowLeft size={12} aria-hidden/> Products</Link><header className="mt-1 flex flex-col gap-5 rounded-xl border border-border bg-card p-4 sm:p-5 lg:flex-row">
      <div className="flex min-w-0 flex-1 flex-col gap-4 sm:flex-row"><ProductAvatar name={p.name} imageUrl={p.image_url} size={120} className="rounded-xl"/>
        <div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h1 className="pesaa-page-title break-words">{p.name}</h1><Pill tone={p.is_active?"good":"plain"}>{p.is_active?"Active":"Inactive"}</Pill></div>
          <p className="mt-1 break-words text-sm text-muted">{[p.brand?.name,p.category?.name,p.unit?.name,p.sku&&`SKU ${p.sku}`,p.barcode&&`barcode ${p.barcode}`].filter(Boolean).join(" · ")}</p>
          <dl className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-5">{medicine.map(([label,value,hint])=><div key={label} className="min-w-0"><dt className="text-xs text-muted">{label}</dt><dd className="mt-1 break-words text-lg font-extrabold tracking-tight sm:text-xl">{value}</dd>{hint && <dd className="mt-1 text-xs text-muted">{hint}</dd>}</div>)}</dl></div></div>
      <div className="flex flex-wrap gap-2 lg:w-36 lg:flex-col lg:flex-nowrap">{can("items","update") && <Button variant="outline" className={GREEN_HOVER} onClick={()=>setEditing(true)}>Edit</Button>}{canAdjust && <Button variant="outline" className={GREEN_HOVER} onClick={()=>p.has_variants?setVariants(true):setRestocking(true)}>Adjust stock</Button>}{data.modules.includes("procurement") && can("purchase_orders","create") && <Button variant="outline" className={GREEN_HOVER} onClick={()=>router.push(`/procurement/orders/new?product=${id}`)}>Order more</Button>}</div>
    </header></div> : <header className="rounded-xl border border-border bg-card p-4 sm:p-6"><div className="flex items-start gap-4"><ProductAvatar name={p.name} imageUrl={p.image_url} size={72} className="rounded-xl"/><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-3"><h1 className="pesaa-page-title break-words">{p.name}</h1><span className="rounded-full bg-surface px-3 py-1 text-xs font-semibold">{p.is_active?"Active":"Inactive"}</span></div><div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted"><span className="break-all">{p.sku||"No SKU"}</span>{p.sku && <Button variant="ghost" size="sm" aria-label="Copy SKU" onClick={async()=>{try{await navigator.clipboard.writeText(p.sku!);setCopied(true);}catch{setCopied(false);}}}><Copy size={14}/>{copied?"Copied":"Copy"}</Button>}</div><p className="mt-2 text-sm text-muted">{[p.category?.name||"Uncategorized",p.brand?.name||"No brand",p.unit?.name||"Unit not set"].join(" · ")}</p></div></div></header>}
    {!byBatch && <ProductGallery productId={id} canEdit={can("items","update")} />}
    {!byBatch && <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">{[["Current stock",data.current_stock==null?"Branch balance unavailable":`${data.current_stock} ${p.unit?.abbreviation||p.unit?.name||"units"}`],...(seeCost ? [["Cost price",fmt(p.cost)] as [string, string]] : []),["Selling price",fmt(p.price)],...(seeCost ? [["Margin",p.price>0?`${(((p.price-p.cost)/p.price)*100).toFixed(1)}%`:"Not available"] as [string, string]] : []),["Total sold",data.total_sold==null?"Not available":`${data.total_sold} units`]].map(([label,value])=><div key={label} className="min-w-0 rounded-xl border border-border bg-card p-4"><p className="text-xs text-muted">{label}</p><p className="mt-2 break-words text-lg font-semibold tabular-nums">{value}</p>{label==="Current stock"&&<p className="mt-1 text-xs text-muted">{data.current_stock==null?"Select all branches for the business total":data.stock_scope==="branch"?"Held in this branch":"Business-wide balance"}</p>}</div>)}</div>}
    <div role="tablist" aria-label="Product sections" className="flex gap-6 overflow-x-auto border-b border-border">{tabs.map(([key,label])=><button key={key} role="tab" aria-selected={activeTab===key} aria-controls="product-panel" onClick={()=>setTab(key)} className={`min-h-11 shrink-0 border-b-2 px-1 text-sm font-semibold ${activeTab===key?"border-accent text-accent":"border-transparent text-muted"}`}>{label}</button>)}</div>
    <section id="product-panel" role="tabpanel" aria-label={activeTab}>
      {activeTab==="overview" && byBatch && <div className="mb-6"><ProductGallery productId={id} canEdit={can("items","update")} /></div>}
      {activeTab==="overview" ? <div className="rounded-xl border border-border bg-card p-4 sm:p-6"><div className="flex flex-wrap items-center justify-between gap-3"><h2 className="pesaa-section-title">General information</h2>{byBatch && can("items","update") && <Button variant="outline" size="sm" onClick={toggleActive}>{p.is_active?"Deactivate product":"Activate product"}</Button>}</div><dl className="mt-6 grid gap-6 sm:grid-cols-2 xl:grid-cols-3">{details.map(([label,value])=><div key={label}><dt className="text-xs text-muted">{label}</dt><dd className="mt-1 break-words text-sm font-medium">{value||"Not recorded"}</dd></div>)}</dl>{p.has_variants && <div className="mt-6 border-t border-border pt-4"><h3 className="text-sm font-semibold">Variants</h3><p className="mt-1 text-sm text-muted">SKU, pricing and stock for this product are managed per variant.</p><Button className="mt-3" variant="secondary" onClick={()=>setVariants(true)}>Manage variants</Button></div>}</div> : activeTab==="stock" ? <div className="space-y-6"><div className="rounded-xl border border-border bg-card p-6"><h2 className="pesaa-section-title">Stock availability</h2><p className="mt-3 text-sm">{data.current_stock==null?"Branch stock is not recorded by this inventory system.":`${data.current_stock} ${data.stock_scope==="branch"?"units in this branch":"business-wide stock units"} · ${data.current_stock<=p.min_stock?"At or below reorder threshold":"Above reorder threshold"}`}</p><p className="mt-2 text-sm text-muted">Reorder threshold: {p.min_stock}. Available and reserved quantities are not tracked separately.</p><p className="mt-2 text-sm text-muted">{data.limitations[0]}</p><div className="mt-4 flex flex-wrap gap-3">{canAdjust && <Button onClick={()=>p.has_variants?setVariants(true):setRestocking(true)}>Adjust stock</Button>}<Link className="inline-flex min-h-11 items-center text-sm font-semibold text-accent" href="/inventory/transfers">Manage transfers →</Link><Link className="inline-flex min-h-11 items-center text-sm font-semibold text-accent" href="/inventory/stock">Stock workspace →</Link></div></div><ProductActivityView key={`${contextKey}:stock`} id={id} name={p.name} category="movements" compact/></div> : activeTab==="by-branch" ? <ProductStockByBranch productId={id} fmt={fmt} unit={p.unit?.abbreviation||p.unit?.name||undefined}/> : activeTab==="branches" && !branchPricing ? <div className="space-y-6"><div className="rounded-xl border border-border bg-card p-4 sm:p-6"><h2 className="pesaa-section-title">Pricing</h2><dl className="mt-4 grid gap-6 sm:grid-cols-2 xl:grid-cols-3">{pricing.map(([label,value])=><div key={label}><dt className="text-xs text-muted">{label}</dt><dd className="mt-1 break-words text-sm font-medium">{value||"Not recorded"}</dd></div>)}</dl></div><h2 className="pesaa-section-title">Price changes</h2><ProductActivityView key={`${contextKey}:prices`} id={id} name={p.name} category="prices" compact/></div> : activeTab==="branches" ? p.has_variants ? <VariantBranchMatrix productId={id} fmt={fmt}/> : <ProductBranchPrices productId={id} fmt={fmt} vatRate={vatEnabled && (!p.vat_treatment || p.vat_treatment==="standard") && vatRate.data?.mode !== "exclusive" ? Number(vatRate.data?.rate ?? 0) : 0}/> : activeTab==="batches" ? <ProductBatches productId={id} name={p.name} unit={p.unit?.abbreviation||p.unit?.name} branch={branch} variants={(p.variants??[]).map(v=>({id:v.id,label:Object.values(v.attributes??{}).join(" / ")||v.sku||"Variant"}))}/> : activeTab==="serials" ? <div className="space-y-4 rounded-xl border border-border bg-card p-4 sm:p-6"><h2 className="pesaa-section-title">Serial tracking</h2><p className="text-sm text-muted">This product tracks individual serial numbers. Register and review them in the stock workspace.</p><Link href="/inventory/stock?tab=serials"><Button>Open serial registry</Button></Link></div> : <ProductActivityView key={`${contextKey}:${activeTab}`} id={id} name={p.name} category={byBatch&&activeTab==="history"?"movements":undefined} kind={activeTab==="sales"?"sale":activeTab==="purchases"?"purchase":activeTab==="transfers"?"transfer":activeTab==="adjustments"?"adjustment":undefined}/>}
    </section>
    {activeTab!=="batches" && <p className="text-xs text-muted">{data.limitations.slice(1).join(" ")}</p>}
    <ProductFormDrawer key={`${p.updated_at}:${editing}:${ownLevel ?? ""}`} open={editing} onClose={()=>setEditing(false)}
      initial={ownBranch && ownLevel != null ? {...initial, minStock: ownLevel} : initial}
      stockNote={p.has_variants ? "Stock is kept per variant. Change it under Variants." : "You don't have access to change stock here."}
      stockProductId={canAdjust && !p.has_variants ? id : undefined}
      productId={id}
      minStockLabel={ownBranch ? "Reorder level in your branch" : undefined}
      onSubmit={async(v,image)=>{
      // The product update never sends stock: a changed Stock figure is saved afterwards as a stock adjustment for its warehouse.
      const payload: Record<string,unknown> = {name:v.name,sku:v.sku||null,barcode:v.barcode||null,subcategory:v.subcategory||null,category_id:v.category_id||null,brand_id:v.brand_id||null,unit_id:v.unit_id||null,...(v.tracksExpiry==null?{}:{tracks_expiry:v.tracksExpiry}),price:v.price,cost:v.cost,...(ownBranch?{}:{min_stock:v.minStock,wholesale_price:v.wholesalePrice??null,wholesale_min_qty:v.wholesalePrice!=null?v.wholesaleMinQty??null:null}),...(v.vatTreatment?{vat_treatment:v.vatTreatment,tax_code:v.taxCode||null,vat_reason:v.vatReason||null}:{})};
      await update.mutateAsync({id,data:payload});
      if(ownBranch && v.minStock!==ownLevel) await setBranchStock.mutateAsync({id,branchId:ownBranch,data:{reorder_level:v.minStock}});await saveFormStock((data)=>restock.mutateAsync({id,data}),v);if(image) await upload.mutateAsync({id,file:image});setEditing(false);
    }}/>
    <RestockDrawer key={`${restocking}`} open={restocking} onClose={()=>setRestocking(false)} productId={id} productName={p.name} currentStock={p.stock} tracksExpiry={p.tracks_expiry} onSubmit={async(v)=>{await applyStockChange((data)=>restock.mutateAsync({id,data}),v);setRestocking(false);}}/>
    <VariantsDrawer open={variants} onClose={()=>setVariants(false)} productId={id} productName={p.name} tracksExpiry={p.tracks_expiry}/>
  </div>;
}
