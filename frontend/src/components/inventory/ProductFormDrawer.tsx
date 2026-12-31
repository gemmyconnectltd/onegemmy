"use client";

import { useState, useRef } from "react";
import { ImagePlus, X } from "lucide-react";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, FormFooter } from "@/components/ui/Form";
import { FormErrorSummary } from "@/components/ui/FormKit";
import { fieldErrorsOf } from "@/lib/api/errors";
import { CsvImportDrawer, type ImportOutcome, type ImportRowMeta } from "@/components/ui/CsvImportDrawer";
import { checkProductRow } from "@/lib/importValues";
import { useCategories, useBrands, useUnits, useProductVatSummary, useBranchPricingStatus, useProductBranches, useUpdateProductBranches, useSavePrices, useProductPrices } from "@/lib/api/hooks";
import type { PriceChangeInput } from "@/lib/api/prices";
import { Toggle } from "@/components/ui/Toggle";
import { PRODUCT_VAT_OPTIONS, type ProductVatTreatment, type ApiBranchSetting, type BranchSettingInput } from "@/lib/api/inventory";
import { resolveUploadUrl } from "@/lib/api/client";
import { useCanChangeCost } from "@/lib/costVisibility";
import { useWholesaleEnabled } from "@/lib/wholesale";
import { useMyEntitlements } from "@/lib/api/hooks";

export type ItemType = "finished_good" | "raw_material" | "packaging" | "returnable_asset" | "service";
const ITEM_TYPES: { value: ItemType; label: string }[] = [
  { value: "finished_good", label: "Finished good (sold)" }, { value: "raw_material", label: "Raw material" },
  { value: "packaging", label: "Packaging" }, { value: "returnable_asset", label: "Returnable asset (container)" }, { value: "service", label: "Service" },
];
/** A manufacturer never types stock in: it comes from production and quality release, goods received or an approved adjustment. */
const MANUFACTURER_STOCK_NOTE = "Stock comes from production and quality release, goods received, or an approved stock adjustment.";
import { batchProblems, newBatch, toBatchInput, useBatchExpiryOn, type BatchInput } from "@/lib/batches";
import { BatchLines, MONTH_ONLY_HINT } from "./BatchLines";
import { useStockPlaces, applyStockChange, type StockPlace } from "./RestockDrawer";
import { BranchPriceGrid } from "./BranchPriceGrid";
import { OpeningStockPanel } from "./OpeningStockPanel";
import { PackagingEditor } from "./PackagingEditor";
import { SaleOptionsEditor } from "./SaleOptionsEditor";

/** Neighbouring branches alternate tints so each branch's warehouses read as one group. Only brand and neutral tints:
 *  amber and red mean warning and error in the design system. */
const BRANCH_TINTS = ["border-accent/30 bg-accent/5", "border-border bg-surface"];

export interface ProductFormValues {
  name: string;
  sku: string;
  barcode?: string;
  subcategory?: string;
  category: string;      // name (display)
  category_id: string;   // uuid
  brand: string;
  brand_id: string;
  unit: string;
  unit_id: string;
  /** Units & packaging: the package (e.g. Box, also the purchase unit), how many base units it holds, and the default selling unit. */
  packUnitId?: string;
  unitsPerPack?: number;
  saleUnitId?: string;
  /** Serial-numbered products are counted one by one: no package size. */
  tracksSerials?: boolean;
  /** Pharmacies: stock comes in with a batch number and expiry date. Left out for other businesses. */
  tracksExpiry?: boolean;
  /** Adding a medicine with stock: the batches of that stock. */
  batches?: BatchInput[];
  price: number;
  cost: number;
  stock: number;
  minStock: number;
  /** What the item is for: only finished goods and services are sold; raw materials, packaging and returnable assets are not. */
  itemType?: ItemType;
  /** Wholesale channel: its price (none = not sold at wholesale) and the least quantity sold at it. */
  wholesalePrice?: number | null;
  wholesaleMinQty?: number | null;
  image_url?: string | null;
  /** "" = not reviewed yet. */
  vatTreatment?: ProductVatTreatment | "";
  taxCode?: string;
  vatReason?: string;
  /** Editing with stock open, without warehouses: the company figure before, so a change becomes an adjustment. */
  stockBefore?: number;
  /** Editing with warehouses: the warehouses whose count was changed in the form. */
  stockCounts?: { warehouseId: string; label: string; qty: number }[];
}

/** After the product is saved: a changed Stock figure becomes a stock adjustment (audited, per warehouse, approval rules apply). */
export async function saveFormStock(run: Parameters<typeof applyStockChange>[0], v: ProductFormValues) {
  const reason = "Corrected in product form";
  if (v.stockCounts?.length) return applyStockChange(run, { mode: "adjust", qty: 0, reason, notes: "", counts: v.stockCounts });
  if (v.stockBefore == null || v.stock === v.stockBefore) return;
  await applyStockChange(run, { mode: "adjust", qty: v.stock, reason, notes: "" });
}

const FALLBACK_UNITS = ["Piece", "Box", "Kilogram", "Gram", "Litre", "Metre", "Pack"];

export const CSV_HEADERS = ["name", "sku", "category", "brand", "unit", "cost", "price", "stock", "minStock", "batchNumber", "expiryDate", "manufacturedDate", "barcode", "subcategory", "imageUrl"];

/** A bulk-import row is a product plus optional batch/lot info — pharmacy,
 *  cosmetics, and anyone else tracking expiry can carry it in the same
 *  spreadsheet instead of adding batches one at a time afterward. */
export interface ProductBulkRow extends ProductFormValues {
  batchNumber: string;
  expiryDate: string;
  manufacturedDate: string;
  /** A picture link (https://...) from the spreadsheet. Pictures can also be added in bulk from a ZIP named after the SKUs. */
  imageUrl: string;
}

