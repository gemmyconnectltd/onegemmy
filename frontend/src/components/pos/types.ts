import type { PriceOrigin, PriceRow, PriceSource } from "@/lib/pricing";

export type BusinessType = {
  id: string;
  label: string;
  icon: string;
  tagline: string;
  accent: string;
  categories: string[];
  products: Product[];
};

export type Product = {
  id: string;
  name: string;
  price: number;
  /** Wholesale channel price (none = not sold at wholesale) and the least quantity sold at it. */
  wholesale_price?: number | null;
  wholesale_min_qty?: number | null;
  cost?: number;
  category: string;
  emoji: string;
  stock: number;
  image_url?: string | null;
  sku?: string | null;
  barcode?: string | null;
  /** Shown on the till so similar products (same name, other size or brand) aren't confused. */
  brand?: string | null;
  unit?: string | null;
  subcategory?: string | null;
  has_variants?: boolean;
  variants?: Variant[];
  /** Packages the product is also sold in (1 Carton = 6 pieces): their own prices, else their base units at the unit price. */
  packages?: SellPackage[];
  /** The price rows the server sent for the till (defaults and this branch's, minor units): what lib/pricing.ts resolves. */
  prices?: PriceRow[];
  /** Made when sold (a refill): `stock` is how many its recipe's materials make here, `limiting_material` the one that runs out first,
   *  `unavailable_reason` why it can't be sold at all (no approved recipe…). */
  made_at_sale?: boolean;
  limiting_material?: string | null;
  unavailable_reason?: string | null;
  /** There is stock, but all of it is past its expiry date (pharmacies): the card says "Expired", not "Out of stock". */
  all_expired?: boolean;
};

export type SellPackage = {
  id: string;
  name: string;
  units_per_package: number;
  barcode?: string | null;
  retail_price: number | null;
  wholesale_price: number | null;
  wholesale_min_qty: number | null;
};

export type Variant = {
  wholesale_price?: number | null;
  wholesale_min_qty?: number | null;
  barcode?: string | null;
  id: string;
  sku?: string | null;
  attributes: Record<string, string>;
  price: number;
  cost?: number;
  stock: number;
};

export type CartItem = {
  id: string;
  product_id?: string;
  variant_id?: string | null;
  name: string;
  price: number;
  cost?: number;
  qty: number;
  emoji: string;
  discount: number;
  /** A price typed by the cashier. Every other line is priced by the one rule in lib/pricing.ts, again on every mode, unit or
   *  quantity change; a manual price survives a mode switch only after the cashier confirms it. */
  manual_price?: number | null;
  /** The product's prices when the line was added, so the line can be repriced even when the product is off the catalogue page. */
  source?: PriceSource;
  /** Where the line's price came from: this branch's own price, the business default, or a package priced from its base units. */
  price_source?: PriceOrigin | null;
  image_url?: string | null;
  sku?: string | null;
  variant_attributes?: Record<string, string> | null;
  /** Brand and unit of the product, shown under the line so the cashier sees exactly which product was added. */
  details?: string | null;
  /** Sold by the package: qty counts packages, price is one package's price and each holds units_per_package base units. */
  packaging_id?: string | null;
  unit_name?: string | null;
  units_per_package?: number | null;
  /** The units this line can be switched to ("" = loose base units), filled by the till for products with packages. */
  unitOptions?: { id: string; label: string }[];
  /** Manufacturers: sold with a sale option (Refill / New container). Its price is the option's, set by the server too. */
  sale_option_id?: string | null;
  sale_option_name?: string | null;
};

export type HeldOrder = {
  channel?: "retail" | "wholesale";
  discountContext?: { couponCode: string; manualValue: string; manualKind: "percent" | "fixed"; discountReason: string; approvalId?: string };
  id: string;
  label: string;
  time: string;
  /** When it was held (ms): it is kept for a day. */
  heldAt: number;
  cart: CartItem[];
  customerName: string;
  customerId?: string | null;
  /** What the cashier chose: a card, null for "No insurance"; left out when they chose nothing. */
  insuranceCardId?: string | null;
  payment?: PaymentMethod;
  cashGiven?: string;
  dueDate?: string;
  notes: string;
};

export type PaymentMethod = "cash" | "mobile" | "card" | "bank";

export type SaleResult = {
  discountDetails?: { name: string; kind: string; type: string; amount: string; coupon_code?: string | null }[];
  cashierName?: string;
  /** Who made the sale (the salesperson credited), printed on the receipt for accountability. */
  salespersonName?: string | null;
  /** The branch the sale was made in, when the order says so. */
  branchName?: string | null;
  orderId: string;
  /** The real backend Order id (UUID), distinct from `orderId` above (a
   *  saved order reference) — needed to download the invoice PDF.
   *  Undefined for sales saved before this field existed. */
  backendOrderId?: string;
  /** Signs the public link to download this receipt (its QR code). */
  receiptToken?: string;
  /** The customer on the sale, so the success screen can link to their account. */
  customerId?: string | null;
  payment: PaymentMethod;
  /** Each method and amount of a sale paid in several ways (a split); absent or a single entry otherwise. */
  tenders?: { method: string; amount: number }[];
  customerName: string;
  /** The customer's taxpayer number, printed on the receipt when recorded. */
  customerTin?: string | null;
  notes: string;
  items: CartItem[];
  subtotal: number;
  discount: number;
  tax: number;
  total: number;
  /** VAT by treatment from the sale's own line snapshots; absent on sales from before line-level VAT. */
  vatBreakdown?: { treatment: string; rate: number; base: number; tax: number }[];
  /** True when VAT was added on top of the prices (VAT-exclusive pricing). */
  vatExclusive?: boolean;
  cashGiven: string;
  change: number;
  timestamp: Date;
  /** What's actually applied to the invoice — equals `total` for a normal
   * fully-paid sale, less than `total` for a partial or credit sale. */
  amountPaid?: number;
  /** total - amountPaid; > 0 means this sale left a customer receivable. */
  balanceDue?: number;
  dueDate?: string | null;
};
