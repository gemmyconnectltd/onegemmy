import { request, downloadFile, qs } from "./client";
import { FILE_TIMEOUT_MS } from "./errors";
import type { PaginatedResponse, SingleResponse } from "./types";
import { periodParams, type PeriodRange } from "@/lib/period";
export interface PictureImportResult {
  matched: number; skipped: number; pictures: { file: string; product: string; sku: string | null; count?: number }[]; problems: { file: string; reason: string }[];
  /** "excel" when the pictures came from pictures pasted into a spreadsheet. */
  source?: "excel"; total_pictures?: number; extra_pictures?: number;
}
export interface ProductGallery { main: string | null; gallery: { id: string; url: string; position: number }[] }

export interface ApiVariant {
  barcode?: string | null;
  id: string;
  product_id: string;
  sku: string | null;
  attributes: Record<string, string>;
  price: number;
  cost: number;
  wholesale_price?: number | null;
  wholesale_min_qty?: number | null;
  stock: number;
  min_stock: number;
  image_url: string | null;
  is_active: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface ApiVariantListItem extends ApiVariant {
  product_name: string | null;
  product_sku: string | null;
}

export type ProductVatTreatment = "standard" | "zero_rated" | "exempt" | "out_of_scope";
export const PRODUCT_VAT_OPTIONS: { value: ProductVatTreatment; label: string; hint: string }[] = [
  { value: "standard", label: "Standard-rated", hint: "The business's standard VAT rate" },
  { value: "zero_rated", label: "Zero-rated (0%)", hint: "A taxable supply at 0%, only where the law allows it" },
  { value: "exempt", label: "Exempt", hint: "Not taxable: no VAT, reported apart from zero-rated sales" },
  { value: "out_of_scope", label: "Out of scope", hint: "Outside the VAT system altogether" },
];
export interface VatClassificationInput { product_ids: string[]; vat_treatment: ProductVatTreatment; tax_code?: string | null; vat_reason?: string | null }

/** One package of a product: how many base units it holds, its own barcode and exact prices (null: priced as its base units). */
export interface ApiPackage {
  id: string; name: string; unit_id: string | null; units_per_package: number; barcode: string | null;
  retail_price: number | null; wholesale_price: number | null; wholesale_min_qty: number | null;
  is_purchase_default: boolean; can_sell: boolean; can_purchase: boolean;
}

export interface ApiProduct {
  /** The till only (for_sale): made when sold, how many its materials make (in `stock`), the limiting material, why not sellable. */
  made_at_sale?: boolean;
  limiting_material?: string | null;
  unavailable_reason?: string | null;
  /** The till of a pharmacy: there is stock, but all of it is past its expiry date. */
  all_expired?: boolean;
  id: string;
  name: string;
  sku: string | null;
  barcode?: string | null;
  subcategory?: string | null;
  description: string | null;
  image_url: string | null;
  price: number;
  cost: number;
  wholesale_price?: number | null;
  wholesale_min_qty?: number | null;
  stock: number;
  min_stock: number;
  item_type?: string;
  is_active: boolean;
  has_variants: boolean;
  tracks_serials?: boolean;
  /** Pharmacies: stock comes in with a batch number and expiry date. */
  tracks_expiry?: boolean;
  conversion_factor?: number;
  category_id: string | null;
  brand_id: string | null;
  unit_id: string | null;
  supplier_id: string | null;
  category: { id: string; name: string } | null;
  brand: { id: string; name: string } | null;
  unit: { id: string; name: string; abbreviation: string | null } | null;
  /** Units & packaging: the package (also the purchase unit; conversion_factor base units each) and the default selling unit. */
  purchase_unit_id?: string | null;
  sale_unit_id?: string | null;
  purchase_unit?: { id: string; name: string; abbreviation: string | null } | null;
  sale_unit?: { id: string; name: string; abbreviation: string | null } | null;
  supplier: { id: string; name: string } | null;
  variants: ApiVariant[];
  /** Active packages (Carton = 6 pieces), largest first; stock is always in the base unit. See lib/api/inventoryManagement.ts. */
  packages?: ApiPackage[];
  /** Set when a barcode scan matched one of the packages: the till adds that package. */
  scanned_package_id?: string | null;
  /** null = not reviewed yet (priced as standard-rated, as before VAT classification existed). */
  vat_treatment?: ProductVatTreatment | null;
  tax_code?: string | null;
  vat_reason?: string | null;
  vat_reviewed_at?: string | null;
  /** Branch prices (the till's list only): `price` is then this branch's price and `default_price` the product's own. */
  default_price?: number | null;
  branch_price?: boolean;
  /** The till's list only: its price rows (defaults and this branch's), amounts in minor units. */
  prices?: import("@/lib/pricing").PriceRow[];
  /** Only with per_branch: see lib/api/branchStock.ts. */
  branch_stock?: {
    branch_id: string | null; quantity: number | null; status: "ok" | "low" | "out" | "none" | "not_sold"; reorder_level?: number;
    warehouses?: { id: string; name: string; quantity: number }[]; value?: number;
    last_movement?: { type: string; quantity: number; at: string; by: string | null } | null;
  }[] | null;
  held_in?: number | null;
  out_in?: string[] | null;
  low_in_any?: boolean | null;
}

/** How one branch sells a product (businesses with branch prices switched on by Pesaa). `price` null = the default. */
export interface ApiBranchSetting {
  branch_id: string;
  branch_name: string;
  is_main: boolean;
  is_available: boolean;
  price: number | null;
  effective_price: number;
  /** This branch's own wholesale price (null = the product's), and what wholesale sells at here (null = not sold at wholesale). */
  wholesale_price?: number | null;
  effective_wholesale?: number | null;
  updated_at: string | null;
  /** Whether this person may change this branch (branch_prices:manage, and it is one of their branches). */
  editable: boolean;
}
export interface ApiProductBranches {
  product_id: string; name: string; default_price: number; default_wholesale_price?: number | null; cost: number; has_variants: boolean; currency: string; branches: ApiBranchSetting[];
  /** The Owner, Admins and the Operations Manager manage every branch: only they get "Sold in these branches" in the product form. */
  all_branches?: boolean;
}
export interface BranchSettingInput { branch_id: string; is_available: boolean; price: number | null; keep_price?: boolean; /** Left out = unchanged. */ wholesale_price?: number | null }
/** Is branch pricing on, may this person switch it (the owner, when Pesaa allows) or change prices, and in which branches. */
export interface BranchPricingStatus { enabled: boolean; self_service: boolean; can_toggle: boolean; can_manage: boolean; editable_branch_ids: string[] }
export interface ApiBranchPriceRow {
  id: string; name: string; sku: string | null; default_price: number; cost: number; has_variants: boolean; branches: ApiBranchSetting[];
  image_url: string | null; category: string | null; default_wholesale_price?: number | null;
  /** A product with variants: each variant and its cell per branch (the row expands to them). */
  variants: { id: string; label: string; sku: string | null; barcode: string | null; attributes: Record<string, string>; price: number; cost: number | null;
    is_active: boolean; wholesale_price?: number | null;
    branches: { branch_id: string; is_available: boolean; price: number | null; effective_price: number; wholesale_price?: number | null; effective_wholesale?: number | null }[] }[];
}
export type BulkPriceAction = "set" | "increase_pct" | "decrease_pct" | "increase_amount" | "decrease_amount" | "reset" | "available" | "unavailable";
export interface BulkPriceInput { channel?: "retail" | "wholesale"; product_ids: string[]; variant_ids: string[]; branch_ids: string[]; action: BulkPriceAction; value: number | null; preview: boolean }
export interface BulkPriceResult {
  saved: boolean; changes: number; errors: number; products: number; branches: string[];
  rows: { product_id: string; product: string; variant_id: string | null; variant: string | null; branch_id: string; branch: string;
    before: { price: number; own: boolean; sold: boolean }; after: { price: number; own: boolean; sold: boolean }; error: string | null }[];
}
export interface ApiPriceHistoryItem {
  id: string; at: string | null; by: string | null; product_id: string | null; product: string; source: string;
  changes: { variant: string | null; branch: string; before: { sold: boolean; price: number | "default" }; after: { sold: boolean; price: number | "default" } }[];
}
export interface ApiBranchPriceList {
  items: ApiBranchPriceRow[]; total: number; page: number; page_size: number;
  summary: { products: number; with_own_price: number; hidden_somewhere: number; currency: string; branches: { id: string; name: string; is_main: boolean; editable: boolean }[] };
}
export type BranchPriceShow = "all" | "differences" | "hidden";
/** One variant in one branch: sold there or not, its own price there (null = the variant's price) and stock there
 *  (null when the business keeps one stock figure). */
export interface ApiVariantBranchCell { branch_id: string; is_available: boolean; price: number | null; effective_price: number; stock: number | null; wholesale_price?: number | null; effective_wholesale?: number | null }
/** A product's variants against every branch. Global values (label, SKU, price, cost, active) are apart from the cells. */
export interface ApiVariantBranches {
  product_id: string; name: string; currency: string; branch_stock: boolean;
  branches: { id: string; name: string; is_main: boolean; editable: boolean; product_hidden: boolean }[];
  variants: { id: string; label: string; sku: string | null; barcode: string | null; attributes: Record<string, string>; price: number; cost: number | null;
    is_active: boolean; stock: number; wholesale_price?: number | null; branches: ApiVariantBranchCell[] }[];
}
export interface VariantBranchInput { variant_id: string; branch_id: string; is_available: boolean; price: number | null; wholesale_price?: number | null }
/** The Products list's narrower filters. Stock reads the branch being viewed (or the business). */
export interface ProductMoreFilters {
  brandId?: string; supplierId?: string; unitId?: string; kind?: "simple" | "variants" | "serials" | "weight"; stock?: "in" | "low" | "out" | "negative";
  priceMin?: number; priceMax?: number; updated?: PeriodRange;
  /** finished_good | raw_material | packaging | returnable_asset | service */
  itemType?: string;
  /** Read the stock filter in this branch rather than the one in the top bar (the page's own "View stock in"). */
  stockBranch?: string;
}

export interface ApiCategory { id: string; name: string; description: string | null; }

export interface ApiCategoryTemplateGroup { name: string; items: string[]; }
export interface ApiCategoryTemplate { id: string; name: string; industry: string; groups: ApiCategoryTemplateGroup[]; }
export interface ApiCategoryTemplates { tenant_industry: string | null; suggested_template_id?: string | null; existing: string[]; templates: ApiCategoryTemplate[]; }
export interface ApiCategoryImportResult { created: ApiCategory[]; skipped: string[]; }
export interface ApiBrand    { id: string; name: string; description: string | null; }
export interface ApiUnit     { id: string; name: string; abbreviation: string | null; }
export interface ApiUnitSuggestion { name: string; abbreviation: string | null; }
export interface ApiUnitSuggestions { suggested: ApiUnitSuggestion[]; existing: string[]; }
export interface ApiUnitImportResult { created: ApiUnit[]; skipped: string[]; }
export interface ApiSupplier { id: string; name: string; email: string | null; phone: string | null; address: string | null; is_active: boolean; /** Days from ordering to delivery; used by Pesaa AI reorder advice. */ lead_time_days?: number | null; }

export interface ValuationLine {
  id: string;
  product_id: string | null;
  kind: "product" | "variant";
  name: string;
  sku: string | null;
  category: string | null;
  brand: string | null;
  unit: string | null;
  stock: number;
  min_stock: number;
  cost: number;
  price: number;
  cost_value: number;
  retail_value: number;
  margin: number;
  margin_pct: number | null;
  status: "out" | "low" | "ok";
}

export interface CategoryValuation {
  name: string;
  units: number;
  cost_value: number;
  retail_value: number;
  margin: number;
}

export interface ValuationSummary {
  product_count: number;
  line_count: number;
  variant_count: number;
  total_units: number;
  cost_value: number;
  retail_value: number;
  margin: number;
  margin_pct: number | null;
  low_stock_count: number;
  out_of_stock_count: number;
}

export interface InventoryValuationReport {
  total: number;
  page: number;
  page_size: number;
  generated_at: string;
  costing_method: string;
  summary: ValuationSummary;
  categories: CategoryValuation[];
  lines: ValuationLine[];
}

const BASE = "/tenants/inventory";

export const inventoryApi = {
  // Products
  /** Server-side low-stock report (every product at/below its own minimum) — the same rule Pesaa AI uses. */
  lowStockReport: () => request<SingleResponse<{ items: { id: string; name: string; stock: number; min_stock: number }[]; total: number }>>("/tenants/inventory/products/low-stock"),
  /** `forSale`: stock as the till sees it (what the active branch's selling warehouse holds) instead of the business total. */
  /** `perBranch`: also each product's quantity and status in every branch the person may see (summary.branches lists the columns). */
  listProducts: (page = 1, pageSize = 100, search?: string, isActive?: boolean, period?: PeriodRange, categoryId?: string, vat?: string, forSale?: boolean, perBranch?: boolean, more?: ProductMoreFilters) =>
    request<PaginatedResponse<ApiProduct>>(`${BASE}/products${qs({ page, page_size: pageSize, search, category_id: categoryId, vat, is_active: isActive === undefined ? undefined : String(isActive), for_sale: forSale ? "true" : undefined, per_branch: perBranch ? "true" : undefined, ...periodParams(period),
      brand_id: more?.brandId, supplier_id: more?.supplierId, unit_id: more?.unitId, kind: more?.kind, stock: more?.stock, item_type: more?.itemType,
      price_min: more?.priceMin, price_max: more?.priceMax, updated_from: more?.updated?.from, updated_to: more?.updated?.to, stock_branch: more?.stockBranch })}`),
  /** Products per VAT treatment ("not_reviewed" for those nobody has classified) and whether this person may classify. */
  vatSummary: () => request<SingleResponse<{ counts: Record<string, number>; can_classify: boolean }>>(`${BASE}/products/vat-summary`),
  classifyVat: (data: VatClassificationInput) =>
    request<SingleResponse<{ updated: number; matched: number; not_found: number }>>(`${BASE}/products/vat-classification`, { method: "POST", body: JSON.stringify(data) }),
  createProduct: (data: object) =>
    request<SingleResponse<ApiProduct>>(`${BASE}/products`, { method: "POST", body: JSON.stringify(data) }),
  bulkCreateProducts: (items: object[]) =>
    request<SingleResponse<{ created: number; failed: number; errors: string[]; ids?: (string | null)[] }>>(`${BASE}/products/bulk`, { method: "POST", body: JSON.stringify({ items }) }),
  getProduct: (id: string) => request<SingleResponse<ApiProduct>>(`/tenants/inventory/products/${id}`),
  updateProduct: (id: string, data: object) =>
    request<SingleResponse<ApiProduct>>(`${BASE}/products/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  productBranches: (id: string) =>
    request<SingleResponse<ApiProductBranches>>(`${BASE}/products/${id}/branches`),
  updateProductBranches: (id: string, branches: BranchSettingInput[]) =>
    request<SingleResponse<ApiProductBranches>>(`${BASE}/products/${id}/branches`, { method: "PUT", body: JSON.stringify({ branches }) }),
  bulkBranchPrices: (body: BulkPriceInput) =>
    request<SingleResponse<BulkPriceResult>>(`${BASE}/branch-prices/bulk`, { method: "POST", body: JSON.stringify(body) }),
  branchPriceHistory: (page: number, pageSize: number, productId?: string) =>
    request<PaginatedResponse<ApiPriceHistoryItem>>(`${BASE}/branch-prices/history${qs({ page, page_size: pageSize, product_id: productId })}`),
  variantBranches: (id: string) =>
    request<SingleResponse<ApiVariantBranches>>(`${BASE}/products/${id}/variant-branches`),
  updateVariantBranches: (id: string, changes: VariantBranchInput[]) =>
    request<SingleResponse<ApiVariantBranches>>(`${BASE}/products/${id}/variant-branches`, { method: "PUT", body: JSON.stringify({ changes }) }),
  branchPrices: (page: number, pageSize: number, search: string | undefined, show: BranchPriceShow, categoryId?: string) =>
    request<SingleResponse<ApiBranchPriceList>>(`${BASE}/branch-prices${qs({ page, page_size: pageSize, search, show, category_id: categoryId })}`),
  branchPricingStatus: () => request<SingleResponse<BranchPricingStatus>>(`${BASE}/branch-pricing/status`),
  switchBranchPricing: (enabled: boolean) =>
    request<SingleResponse<BranchPricingStatus>>(`${BASE}/branch-pricing/status`, { method: "PUT", body: JSON.stringify({ enabled }) }),
  setBranchVisibility: (data: { product_ids: string[]; branch_id: string; visible: boolean }) =>
    request<SingleResponse<{ changed: number }>>(`${BASE}/branch-prices/visibility`, { method: "PUT", body: JSON.stringify(data) }),
  updateBranchPrices: (changes: (BranchSettingInput & { product_id: string })[]) =>
    request<SingleResponse<{ changed: number }>>(`${BASE}/branch-prices`, { method: "PUT", body: JSON.stringify({ changes }) }),
  deleteProduct: (id: string) =>
    request<SingleResponse<null>>(`${BASE}/products/${id}`, { method: "DELETE" }),
  restockProduct: (id: string, data: { qty: number; mode: string; reason?: string; notes?: string; warehouse_id?: string; batches?: import("@/lib/batches").BatchInput[] }) =>
    request<SingleResponse<ApiProduct>>(`${BASE}/products/${id}/restock`, { method: "POST", body: JSON.stringify(data) }),
  uploadProductImage: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    // Through request(): a rejected upload now throws instead of resolving with the error body as if it had worked.
    return request<SingleResponse<ApiProduct>>(`${BASE}/products/${id}/image`, { method: "POST", body: form }, FILE_TIMEOUT_MS);
  },

  /** A ZIP of pictures named after each product's SKU or barcode. */
  importProductPictures: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<SingleResponse<PictureImportResult>>(`${BASE}/products/import-pictures`, { method: "POST", body: form }, FILE_TIMEOUT_MS);
  },

  // Product gallery: extra pictures beside the main one
  productGallery: (id: string) => request<SingleResponse<ProductGallery>>(`${BASE}/products/${id}/images`),
  addGalleryImage: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<SingleResponse<ProductGallery>>(`${BASE}/products/${id}/images`, { method: "POST", body: form }, FILE_TIMEOUT_MS);
  },
  removeGalleryImage: (id: string, imageId: string) => request<SingleResponse<ProductGallery>>(`${BASE}/products/${id}/images/${imageId}`, { method: "DELETE" }),
  makeMainImage: (id: string, imageId: string) => request<SingleResponse<ProductGallery>>(`${BASE}/products/${id}/images/${imageId}/make-main`, { method: "POST" }),

  // Variants
  listAllVariants: (page = 1, pageSize = 200) =>
    request<PaginatedResponse<ApiVariantListItem>>(`${BASE}/variants?page=${page}&page_size=${pageSize}`),
  listVariants: (productId: string) =>
    request<SingleResponse<ApiVariant[]>>(`${BASE}/products/${productId}/variants`),
  createVariant: (productId: string, data: object) =>
    request<SingleResponse<ApiVariant>>(`${BASE}/products/${productId}/variants`, { method: "POST", body: JSON.stringify(data) }),
  updateVariant: (productId: string, id: string, data: object) =>
    request<SingleResponse<ApiVariant>>(`${BASE}/products/${productId}/variants/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  restockVariant: (productId: string, id: string, data: { qty: number; mode: string; warehouse_id?: string; batches?: import("@/lib/batches").BatchInput[] }) =>
    request<SingleResponse<ApiVariant>>(`${BASE}/products/${productId}/variants/${id}/restock`, { method: "POST", body: JSON.stringify(data) }),
  deleteVariant: (productId: string, id: string) =>
    request<SingleResponse<null>>(`${BASE}/products/${productId}/variants/${id}`, { method: "DELETE" }),

  // Categories
  listCategories: () =>
    request<PaginatedResponse<ApiCategory>>(`${BASE}/categories?page_size=200`),
  createCategory: (data: object) =>
    request<SingleResponse<ApiCategory>>(`${BASE}/categories`, { method: "POST", body: JSON.stringify(data) }),
  updateCategory: (id: string, data: object) =>
    request<SingleResponse<ApiCategory>>(`${BASE}/categories/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteCategory: (id: string) =>
    request<SingleResponse<null>>(`${BASE}/categories/${id}`, { method: "DELETE" }),
  categoryTemplates: () =>
    request<SingleResponse<ApiCategoryTemplates>>(`${BASE}/categories/templates`),
  importCategories: (names: string[]) =>
    request<SingleResponse<ApiCategoryImportResult>>(`${BASE}/categories/import`, { method: "POST", body: JSON.stringify({ names }) }),

  // Brands
  listBrands: () =>
    request<PaginatedResponse<ApiBrand>>(`${BASE}/brands?page_size=200`),
  createBrand: (data: object) =>
    request<SingleResponse<ApiBrand>>(`${BASE}/brands`, { method: "POST", body: JSON.stringify(data) }),
  updateBrand: (id: string, data: object) =>
    request<SingleResponse<ApiBrand>>(`${BASE}/brands/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteBrand: (id: string) =>
    request<SingleResponse<null>>(`${BASE}/brands/${id}`, { method: "DELETE" }),

  // Units
  listUnits: () =>
    request<PaginatedResponse<ApiUnit>>(`${BASE}/units?page_size=200`),
  createUnit: (data: object) =>
    request<SingleResponse<ApiUnit>>(`${BASE}/units`, { method: "POST", body: JSON.stringify(data) }),
  updateUnit: (id: string, data: object) =>
    request<SingleResponse<ApiUnit>>(`${BASE}/units/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteUnit: (id: string) =>
    request<SingleResponse<null>>(`${BASE}/units/${id}`, { method: "DELETE" }),
  unitSuggestions: () =>
    request<SingleResponse<ApiUnitSuggestions>>(`${BASE}/units/suggestions`),
  importUnits: (units: ApiUnitSuggestion[]) =>
    request<SingleResponse<ApiUnitImportResult>>(`${BASE}/units/import`, { method: "POST", body: JSON.stringify({ units }) }),

  // Suppliers
  listSuppliers: (page = 1, pageSize = 20, search?: string) =>
    request<PaginatedResponse<ApiSupplier>>(`${BASE}/suppliers${qs({ page, page_size: pageSize, search })}`),
  createSupplier: (data: object) =>
    request<SingleResponse<ApiSupplier>>(`${BASE}/suppliers`, { method: "POST", body: JSON.stringify(data) }),
  bulkCreateSuppliers: (items: object[]) =>
    request<SingleResponse<{ created: number; skipped: number; failed: number; errors: string[] }>>(`${BASE}/suppliers/bulk`, { method: "POST", body: JSON.stringify({ items }) }),
  updateSupplier: (id: string, data: object) =>
    request<SingleResponse<ApiSupplier>>(`${BASE}/suppliers/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteSupplier: (id: string) =>
    request<SingleResponse<null>>(`${BASE}/suppliers/${id}`, { method: "DELETE" }),

  // Reports
  valuationReport: (page = 1, status = "all", search?: string, pageSize = 50) =>
    request<SingleResponse<InventoryValuationReport>>(`${BASE}/reports/valuation${qs({ page, page_size: pageSize, status, search: search || undefined })}`),
  // The server names the file after the business and date; downloadFile adds the file timeout, session refresh and errors.
  /** The Inventory Overview in one request, for the branch in the top bar (or every branch this person may see). */
  overview: (from: string, to: string) => request<SingleResponse<InventoryOverview>>(`${BASE}/reports/overview${qs({ from_date: from, to_date: to })}`),
  exportValuationReport: (format: "csv" | "pdf") => downloadFile(`${BASE}/reports/valuation/export?format=${format}`, `inventory-valuation.${format}`),
};


/** Inventory Overview. `ledger` false = the business keeps one stock figure (no warehouses): trend, movements and recent are null
 *  ("not tracked"), never zeros. Value over time is units from the ledger at today's cost. */
export interface InventoryOverview {
  from_date: string; to_date: string; branch_id: string | null; currency: string; ledger: boolean;
  kpis: { value: number; retail: number; units: number; products: number; lines: number; low: number; out: number; new_products: number };
  health: { in: number; low: number; out: number; negative: number };
  top: { product_id: string; name: string; sku: string | null; units: number; value: number; status: "ok" | "low" | "out" }[];
  trend: null | { grain: "day" | "week" | "month"; previous_from: string; previous_to: string; start: { units: number; value: number }; end: { units: number; value: number };
    points: { date: string; units: number; value: number; previous_units: number | null; previous_value: number | null }[] };
  movements: null | Record<"received" | "issued" | "adjusted", { units: number; count: number }> & { transferred: { units: number; count: number; in: number; out: number } };
  recent: null | { id: string; created_at: string; type: string; product: string | null; product_id: string; quantity: number; reference: string | null; branch: string | null }[];
  alerts: { kind: string; tone: "error" | "warning" | "info"; count: number; title: string; detail: string; action: string; href: string }[];
}
