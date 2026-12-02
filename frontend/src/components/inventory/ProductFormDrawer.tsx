"use client";

import { useState, useRef } from "react";
import { XCircle, ImagePlus, X } from "lucide-react";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, FormFooter } from "@/components/ui/Form";
import { CsvImportDrawer, type ImportOutcome, type ImportRowMeta } from "@/components/ui/CsvImportDrawer";
import { checkProductRow } from "@/lib/importValues";
import { useCategories, useBrands, useUnits, useProductVatSummary } from "@/lib/api/hooks";
import { PRODUCT_VAT_OPTIONS, type ProductVatTreatment } from "@/lib/api/inventory";
import { resolveUploadUrl } from "@/lib/api/client";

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
  price: number;
  cost: number;
  stock: number;
  minStock: number;
  image_url?: string | null;
  /** "" = not reviewed yet. */
  vatTreatment?: ProductVatTreatment | "";
  taxCode?: string;
  vatReason?: string;
}

const FALLBACK_CATEGORIES = ["Accessories", "Cables", "Audio", "Chargers", "Storage", "Networking"];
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
}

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
    price: initial?.price != null ? String(initial.price) : "",
    cost: initial?.cost != null ? String(initial.cost) : "",
    stock: initial?.stock != null ? String(initial.stock) : "",
    minStock: initial?.minStock != null ? String(initial.minStock) : "",
    vatTreatment: initial?.vatTreatment ?? "",
    taxCode: initial?.taxCode ?? "",
    vatReason: initial?.vatReason ?? "",
  };
}

function isValid(f: Record<string, string>) {
  // Zero-rated, exempt and out-of-scope products need the reason (legal basis), as the server requires.
  const vatOk = !f.vatTreatment || f.vatTreatment === "standard" || !!f.vatReason?.trim();
  return f.name.trim() && f.price.trim() && f.cost.trim() && f.stock.trim() && f.minStock.trim() && vatOk;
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
    price: Number(f.price),
    cost: Number(f.cost),
    stock: Number(f.stock),
    minStock: Number(f.minStock),
    vatTreatment: (f.vatTreatment || "") as ProductVatTreatment | "",
    taxCode: f.taxCode?.trim() ?? "",
    vatReason: f.vatReason?.trim() ?? "",
  };
}

// ── Single form ──────────────────────────────────────────────────────────────

