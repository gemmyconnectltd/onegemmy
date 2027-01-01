"use client";
import { apiErrorMessage } from "@/lib/api/errors";

import { fromBusinessInput } from "@/lib/date";
import { useEffect, useMemo, useRef, useState } from "react";
import { useWideScreen } from "@/components/ui/ListFilters";
import { useQueryClient } from "@tanstack/react-query";
import { Boxes, RefreshCw, Search, ShoppingBag, Store, X } from "lucide-react";

import { CartPanel } from "@/components/pos/CartPanel";
import { timeLabel } from "@/components/pos/constants";
import { POSHeader } from "@/components/pos/POSHeader";
import { SaleInsurance } from "@/components/pos/SaleInsurance";
import { useInsuranceOn } from "@/lib/insurance";
import { PaymentPanel, type Checkout } from "@/components/pos/PaymentPanel";
import { useCustomerCards, useInsurancePreview } from "@/lib/api/insurance";
import { cardForSale, type InsuranceChoice } from "@/lib/pos/insuranceCard";
import { heldKey, readHeld, writeHeld } from "@/lib/pos/heldSales";
import { draftKey, readDraft, writeDraft, type SaleDraft } from "@/lib/pos/saleDraft";
import { batchesForCart } from "@/lib/pos/cartBatches";
import { useTillLots } from "@/lib/api/lots";
import { useBatchExpiryOn } from "@/lib/batches";
import { ConfirmSaleDialog } from "@/components/pos/ConfirmSaleDialog";
import { ProductCard } from "@/components/pos/ProductCard";
import { Receipt } from "@/components/pos/Receipt";
import type { CartItem, HeldOrder, PaymentMethod, Product, SaleResult, SellPackage, Variant } from "@/components/pos/types";
import { PosDiscounts, type ManualRequest } from "@/components/pos/PosDiscounts";
import { usePricingExpiry } from "@/components/pos/usePricingExpiry";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { PageLoader } from "@/components/ui/PageLoader";
import { useAppConfig } from "@/lib/appConfig";
import { orderToSale } from "@/lib/orders";
import { useAuth } from "@/lib/auth";
import { useCan } from "@/lib/can";
import { saleAtLabel } from "@/components/pos/SaleDate";
import { useBackdating } from "@/lib/backdating";
import { CalendarClock, UserRound, UserPlus } from "lucide-react";
import { saveSale } from "@/lib/invoices";
import { useCategories, useCatalogPrices, useDiscountSettings, useDiscountPrice, useRequestDiscountApproval, useProducts, useCustomers, useCreateOrder, useCurrentTenant, useVatRate, useTaxPreview, useCreateQuotation, useMyEntitlements, useSkuProfiles, useSalesTeam, useMyBranches } from "@/lib/api/hooks";
import { QuotationDetails } from "@/components/sales/QuotationDetails";
import type { ApiProduct } from "@/lib/api";
import { usePageTitle } from "@/lib/pageTitles";
import { askConfirm } from "@/lib/feedback";
import { MADE_AT_SALE_LOW, useRefillWords } from "@/lib/pos/refillWords";
import { CONTENTS_KINDS, type TillSaleOption, useTillSaleOptions } from "@/lib/api/saleOptions";
import { useMfgTerms } from "@/lib/manufacturing/terms";
import { Select } from "@/components/ui/Form";
import { useWholesaleEnabled } from "@/lib/wholesale";
import { usePosPartsOff } from "@/lib/useFeatureActions";
import { currencyPlaces, legacyRows, linesTotal, priceLines, quote, rulePrice, type PriceContext, type PriceOrigin, type PriceSource } from "@/lib/pricing";
import { isApiError } from "@/lib/api/errors";

/** The catalogue's Refills tab (not a category of the business's own). */
const REFILL_TAB = "__refills";

function apiToProduct(p: ApiProduct): Product {
  return {
    id: p.id,
    name: p.name,
    price: p.price,
    // The loose (base unit) wholesale price. With a package size the product's own wholesale price is per package (it lives on
    // that package), so the loose unit has none: never divide it (27,000 a bundle of 30 is not 900 a kg).
    wholesale_price: Number(p.conversion_factor ?? 1) !== 1 ? null : p.wholesale_price ?? null,
    wholesale_min_qty: Number(p.conversion_factor ?? 1) !== 1 ? null : p.wholesale_min_qty ?? null,
    cost: p.cost,
    category: p.category?.name ?? "Uncategorized",
    emoji: "📦",
    stock: p.stock,
    made_at_sale: p.made_at_sale ?? false,
    limiting_material: p.limiting_material ?? null,
    unavailable_reason: p.unavailable_reason ?? null,
    all_expired: p.all_expired ?? false,
    image_url: p.image_url,
    sku: p.sku,
    barcode: p.barcode,
    brand: p.brand?.name ?? null,
    unit: p.unit ? (p.unit.abbreviation || p.unit.name) : null,
    subcategory: p.subcategory ?? null,
    has_variants: p.has_variants && (p.variants?.length ?? 0) > 0,
    variants: p.variants?.map((v) => ({
      id: v.id,
      sku: v.sku,
      barcode: v.barcode,
      attributes: v.attributes,
      price: v.price,
      wholesale_price: v.wholesale_price ?? null,
      wholesale_min_qty: v.wholesale_min_qty ?? null,
      cost: v.cost,
      stock: v.stock,
    })),
    packages: p.has_variants ? [] : (p.packages ?? []).filter((k) => k.can_sell).map((k) => ({
      id: k.id, name: k.name, units_per_package: Number(k.units_per_package), barcode: k.barcode,
      retail_price: k.retail_price == null ? null : Number(k.retail_price),
      wholesale_price: k.wholesale_price == null ? null : Number(k.wholesale_price),
      wholesale_min_qty: k.wholesale_min_qty == null ? null : Number(k.wholesale_min_qty),
    })),
    prices: p.prices,
  };
}

/** What the price rule needs to know about a product: the rows the server sent (older servers: rows from its price fields). */
function priceSource(p: Product, places: number): PriceSource {
  return {
    id: p.id,
    rows: p.prices?.length ? p.prices : legacyRows({ ...p, packages: p.packages, variants: p.variants }, places),
    packages: (p.packages ?? []).map((k) => ({ id: k.id, units_per_package: k.units_per_package })),
  };
}