interface ProductFormDrawerProps {
  open: boolean;
  mode?: "single" | "bulk";
  onClose: () => void;
  initial?: ProductFormValues | null;
  onSubmit: (values: ProductFormValues, imageFile?: File) => Promise<void>;
  onBulkSubmit?: (values: ProductBulkRow[], file?: File, progress?: (status: string) => void, rows?: ImportRowMeta[]) => void | Promise<void | ImportOutcome>;
  /** Formats an amount in the business currency, for the import confirmation. */
  money?: (value: number) => string;
  color?: string;
  /** Editing: stock is shown, not changed here. Quantities change with Adjust stock, for one branch and warehouse. */
  stockNote?: string;
  /** A branch user's minimum is their own branch's reorder level. */
  minStockLabel?: string;
  /** Editing, and allowed to change stock: the Stock field is open and a new figure is saved as a stock adjustment
   *  (for one warehouse of the branch when the business uses warehouses). */
  stockProductId?: string;
  /** Editing: the product's id, so its prices by branch can be changed in the same form (branch prices switched on). */
  productId?: string;
}

type BranchDraft = { is_available: boolean; price: string; wholesale: string };
const branchFromRow = (r: ApiBranchSetting): BranchDraft => ({ is_available: r.is_available, price: r.price == null ? "" : String(r.price), wholesale: r.wholesale_price == null ? "" : String(r.wholesale_price) });

function toForm(initial?: ProductFormValues | null) {
  return {
    name: initial?.name ?? "",
    sku: initial?.sku ?? "",
    barcode: initial?.barcode ?? "",
    subcategory: initial?.subcategory ?? "",
    category: initial?.category ?? "",
    category_id: initial?.category_id ?? "",
    brand: initial?.brand ?? "",
    brand_id: initial?.brand_id ?? "",
    unit: initial?.unit ?? "",
    unit_id: initial?.unit_id ?? "",
    packUnitId: initial?.packUnitId ?? "",
    unitsPerPack: initial?.unitsPerPack != null && initial.unitsPerPack !== 1 ? String(initial.unitsPerPack) : "",
    saleUnitId: initial?.saleUnitId ?? "",
    price: initial?.price != null ? String(initial.price) : "",
    cost: initial?.cost != null ? String(initial.cost) : "",
    stock: initial?.stock != null ? String(initial.stock) : "",
    wholesalePrice: initial?.wholesalePrice != null ? String(initial.wholesalePrice) : "",
    wholesaleMinQty: initial?.wholesaleMinQty != null ? String(initial.wholesaleMinQty) : "",
    minStock: initial?.minStock != null ? String(initial.minStock) : "",
    vatTreatment: initial?.vatTreatment ?? "",
    taxCode: initial?.taxCode ?? "",
    vatReason: initial?.vatReason ?? "",
    itemType: initial?.itemType ?? "finished_good",
  };
}

function isValid(f: Record<string, string>, costAsked = true) {
  // Zero-rated, exempt and out-of-scope products need the reason (legal basis), as the server requires.
  const vatOk = !f.vatTreatment || f.vatTreatment === "standard" || !!f.vatReason?.trim();
  return f.name.trim() && f.price.trim() && (!costAsked || f.cost.trim()) && f.stock.trim() && f.minStock.trim() && vatOk && !packagingProblem(f);
}

/** The same rules the server applies (inventory.service.product.check_packaging), so the form can say what's wrong before saving. */
export function packagingProblem(f: { unit_id?: string; packUnitId?: string; unitsPerPack?: string; wholesaleMinQty?: string }): string | null {
  if (!f.packUnitId) return null;
  const size = Number(f.unitsPerPack);
  if (!f.unitsPerPack?.trim() || !(size > 0)) return "Enter how many base units one package holds";
  if (size === 1) return "A package holds more than one base unit (or choose no package)";
  if (f.packUnitId === f.unit_id) return "The package unit must differ from the base unit";
  const min = f.wholesaleMinQty?.trim() ? Number(f.wholesaleMinQty) : null;
  if (min != null && !Number.isInteger(min)) return "The wholesale minimum is a whole number of packages";
  return null;
}

function parseForm(f: Record<string, string>): ProductFormValues {
  return {
    name: f.name.trim(),
    sku: f.sku?.trim().toUpperCase() ?? "",
    barcode: f.barcode?.trim() ?? "",
    subcategory: f.subcategory?.trim() ?? "",
    category: f.category || "",
    category_id: f.category_id || "",
    brand: f.brand?.trim() ?? "",
    brand_id: f.brand_id || "",
    unit: f.unit || "",
    unit_id: f.unit_id || "",
    packUnitId: f.packUnitId || "",
    unitsPerPack: f.packUnitId && f.unitsPerPack?.trim() ? Number(f.unitsPerPack) : 1,
    saleUnitId: f.saleUnitId || "",
    price: Number(f.price),
    cost: Number(f.cost),
    stock: Number(f.stock),
    minStock: Number(f.minStock),
    wholesalePrice: f.wholesalePrice?.trim() ? Number(f.wholesalePrice) : null,
    wholesaleMinQty: f.wholesaleMinQty?.trim() ? Number(f.wholesaleMinQty) : null,
    vatTreatment: (f.vatTreatment || "") as ProductVatTreatment | "",
    taxCode: f.taxCode?.trim() ?? "",
    vatReason: f.vatReason?.trim() ?? "",
    itemType: (f.itemType || "finished_good") as ItemType,
  };
}

// ── Single form ──────────────────────────────────────────────────────────────