function SingleForm({ initial, onClose, onSubmit, color, stockNote, minStockLabel }: { initial?: ProductFormValues | null; onClose: () => void; onSubmit: (v: ProductFormValues, imageFile?: File) => Promise<void>; color?: string; stockNote?: string; minStockLabel?: string }) {
  const vatSummary = useProductVatSummary();
  const canClassify = vatSummary.data?.can_classify ?? false;
  const [form, setForm] = useState(() => toForm(initial));
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(() => resolveUploadUrl(initial?.image_url));
  const imageInputRef = useRef<HTMLInputElement>(null);
  const valid = Boolean(isValid(form));
  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }));

  const { data: categoriesData } = useCategories();
  const { data: brandsData } = useBrands();
  const { data: unitsData } = useUnits();
  const categories = categoriesData?.items ?? [];
  const brands = brandsData?.items ?? [];
  const units = unitsData?.items ?? [];

  if (form.category_id === "" && categories.length > 0) {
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
    setError(null);
    setSubmitting(true);
    try {
      await onSubmit(parseForm(form), imageFile ?? undefined);
      onClose();
    } catch (err: unknown) {
      console.error("ProductFormDrawer error:", err);
      if (err instanceof TypeError) {
        setError("Cannot reach the server. Check your connection.");
      } else {
        const detail = (err as { detail?: string })?.detail;
        setError(detail || "Something went wrong. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const categoryOptions = categories.length > 0 ? categories : FALLBACK_CATEGORIES.map((n, i) => ({ id: `__fb_cat_${i}`, name: n }));
  const unitOptions = units.length > 0 ? units : FALLBACK_UNITS.map((n, i) => ({ id: `__fb_unit_${i}`, name: n }));

  return (
    <Drawer
      open
      onClose={onClose}
      title={initial ? "Edit Product" : "Add Product"}
      description={initial ? `Update ${initial.name}` : "Create a new product in your inventory"}
      side="center"
      size="wide"
      footer={<form onSubmit={submit}><FormFooter submitLabel={initial ? "Save Changes" : "Add Product"} busy={submitting} busyLabel="Saving…" onCancel={onClose} disabled={!valid || submitting} color={color} /></form>}
    >
      {/* Wide screens: the picture on the left (it stays while the fields scroll), the fields on the right. */}
      <div className="grid gap-5 p-5 md:grid-cols-[13rem_minmax(0,1fr)] md:items-start">
        {error && (
          <div className="flex items-start gap-2.5 px-3.5 py-3 bg-red-50 border border-red-200 rounded-lg md:col-span-2">
            <XCircle size={15} className="text-red-500 flex-shrink-0 mt-0.5" />
            <p className="text-sm text-red-700 font-medium">{error}</p>
          </div>
        )}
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

        <div className="min-w-0 space-y-4">
        <Field label="Product name" required>
          <Input value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. Phone Case - iPhone" autoFocus />
        </Field>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="SKU (optional)">
            <Input value={form.sku} onChange={(e) => set("sku", e.target.value)} placeholder="Leave blank to generate" maxLength={100} className="font-mono" />
          </Field>
          <Field label="Category">
            <Select
              value={form.category_id}
              onChange={(e) => {
                const opt = categoryOptions.find((c) => c.id === e.target.value);
                setForm((f) => ({ ...f, category_id: e.target.value, category: opt?.name ?? e.target.value }));
              }}
            >
              {categoryOptions.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </Select>
          </Field>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="Subcategory (optional)">
            <Input value={form.subcategory} onChange={(e) => set("subcategory", e.target.value)} placeholder="e.g. Phone cases" maxLength={255} />
          </Field>
          <Field label="Barcode (optional)">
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
          <Field label="Unit">
            <Select
              value={form.unit_id}
              onChange={(e) => {
                const opt = unitOptions.find((u) => u.id === e.target.value);
                setForm((f) => ({ ...f, unit_id: e.target.value, unit: opt?.name ?? e.target.value }));
              }}
            >
              {unitOptions.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
            </Select>
          </Field>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="Purchase price" required>
            <Input type="number" min="0" value={form.cost} onChange={(e) => set("cost", e.target.value)} placeholder="0" className="font-mono" />
          </Field>
          <Field label="Selling price" required>
            <Input type="number" min="0" value={form.price} onChange={(e) => set("price", e.target.value)} placeholder="0" className="font-mono" />
          </Field>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="Stock" required={!stockNote} hint={stockNote}>
            <Input type="number" min="0" value={form.stock} onChange={(e) => set("stock", e.target.value)} placeholder="0" readOnly={!!stockNote} aria-readonly={!!stockNote} className={stockNote ? "bg-surface text-muted" : undefined} />
          </Field>
          <Field label={minStockLabel ?? "Min stock"} required>
            <Input type="number" min="0" value={form.minStock} onChange={(e) => set("minStock", e.target.value)} placeholder="0" />
          </Field>
        </div>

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
            <Field label="Tax code (optional)">
              <Input value={form.taxCode} onChange={(e) => set("taxCode", e.target.value)} maxLength={30} placeholder="e.g. your EBM tax code" />
            </Field>
            <Field label={`Reason${form.vatTreatment && form.vatTreatment !== "standard" ? "" : " (optional)"}`} required={!!form.vatTreatment && form.vatTreatment !== "standard"}>
              <Input value={form.vatReason} onChange={(e) => set("vatReason", e.target.value)} maxLength={255} placeholder="Legal basis for this treatment" />
            </Field>
          </div>
        </fieldset>
        </div>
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

function importEffects(items: ProductBulkRow[], money: (value: number) => string) {
  const units = items.reduce((sum, p) => sum + p.stock, 0);
  const value = items.reduce((sum, p) => sum + p.stock * p.cost, 0);
  const batches = items.filter((p) => p.batchNumber).length;
  return [
    `Creates ${items.length.toLocaleString()} product${items.length === 1 ? "" : "s"} with ${units.toLocaleString()} units of opening stock, worth ${money(value)} at cost.`,
    "Opening stock is each product's starting quantity. Like adding a product by hand, it isn't posted to the accounts; use a stock adjustment or purchase for that.",
    ...(batches ? [`Creates ${batches} batch${batches === 1 ? "" : "es"} with their expiry dates.`] : []),
    "Prices are saved as entered. VAT treatment stays \"not reviewed\" until you classify the products.",
  ];
}

function BulkImport({ onClose, onBulkSubmit, money, color }: { onClose: () => void; onBulkSubmit: NonNullable<ProductFormDrawerProps["onBulkSubmit"]>; money: (value: number) => string; color?: string }) {
  return (
    <CsvImportDrawer<ProductBulkRow>
      open
      module="products"
      pictures
      effects={(items) => importEffects(items, money)}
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
        { key: "cost", label: "Cost", align: "right", required: true },
        { key: "price", label: "Price", align: "right", required: true },
        { key: "stock", label: "Stock", align: "right", required: true },
        { key: "minstock", label: "Min Stock", align: "right", required: true },
        { key: "batchnumber", label: "Batch #" },
        { key: "expirydate", label: "Expiry" },
        { key: "manufactureddate", label: "Manufactured" },
        { key: "imageurl", label: "Picture link" },
      ]}
      parseRow={parseProductRow}
      color={color}
    />
  );
}

// ── Public component ─────────────────────────────────────────────────────────

export function ProductFormDrawer({ open, mode = "single", onClose, initial, onSubmit, onBulkSubmit, money = (v) => v.toLocaleString(), color, stockNote, minStockLabel }: ProductFormDrawerProps) {
  if (!open) return null;
  if (mode === "bulk") return <BulkImport onClose={onClose} onBulkSubmit={onBulkSubmit ?? (() => {})} money={money} color={color} />;
  return <SingleForm initial={initial} onClose={onClose} onSubmit={onSubmit} color={color} stockNote={stockNote} minStockLabel={minStockLabel} />;
}