export default function POSPage() {
  usePageTitle("Point of Sale");
  const { currency, currencySymbol, locale, setLocale, locales, theme, setTheme, vatEnabled: configuredVatEnabled } = useAppConfig();
  const vat = useVatRate();
  const vatEnabled = vat.data?.enabled ?? configuredVatEnabled;
  const { data: tenant } = useCurrentTenant();
  const places = currencyPlaces(currency);  // RWF 0: every price is whole francs
  const fmt = (v: number) => v.toLocaleString(locale, { minimumFractionDigits: 0, maximumFractionDigits: places });

  const [category, setCategory] = useState("All");
  const categoryData = useCategories();
  const selectedCategoryId = categoryData.data?.items.find(item => item.name === category)?.id;
  const [catalogPage, setCatalogPage] = useState(1);
  const [search, setSearch] = useState("");

  // ── inventory ────────────────────────────────────────────────────────────
  const { data: productData, isLoading, isPlaceholderData, isError, refetch } = useProducts(catalogPage, 40, search || undefined, true, undefined, undefined, selectedCategoryId, undefined, true);  // stock of this branch's selling warehouse
  const loading = isLoading || isPlaceholderData;
  const error = isError ? "Products couldn't load. Check your internet connection and try again." : null;
  const products = useMemo(
    () => (productData?.items ?? []).filter((p) => p.is_active && (!p.item_type || p.item_type === "finished_good" || p.item_type === "service")).map(apiToProduct),
    [productData]
  );

  const categories = useMemo(
    () => ["All", ...(categoryData.data?.items.map(item => item.name) ?? Array.from(new Set(products.map((product) => product.category))))],
    [categoryData.data, products]
  );

  // New sales name active customers only; inactive and archived customers keep their history but are not offered here.
  const { data: customersData } = useCustomers(1, 500, undefined, undefined, undefined, undefined, "active");
  const customers = useMemo(() => customersData?.items ?? [], [customersData]);
  // "Create sale" from a customer's profile opens the till with that customer already chosen (/pos?customer=<id>).
  const presetCustomer = useRef(typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("customer"));

  const createOrder = useCreateOrder();

  // ── ui state ─────────────────────────────────────────────────────────────
  const [showLang, setShowLang] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  const saleInFlight = useRef(false);
  const [cartOpen, setCartOpen] = useState(false);
  const can = useCan();
  const { user, hasPermission, activeBranchId, setActiveBranchId } = useAuth();
  /** Prices for this sale: its mode, the currency's minor units and the branch it is sold in (lib/pricing.ts, as the server). */
  const myBranches = useMyBranches();
  const priceCtx = (mode: "retail" | "wholesale"): PriceContext => ({ mode, places, branchId: activeBranchId });
  const backdating = useBackdating();
  const posPartsOff = usePosPartsOff();  // parts of the till switched off for this business
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const toggleExpanded = (id: string) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });

  // ── cart ─────────────────────────────────────────────────────────────────
  const [cart, setCart] = useState<CartItem[]>([]);
  const [customerName, setCustomerName] = useState("");
  const [customerId, setCustomerId] = useState<string | null>(null);
  // The insurance card this sale uses: what the cashier chose, else the customer's own card when they have exactly one that can be used.
  const insuranceOn = useInsuranceOn();
  const batchExpiryOn = useBatchExpiryOn();
  const [insuranceChoice, setInsuranceChoice] = useState<InsuranceChoice>(undefined);
  // Retail or wholesale: one catalogue and one stock, two price lists. The server checks the customer and minimums again.
  const wholesaleOn = useWholesaleEnabled();  // Pesaa switches wholesale on per business; off = retail only
  const [channel, setChannel] = useState<"retail" | "wholesale">("retail");
  useEffect(() => {
    const wanted = presetCustomer.current;
    if (!wanted) return;
    const match = customers.find((c) => c.id === wanted);
    if (!match) return;
    presetCustomer.current = null;
    setCustomerId(match.id);
    setCustomerName(match.name);
    setInsuranceChoice(undefined);
  }, [customers]);
  const [saleAt, setSaleAt] = useState<string | null>(null);
  const [backdateReason, setBackdateReason] = useState("");
  const [notes, setNotes] = useState("");
  const [payment, setPayment] = useState<PaymentMethod>("cash");
  const [cashGiven, setCashGiven] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [bumpId, setBumpId] = useState<string | null>(null);

  // ── held / session ───────────────────────────────────────────────────────
  // Held sales are kept in this browser, apart for each person and branch.
  const heldStore = heldKey(user?.tenantId, user?.id, activeBranchId);
  const [held, setHeld] = useState<{ store: string | null; orders: HeldOrder[] }>({ store: null, orders: [] });
  if (held.store !== heldStore) setHeld({ store: heldStore, orders: readHeld(heldStore) ?? [] });
  const heldOrders = held.orders;
  const changeHeld = (change: (orders: HeldOrder[]) => HeldOrder[]) => {
    const orders = change(readHeld(heldStore) ?? heldOrders);
    writeHeld(heldStore, orders);
    setHeld({ store: heldStore, orders });
  };
  const [showHeld, setShowHeld] = useState(false);
  const [todayCount, setTodayCount] = useState(0);
  const [todayRevenue, setTodayRevenue] = useState(0);
  const [completedSale, setCompletedSale] = useState<SaleResult | null>(null);
  const [saving, setSaving] = useState(false);
  const [saleError, setSaleError] = useState<string | null>(null);
  const [quoteId, setQuoteId] = useState<string | null>(null);
  const createQuotation = useCreateQuotation();
  const queryClient = useQueryClient();
  const [review, setReview] = useState<Checkout | null>(null);

  // ── keyboard shortcuts: / or F2 search · F4 customer · F8 hold · F9 complete the sale ─────────────────
  // F4 and F9 press the real buttons, so a disabled Complete button (missing customer, pricing pending…) stays disabled.
  const holdRef = useRef<() => void>(() => {});
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if ((e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA") || e.key === "F2") {
        e.preventDefault();
        searchRef.current?.focus();
      } else if (e.key === "F4") {
        e.preventDefault();
        document.getElementById("pos-customer")?.click();
      } else if (e.key === "F8") {
        e.preventDefault();
        holdRef.current();
      } else if (e.key === "F9") {
        e.preventDefault();
        document.getElementById("pos-charge")?.click();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);
  // Desktop (≥1280px): the current sale and the payment each get a full-height column; smaller screens stack them.
  const wide = useWideScreen();

  // ── filtered products ────────────────────────────────────────────────────
  const filtered = useMemo(
    () =>
      products.filter(
        (p) =>
          (category === "All" || category === REFILL_TAB || p.category === category) &&
          (p.name.toLowerCase().includes(search.toLowerCase()) ||
            (p.sku ?? "").toLowerCase().includes(search.toLowerCase()) ||
            (p.barcode ?? "").toLowerCase().includes(search.toLowerCase()) ||
            (p.packages ?? []).some(pack => (pack.barcode ?? "").toLowerCase() === search.toLowerCase() && search !== "") ||
            (p.variants ?? []).some(variant => ((variant.sku ?? "").toLowerCase().includes(search.toLowerCase()) || (variant.barcode ?? "").toLowerCase().includes(search.toLowerCase()))))
      )
      // Wholesale: every product stays listed; the card shows the loose price the rule gives at the wholesale minimum (rule d, else e).
      .map((p) => {
        if (channel === "retail") return p;
        const src = priceSource(p, places);
        // At or above any wholesale minimum: the card shows the wholesale price where there is one, else the retail price.
        const at = (variantId?: string) => rulePrice({ product_id: p.id, variant_id: variantId ?? null, qty: 1e9 }, src, priceCtx("wholesale")) ?? p.price;
        return { ...p, price: at(), variants: p.variants?.map((v) => ({ ...v, price: at(v.id) })) };
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- priceCtx follows the active branch
    [products, category, search, channel, places, activeBranchId]
  );

  // ── prices: one rule (lib/pricing.ts) for every line, on every mode, unit and quantity change ───────────────────
  /** Every product the cart knows: the snapshot taken when each line was added, refreshed by the products on screen. */
  const sourcesFor = (lines: CartItem[]) => {
    const map = new Map<string, PriceSource>();
    for (const line of lines) if (line.product_id && line.source) map.set(line.product_id, line.source);
    for (const p of products) if (map.has(p.id)) map.set(p.id, priceSource(p, places));
    return map;
  };
  // A line sold with a manufacturing sale option keeps the option's price (the server sets the same).
  const reprice = (lines: CartItem[], mode: "retail" | "wholesale" = channel) =>
    priceLines(lines, sourcesFor(lines), priceCtx(mode)).map((line, index) => (lines[index].sale_option_id ? lines[index] : line));

  // ── sales channel ────────────────────────────────────────────────────────
  const switchChannel = async (next: "retail" | "wholesale") => {
    if (next === channel || saleInFlight.current) return;
    if (cart.length) {
      // Every line is priced again by the rule: a package stays a package (a Bundle of 30 kg is never priced as one kg).
      const repriced = reprice(cart, next).map((item) => ({ ...item, discount: 0 }));
      const manual = cart.filter((item) => item.manual_price != null);
      const before = linesTotal(cart, places);
      const after = linesTotal(repriced, places);
      if (manual.length || before !== after) {
        const typed = manual.length ? ` ${manual.map((item) => item.name).join(", ")} ${manual.length === 1 ? "keeps its price" : "keep their prices"} typed by hand.` : "";
        const ok = await askConfirm({ title: `Switch to ${next === "retail" ? "Retail" : "Wholesale"}?`,
          confirmLabel: manual.length ? "Switch and keep typed prices" : "Switch and reprice",
          message: `Every line is repriced at ${next} prices.${typed} Total ${currencySymbol} ${fmt(before)} → ${currencySymbol} ${fmt(after)}.` });
        if (!ok) return;
      }
      setCart(repriced);
      setCashGiven("");
    }
    setSaleError(null);
    setChannel(next);
  };

  // ── branch switch: once the new branch's products are loaded, the cart is repriced at its prices (old → new total confirmed;
  // "Keep the branch" switches back) ────────────────────────────────────────────────────────────────────────────────────────
  const pricedBranch = useRef<{ branch: string | null; staleData?: unknown }>({ branch: activeBranchId });
  useEffect(() => {
    const at = pricedBranch.current;
    if (at.branch === activeBranchId) return;
    if (at.staleData === undefined) at.staleData = productData ?? null;  // what was on screen when the branch changed
    if (isLoading || isPlaceholderData || !productData || productData === at.staleData) return;
    const previous = at.branch;
    pricedBranch.current = { branch: activeBranchId };
    if (!cart.length || saleInFlight.current) return;
    const repriced = reprice(cart);
    const before = linesTotal(cart, places);
    const after = linesTotal(repriced, places);
    if (before === after) return;  // same total here: lines are repriced as they change
    void askConfirm({ title: "Prices in this branch", confirmLabel: "Reprice the cart", cancelLabel: "Switch back",
      message: `This branch has its own prices. Total ${currencySymbol} ${fmt(before)} → ${currencySymbol} ${fmt(after)}.` }).then((ok) => {
      if (ok) {
        setCart(repriced);
        setCashGiven("");
      } else {
        pricedBranch.current = { branch: previous };
        setActiveBranchId(previous);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per branch change, when that branch's products have loaded
  }, [activeBranchId, productData, isLoading, isPlaceholderData]);

  // ── cart actions ─────────────────────────────────────────────────────────
  /** The rule's price for a loose product or variant and the quantity a new line starts at (the wholesale minimum, where its
   *  wholesale price applies). */
  const channelPrice = (p: Product, v?: Variant): { price: number; minQty: number; source: PriceOrigin } | null => {
    const src = priceSource(p, places);
    const min = channel === "wholesale" && (v ? (v.wholesale_price ?? p.wholesale_price) : p.wholesale_price) != null
      ? Math.max(1, Number((v ? (v.wholesale_min_qty ?? p.wholesale_min_qty) : p.wholesale_min_qty) ?? 1)) : 1;
    const got = quote({ product_id: p.id, variant_id: v?.id ?? null, qty: min }, src, priceCtx(channel));
    return got == null ? null : { price: got.price, minQty: min, source: got.source };
  };
  const notWholesale = (name: string) => setSaleError(`${name} has no wholesale price. Set one on the product, or switch to Retail.`);

  const addToCart = (p: Product) => {
    if (saleInFlight.current || p.stock <= 0 || p.has_variants) return;
    const priced = channelPrice(p);
    if (!priced) return notWholesale(p.name);
    setCart((prev) => {
      const existing = prev.find((i) => i.id === p.id);
      if (existing) return reprice(prev.map((i) => i.id === p.id ? { ...i, qty: Math.min(p.stock, i.qty + 1) } : i));
      return [...prev, { id: p.id, product_id: p.id, variant_id: null, name: p.name, price: priced.price, cost: p.cost, qty: Math.min(p.stock, priced.minQty), emoji: p.emoji, discount: 0, image_url: p.image_url, sku: p.sku, variant_attributes: null, details: [p.brand, p.unit].filter(Boolean).join(" · ") || null, source: priceSource(p, places), price_source: priced.source }];
    });
    setCashGiven("");
    setBumpId(p.id);
    window.setTimeout(() => setBumpId((c) => (c === p.id ? null : c)), 220);
  };

  const addVariantToCart = (p: Product, v: Variant) => {
    if (saleInFlight.current || v.stock <= 0) return;
    const priced = channelPrice(p, v);
    if (!priced) return notWholesale(p.name);
    const id = `${p.id}::${v.id}`;
    setCart((prev) => {
      const existing = prev.find((i) => i.id === id);
      if (existing) return reprice(prev.map((i) => i.id === id ? { ...i, qty: Math.min(v.stock, i.qty + 1) } : i));
      return [...prev, {
        id, product_id: p.id, variant_id: v.id, name: p.name, price: priced.price, cost: v.cost,
        qty: Math.min(v.stock, priced.minQty), emoji: p.emoji, discount: 0, image_url: p.image_url,
        sku: v.sku ?? p.sku, variant_attributes: v.attributes, details: [p.brand, p.unit].filter(Boolean).join(" · ") || null, source: priceSource(p, places),
        price_source: priced.source,
      }];
    });
    setCashGiven("");
    setBumpId(id);
    window.setTimeout(() => setBumpId((c) => (c === id ? null : c)), 220);
  };

  /** One package's price by the rule (its wholesale price at its minimum, else its retail price, else its base units at the
   *  base retail price) and the count a new line starts at. */
  const packagePrice = (productId: string, pack: SellPackage): { price: number; minQty: number; source: PriceOrigin | null } => {
    const raw = products.find((product) => product.id === productId);
    const minQty = channel === "wholesale" && pack.wholesale_price != null ? Math.max(1, Math.ceil(pack.wholesale_min_qty ?? 1)) : 1;
    const got = raw ? quote({ product_id: productId, packaging_id: pack.id, qty: minQty }, priceSource(raw, places), priceCtx(channel)) : null;
    return { price: got?.price ?? pack.retail_price ?? 0, minQty, source: got?.source ?? null };
  };
  const packageLine = (p: Product, pack: SellPackage, qty: number): CartItem => ({
    id: `${p.id}::pkg::${pack.id}`, product_id: p.id, variant_id: null, name: p.name, price: packagePrice(p.id, pack).price,
    price_source: packagePrice(p.id, pack).source,
    cost: (p.cost ?? 0) * pack.units_per_package, qty, emoji: p.emoji, discount: 0, image_url: p.image_url, sku: p.sku, variant_attributes: null,
    details: [p.brand, `${pack.name} of ${pack.units_per_package}${p.unit ? ` ${p.unit}` : ""}`].filter(Boolean).join(" · "),
    packaging_id: pack.id, unit_name: pack.name, units_per_package: pack.units_per_package, source: priceSource(p, places),
  });
  const addPackageToCart = (p: Product, pack: SellPackage) => {
    const fits = Math.floor(p.stock / pack.units_per_package);
    if (saleInFlight.current || fits <= 0) {
      if (fits <= 0) setSaleError(`Not enough ${p.name} in stock for one ${pack.name} (${pack.units_per_package} needed).`);
      return;
    }
    const line = packageLine(p, pack, Math.min(fits, packagePrice(p.id, pack).minQty));
    setCart((prev) => prev.some((i) => i.id === line.id)
      ? reprice(prev.map((i) => i.id === line.id ? { ...i, qty: Math.min(fits, i.qty + 1) } : i))
      : [...prev, line]);
    setCashGiven("");
    setBumpId(line.id);
    window.setTimeout(() => setBumpId((c) => (c === line.id ? null : c)), 220);
  };
  /** Switch a line between loose units and one of the product's packages, keeping the count (2 pieces → 2 cartons). */
  const changeUnit = (id: string, packId: string) => {
    if (saleInFlight.current) return;
    const line = cart.find((item) => item.id === id);
    const product = products.find((item) => item.id === line?.product_id);
    if (!line || !product) return;
    const pack = product.packages?.find((item) => item.id === packId);
    let next: CartItem;
    if (pack) {
      const fits = Math.floor(product.stock / pack.units_per_package);
      if (fits <= 0) return setSaleError(`Not enough ${product.name} in stock for one ${pack.name} (${pack.units_per_package} needed).`);
      next = packageLine(product, pack, Math.min(fits, Math.max(line.qty, packagePrice(product.id, pack).minQty)));
    } else {
      const priced = channelPrice(product);
      if (!priced) return notWholesale(product.name);
      next = { id: product.id, product_id: product.id, variant_id: null, name: product.name, price: priced.price, cost: product.cost,
        qty: Math.min(product.stock, Math.max(line.qty, priced.minQty)), emoji: product.emoji, discount: 0, image_url: product.image_url,
        sku: product.sku, variant_attributes: null, details: [product.brand, product.unit].filter(Boolean).join(" · ") || null, source: priceSource(product, places) };
    }
    setCart((prev) => {
      const without = prev.filter((item) => item.id !== id && item.id !== next.id);
      const at = prev.findIndex((item) => item.id === id);
      without.splice(Math.min(at, without.length), 0, next);
      return reprice(without);
    });
    setCashGiven(""); setApprovalId(undefined); setReview(null); setSaleError(null);
  };

  const updateQty = (id: string, delta: number) => {
    if (saleInFlight.current) return;
    const line = cart.find(item => item.id === id);
    const product = products.find(product => product.id === line?.product_id);
    const base = line?.variant_id ? product?.variants?.find(variant => variant.id === line.variant_id)?.stock : product?.stock;
    const stock = base != null && line?.units_per_package ? Math.floor(base / line.units_per_package) : base;
    // The quantity can cross a wholesale minimum: the line is priced again by the rule.
    setCart((prev) =>
      reprice(prev.map((i) => i.id === id ? { ...i, qty: Math.min(stock ?? Infinity, Math.max(0, i.qty + delta)) } : i).filter((i) => i.qty > 0))
    );
    setCashGiven("");
  };

  const updatePrice = (id: string, price: number) => {
    if (saleInFlight.current || !Number.isFinite(price) || price < 0) return;
    const item = cart.find(line => line.id === id);
    const product = products.find(product => product.id === item?.product_id);
    const unitCost = item?.variant_id ? product?.variants?.find(variant => variant.id === item.variant_id)?.cost : product?.cost;
    const cost = item?.sale_option_id ? item.cost : unitCost != null && item?.units_per_package ? unitCost * item.units_per_package : unitCost;
    if (price < (cost ?? item?.cost ?? 0)) {
      setSaleError("The price can't be lower than the product's cost.");
      return;
    }
    const typed = Math.round(price * 10 ** places) / 10 ** places;
    setCart(previous => previous.map(line => line.id === id ? {
      ...line, price: typed, manual_price: typed,
      discount: Math.min(line.discount, Math.round(price * line.qty * 100) / 100),
    } : line));
    setCashGiven("");
    setApprovalId(undefined);
    setReview(null);
    setSaleError(null);
  };

  const updateDiscount = (id: string, discount: number) => {
    setCart((prev) => prev.map((i) => i.id === id ? { ...i, discount: Math.max(0, discount) } : i));
    setCashGiven("");
  };

  const removeItem = (id: string) => {
    setCart((prev) => prev.filter((i) => i.id !== id));
    setCashGiven("");
  };

  // Returnable containers (a manufacturer's returnable SKUs): empties handed back now (they wait for inspection) and the deposit taken.
  const isMaker = useMyEntitlements().data?.features?.manufacturer === true;
  // Who is selling: Pesaa switches the picker on per business and sets who may pick (admin portal). The server answers for this
  // person (entitlements) and lists only the people they may credit; it checks the same rules on every sale.
  const canPickSeller = useMyEntitlements().data?.features?.pos_salesperson_picker === true;
  const team = useSalesTeam({ enabled: canPickSeller });
  const [salespersonId, setSalespersonId] = useState("");
  const skuProfiles = useSkuProfiles(1, 500, true, { enabled: isMaker });
  const returnableIds = new Set((skuProfiles.data?.items ?? []).filter((p) => p.is_returnable || p.container_model === "returnable").map((p) => p.product_id));
  // Sold as a refill too (manufacturers only): tapping the full product asks whether the customer brought their own container.
  // Each answer sells its own product (own price, recipe, stock and quality release), so stock, cost and postings are unchanged.
  const refillFor = useMemo(() => new Map((isMaker ? skuProfiles.data?.items ?? [] : []).filter((p) => p.is_active && p.refill_product_id).map((p) => [p.product_id, p])), [isMaker, skuProfiles.data]);
  const [refillChoice, setRefillChoice] = useState<{ full: Product; refillId: string; refillName: string; container: string } | null>(null);
  const refillQ = useProducts(1, 20, refillChoice?.refillName, true, { enabled: !!refillChoice }, undefined, undefined, undefined, true);
  const refillProduct = useMemo(() => {
    const found = refillChoice ? refillQ.data?.items.find((p) => p.id === refillChoice.refillId) : undefined;
    return found ? apiToProduct(found) : null;
  }, [refillChoice, refillQ.data]);
  const rw = useRefillWords();
  // Manufacturing sale options: one product sold as a Refill or with a New container, each at its own price (Manufacturing module only).
  // Refill / New container options: Manufacturing on and switched on by Pesaa for this business.
  const entitlementFeatures = useMyEntitlements().data?.features;
  const hasManufacturing = entitlementFeatures?.sale_options === true;
  // The owner may let refills and exchanges sell when a material shows short (Manufacturing › Settings): such sales are flagged.
  const allowShortRefills = entitlementFeatures?.mfg_refills_allow_short === true;
  const containerWord = useMfgTerms(hasManufacturing).lower("container");
  const tillOptions = useTillSaleOptions(hasManufacturing);
  const optionsFor = useMemo(() => new Map((tillOptions.data ?? []).map((t) => [t.product_id, t.options])), [tillOptions.data]);
  const [optionChoice, setOptionChoice] = useState<{ product: Product; options: TillSaleOption[] } | null>(null);
  /** How many of an option can be sold: its scarcest material ÷ what one unit takes. A Refill or an Exchange sells the contents only, so
   *  the full product's stock never limits it; a New container also needs the product. Infinity when nothing limits it. */
  const optionLimit = (p: Product, o: TillSaleOption) => {
    const materials = o.materials_available ?? Infinity;
    return Math.max(0, CONTENTS_KINDS.includes(o.kind) ? materials : Math.min(p.stock, materials));
  };
  /** Why an option can't be added (or, when short refills are allowed, the warning), in the till's language. */
  const optionShort = (p: Product, o: TillSaleOption, left: number) => {
    if (left > 0) return null;
    if (!CONTENTS_KINDS.includes(o.kind) && p.stock <= 0) return rw("outOfStock");
    if (CONTENTS_KINDS.includes(o.kind) && allowShortRefills) return rw("shortFlagged");
    return rw("noneLeft", { m: o.limiting_material ?? containerWord });
  };
  const optionBlocked = (o: TillSaleOption, left: number) => left <= 0 && !(CONTENTS_KINDS.includes(o.kind) && allowShortRefills);
  const tileOptions = (p: Product) => optionsFor.get(p.id)?.map((o) => {
    const left = optionLimit(p, o);
    return { id: o.id, name: o.name, kind: o.kind, price: o.price, available: Number.isFinite(left) ? left : null,
      blocked: optionBlocked(o, left), short: optionShort(p, o, left) };
  });
  const addOptionToCart = (p: Product, o: TillSaleOption) => {
    setOptionChoice(null);
    if (saleInFlight.current) return;
    const id = `${p.id}::opt::${o.id}`;
    const left = optionLimit(p, o);
    if (optionBlocked(o, left)) {
      setTileNotice(!CONTENTS_KINDS.includes(o.kind) && p.stock <= 0 ? rw("cantAddOut", { p: p.name })
        : rw("cantAddShort", { p: `${p.name} (${o.name})`, m: o.limiting_material ?? containerWord }));
      return;
    }
    const most = left > 0 ? left : Infinity;  // short but allowed: the server flags the sale
    setCart((prev) => prev.some((i) => i.id === id)
      ? prev.map((i) => i.id === id ? { ...i, qty: Math.min(most, i.qty + 1) } : i)
      : [...prev, { id, product_id: p.id, variant_id: null, name: `${p.name} · ${o.name}`, price: o.price, cost: o.cost, qty: 1, emoji: p.emoji, discount: 0, image_url: p.image_url,
        sku: p.sku, variant_attributes: null, details: [o.kind === "refill" ? rw("ownContainer", { c: containerWord }) : o.kind === "exchange" ? rw("emptyExchanged", { c: containerWord })
          : rw("newIncluded", { c: containerWord }), p.brand].filter(Boolean).join(" · "), source: priceSource(p, places), price_source: null,
        sale_option_id: o.id, sale_option_name: o.name }]);
    setCashGiven("");
    setBumpId(id);
    window.setTimeout(() => setBumpId((c) => (c === id ? null : c)), 220);
  };
  // A tile that can't be added says why, next to the catalogue (a sold-out tile used to do nothing when tapped).
  const [tileNotice, setTileNotice] = useState<string | null>(null);
  useEffect(() => {
    if (!tileNotice) return;
    const id = window.setTimeout(() => setTileNotice(null), 5000);
    return () => window.clearTimeout(id);
  }, [tileNotice]);
  const whyNot = (p: Product) => p.unavailable_reason ? rw("cantAddWhy", { p: p.name, r: p.unavailable_reason })
    : p.made_at_sale && p.limiting_material ? rw("cantAddShort", { p: p.name, m: p.limiting_material }) : rw("cantAddOut", { p: p.name });
  const pickProduct = (p: Product) => {
    // Sale options (Refill / New container of one product) come first where the business set them up.
    const opts = optionsFor.get(p.id);
    if (opts?.length && !saleInFlight.current && !p.has_variants) { setOptionChoice({ product: p, options: opts }); return; }
    const profile = refillFor.get(p.id);
    if (profile?.refill_product_id && !saleInFlight.current) {  // asks even when the new container is sold out: the refill may not be
      setRefillChoice({ full: p, refillId: profile.refill_product_id, refillName: profile.refill_product_name ?? "", container: profile.container_asset_type?.trim() || "container" });
      return;
    }
    if (!p.has_variants && (p.stock <= 0 || p.unavailable_reason)) return setTileNotice(whyNot(p));
    setTileNotice(null);
    addToCart(p);
  };
  const refillOptions = refillChoice ? [
    { key: "refill", product: refillProduct, title: rw("refill"), note: rw("ownContainer", { c: refillChoice.container }), loading: refillQ.isLoading },
    { key: "full", product: refillChoice.full as Product | null, title: rw("newContainer", { c: refillChoice.container }), note: rw("comesWith", { c: refillChoice.container }), loading: false },
  ].map((o) => {
    const p = o.product;
    const out = !p || p.stock <= 0 || !!p.unavailable_reason;
    const count = p ? (p.made_at_sale ? rw("available", { n: p.stock.toLocaleString() }) : rw("inStock", { n: p.stock.toLocaleString() })) : "";
    const status = o.loading ? rw("checking") : !p ? rw("refillMissing") : out ? whyNot(p)
      : p.made_at_sale && p.limiting_material && p.stock <= MADE_AT_SALE_LOW ? rw("short", { m: p.limiting_material, n: p.stock.toLocaleString() }) : count;
    const limit = p && !out && p.made_at_sale && p.limiting_material && p.stock > MADE_AT_SALE_LOW ? rw("limitedBy", { m: p.limiting_material }) : null;
    return { ...o, out, price: p ? channelPrice(p)?.price ?? null : null, status, limit };
  }) : [];
  const chooseRefill = (p: Product | null) => {
    if (p) addToCart(p);
    setRefillChoice(null);
  };
  // A refill's own tile stays hidden while its full product is on screen and in stock (the full product's tile asks which);
  // search and barcodes still find it.
  const hiddenRefills = new Set([...refillFor.values()].filter((p) => p.refill_product_id && products.some((x) => x.id === p.product_id && x.stock > 0)).map((p) => p.refill_product_id!));
  // The Refills tab: refills are most sales for a water business, so they are one tap away (the tile adds the refill directly).
  const refillTargets = new Set([...refillFor.values()].map((p) => p.refill_product_id!));
  const isRefill = (p: Product) => !!p.made_at_sale || refillTargets.has(p.id);
  const showRefillTab = isMaker && (refillTargets.size > 0 || products.some((p) => p.made_at_sale));
  const [empties, setEmpties] = useState("");
  const [deposit, setDeposit] = useState("");
  const hasReturnable = cart.some((i) => i.product_id && returnableIds.has(i.product_id));
  const clearCart = () => {
    checkoutReference.current = "";  // the next sale is another sale, also after one that could not be confirmed
    setCart([]);
    setEmpties(""); setDeposit("");
    setCouponCode(""); setManualValue(""); setDiscountReason(""); setApprovalId(undefined);
    setCustomerId(null);
    setInsuranceChoice(undefined);
    setSaleAt(null);
    setBackdateReason("");
    setSalespersonId("");
    setCustomerName("");
    setNotes("");
    setCashGiven("");
    setDueDate("");
    setSaleError(null);
  };

  const handleSearchKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== "Enter" || filtered.length === 0) return;
    const packMatch = filtered.find(product => product.packages?.some(pack => pack.barcode === search));
    const pack = packMatch?.packages?.find(item => item.barcode === search);
    const match = filtered.find(product => product.barcode === search || product.sku === search) ?? packMatch ?? filtered[0];
    const variant = match.variants?.find(variant => variant.sku === search || variant.barcode === search);
    if (pack && packMatch && match === packMatch) addPackageToCart(packMatch, pack);
    else if (variant) addVariantToCart(match, variant);
    else if (match.has_variants) toggleExpanded(match.id);
    else pickProduct(match);
    setSearch("");
  };

  const checkoutReference = useRef<string>("");
  // Discounts at the till only while the Discounts & Promotions module is on for the business (plan, Pesaa and the business's own
  // switch, as the sidebar). Off: no discount or coupon controls and prices are not sent for discount pricing.
  const discountsOn = entitlementFeatures ? entitlementFeatures.discounts === true : true;
  const discountSettingsQuery = useDiscountSettings();
  const discountSettings = discountsOn || !discountSettingsQuery.data ? discountSettingsQuery
    : { ...discountSettingsQuery, data: { ...discountSettingsQuery.data, enabled: false } };
  const [couponCode, setCouponCode] = useState("");
  const [manualValue, setManualValue] = useState("");
  const [manualKind, setManualKind] = useState<"percent" | "fixed">("percent");
  const [discountReason, setDiscountReason] = useState("");
  const [approvalId, setApprovalId] = useState<string>();
  const requestDiscountApproval = useRequestDiscountApproval();
  const manualAvailable = !!discountSettings.data?.enabled && !!discountSettings.data?.manual_pos && hasPermission("discounts:apply");
  /** A line as priced: a package line is its package price × packages (2 Cartons at 11,000), never a divided unit price.
   *  The server prices discounts the same way and turns packages into base units for stock. */
  const asSold = (i: CartItem) => ({ unit_price: i.price, quantity: i.qty, ...(i.units_per_package ? { units_per_package: i.units_per_package } : {}) });
  const pricingInput = {
    items: cart.map(i => ({ product_id: i.product_id ?? null, variant_id: i.variant_id ?? null, ...asSold(i), discount: manualAvailable ? i.discount : 0,
      ...(i.sale_option_id ? { sale_option_id: i.sale_option_id } : {}) })),
    customer_id: customerId, channel: "pos" as const, sale_mode: channel, manual_reason: discountReason || undefined, discount_approval_id: approvalId,
    coupon_codes: discountSettings.data?.enabled && discountSettings.data.coupons && couponCode.trim() ? [couponCode.trim()] : [],
    ...(manualAvailable && Number(manualValue) > 0 ? { manual_discount: { kind: manualKind, value: Number(manualValue), reason: discountReason } } : {}),
  };
  const pricingContext = `${activeBranchId ?? "main"}:${saleAt ?? "now"}`;
  const discountPricing = useDiscountPrice(pricingInput, !!discountSettings.data?.enabled && cart.length > 0, pricingContext);
  const cartPricingExpired = usePricingExpiry(discountPricing.data?.valid_until, discountPricing.refetch);
  const livePricing = discountSettings.data?.enabled && !cartPricingExpired ? discountPricing.data : undefined;
  const catalogInput = {
    products: products.flatMap<{ product_id: string; variant_id: string | null }>(product => product.has_variants ? (product.variants ?? []).map(variant => ({ product_id: product.id, variant_id: variant.id })) : [{ product_id: product.id, variant_id: null }]),
    customer_id: customerId,
    // Loose lines only: a package line's price is a package price, and taken as the product's unit price the card would show it.
    ...(cart.some(i => !i.packaging_id) ? { cart: { ...pricingInput, items: pricingInput.items.filter((_, index) => !cart[index].packaging_id) } } : {}),
  };
  const catalogPricing = useCatalogPrices(catalogInput, !!discountSettings.data?.enabled && catalogInput.products.length > 0, pricingContext);
  const catalogExpired = usePricingExpiry(catalogPricing.data?.valid_until, catalogPricing.refetch);
  const verifiedCatalog = discountSettings.data?.enabled && !catalogExpired && !catalogPricing.isError ? catalogPricing.data?.items ?? [] : [];
  const pricesByProduct = Object.fromEntries(verifiedCatalog.filter(price => !price.variant_id).map(price => [price.product_id, price]));
  const pricesByVariant = Object.fromEntries(verifiedCatalog.filter(price => price.variant_id).map(price => [price.variant_id!, price]));
  const confirmedPricing = useRef<string | undefined>(undefined);

  // VAT per line from the server's tax engine. With Discounts on, its preview already carries the VAT; otherwise the
  // till asks for the VAT alone. Either way the total shown is the total the checkout records.
  const vatMode = vat.data?.mode ?? "inclusive";
  const taxInput = { items: cart.map(i => ({ product_id: i.product_id ?? null, variant_id: i.variant_id ?? null, line_total: Math.round(i.price * i.qty * 100) / 100 })), discount: 0 };
  const taxPreview = useTaxPreview(taxInput, !discountSettings.data?.enabled && cart.length > 0 && vatEnabled);
  const vatLines = livePricing?.vat ?? (!discountSettings.data?.enabled ? taxPreview.data : undefined);
  // Discount settings that fail to load never lock the till: the server prices every sale itself, discounts included.
  const pricingBlocked = (vatEnabled && vatMode === "exclusive" && cart.length > 0 && !discountSettings.data?.enabled && (taxPreview.isFetching || !taxPreview.data)) || (discountSettings.isPending && !discountSettings.isError) || (discountSettings.data?.enabled && cart.length > 0 && (discountPricing.isFetching || discountPricing.isError || !livePricing || !!livePricing.blocked || !!livePricing.coupon_errors?.length || (livePricing.approval_required && livePricing.approval_status !== "approved")));

  // Wholesale may sell below cost (the business's choice); the cashier sees what it costs the business, without being stopped.
  const costWarning = (() => {
    if (channel !== "wholesale") return null;
    const losses = cart.flatMap((i) => {
      const size = i.units_per_package || 1;
      const perUnit = i.price / size;
      const cost = Number(i.cost ?? 0);
      if (!(cost > 0) || perUnit >= cost) return [];
      return [{ name: i.name, loss: (cost - perUnit) * i.qty * size }];
    });
    if (!losses.length) return null;
    const total = losses.reduce((sum, l) => sum + l.loss, 0);
    return `Below cost: ${losses.map((l) => l.name).join(", ")} ${losses.length === 1 ? "sells" : "sell"} under what ${losses.length === 1 ? "it costs" : "they cost"}. This sale loses ${currencySymbol} ${fmt(Math.round(total))}.`;
  })();

  // Why Complete Sale is unavailable, said to the cashier instead of a silently grey button.
  const pricingReason = !pricingBlocked || cart.length === 0 ? null
    // The server's own reason when it refused the price (e.g. below cost); the connection message only when it couldn't be reached.
    : discountSettings.data?.enabled && discountPricing.isError ? ((discountPricing.error as { detail?: string } | null)?.detail
      || "We couldn't confirm the price. Check your internet connection and tap Retry.")
    : livePricing?.blocked ? livePricing.blocked
    : livePricing?.coupon_errors?.length ? `This coupon can't be used: ${livePricing.coupon_errors.join("; ")}. Remove it to continue.`
    : livePricing?.approval_required && livePricing.approval_status !== "approved" ? "A manager needs to approve this discount before you can complete the sale."
    : vatEnabled && vatMode === "exclusive" && taxPreview.isError ? "We couldn't calculate VAT. Check your internet connection and tap Retry."
    : "Checking the price…";
  const retryPricing = () => { void discountSettings.refetch(); if (discountSettings.data?.enabled) void discountPricing.refetch(); else void taxPreview.refetch(); };

  // ── totals ───────────────────────────────────────────────────────────────
  const subtotal = livePricing ? Number(livePricing.subtotal) : cart.reduce((sum, item) => sum + Math.round(item.price * item.qty * 100), 0) / 100;
  const discount = livePricing ? Number(livePricing.total_discount) : manualAvailable ? cart.reduce((sum, item) => sum + item.discount, 0) : 0;
  const gross = subtotal - discount;
  // The server sends the VAT rate as a percentage (18), the sums below use a fraction (0.18).
  const vatRate = vatEnabled ? (vat.data?.rate ?? 0) / 100 : 0;
  const taxable = Math.round(gross / (1 + vatRate) * 100) / 100;
  const tax = livePricing ? Number(livePricing.tax) : vatLines ? Number(vatLines.tax) : Math.round((gross - taxable) * 100) / 100;
  const total = livePricing ? Number(livePricing.total) : vatLines ? Number(vatLines.gross) : gross;

  // ── insurance: the insurer's part is claimed from it later; the customer pays the rest now ─────────────
  const customerCards = useCustomerCards(customerId, insuranceOn);
  const cardsLoading = insuranceOn && !!customerId && insuranceChoice === undefined && customerCards.isLoading;
  const insuranceCardId = insuranceOn && customerId ? cardForSale(insuranceChoice, customerCards.data) : null;
  const withCard = insuranceOn && !!insuranceCardId && !!customerId && cart.length > 0;
  const insurancePreview = useInsurancePreview(withCard ? {
    card_id: insuranceCardId, customer_id: customerId, ...(saleAt ? { sold_at: fromBusinessInput(saleAt) } : {}),
    items: cart.map((i, index) => ({ product_id: i.product_id ?? null, variant_id: i.variant_id ?? null, product_name: i.name,
      line_total: Math.round((livePricing ? Number(livePricing.lines[index]?.net ?? 0) : i.price * i.qty - pricingInput.items[index].discount) * 100) / 100 })),
  } : null);
  const insurance = withCard && !insurancePreview.isFetching && !insurancePreview.isError ? insurancePreview.data : undefined;
  const insurerPays = insurance ? Number(insurance.insurer_amount) : 0;
  const customerTotal = Math.round((total - insurerPays) * 100) / 100;
  const insuranceBlocked = cardsLoading || (withCard && !insurance);
  const insuranceReason = !insuranceBlocked ? null : cardsLoading ? "Checking the customer's insurance…" : insurancePreview.isError ? "The insurer's share could not be calculated. Try again, or choose No insurance." : "Calculating the insurer's share…";
  const chooseCard = (id: string | null) => { setInsuranceChoice(id); setCashGiven(""); setSaleError(null); };
  const chooseCustomer = (id: string, name: string) => {
    // A card belongs to one customer: start from the new customer's own, and take the cash again as their part may differ.
    if ((id || null) !== customerId) { setInsuranceChoice(undefined); if (insuranceOn) { setCashGiven(""); setSaleError(null); } }
    setCustomerId(id || null); setCustomerName(name);
  };

  // ── hold / resume ────────────────────────────────────────────────────────
  const holdSale = () => {
    if (saleInFlight.current || cart.length === 0 || posPartsOff.has("pos.hold")) return;  // F8 too
    changeHeld((prev) => [
      { id: `H-${Date.now()}`, label: customerName.trim() || `Held at ${timeLabel()}`, time: timeLabel(), heldAt: Date.now(), channel, cart, customerName, customerId, insuranceCardId: insuranceChoice, notes, payment, cashGiven, dueDate, discountContext: { couponCode, manualValue, manualKind, discountReason, approvalId } },
      ...prev,
    ]);
    clearCart();
  };

  // A quotation from the cart: the customer gets the list and prices (PDF, WhatsApp, email) before anything is sold. The cart stays,
  // so the sale can still be charged now; later the quotation is accepted and converted in Sales → Quotations.
  const saveQuote = async () => {
    if (saleInFlight.current || cart.length === 0 || createQuotation.isPending) return;
    setSaleError(null);
    try {
      const created = await createQuotation.mutateAsync({
        customer_id: customerId,
        ...(canPickSeller && salespersonId ? { salesperson_id: salespersonId } : {}),
        notes: notes.trim() || null,
        items: cart.map((i, index) => ({ product_id: i.product_id ?? null, variant_id: i.variant_id ?? null, product_name: i.name, sku: i.sku ?? null,
          // Quotations have no package lines yet: a package is quoted as its base units at the package price spread over them.
          ...(i.units_per_package ? { unit_price: i.price / i.units_per_package, quantity: i.qty * i.units_per_package } : asSold(i)),
          discount: pricingInput.items[index].discount })),
      });
      // Show the saved quotation at once from the reply, instead of loading it again.
      queryClient.setQueryData(["sales", "quotations", created.data.id], created);
      setQuoteId(created.data.id);
    } catch (cause) {
      setSaleError(`The quotation wasn't saved. ${apiErrorMessage(cause, "Please try again.")}`);
    }
  };

  const resumeHeld = (id: string) => {
    if (saleInFlight.current) return;
    const held = (readHeld(heldStore) ?? heldOrders).find((h) => h.id === id);
    if (!held) { changeHeld((prev) => prev); return; }  // already resumed in another tab
    setCart(held.cart);
    setCouponCode(held.discountContext?.couponCode ?? "");
    setManualValue(held.discountContext?.manualValue ?? "");
    setManualKind(held.discountContext?.manualKind ?? "percent");
    setDiscountReason(held.discountContext?.discountReason ?? "");
    setApprovalId(held.discountContext?.approvalId);
    setCustomerId(held.customerId ?? null);
    setInsuranceChoice(held.insuranceCardId);
    setChannel(held.channel === "wholesale" && wholesaleOn ? "wholesale" : "retail");
    setPayment(held.payment ?? "cash");
    setCashGiven(held.cashGiven ?? "");
    setDueDate(held.dueDate ?? "");
    setCustomerName(held.customerName);
    setNotes(held.notes);
    changeHeld((prev) => prev.filter((h) => h.id !== id));
    setShowHeld(false);
  };

  const deleteHeld = (id: string) => !saleInFlight.current && changeHeld((prev) => prev.filter((h) => h.id !== id));

  // ── complete sale ────────────────────────────────────────────────────────
  // Simple full payments are charged straight away. Anything with a split, a debt or a past date is reviewed first.
  const requestCharge = (checkout: Checkout) => {
    if (saleInFlight.current || saving || cart.length === 0) return;
    if (pricingBlocked || insuranceBlocked) return;
    confirmedPricing.current = livePricing?.pricing_hash;
    if (checkout.kind !== "single" || checkout.outstanding > 0 || saleAt) setReview(checkout);
    else void completeSale(checkout);
  };

  const completeSale = async (checkout: Checkout) => {
    if (saleInFlight.current || saving || cart.length === 0) return;
    if (checkout.outstanding > 0 && !customerId) {
      setReview(null);
      setSaleError("Choose a customer for a partial payment or credit sale.");
      return;
    }
    if (checkout.outstanding > 0 && !checkout.dueDate) {
      setReview(null);
      setSaleError("Choose when the balance is due.");
      return;
    }
    saleInFlight.current = true;
    setSaving(true);
    setSaleError(null);
    try {
      // order-level discount is 0 — item discounts are already baked into each line_total
      if (pricingBlocked) throw new Error("Please wait while the price is confirmed.");
      if (insuranceBlocked) throw new Error("Please wait while the insurer's share is calculated.");
      if (discountSettings.data?.enabled && confirmedPricing.current !== livePricing?.pricing_hash) throw new Error("The price has changed. Check the new total and complete the sale again.");
      if (!checkoutReference.current) checkoutReference.current = crypto.randomUUID();
      saveDraft();  // with its reference, before it is sent
      const created = await createOrder.mutateAsync({
        status: "Completed",
        pricing_channel: "pos",
        sales_channel: channel,
        expected_pricing_hash: discountSettings.data?.enabled ? confirmedPricing.current : undefined,
        // What the cart shows for the lines; the server prices them again with the same rule and refuses a different total.
        expected_lines_total: linesTotal(cart, places),
        client_order_id: checkoutReference.current,
        ...(discountSettings.data?.enabled ? { coupon_codes: pricingInput.coupon_codes, manual_discount: pricingInput.manual_discount, manual_discount_reason: discountReason || undefined, discount_approval_id: approvalId } : {}),
        customer_id: customerId,
        // The insurer's share as shown: if a rule changed meanwhile the server refuses, so nobody is charged a different amount.
        ...(insurance ? { insurance_card_id: insuranceCardId, expected_insurance_amount: insurerPays } : {}),
        ...(canPickSeller && salespersonId ? { salesperson_id: salespersonId } : {}),
        ...(saleAt ? { ordered_at: fromBusinessInput(saleAt), ...(backdateReason.trim() ? { backdate_reason: backdateReason.trim() } : {}) } : {}),  // a time on the business's clock
        notes: `POS — ${checkout.kind === "split" ? "split" : checkout.kind === "credit" ? "credit" : payment}${customerName.trim() ? ` — ${customerName.trim()}` : ""}${notes.trim() ? ` | ${notes.trim()}` : ""}`,
        discount: 0,
        tax,
        ...(hasReturnable ? { empties_received: Number(empties) || 0, container_deposit: Number(deposit) || 0 } : {}),
        // One sale. A split sends one entry per payment; everything else uses the single-payment fields exactly as before.
        ...(checkout.kind === "split"
          ? { payments: checkout.payments.map((p) => ({ method: p.method, amount: p.amount, reference: p.reference ?? null })) }
          : checkout.kind === "credit"
            ? { payment_method: "cash", amount_paid: 0 }
            : { payment_method: checkout.payments[0]?.method ?? payment, amount_paid: checkout.paid, amount_tendered: checkout.payments[0]?.tendered ?? checkout.paid, change_due: checkout.change, payment_reference: checkout.payments[0]?.reference ?? null }),
        due_date: checkout.outstanding > 0 ? checkout.dueDate : null,
        items: cart.map((i, index) => ({
          product_id: i.product_id ?? null,
          variant_id: i.variant_id ?? null,
          product_name: i.name,
          sku: i.sku ?? null,
          variant_attributes: i.variant_attributes ?? null,
          ...asSold(i),
          ...(i.packaging_id ? { packaging_id: i.packaging_id, package_quantity: i.qty } : {}),
          ...(i.sale_option_id ? { sale_option_id: i.sale_option_id } : {}),
          manual_price: i.manual_price != null,
          discount: pricingInput.items[index].discount,
          line_total: i.price * i.qty - pricingInput.items[index].discount,
        })),
      });

      checkoutReference.current = "";
      setCouponCode(""); setManualValue(""); setApprovalId(undefined);
      // Credit over the customer's daily limit is held for the General Manager/CEO: nothing was sold or posted yet,
      // so no receipt — tell the cashier clearly and let them carry on.
      if (created.data.status === "Awaiting Approval") {
        clearCart();
        setSaleError(created.data.held_reason === "policy"
          ? `Sale ${created.data.order_number} is waiting for a manager's approval. Take payment once it is approved.`
          : `This customer has reached today's credit limit. Sale ${created.data.order_number} is waiting for a manager's approval.`);
        return;
      }

      const sale: SaleResult = { ...orderToSale(created.data), cashierName: user?.name, customerId: created.data.customer_id ?? null };
      setCartOpen(false);
      setCompletedSale(sale);
      saveSale(sale);
      setTodayCount((c) => c + 1);
      setTodayRevenue((r) => r + sale.total);
      clearCart();
    } catch (e: unknown) {
      // 409 "prices changed": the server's prices win. The cart takes them line by line so the cashier sees and charges the right total.
      const corrected = isApiError(e) && e.status === 409 ? (e.errors as { lines?: { unit_price: number }[] } | undefined)?.lines : undefined;
      if (corrected && corrected.length === cart.length) {
        setCart((prev) => prev.map((line, index) => ({ ...line, price: Number(corrected[index].unit_price) })));
        setCashGiven("");
        checkoutReference.current = "";
      }
      // The insurer's share changed (or the card can't be used any more): show the new amounts before charging again.
      if (withCard && isApiError(e) && (e.status === 409 || e.status === 422)) {
        setCashGiven("");
        checkoutReference.current = "";
        void queryClient.invalidateQueries({ queryKey: ["insurance"] });
      }
      setSaleError(
        (e as { detail?: string })?.detail ??
          "The sale wasn't saved. Check your internet connection and try again."
      );
    } finally {
      saleInFlight.current = false;
      setSaving(false);
    }
  };

  const startNewSale = () => {
    clearCart();
    setCartOpen(false);
    setCompletedSale(null);
    setPayment("cash");
  };

  // ── the sale in progress survives a refresh ──────────────────────────────
  const draftStore = draftKey(user?.tenantId, user?.id);
  const [draft, setDraft] = useState<{ store: string | null; found: SaleDraft | null }>({ store: null, found: null });
  if (draft.store !== draftStore) {  // once, when the person is known; later the sale on screen is the one that counts
    const d = readDraft(draftStore, activeBranchId);
    setDraft({ store: draftStore, found: d });
    if (d) {
      const rules = d.discountContext;
      setCart(d.cart); setChannel(d.channel ?? "retail"); setCustomerId(d.customerId ?? null); setCustomerName(d.customerName); setInsuranceChoice(d.insuranceCardId);
      setNotes(d.notes); setPayment(d.payment ?? "cash"); setDueDate(d.dueDate ?? ""); setSaleAt(d.saleAt); setBackdateReason(d.backdateReason); setSalespersonId(d.salespersonId);
      setEmpties(d.empties); setDeposit(d.deposit);
      setCouponCode(rules?.couponCode ?? ""); setManualValue(rules?.manualValue ?? ""); setManualKind(rules?.manualKind ?? "percent");
      setDiscountReason(rules?.discountReason ?? ""); setApprovalId(rules?.approvalId);
    }
  }
  useEffect(() => { if (draft.found) checkoutReference.current = draft.found.reference; }, [draft.found]);
  const saveDraft = () => writeDraft(draftStore, { savedAt: Date.now(), branchId: activeBranchId, cart, channel, customerId, customerName, insuranceCardId: insuranceChoice, notes, payment, dueDate,
    saleAt, backdateReason, salespersonId, empties, deposit, reference: checkoutReference.current, discountContext: { couponCode, manualValue, manualKind, discountReason, approvalId } } satisfies SaleDraft);
  useEffect(() => {
    if (draftStore && draft.store === draftStore) saveDraft();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- whenever something of the sale changes
  }, [draftStore, draft.store, activeBranchId, cart, channel, customerId, customerName, insuranceChoice, notes, payment, dueDate, saleAt, backdateReason, salespersonId, empties, deposit, couponCode, manualValue, manualKind, discountReason, approvalId]);

  useEffect(() => { holdRef.current = holdSale; });  // F8 always holds the sale as it is now
  // Retail / Wholesale lives in the top bar; in Wholesale the cart keeps a tinted line saying so, so the mode is never missed.
  const channelSwitch = !wholesaleOn ? null : (
    <div className="flex items-center gap-2 px-1">
      <span className="hidden pl-1 text-[11px] font-bold uppercase tracking-wide text-muted sm:inline">Sale type</span>
      <div role="radiogroup" aria-label="Sale type" className="flex rounded-lg bg-card p-0.5">
        {(["retail", "wholesale"] as const).map((c) => {
          const Icon = c === "retail" ? ShoppingBag : Boxes;
          return (
            <button key={c} type="button" role="radio" aria-checked={channel === c} onClick={() => void switchChannel(c)}
              className={`flex min-h-9 items-center gap-1.5 rounded-md px-3.5 text-sm font-bold transition-colors ${channel === c ? "bg-accent text-white shadow" : "text-muted hover:text-foreground"}`}>
              <Icon size={15} aria-hidden />{c === "retail" ? "Retail" : "Wholesale"}</button>
          );
        })}
      </div>
    </div>
  );
  const channelBar = wholesaleOn && channel === "wholesale" ? (
    <p className="shrink-0 border-b border-accent/30 bg-accent/10 px-3 py-1.5 text-[11px] font-semibold text-accent">Wholesale sale · below a minimum, retail applies</p>
  ) : null;
  // Branch prices: someone who works in several branches can sell for another one here; the cart is repriced with a confirm.
  const sellBranches = myBranches.data?.items ?? [];
  // The branch switch is for a business with more than one branch, and only for those who work in every branch (Owner, Admin,
  // Operations Manager); everyone else sees the branch they sell in, as a label.
  const seesAllBranches = useMyEntitlements().data?.features?.all_branches === true;
  // The branch the till sells for: the one chosen, else the person's own, else the business's main branch.
  const branchName = sellBranches.find((b) => b.id === activeBranchId)?.name ?? user?.branchName
    ?? (sellBranches.find((b) => (b as { is_main?: boolean }).is_main) ?? sellBranches[0])?.name ?? null;
  const branchSwitch = seesAllBranches && sellBranches.length > 1 ? (
    <label className="flex items-center gap-2 px-1">
      <Store size={16} aria-hidden className={`shrink-0 ${activeBranchId ? "text-muted" : "text-(--warning)"}`} />
      <span className={`hidden shrink-0 text-[11px] font-bold uppercase tracking-wide sm:inline ${activeBranchId ? "text-muted" : "text-(--warning)"}`}>Branch</span>
      <Select id="pos-branch" aria-label="Branch you are selling in" value={activeBranchId ?? ""} className="h-9 w-44 text-sm font-semibold"
        onChange={(e) => setActiveBranchId(e.target.value || null)}>
        {!activeBranchId && <option value="">Choose a branch</option>}
        {sellBranches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
      </Select>
    </label>
  ) : branchName ? (
    <span className="flex min-h-11 items-center gap-2 px-1 text-sm font-semibold text-foreground">
      <Store size={16} aria-hidden className="text-muted" />{branchName}
    </span>
  ) : null;
  const containerBar = hasReturnable && (
    <div className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-2">
      <label className="flex flex-1 items-center gap-2 text-xs font-semibold text-muted">Empties back
        <input type="number" min={0} inputMode="numeric" value={empties} onChange={(e) => setEmpties(e.target.value)}
          className="h-8 w-16 rounded-md border border-border bg-card px-2 text-sm text-foreground" aria-label="Empty containers received" /></label>
      <label className="flex flex-1 items-center gap-2 text-xs font-semibold text-muted">Deposit
        <input type="number" min={0} inputMode="decimal" value={deposit} onChange={(e) => setDeposit(e.target.value)}
          className="h-8 w-24 rounded-md border border-border bg-card px-2 text-sm text-foreground" aria-label="Container deposit taken" /></label>
    </div>
  );
  // Pharmacies: the batch to take from the shelf for each line.
  const tillLots = useTillLots(cart.flatMap((i) => i.product_id ?? []), batchExpiryOn).data;
  const cartBatches = batchExpiryOn && tillLots ? batchesForCart(cart, tillLots) : undefined;
  const cartPanel = (
            <div className="flex h-full min-h-0 flex-col">{channelBar}{containerBar}<div className="min-h-0 flex-1">
            <CartPanel
              cart={cart.map(item => {
                if (item.sale_option_id) return item;  // a sale option: its own cost (product + its packaging), sold by the unit
                const product = products.find(product => product.id === item.product_id);
                const unitCost = item.variant_id ? product?.variants?.find(variant => variant.id === item.variant_id)?.cost : product?.cost;
                const cost = unitCost != null && item.units_per_package ? unitCost * item.units_per_package : unitCost;
                const unitOptions = !item.variant_id && product?.packages?.length
                  ? [{ id: "", label: product.unit || "Unit" }, ...product.packages.map(pack => ({ id: pack.id, label: `${pack.name} (${pack.units_per_package})` }))]
                  : undefined;
                return { ...item, cost: cost ?? item.cost, unitOptions };
              })}
              linePricing={livePricing?.lines}
              lineVat={vatLines?.lines}
              customers={customers}
              customerId={customerId}
              customerName={customerName}
              notes={notes}
              currencySymbol={currencySymbol}
              fmt={fmt}
              onCustomerChange={chooseCustomer} onInsuranceCard={chooseCard} saleTotal={total}
              batches={cartBatches}
              saleAt={saleAt}
              onSaleAtChange={setSaleAt}
              team={canPickSeller ? team.data ?? [] : []}
              salespersonId={salespersonId}
              onSalespersonChange={canPickSeller ? setSalespersonId : undefined}
              onNotesChange={setNotes}
              onUpdateQty={updateQty}
              onUpdateDiscount={updateDiscount}
              onUpdatePrice={updatePrice}
              onChangeUnit={changeUnit}
              priceEditingDisabled={saving}
              onRemoveItem={removeItem}
              onClear={clearCart}
              onHold={holdSale}
              onQuote={hasPermission("orders:create") ? () => void saveQuote() : undefined}
              quoting={createQuotation.isPending}
            /></div></div>
  );
  const paymentPanel = (<>
              {discountsOn && discountSettings.data && <PosDiscounts settings={discountSettings.data} canApply={hasPermission("discounts:apply")} cart={cart} pricing={livePricing}
                error={discountPricing.error?.message} coupon={pricingInput.coupon_codes[0] ?? ""} onCoupon={code => { setCouponCode(code); setApprovalId(undefined); setCashGiven(""); }}
                onManual={(request: ManualRequest) => {
                  setDiscountReason(request.reason); setApprovalId(undefined); setCashGiven("");
                  setCart(items => items.map(item => ({ ...item, discount: request.scope === item.id ? (request.kind === "percent" ? Math.round(item.price * item.qty * request.value) / 100 : request.value) : 0 })));
                  setManualKind(request.kind); setManualValue(request.scope === "sale" ? String(request.value) : "");
                }}
                onRemoveManual={() => { setManualValue(""); setCart(items => items.map(item => ({ ...item, discount: 0 }))); setApprovalId(undefined); setCashGiven(""); }}
                money={amount => `${currencySymbol} ${fmt(amount)}`} approvalId={approvalId} onApprovalId={setApprovalId} requesting={requestDiscountApproval.isPending}
                onRequestApproval={() => requestDiscountApproval.mutate({ ...pricingInput, reason: discountReason }, { onSuccess: result => setSaleError(`Approval requested. When the manager approves it, enter this approval code: ${result.data.id}`), onError: error => setSaleError(error.message) })} />}
              {insuranceOn && <SaleInsurance key={customerId ?? "walk-in"} customerId={customerId} customerName={customerName} value={insuranceCardId} undecided={insuranceChoice === undefined} onChange={chooseCard} preview={insurance}
                checking={insurancePreview.isFetching} error={insurancePreview.isError ? insurancePreview.error : undefined} onRetry={() => void insurancePreview.refetch()} onNeedCustomer={() => document.getElementById("pos-customer")?.click()} disabled={saving} />}
              <PaymentPanel
                payment={payment}
                cashGiven={cashGiven}
                subtotal={subtotal}
                discount={discount}
                discountBreakdown={livePricing ? { product: Number(livePricing.product_discount_total), order: Number(livePricing.order_discount_total), coupon: Number(livePricing.coupon_discount_total) } : undefined}
                tax={tax}
                total={customerTotal}
                insured={!!insurance}
                cartCount={cart.length}
                hasCustomer={!!customerId}
                customerName={customerName}
                customerId={customerId}
                customers={customers}
                onCustomerChange={chooseCustomer}
                dueDate={dueDate}
                currencySymbol={currencySymbol}
                fmt={fmt}
                saving={saving}
                pricingPending={(discountSettings.isPending && !discountSettings.isError) || (discountSettings.data?.enabled && discountPricing.isFetching && cart.length > 0)}
                checkoutBlocked={!!pricingBlocked || insuranceBlocked}
                blockedReason={pricingReason ?? insuranceReason}
                onRetryPricing={pricingBlocked ? retryPricing : () => void insurancePreview.refetch()}
                approvalPending={!!livePricing?.approval_required && livePricing.approval_status !== "approved"}
                saleError={saleError}
                costWarning={costWarning}
                onPaymentChange={(m) => { setPayment(m); setCashGiven(""); }}
                onCashChange={setCashGiven}
                onDueDateChange={setDueDate}
                onCharge={requestCharge}
                notes={notes}
                onNotesChange={setNotes}
                vatEnabled={vatEnabled}
                vatRate={vatRate}
                vatMode={vatMode}
                vatBreakdown={vatLines?.breakdown}
              />
  </>);
  // Narrow screens and the cart drawer: the cart on top, the checkout under it.
  const checkoutPanel = (
    <fieldset disabled={saving} className="flex h-full min-h-0 min-w-0 flex-1 flex-col [min-inline-size:0]">
          {/* Cart items: take all the space the header and the checkout footer leave, never less than a usable floor, scrolling on their own */}
          <div className="min-h-[15rem] flex-1 overflow-hidden">{cartPanel}</div>
          {/* Checkout footer: natural height; on a short screen it scrolls itself instead of crushing the cart */}
          <div className="max-h-[58%] shrink-0 overflow-y-auto overscroll-contain border-t border-border bg-card p-3 shadow-[0_-6px_12px_-8px_rgba(0,0,0,0.12)] pb-[max(0.75rem,env(safe-area-inset-bottom))]">{paymentPanel}</div>
    </fieldset>
  );

  // ── render ───────────────────────────────────────────────────────────────
  return (
    <div className="h-dvh min-w-0 flex flex-col overflow-hidden bg-background">
      {/* Review before confirming anything other than a simple full payment */}
      {review && (
        <ConfirmSaleDialog checkout={review} cart={cart.map((item, index) => ({ ...item, discount: Number(livePricing?.lines[index]?.discount ?? pricingInput.items[index].discount) }))} total={total} insurer={insurerPays} customerName={customerName} saleAt={saleAt} reasonRequired={backdating.reasonRequired} reason={backdateReason} onReason={setBackdateReason} currencySymbol={currencySymbol} fmt={fmt} saving={saving || !!pricingBlocked}
          onCancel={() => setReview(null)} onConfirm={() => { const c = review; setReview(null); void completeSale(c); }} />
      )}
      {quoteId && <QuotationDetails id={quoteId} onClose={() => setQuoteId(null)} />}
      {/* Receipt modal */}
      <Drawer open={!!completedSale} onClose={startNewSale} side="center" size="md">
        {completedSale && (
          <Receipt sale={completedSale} currencySymbol={currencySymbol} fmt={fmt} onNewSale={startNewSale} vatEnabled={vatEnabled} tenant={tenant} />
        )}
      </Drawer>

      <Drawer open={!!refillChoice} onClose={() => setRefillChoice(null)} side="center" size="sm" title={refillChoice?.full.name}
        description={refillChoice ? rw("question", { c: refillChoice.container }) : undefined}>
        {refillChoice && <div className="grid gap-3 p-5 sm:grid-cols-2">
          {refillOptions.map((o) => (
            <Button key={o.key} type="button" variant={o.key === "refill" ? "primary" : "secondary"} disabled={o.out || o.loading} autoFocus={o.key === "refill"}
              className="h-auto min-h-28 w-full flex-col items-start justify-start gap-1 whitespace-normal px-4 py-3 text-left sm:h-auto sm:px-4"
              onClick={() => chooseRefill(o.product)}>
              <span className="text-base font-bold">{o.title}</span>
              <span className="text-xs font-normal opacity-80">{o.note}</span>
              <span className="text-lg sm:text-xl font-extrabold tracking-tight tabular-nums">{o.loading ? "…" : o.price != null ? fmt(o.price) : "—"}</span>
              <span className="text-xs font-normal opacity-80">{o.status}</span>
              {o.limit && <span className="text-[11px] font-normal opacity-70">{o.limit}</span>}
            </Button>
          ))}
        </div>}
      </Drawer>

      <Drawer open={!!optionChoice} onClose={() => setOptionChoice(null)} side="center" size="sm" title={optionChoice?.product.name}
        description="How is it sold this time?">
        {optionChoice && <div className="grid gap-3 p-5 sm:grid-cols-2">
          {optionChoice.options.map((o, index) => {
            const most = optionLimit(optionChoice.product, o);
            const why = optionShort(optionChoice.product, o, most);
            return (
              <Button key={o.id} type="button" variant={index === 0 ? "primary" : "secondary"} disabled={optionBlocked(o, most)} autoFocus={index === 0}
                className="h-auto min-h-28 w-full flex-col items-start justify-start gap-1 whitespace-normal px-4 py-3 text-left sm:h-auto sm:px-4"
                onClick={() => addOptionToCart(optionChoice.product, o)}>
                <span className="text-base font-bold">{o.name}</span>
                <span className="text-xs font-normal opacity-80">{o.kind === "refill" ? rw("ownContainer", { c: containerWord })
                  : o.kind === "exchange" ? rw("emptyExchanged", { c: containerWord }) : rw("newIncluded", { c: containerWord })}</span>
                <span className="text-lg sm:text-xl font-extrabold tracking-tight tabular-nums">{fmt(o.price)}</span>
                <span className="text-xs font-normal opacity-80">{why ?? (Number.isFinite(most) ? rw("canBeSold", { n: most.toLocaleString() }) : "")}</span>
              </Button>);
          })}
        </div>}
      </Drawer>

      <Drawer open={cartOpen} onClose={() => setCartOpen(false)} side="right" size="md" title="Cart & checkout">
        <div className="flex h-[calc(100dvh-4rem)] min-h-0 flex-col">{cartOpen && checkoutPanel}</div>
      </Drawer>
      {/* Header */}
      <POSHeader
        heldCount={heldOrders.length}
        heldOrders={heldOrders}
        showHeld={showHeld}
        todayCount={todayCount}
        todayRevenue={todayRevenue}
        locale={locale}
        locales={locales}
        currencySymbol={currencySymbol}
        fmt={fmt}
        theme={theme}
        onToggleHeld={() => setShowHeld((v) => !v)}
        onResumeHeld={resumeHeld}
        onDeleteHeld={deleteHeld}
        onToggleLang={() => setShowLang((v) => !v)}
        showLang={showLang}
        onSetLocale={(c) => setLocale(c)}
        onToggleTheme={() => setTheme(theme === "dark" ? "light" : "dark")}
        controls={channelSwitch || branchSwitch ? <>{channelSwitch}{branchSwitch}</> : undefined}
      />

      {/* Body */}
      <div className="flex-1 min-w-0 flex overflow-hidden min-h-0">

        {/* ── Left: catalog ── */}
        <div className="min-w-0 flex-1 flex flex-col overflow-hidden min-h-0">

          {/* Status bar */}
          <div className="flex items-center gap-2 px-4 pt-3 flex-shrink-0">
            {loading ? null : error ? (
              <span className="flex items-center gap-2 text-[11px] text-red-500">
                {error}
                <button onClick={() => refetch()} className="flex items-center gap-1 underline">
                  <RefreshCw size={11} /> Retry
                </button>
              </span>
            ) : (
              <span className="flex items-center gap-1.5 text-[11px] text-emerald-600 font-medium">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                {products.length} products loaded
                <button onClick={() => refetch()} className="ml-1 text-muted hover:text-foreground">
                  <RefreshCw size={11} />
                </button>
              </span>
            )}
          </div>

          {/* Search */}
          <div className="px-4 pt-2 flex-shrink-0">
            <div className="flex items-center gap-2 bg-card border border-border rounded-xl px-3 py-2.5 focus-within:border-accent focus-within:ring-1 focus-within:ring-accent transition-colors">
              <Search size={14} className="text-muted flex-shrink-0" />
              <input
                aria-label="Search products by name, SKU or barcode"
                ref={searchRef}
                value={search}
                onChange={(e) => { setSearch(e.target.value); setCatalogPage(1); }}
                onKeyDown={handleSearchKeyDown}
                placeholder="Search products or scan a barcode"
                className="min-w-0 flex-1 text-[13px] outline-none! bg-transparent text-foreground placeholder:text-muted"
              />
              <kbd className="hidden shrink-0 rounded border border-border px-1.5 font-mono text-[10px] text-muted xl:inline">F2</kbd>
              {search && (
                <button onClick={() => setSearch("")} className="text-muted hover:text-foreground transition-colors">
                  <X size={13} />
                </button>
              )}
            </div>
          </div>

          {/* Category tabs */}
          <div onWheel={(e) => { if (!e.deltaX) e.currentTarget.scrollLeft += e.deltaY; }} className="no-scrollbar flex gap-1.5 overflow-x-auto px-4 pt-2 flex-shrink-0">
            {(showRefillTab ? [categories[0], REFILL_TAB, ...categories.slice(1)] : categories).map((c) => (
              <button
                key={c}
                aria-pressed={category === c}
                onClick={() => { setCategory(c); setCatalogPage(1); }}
                className={`px-3 py-1.5 text-[12px] font-semibold whitespace-nowrap rounded-lg transition-all flex-shrink-0 ${
                  category === c
                    ? "bg-accent text-white"
                    : "bg-card border border-border text-foreground/60 hover:text-foreground hover:border-accent/40"
                }`}
              >
                {c === REFILL_TAB ? rw("refills") : c}
              </button>
            ))}
          </div>


          {tileNotice && <p role="status" className="mx-4 mt-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-300">{tileNotice}</p>}
          {catalogPricing.isError && <p role="status" className="px-4 py-2 text-xs text-muted">Offers couldn&apos;t load right now. Regular prices are shown, and the final price is confirmed at checkout.</p>}
          <div className="flex items-center justify-between gap-2 px-4 py-2"><Button size="sm" variant="secondary" disabled={catalogPage <= 1} onClick={() => { setCatalogPage(page => page - 1); setCategory("All"); }}>Previous</Button><span className="text-xs text-muted">Page {catalogPage} of {Math.max(1, Math.ceil((productData?.total ?? 0) / 40))}</span><Button size="sm" variant="secondary" disabled={catalogPage * 40 >= (productData?.total ?? 0)} onClick={() => { setCatalogPage(page => page + 1); setCategory("All"); }}>Next</Button></div>
          {/* Product grid. Offers reload on every cart change: their loader floats over the grid and never moves the cards, so a
              second quick tap lands on the product the cashier aimed at. */}
          <div className="relative flex-1 overflow-y-auto px-4 pt-3 pb-4 min-h-0">
            {discountSettings.data?.enabled && catalogPricing.isPending && products.length > 0 && !loading && (
              <span role="status" className="pointer-events-none absolute right-4 top-1 z-10 rounded-md bg-card/90 px-2 py-0.5 text-[11px] text-muted shadow-sm">Checking offers…</span>)}
            {loading ? (
              <PageLoader variant="compact" />
            ) : filtered.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-full text-muted gap-2 py-16">
                <Search size={28} strokeWidth={1.5} />
                <p className="text-[13px]">
                  {search ? `No results for "${search}"` : "No products in this category"}
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-3 xl:grid-cols-4 gap-2.5">
                {filtered.filter((p) => category === REFILL_TAB ? isRefill(p) : (search || !hiddenRefills.has(p.id))).map((p) => {
                  const inCartQty = cart.filter(item => (item.product_id ?? item.id) === p.id).reduce((sum, item) => sum + item.qty, 0);
                  return (
                    <ProductCard
                      key={p.id}
                      product={p}
                      // Offers are worked out on retail prices: in Wholesale the card shows the rule's wholesale price alone.
                      pricing={channel === "retail" ? pricesByProduct[p.id] : undefined}
                      variantPricing={channel === "retail" ? pricesByVariant : undefined}
                      inCartQty={inCartQty}
                      bumping={bumpId === p.id}
                      expanded={expanded.has(p.id)}
                      currencySymbol={currencySymbol}
                      fmt={fmt}
                      onAdd={pickProduct}
                      onAddVariant={addVariantToCart}
                      onToggle={toggleExpanded}
                      saleOptions={tileOptions(p)}
                      onAddOption={(product, id) => { const o = optionsFor.get(product.id)?.find((x) => x.id === id); if (o) addOptionToCart(product, o); }}
                    />
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {!cartOpen && (wide
          ? <fieldset disabled={saving} className="flex min-h-0 min-w-0 shrink-0 [min-inline-size:0]">
              {/* Current sale: its own full-height column */}
              <section aria-label="Current sale" className="flex w-[clamp(300px,24vw,380px)] min-w-0 flex-col overflow-hidden border-l border-border bg-card">{cartPanel}</section>
              {/* Payment: its own column; Complete sale stays pinned at the bottom */}
              <section aria-label="Payment" className="flex w-[clamp(320px,24vw,380px)] min-w-0 flex-col overflow-y-auto overscroll-contain border-l border-border bg-card p-3">{paymentPanel}</section>
            </fieldset>
          : <aside className="hidden min-w-0 w-[clamp(320px,27vw,400px)] shrink-0 flex-col overflow-hidden border-l border-border bg-card lg:flex">{checkoutPanel}</aside>)}

      </div>
      {/* Phone: who the sale is for and when it happened stay in view here; tap to change them in the cart. */}
      <div className="flex shrink-0 items-center gap-2 px-3 pt-2 lg:hidden">
        <button type="button" onClick={() => setCartOpen(true)} aria-label="Customer: change or add" className="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-xl border border-border bg-surface px-3 text-left text-[13px]">
          <UserRound size={14} className={customerName ? "shrink-0 text-accent" : "shrink-0 text-muted"} aria-hidden />
          <span className="min-w-0 flex-1 truncate font-medium">{customerName || "Walk-in customer"}</span>
          <span className="flex shrink-0 items-center gap-1 text-[12px] font-semibold text-accent">{customerName ? "Change" : <><UserPlus size={13} aria-hidden />Add</>}</span>
        </button>
        {backdating.allowed && !posPartsOff.has("pos.backdate") && <button type="button" onClick={() => setCartOpen(true)} aria-label="Sale date: change" className={`flex h-9 shrink-0 items-center gap-1.5 rounded-xl border px-3 text-[13px] font-medium ${saleAt ? "border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300" : "border-border bg-surface"}`}>
          <CalendarClock size={14} aria-hidden /><span className="max-w-[7.5rem] truncate">{saleAt ? saleAtLabel(saleAt) : "Now"}</span>
        </button>}
      </div>
      <button onClick={() => setCartOpen(true)} className="m-3 flex min-h-11 shrink-0 items-center justify-between rounded-lg bg-accent px-4 font-semibold text-white lg:hidden">
        <span>Cart · {cart.reduce((sum, item) => sum + item.qty, 0)} items</span><span>{currencySymbol} {fmt(total)}</span>
      </button>
    </div>
  );
}