function SingleForm({ initial, onClose, onSubmit, color, stockNote, minStockLabel, stockProductId, productId }: { initial?: ProductFormValues | null; onClose: () => void; onSubmit: (v: ProductFormValues, imageFile?: File) => Promise<void>; color?: string; stockNote?: string; minStockLabel?: string; stockProductId?: string; productId?: string }) {
  const vatSummary = useProductVatSummary();
  // The purchase price is entered and changed only by people allowed to ("Change cost prices"); for anyone else the box
  // isn't shown, a new product starts at zero and an edit leaves the cost as it is (the server ignores a zero).
  const askCost = useCanChangeCost();
  const entitlements = useMyEntitlements().data?.features;
  const isMaker = entitlements?.manufacturer === true;
  // Manufacturing Sales Configurations (Refill / New container): businesses with the Manufacturing module only (the server checks it too).
  const hasManufacturing = entitlements?.sale_options === true; // Manufacturing on and sale options switched on by Pesaa
  const canClassify = vatSummary.data?.can_classify ?? false;
  const [form, setForm] = useState(() => toForm(initial));
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // Pharmacies: on for a new medicine unless switched off; a serial-numbered product can't be tracked by batch.
  const batchOn = useBatchExpiryOn() && !initial?.tracksSerials;
  const [trackChoice, setTrackChoice] = useState<boolean | null>(null);
  const tracksExpiry = batchOn && (trackChoice ?? (initial ? !!initial.tracksExpiry : form.itemType === "finished_good"));
  const [batches, setBatches] = useState(() => [newBatch()]);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const askBatches = tracksExpiry && !initial && Number(form.stock) > 0;
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(() => resolveUploadUrl(initial?.image_url));
  const imageInputRef = useRef<HTMLInputElement>(null);
  const validBase = Boolean(isValid(isMaker && !initial ? { ...form, stock: form.stock || "0" } : form, askCost));
  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }));

  // Editing stock in place. With warehouses every warehouse on offer gets its own count box (grouped by branch, each branch
  // its own tint); without, the one company-wide figure. A changed figure is saved as a stock adjustment.
  const stockQ = useStockPlaces(stockProductId, !!stockProductId);
  const perWarehouse = !!stockProductId && stockQ.uses;
  const [counts, setCounts] = useState<Record<string, string>>({});
  const countOf = (p: StockPlace) => counts[p.id] ?? String(p.onHand ?? 0);
  const changedCounts = perWarehouse ? stockQ.places.filter((p) => countOf(p).trim() !== "" && Number(countOf(p)) !== (p.onHand ?? 0)) : [];
  const countsValid = stockQ.places.every((p) => countOf(p).trim() !== "" && Number(countOf(p)) >= 0);
  const stockOpen = !!stockProductId && !stockQ.loading && !stockQ.uses;
  const stockBefore = initial?.stock ?? 0;
  const stockChange = stockOpen && form.stock.trim() !== "" ? Number(form.stock) - stockBefore : 0;
  const stockHint = isMaker ? MANUFACTURER_STOCK_NOTE : (!stockOpen ? stockNote
    : stockChange ? `${stockChange > 0 ? "+" : ""}${stockChange.toLocaleString()} units. Saved as a stock adjustment, with who and when.`
    : "A new figure is saved as a stock adjustment.");
  const stockLocked = isMaker || (!!stockNote && !stockOpen);
  const branchOrder = [...new Set(stockQ.places.map((p) => p.branchId ?? ""))];

  // Prices by branch: only for an existing product, with branch prices on and the right to change them.
  const wholesaleOn = useWholesaleEnabled();  // wholesale fields only where Pesaa switched wholesale on
  const pricing = useBranchPricingStatus({ enabled: !!productId });
  const byBranch = !!productId && !!pricing.data?.enabled && !!pricing.data?.can_manage;
  const branchesQ = useProductBranches(productId, { enabled: byBranch });
  const saveBranches = useUpdateProductBranches();
  const [branchDraft, setBranchDraft] = useState<Record<string, BranchDraft>>({});
  const branchRows = byBranch ? branchesQ.data?.branches ?? [] : [];
  const branchChanges: BranchSettingInput[] = branchRows.flatMap((r) => {
    const d = branchDraft[r.branch_id];
    if (!d) return [];
    const price = d.price.trim() === "" ? null : Number(d.price);
    const wholesale = d.wholesale.trim() === "" ? null : Number(d.wholesale);
    const wholesaleChanged = wholesale !== (r.wholesale_price ?? null);
    // Only a changed wholesale price is sent, so a retail edit never clears it.
    return d.is_available !== r.is_available || price !== r.price || wholesaleChanged
      ? [{ branch_id: r.branch_id, is_available: d.is_available, price, ...(wholesaleChanged ? { wholesale_price: wholesale } : {}) }] : [];
  });
  const branchPricesValid = branchChanges.every((c) => (c.price == null || c.price > 0) && (c.wholesale_price == null || c.wholesale_price > 0));
  const setBranch = (r: ApiBranchSetting, patch: Partial<BranchDraft>) => setBranchDraft((all) => ({ ...all, [r.branch_id]: { ...(all[r.branch_id] ?? branchFromRow(r)), ...patch } }));
  // Editing: every price (base unit and packages, retail and wholesale, default and per branch) is in one grid, saved with
  // Save Changes; the separate price boxes are for a new product only.
  const editing = !!productId;
  const savePrices = useSavePrices();
  const [priceChanges, setPriceChanges] = useState<PriceChangeInput[]>([]);
  const [priceProblem, setPriceProblem] = useState<string | null>(null);
  // Stock, once: a product with no stock anywhere yet gets its opening stock (counted in any unit); one that has stock gets its
  // warehouse counts (each change an adjustment). Never both.
  const noStockYet = perWarehouse && !stockQ.loading && stockQ.places.every((p) => (p.onHand ?? 0) === 0);
  // Wholesale, editing: one price and the quantity it starts from, on the line the till sells wholesale (the package when the
  // product has a package size, else the base unit). Read from and saved to the prices themselves, never the product's old copy.
  const pricesQ = useProductPrices(productId, { enabled: editing });
  const wsLine = (() => {
    const lines = pricesQ.data?.lines ?? [];
    if (pricesQ.data?.loose_wholesale !== false) return lines.find((l) => !l.packaging_id);
    const size = Number(initial?.unitsPerPack ?? 0);
    return lines.find((l) => l.packaging_id && l.units_per_package === size) ?? lines.find((l) => l.packaging_id);
  })();
  const wsCell = wsLine?.cells.default?.wholesale;
  const [ws, setWs] = useState<{ price: string; min: string } | null>(null);
  const wsShown = ws ?? { price: wsCell?.own == null ? "" : String(wsCell.own), min: wsCell?.min == null ? "" : String(wsCell.min) };
  const wsChanged = !!ws && !!wsLine && (ws.price !== (wsCell?.own == null ? "" : String(wsCell.own)) || ws.min !== (wsCell?.min == null ? "" : String(wsCell.min)));
  const wsProblem = !ws ? null : ws.price.trim() !== "" && !(Number(ws.price) > 0) ? "The wholesale price must be more than zero, or empty if it isn't sold at wholesale."
    : ws.min.trim() !== "" && !(Number(ws.min) > 0) ? "Starts from must be more than zero, or empty for any quantity."
    : wsLine?.packaging_id && ws.min.trim() !== "" && !Number.isInteger(Number(ws.min)) ? `Starts from is a whole number of ${wsLine.unit_name}.` : null;

  const valid = validBase && (!perWarehouse || countsValid) && branchPricesValid && !priceProblem && !wsProblem;

  const { data: categoriesData } = useCategories();
  const { data: brandsData } = useBrands();
  const { data: unitsData } = useUnits();
  const categories = categoriesData?.items ?? [];
  const brands = brandsData?.items ?? [];
  const units = unitsData?.items ?? [];

  // A new product starts in the first category; editing keeps an uncategorised product uncategorised.
  if (!initial && form.category_id === "" && categories.length > 0) {
    setForm((f) => (f.category_id ? f : { ...f, category: categories[0].name, category_id: categories[0].id }));
  }
  if (form.unit_id === "" && units.length > 0) {
    setForm((f) => (f.unit_id ? f : { ...f, unit: units[0].name, unit_id: units[0].id }));
  }

  const handleImageChange = (file: File) => {
    setImageFile(file);
    setImagePreview(URL.createObjectURL(file));
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!valid || submitting) return;
    const missing = askBatches ? batchProblems(batches, form.stock) : {};
    setProblems(missing);
    if (Object.keys(missing).length) { setError({ detail: missing.batches ?? "Complete the batch number and expiry date of the opening stock." }); return; }
    setError(null);
    setSubmitting(true);
    try {
      await onSubmit({
        ...parseForm(form),
        ...(batchOn ? { tracksExpiry } : {}),
        ...(askBatches ? { batches: toBatchInput(batches, form.stock) } : {}),
        ...(askCost ? {} : { cost: 0 }),
        ...(stockOpen ? { stockBefore } : {}),
        ...(changedCounts.length ? { stockCounts: changedCounts.map((p) => ({ warehouseId: p.id, label: `${p.branchName} · ${p.warehouseName}`, qty: Number(countOf(p)) })) } : {}),
      }, imageFile ?? undefined);
      // The product is saved first, so a new default price is in place before the branches are compared with it.
      if (productId && branchChanges.length) await saveBranches.mutateAsync({ id: productId, branches: branchChanges });
      // Prices last, so they are what stays.
      const wholesale: PriceChangeInput[] = productId && wsChanged && wsLine && ws ? [{ product_id: productId, packaging_id: wsLine.packaging_id, branch_id: null,
        mode: "wholesale", amount: ws.price.trim() === "" ? null : Number(ws.price), wholesale_min_qty: ws.min.trim() === "" ? null : Number(ws.min) }] : [];
      if (productId && (priceChanges.length || wholesale.length)) await savePrices.mutateAsync([...priceChanges, ...wholesale]);
      onClose();
    } catch (err: unknown) {
      // The form keeps everything typed; the summary says what to fix and each field shows the server's message for it.
      setError(err);
    } finally {
      setSubmitting(false);
    }
  };

  // Only this business's own categories: never invented ones that can't be saved.
  const categoryOptions = categories;
  const unitOptions = units.length > 0 ? units : FALLBACK_UNITS.map((n, i) => ({ id: `__fb_unit_${i}`, name: n }));
  const realUnits = units;  // a package unit must be a saved unit of this business (Inventory › Units)
  const baseName = unitOptions.find((u) => u.id === form.unit_id)?.name ?? form.unit ?? "";
  const packName = units.find((u) => u.id === form.packUnitId)?.name ?? "";
  const wsUnit = wsLine?.unit_name ?? (packName || baseName);
  // A wholesale price under the cost of what it covers is allowed but loses money: said here, before it reaches a sale.
  const wsBelowCost = (() => {
    const price = Number(wsShown.price), cost = Number(form.cost), size = wsLine?.units_per_package || 1;
    if (!askCost || !(price > 0) || !(cost > 0) || price >= cost * size) return null;
    return `Below cost: ${size > 1 ? `one ${wsUnit} costs ${(cost * size).toLocaleString()}` : `it costs ${cost.toLocaleString()}`}. Wholesale sales at this price lose money (the till will warn).`;
  })();
  // A stock figure in base units, said in packages too: 100 Piece with 6 per Carton = "16 Carton + 4 Piece".
  const inPackages = (value: string) => {
    const qty = Number(value);
    if (!(packSize > 1) || !packName || value.trim() === "" || !(qty >= 0)) return null;
    const whole = Math.floor(qty / packSize);
    const rest = Number((qty - whole * packSize).toFixed(3));
    return `= ${whole.toLocaleString()} ${packName}${rest ? ` + ${rest.toLocaleString()} ${baseName}` : ""}`;
  };
  const packSize = form.packUnitId ? Number(form.unitsPerPack) || 0 : 1;
  const packLocked = !!initial?.tracksSerials;
  const packProblem = packagingProblem(form);

  return (
    <Drawer
      open
      onClose={onClose}
      title={initial ? "Edit Product" : "Add Product"}
      description={initial ? `Update ${initial.name}` : "Create a new product in your inventory"}
      side="center"
      size="full"
      footer={<form onSubmit={submit}><FormFooter submitLabel={initial ? "Save Changes" : "Add Product"} busy={submitting} busyLabel="Saving…" onCancel={onClose} disabled={!valid || submitting} color={color} /></form>}
    >
      {/* Wide screens: the picture on the left (it stays while the fields scroll), the fields on the right. */}
      <div className="grid gap-5 p-5 md:grid-cols-[13rem_minmax(0,1fr)] md:items-start">
        {error ? <div className="md:col-span-2"><FormErrorSummary error={error} /></div> : null}
        {/* Image picker */}
        <div
          onClick={() => imageInputRef.current?.click()}
          className="relative w-full h-36 border-2 border-dashed border-border rounded-lg flex flex-col items-center justify-center cursor-pointer hover:border-foreground/30 hover:bg-surface/40 transition-colors overflow-hidden md:sticky md:top-0 md:h-52"
        >
          <input
            ref={imageInputRef}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            className="hidden"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) handleImageChange(f); }}
          />
          {imagePreview ? (
            <>
              <img src={imagePreview} alt="preview" className="absolute inset-0 w-full h-full object-cover" />
              <button
                type="button"
                onClick={(e) => { e.stopPropagation(); setImageFile(null); setImagePreview(null); }}
                className="absolute top-2 right-2 w-6 h-6 bg-black/60 rounded-full flex items-center justify-center hover:bg-black/80 transition-colors"
              >
                <X size={12} className="text-white" />
              </button>
            </>
          ) : (
            <>
              <ImagePlus size={22} className="text-muted mb-1.5" />
              <p className="text-xs text-muted">Click to upload product image</p>
              <p className="text-xs text-muted/50 mt-0.5">JPEG, PNG or WebP · max 5MB</p>
            </>
          )}
        </div>

        <FieldErrors errors={{ ...fieldErrorsOf(error), ...problems }}>
        <div className="min-w-0 space-y-4">
        <Field label="Product name" required name="name">
          <Input value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. Phone Case - iPhone" autoFocus />
        </Field>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="SKU (optional)" name="sku">
            <Input value={form.sku} onChange={(e) => set("sku", e.target.value)} placeholder="Leave blank to generate" maxLength={100} className="font-mono" />
          </Field>
          <Field label="Category" name="category_id">
            <Select
              value={form.category_id}
              onChange={(e) => {
                const opt = categoryOptions.find((c) => c.id === e.target.value);
                setForm((f) => ({ ...f, category_id: e.target.value, category: opt?.name ?? e.target.value }));
              }}
            >
              <option value="">{categoryOptions.length ? "Uncategorized" : "No categories yet (add them under Inventory › Categories)"}</option>
              {categoryOptions.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </Select>
          </Field>
          <Field label="Item type">
            <Select value={form.itemType} onChange={(e) => set("itemType", e.target.value)}>
              {ITEM_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </Select>
          </Field>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="Subcategory (optional)" name="subcategory">
            <Input value={form.subcategory} onChange={(e) => set("subcategory", e.target.value)} placeholder="e.g. Phone cases" maxLength={255} />
          </Field>
          <Field label="Barcode (optional)" name="barcode">
            <Input value={form.barcode} onChange={(e) => set("barcode", e.target.value)} placeholder="Enter or scan barcode" maxLength={100} className="font-mono" />
          </Field>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="Brand">
            <Select
              value={form.brand_id}
              onChange={(e) => {
                const opt = brands.find((b) => b.id === e.target.value);
                setForm((f) => ({ ...f, brand_id: e.target.value, brand: opt?.name ?? "" }));
              }}
            >
              <option value="">— None —</option>
              {brands.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </Select>
          </Field>
        </div>
        {batchOn && (
          <div className="flex items-start justify-between gap-3 rounded-xl border border-border p-3">
            <div className="min-w-0">
              <p className="text-sm font-semibold text-foreground">Track batch and expiry</p>
              <p className="mt-0.5 text-xs text-muted">Every delivery of this product is received with its batch number and expiry date. Switch it off for items that don&apos;t expire.</p>
            </div>
            <Toggle checked={tracksExpiry} onChange={setTrackChoice} label="Track batch and expiry" />
          </div>
        )}
        <fieldset className="space-y-3 rounded-xl border border-border p-3">
          <legend className="px-1 text-sm font-semibold text-foreground">Units &amp; packaging</legend>
          <p className="text-xs text-muted">Stock is kept in the base unit. A package (e.g. a Box) holds a number of base units: purchase orders are entered in packages, and the wholesale price is per package.</p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Base unit" hint="Stock, retail price and cost are per this unit">
              <Select value={form.unit_id} onChange={(e) => {
                const opt = unitOptions.find((u) => u.id === e.target.value);
                setForm((f) => ({ ...f, unit_id: e.target.value, unit: opt?.name ?? e.target.value }));
              }}>
                {unitOptions.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
              </Select>
            </Field>
            {!editing && <>
            <Field label="Package / purchase unit" hint={packLocked ? "Serial-numbered items are counted one by one" : "Leave as none if it is only bought and sold loose"}>
              <Select value={form.packUnitId} disabled={packLocked} onChange={(e) => setForm((f) => ({ ...f, packUnitId: e.target.value, ...(e.target.value ? {} : { unitsPerPack: "", saleUnitId: f.saleUnitId === f.packUnitId ? "" : f.saleUnitId }) }))}>
                <option value="">None</option>
                {realUnits.filter((u) => u.id !== form.unit_id).map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
              </Select>
            </Field>
            <Field label={`${baseName || "Base units"} per package`} hint={form.packUnitId ? `How many ${baseName} are in one ${packName}` : "Choose a package unit first"}>
              <Input type="number" min="0" step="any" value={form.unitsPerPack} disabled={!form.packUnitId} onChange={(e) => set("unitsPerPack", e.target.value)} placeholder="e.g. 60" className="font-mono" aria-label="Units per package" />
            </Field>
            </>}
            <Field label="Default selling unit" hint="What the till starts with">
              <Select value={form.saleUnitId} onChange={(e) => set("saleUnitId", e.target.value)}>
                <option value="">{baseName ? `${baseName} (base unit)` : "Base unit"}</option>
                {form.packUnitId && <option value={form.packUnitId}>{packName} (package)</option>}
              </Select>
            </Field>
          </div>
          {!editing && packSize > 1 && <p className="text-xs font-medium text-foreground">1 {packName} = {packSize.toLocaleString()} {baseName}. Stock stays in {baseName}; it is shown with its equivalent in {packName}.</p>}
          {packProblem && <p role="alert" className="text-xs text-red-600">{packProblem}</p>}
          {productId ? (
            // Editing: every package (Carton, Pack…), its size, barcode and prices, managed here without leaving the product.
            <div className="space-y-2 border-t border-border pt-3">
              <p className="text-sm font-medium text-foreground">Packages</p>
              <PackagingEditor productId={productId} />
            </div>
          ) : <p className="text-xs text-muted">After saving, add more packages, their barcodes and prices here in Edit product.</p>}
        </fieldset>
        {productId && hasManufacturing && form.itemType === "finished_good" && (
          <fieldset className="space-y-2 rounded-lg border border-border p-3">
            <legend className="px-1 text-sm font-semibold">Manufacturing Sales Configurations</legend>
            <p className="text-xs text-muted">Sell this product as a Refill (the customer brings the container) or with a New container, each at its own price.</p>
            <SaleOptionsEditor productId={productId} />
          </fieldset>
        )}
        <div className={`grid grid-cols-1 gap-3 ${askCost ? "sm:grid-cols-2" : ""}`}>
          {askCost && <Field name="cost" label={baseName ? `Cost per ${baseName}` : "Purchase price"} required hint={packSize > 1 ? `One ${packName} costs ${packSize.toLocaleString()} × this` : undefined}>
            <Input type="number" min="0" value={form.cost} onChange={(e) => set("cost", e.target.value)} placeholder="0" className="font-mono" />
          </Field>}
          <Field label={baseName ? `Retail price per ${baseName}` : "Selling price"} required name="price">
            <Input type="number" min="0" value={form.price} onChange={(e) => set("price", e.target.value)} placeholder="0" className="font-mono" />
          </Field>
        </div>
        {wholesaleOn && editing && (
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-foreground">Wholesale</legend>
            {pricesQ.isLoading ? <p className="text-sm text-muted">Loading the wholesale price…</p> : (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <Field label={`Wholesale price per ${wsUnit}`} hint="Leave empty if it isn't sold at wholesale">
                  <Input type="number" min="0" inputMode="decimal" value={wsShown.price} onChange={(e) => setWs({ ...wsShown, price: e.target.value })}
                    placeholder="Not sold at wholesale" className="font-mono" aria-label="Wholesale price" />
                </Field>
                <Field label={`Starts from (${wsUnit})`} hint={`The wholesale price applies when a customer buys at least this many ${wsUnit}`}>
                  <Input type="number" min="0" step="any" inputMode="decimal" value={wsShown.min} onChange={(e) => setWs({ ...wsShown, min: e.target.value })}
                    placeholder="Any quantity" className="font-mono" disabled={wsShown.price.trim() === ""} aria-label="Wholesale starts from" />
                </Field>
              </div>
            )}
            {wsProblem && <p role="alert" className="text-xs text-red-600">{wsProblem}</p>}
            {wsBelowCost && <p role="alert" className="text-xs font-medium text-(--warning)">{wsBelowCost}</p>}
          </fieldset>
        )}
        {wholesaleOn && !editing && <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label={packSize > 1 ? `Wholesale price per ${packName}` : "Wholesale price"} hint={byBranch ? "Default for branches without their own. Set per branch below" : "Leave empty if it isn't sold at wholesale"}>
            <Input type="number" min="0" value={form.wholesalePrice} onChange={(e) => set("wholesalePrice", e.target.value)} placeholder="Not sold at wholesale" className="font-mono" />
          </Field>
          <Field label={packSize > 1 ? `Wholesale minimum (${packName})` : "Wholesale minimum quantity"} hint={packSize > 1 ? `Whole ${packName} a wholesale customer buys at least` : "The least a wholesale customer buys at that price"}>
            <Input type="number" min="0" step="any" value={form.wholesaleMinQty} onChange={(e) => set("wholesaleMinQty", e.target.value)} placeholder="No minimum" className="font-mono" disabled={!byBranch && !form.wholesalePrice} />
          </Field>
        </div>}
        {byBranch && branchesQ.data?.all_branches && (
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-foreground">Sold in these branches</legend>
            <p className="text-xs text-muted">Switch a branch off to stop selling this product there. Branch prices are in Package and branch prices below.</p>
            {branchesQ.isLoading ? <p className="text-sm text-muted">Loading branches…</p>
              : branchesQ.error ? <p role="alert" className="text-sm text-red-600">The branch prices could not be loaded.</p>
              : <div className="divide-y divide-border rounded-lg border border-border">{branchRows.map((r) => {
                  const d = branchDraft[r.branch_id] ?? branchFromRow(r);
                  return (
                    <div key={r.branch_id} className="flex items-center justify-between gap-2 px-3 py-2">
                      <p className="min-w-0 truncate text-sm font-medium text-foreground">{r.branch_name}{r.is_main && <span className="ml-1.5 text-xs font-normal text-muted">Main</span>}</p>
                      <label className="flex items-center gap-2 text-xs text-muted">
                        <Toggle checked={d.is_available} onChange={(on) => setBranch(r, { is_available: on })} disabled={!r.editable} size="sm" label={`Sold in ${r.branch_name}`} />Sold
                      </label>
                    </div>
                  );
                })}</div>}
            {!branchPricesValid && <p role="alert" className="text-xs text-red-600">Branch prices must be more than zero.</p>}
          </fieldset>
        )}
        {productId && (
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-foreground">{byBranch && branchesQ.data?.all_branches ? "Package and branch prices" : "Package prices"}</legend>
            <BranchPriceGrid productId={productId} retailOnly baseInForm onPending={(changes, problem) => { setPriceChanges(changes); setPriceProblem(problem); }} />
          </fieldset>
        )}
        {productId && !isMaker && noStockYet && (
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-foreground">Opening stock per branch</legend>
            <p className="text-xs text-muted">Count it in any unit: 3 Carton is kept as its base units, in that branch only.</p>
            <OpeningStockPanel productId={productId} name={initial?.name} tracksExpiry={initial?.tracksExpiry} />
          </fieldset>
        )}
        {perWarehouse && !(noStockYet && !isMaker) && (
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-foreground">Stock{baseName && packName && packSize > 1 ? ` (in ${baseName})` : ""}</legend>
            {stockQ.loading ? <p className="text-sm text-muted">Loading this product&apos;s stock…</p>
              : !stockQ.places.length ? <p role="alert" className="rounded-lg border border-(--warning)/30 bg-(--warning)/10 px-3 py-2 text-sm text-foreground">This branch has no warehouse of its own yet. Add one under Inventory › Warehouses first.</p>
              : <div className="grid gap-2 sm:grid-cols-2">{branchOrder.map((b, i) => {
                  const rows = stockQ.places.filter((p) => (p.branchId ?? "") === b);
                  return (
                    <div key={b} className={`rounded-lg border p-3 ${BRANCH_TINTS[i % BRANCH_TINTS.length]}`}>
                      <p className="text-xs font-semibold text-foreground">{rows[0].branchName}</p>
                      {rows.map((p) => {
                        const change = Number(countOf(p)) - (p.onHand ?? 0);
                        const packs = inPackages(countOf(p));
                        return (
                          <div key={p.id} className="mt-2">
                          <div className="flex items-center gap-2">
                            <span className="min-w-0 flex-1 truncate text-sm text-muted" title={p.warehouseName}>{p.warehouseName}</span>
                            {countOf(p).trim() !== "" && change !== 0 && <span className={`text-xs tabular-nums ${change > 0 ? "text-accent" : "text-(--error)"}`}>{change > 0 ? "+" : ""}{change.toLocaleString()}</span>}
                            <Input type="number" min="0" inputMode="decimal" aria-label={`Stock in ${p.branchName}, ${p.warehouseName}`} value={countOf(p)}
                              onChange={(e) => setCounts((c) => ({ ...c, [p.id]: e.target.value }))} className="w-28 bg-card font-mono" />
                          </div>
                          {packs && <p className="mt-1 text-right text-lg sm:text-xl font-extrabold tracking-tight text-foreground tabular-nums">{packs}</p>}
                          </div>);
                      })}
                    </div>);
                })}</div>}
            {stockQ.branchCount > 1 && (() => {
              // Whole business: every branch's stock, with the counts typed here instead of the old figures.
              const total = stockQ.total + changedCounts.reduce((sum, p) => sum + Number(countOf(p)) - (p.onHand ?? 0), 0);
              const packs = inPackages(String(total));
              return (
                <div className="flex flex-wrap items-baseline justify-between gap-2 rounded-lg border border-border bg-surface px-3 py-2">
                  <span className="text-sm font-semibold text-foreground">Whole business</span>
                  <span className="text-right">
                    <span className="block text-lg sm:text-xl font-extrabold tracking-tight text-foreground tabular-nums">{total.toLocaleString()} {baseName}</span>
                    {packs && <span className="block text-xs text-muted tabular-nums">{packs}</span>}
                  </span>
                </div>
              );
            })()}
            <p className="text-xs text-muted">{changedCounts.length ? `${changedCounts.length} warehouse${changedCounts.length === 1 ? "" : "s"} changed. Each is saved as a stock adjustment, with who and when.` : "Change a count and save: it is recorded as a stock adjustment, with who and when."}</p>
          </fieldset>
        )}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {!perWarehouse && !(isMaker && !initial) && <Field label={baseName && packName && packSize > 1 ? `Stock (${baseName})` : "Stock"} required={!stockLocked}
            hint={stockHint}>
            <Input type="number" min="0" value={form.stock} onChange={(e) => set("stock", e.target.value)} placeholder="0" readOnly={stockLocked} aria-readonly={stockLocked} className={stockLocked ? "bg-surface text-muted" : "font-mono"} />
            {inPackages(form.stock) && <p className="mt-1 text-lg sm:text-xl font-extrabold tracking-tight text-foreground tabular-nums">{inPackages(form.stock)}</p>}
          </Field>}
          <Field label={minStockLabel ?? "Min stock"} required name="min_stock">
            <Input type="number" min="0" value={form.minStock} onChange={(e) => set("minStock", e.target.value)} placeholder="0" />
          </Field>
        </div>
        {askBatches && (
          <fieldset className="space-y-3 rounded-xl border border-border p-3">
            <legend className="px-1 text-sm font-semibold text-foreground">Batch of the opening stock</legend>
            <BatchLines name={form.name.trim() || "this product"} rows={batches} received={form.stock} unit={baseName} problem={problems.batches}
              onChange={(rows) => { setBatches(rows); setProblems({}); setError(null); }} />
            <p className="text-xs text-muted">{MONTH_ONLY_HINT}</p>
          </fieldset>
        )}

        {/* Tax & VAT: classified by someone allowed to make tax decisions; everyone else sees it read-only. */}
        <fieldset className="space-y-3 border-t border-border pt-4" disabled={!canClassify}>
          <legend className="text-sm font-semibold text-foreground">Tax &amp; VAT</legend>
          <Field label="Sales VAT treatment" hint={!canClassify ? "Changing VAT treatment needs the tax permission." : PRODUCT_VAT_OPTIONS.find((o) => o.value === form.vatTreatment)?.hint ?? "Not reviewed yet: sold at the standard rate until someone classifies it."}>
            <Select value={form.vatTreatment} onChange={(e) => set("vatTreatment", e.target.value)} aria-label="Sales VAT treatment">
              {!form.vatTreatment && <option value="">Not reviewed (standard rate applies)</option>}
              {PRODUCT_VAT_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </Select>
          </Field>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Tax code (optional)" name="tax_code">
              <Input value={form.taxCode} onChange={(e) => set("taxCode", e.target.value)} maxLength={30} placeholder="e.g. your EBM tax code" />
            </Field>
            <Field label={`Reason${form.vatTreatment && form.vatTreatment !== "standard" ? "" : " (optional)"}`} required={!!form.vatTreatment && form.vatTreatment !== "standard"}>
              <Input value={form.vatReason} onChange={(e) => set("vatReason", e.target.value)} maxLength={255} placeholder="Legal basis for this treatment" />
            </Field>
          </div>
        </fieldset>
        </div>
        </FieldErrors>
      </div>
    </Drawer>
  );
}

// ── Bulk import (Excel or CSV) ────────────────────────────────────────────────

function parseProductRow(row: Record<string, string>) {
  // Amounts typed with separators or a currency ("2,500", "RWF 5,000") count as numbers; each problem names its column and value.
  const { price, cost, stock, minStock, issues } = checkProductRow(row);
  // Category, brand and unit names are matched to this business's own records by the import check (_category_id etc.).
  const base = parseForm({ ...row, name: row.name ?? "", price: "0", cost: "0", stock: "0", minStock: "0", category_id: row._category_id ?? "", brand_id: row._brand_id ?? "", unit_id: row._unit_id ?? "" });
  return {
    data: {
      ...base,
      price, cost, stock, minStock,
      batchNumber: row.batchnumber?.trim() ?? "",
      expiryDate: row.expirydate?.trim() ?? "",
      manufacturedDate: row.manufactureddate?.trim() ?? "",
      imageUrl: row.imageurl?.trim() ?? "",
    },
    errors: issues,
  };
}

const PRODUCT_TEMPLATE_HOW_TO = [
  "How to import products",
  "",
  "1. Fill one product per row on the Template sheet (the first sheet). Keep the heading row.",
  "2. Required: name, cost, price, stock, minStock. Everything else is optional.",
  "3. cost, price, stock and minStock are plain numbers. 2500, 2,500 and RWF 2,500 are all read as 2500. Don't use negative numbers.",
  "4. Dates (expiryDate, manufacturedDate) are written YYYY-MM-DD, for example 2026-04-01. Excel date cells also work.",
  "5. Pictures: paste each picture over its product's row. The leftmost picture becomes the main picture, the others extra pictures.",
  "   Products and their pictures are imported together in one step. Pictures can be JPEG, PNG or WebP, up to 5MB each.",
  "6. imageUrl is optional: a picture link starting with https://.",
  "7. Upload the file on Inventory > Products > Import. You don't need this template: your own sheet works too, its columns are matched for you.",
  "8. Category, brand and unit are matched by name to the ones already in Pesaa. Problems can be fixed on screen before importing.",
];

function importEffects(items: ProductBulkRow[], money: (value: number) => string, withCost = true) {
  const units = items.reduce((sum, p) => sum + p.stock, 0);
  const value = items.reduce((sum, p) => sum + p.stock * p.cost, 0);
  const batches = items.filter((p) => p.batchNumber).length;
  return [
    `Creates ${items.length.toLocaleString()} product${items.length === 1 ? "" : "s"} with ${units.toLocaleString()} units of opening stock${withCost ? `, worth ${money(value)} at cost` : ""}.`,
    "Opening stock is each product's starting quantity. Like adding a product by hand, it isn't posted to the accounts; use a stock adjustment or purchase for that.",
    ...(batches ? [`Creates ${batches} batch${batches === 1 ? "" : "es"} with their expiry dates.`] : []),
    "Prices are saved as entered. VAT treatment stays \"not reviewed\" until you classify the products.",
  ];
}

function BulkImport({ onClose, onBulkSubmit, money, color }: { onClose: () => void; onBulkSubmit: NonNullable<ProductFormDrawerProps["onBulkSubmit"]>; money: (value: number) => string; color?: string }) {
  // Without "Change cost prices" a sheet's cost column is ignored: the products start at zero cost for an authorised person to set.
  const askCost = useCanChangeCost();
  return (
    <CsvImportDrawer<ProductBulkRow>
      open
      module="products"
      pictures
      effects={(items) => [...importEffects(items, money, askCost), ...(askCost ? [] : ["Cost prices are left at zero: the owner or someone allowed to change cost prices sets them."])]}
      onClose={onClose}
      onSubmit={async (items, file, progress, rows) => onBulkSubmit(items, file, progress, rows)}
      title="Import Products"
      itemNoun="product"
      templateFilename="products_template.xlsx"
      templateHeaders={CSV_HEADERS}
      templateNumberColumns={["cost", "price", "stock", "minStock"]}
      templateHowTo={PRODUCT_TEMPLATE_HOW_TO}
      templateSampleRows={[
        ["Phone Case - iPhone", "PC-001", "Accessories", "Generic", "Piece", "2500", "5000", "45", "10", "", "", "", "", "", "https://example.com/pictures/pc-001.jpg"],
        ["Amoxicillin 500mg", "AMX-500", "Antibiotics", "GSK", "Box", "8000", "12000", "60", "10", "LOT-2026-04", "2026-04-01", "2025-10-01", "", "", ""],
      ]}
      previewColumns={[
        { key: "name", label: "Name", required: true },
        { key: "sku", label: "SKU", unique: true },
        { key: "category", label: "Category" },
        { key: "subcategory", label: "Subcategory" },
        { key: "barcode", label: "Barcode", unique: true },
        { key: "brand", label: "Brand" },
        { key: "unit", label: "Unit" },
        ...(askCost ? [{ key: "cost", label: "Cost", align: "right" as const, required: true }] : []),
        { key: "price", label: "Price", align: "right", required: true },
        { key: "stock", label: "Stock", align: "right", required: true },
        { key: "minstock", label: "Min Stock", align: "right", required: true },
        { key: "batchnumber", label: "Batch #" },
        { key: "expirydate", label: "Expiry" },
        { key: "manufactureddate", label: "Manufactured" },
        { key: "imageurl", label: "Picture link" },
      ]}
      parseRow={askCost ? parseProductRow : (row) => parseProductRow({ ...row, cost: "0" })}
      color={color}
    />
  );
}

// ── Public component ─────────────────────────────────────────────────────────

export function ProductFormDrawer({ open, mode = "single", onClose, initial, onSubmit, onBulkSubmit, money = (v) => v.toLocaleString(), color, stockNote, minStockLabel, stockProductId, productId }: ProductFormDrawerProps) {
  if (!open) return null;
  if (mode === "bulk") return <BulkImport onClose={onClose} onBulkSubmit={onBulkSubmit ?? (() => {})} money={money} color={color} />;
  return <SingleForm initial={initial} onClose={onClose} onSubmit={onSubmit} color={color} stockNote={stockNote} minStockLabel={minStockLabel} stockProductId={stockProductId} productId={productId} />;
}
