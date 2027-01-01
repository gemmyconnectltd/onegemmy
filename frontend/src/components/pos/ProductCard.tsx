"use client";
import { useState } from "react";
import { AlertTriangle, ArrowLeftRight, ChevronDown, Droplets, PackagePlus, Plus } from "lucide-react";
import { resolveUploadUrl } from "@/lib/api/client";

import type { CatalogProductPrice } from "@/lib/api/discounts";
import { ProductDiscountBadge } from "./ProductDiscountBadge";

import { LOW_STOCK_THRESHOLD } from "./constants";
import { MADE_AT_SALE_LOW, useRefillWords } from "@/lib/pos/refillWords";
import { IconBadge, getProductIcon, productAccent } from "./icons";
import type { Product, Variant } from "./types";

interface ProductCardProps {
  product: Product;
  pricing?: CatalogProductPrice;
  variantPricing?: Record<string, CatalogProductPrice>;
  inCartQty: number;
  bumping: boolean;
  expanded: boolean;
  currencySymbol: string;
  fmt: (v: number) => string;
  onAdd: (p: Product) => void;
  onAddVariant: (p: Product, v: Variant) => void;
  onToggle: (id: string) => void;
  layout?: "vertical" | "horizontal";
  /** Manufacturers only: the ways this product is sold (Refill / New container), each added with one tap at its own price. */
  saleOptions?: TileOption[];
  onAddOption?: (p: Product, optionId: string) => void;
}

/** `available`: how many can be sold (the scarcest material ÷ what one unit takes; a New container also its stock); null when nothing limits it.
 *  `blocked`: it can't be added now, `short` says why (or, when the business allows short refills, warns). */
export type TileOption = { id: string; name: string; kind: "refill" | "exchange" | "new_container"; price: number; available: number | null;
  blocked: boolean; short: string | null };

/** One tap per way of selling: Refill (the customer's container), Exchange (their empty for a full one) or New, with its price and what is left. */
function OptionButtons({ product, options, onAdd, currencySymbol, fmt, compact }: { product: Product; options: TileOption[]; onAdd: (p: Product, id: string) => void;
  currencySymbol: string; fmt: (v: number) => string; compact?: boolean }) {
  const rw = useRefillWords();
  return (
    <div className={`grid min-w-0 gap-1.5 ${compact ? "grid-cols-2" : "grid-cols-1"}`} role="group" aria-label={`How ${product.name} is sold`}>
      {options.map((o) => {
        const Icon = o.kind === "refill" ? Droplets : o.kind === "exchange" ? ArrowLeftRight : PackagePlus;
        const contents = o.kind !== "new_container";
        const out = o.blocked;
        return (
          <button key={o.id} type="button" disabled={out} onClick={() => onAdd(product, o.id)}
            aria-label={`${o.name}, ${currencySymbol} ${fmt(o.price)}${out ? `, ${o.short ?? "none left"}` : ""}`}
            className={`flex w-full min-w-0 flex-col gap-0.5 rounded-lg border px-2 py-1.5 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent ${
              out ? "cursor-not-allowed border-border opacity-50" : contents
                ? "border-accent/40 bg-accent/5 hover:bg-accent/10 active:scale-[0.98]" : "border-border bg-card hover:border-accent/60 active:scale-[0.98]"}`}>
            <span className="flex min-w-0 items-center gap-1.5">
              <Icon size={14} aria-hidden className={contents ? "shrink-0 text-accent" : "shrink-0 text-muted"} />
              <span className="min-w-0 truncate text-[12px] font-semibold text-foreground" title={o.name}>{o.name}</span>
            </span>
            <span className="flex min-w-0 items-baseline justify-between gap-1">
              <span className="truncate font-mono text-[13px] font-bold tabular-nums text-foreground">{fmt(o.price)}</span>
              <span className={`shrink-0 text-[10px] ${o.short && !out ? "text-(--warning)" : "text-muted"}`}>
                {out || o.short ? (o.short ?? rw("outOfStock")) : o.available != null ? rw("left", { n: o.available.toLocaleString() }) : ""}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** Brand, kind and unit, e.g. "Inyange · Dairy · 500ml": what tells two similar names apart. */
function detailLine(product: Product) {
  return [product.brand, product.subcategory || (product.category !== "Uncategorized" ? product.category : null), product.unit].filter(Boolean).join(" · ");
}

/** The code a cashier can check on the package: SKU, or the barcode when there is no SKU. Generated SKUs (PRD-…) mean nothing on a shelf. */
function productCode(product: Product) {
  const sku = product.sku && !/^PRD-[0-9A-F]{32}$/i.test(product.sku) ? product.sku : null;
  return sku ?? product.barcode ?? null;
}

function attrLabel(attrs: Record<string, string>) {
  const entries = Object.entries(attrs);
  return entries.length ? entries.map(([k, v]) => `${k}: ${v}`).join(" · ") : "";
}

export function ProductCard({ product, pricing, variantPricing, inCartQty, bumping, expanded, currencySymbol, fmt, onAdd, onAddVariant, onToggle, layout = "vertical", saleOptions, onAddOption }: ProductCardProps) {
  const options = saleOptions?.length && onAddOption && !product.has_variants ? saleOptions : null;
  const isVariantGroup = product.has_variants && (product.variants?.length ?? 0) > 0;
  const availableStock = isVariantGroup ? (product.variants ?? []).reduce((sum, variant) => sum + variant.stock, 0) : product.stock;
  const outOfStock = availableStock <= 0;
  const made = !!product.made_at_sale && !isVariantGroup;
  const lowStock = !outOfStock && availableStock <= (made ? MADE_AT_SALE_LOW : LOW_STOCK_THRESHOLD);
  const w = useRefillWords();
  const outLabel = product.all_expired ? w("expired") : made ? w("outOfStock") : "Out of stock";
  // A refill shows how many its materials make ("1,401 available"); when one runs short it names it ("Not enough Chlorine: 68 left").
  const stockText = outOfStock
    ? (made && product.limiting_material ? w("noneLeft", { m: product.limiting_material }) : made ? w("outOfStock") : product.all_expired ? w("expired") : "Unavailable")
    : made ? w("available", { n: availableStock.toLocaleString() }) : `${availableStock} in stock`;
  const shortText = made && lowStock && product.limiting_material ? w("short", { m: product.limiting_material, n: availableStock.toLocaleString() }) : null;
  const offers = isVariantGroup ? Array.from(new Map((product.variants ?? []).flatMap(variant => variantPricing?.[variant.id]?.offers ?? []).map(offer => [offer.rule_id, { ...offer, label: "VARIANT OFFER", conditional: true }])).values()) : pricing?.offers ?? [];
  const accent = productAccent(product.id);
  const disabled = outOfStock;
  const [failedImage, setFailedImage] = useState<string | null>(null);
  const imageSrc = resolveUploadUrl(product.image_url);
  const hasImage = !!imageSrc && failedImage !== imageSrc;
  const details = detailLine(product);
  const code = productCode(product);
  const fullTitle = [product.name, details, code].filter(Boolean).join("\n");

  // ── Horizontal (mobile list) ────────────────────────────────────────────────
  if (layout === "horizontal") {
    return (
      <div className={`bg-card rounded-2xl overflow-hidden ${disabled ? "opacity-40" : ""}`}>
        <button
          type="button"
          onClick={() => (isVariantGroup ? onToggle(product.id) : onAdd(product))}
          aria-disabled={outOfStock}
          className="w-full flex items-center gap-3 px-3 py-2.5 text-left active:bg-surface/60 transition-colors"
        >
          {/* Small thumbnail */}
          <div className="w-14 h-14 rounded-xl overflow-hidden relative flex-shrink-0 bg-surface">
            {hasImage ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={imageSrc ?? undefined}
                alt={product.name}
                className="w-full h-full object-cover"
                loading="lazy" decoding="async" onError={() => setFailedImage(imageSrc ?? "")}
              />
            ) : (
              <div
                className="w-full h-full flex items-center justify-center"
                style={{ background: `linear-gradient(145deg, ${accent}1F 0%, ${accent}08 100%)` }}
              >
                <IconBadge Icon={getProductIcon(product)} size={18} color={accent} />
              </div>
            )}
            {outOfStock && <div className="absolute inset-0 bg-background/60" />}
            {!!offers.length && <span className="absolute inset-x-1 top-1"><ProductDiscountBadge offers={offers} currencySymbol={currencySymbol} fmt={fmt} /></span>}
          </div>

          {/* Info */}
          <div className="min-w-0 flex-1">
            <p className="text-[13px] font-semibold text-foreground leading-tight line-clamp-2" title={fullTitle}>{product.name}</p>
            {details && <p className="text-[11px] text-muted truncate mt-0.5">{details}</p>}
            <p className="text-[10px] text-muted truncate">
              {isVariantGroup ? `${product.variants?.length} variants` : <>{code && <span className="font-mono">{code} · </span>}{stockText}</>}
            </p>
            {shortText && <p className="truncate text-[10px] font-semibold text-amber-700 dark:text-amber-400">{shortText}</p>}
            <div className="flex items-center gap-2 mt-1">
              <CardPrice regular={product.price} pricing={pricing} currencySymbol={currencySymbol} fmt={fmt} />
              {lowStock && !isVariantGroup && !made && (
                <span className="flex items-center gap-0.5 text-[10px] font-semibold text-amber-600">
                  <AlertTriangle size={9} /> {product.stock} left
                </span>
              )}
            </div>
          </div>

          {/* Right affordance */}
          {outOfStock ? (
            <span className="text-[9px] font-bold text-red-500 bg-red-500/10 px-2 py-1 rounded-full flex-shrink-0">{outLabel}</span>
          ) : inCartQty > 0 ? (
            <span className="w-7 h-7 rounded-full bg-accent text-white text-[12px] font-bold flex items-center justify-center flex-shrink-0 shadow-sm">{inCartQty}</span>
          ) : (
            <span className="w-7 h-7 rounded-full bg-surface text-accent flex items-center justify-center flex-shrink-0">
              <Plus size={15} />
            </span>
          )}
        </button>
        {options && <div className="px-3 pb-2.5"><OptionButtons product={product} options={options} onAdd={onAddOption!} currencySymbol={currencySymbol} fmt={fmt} compact /></div>}

        {/* Variant sub-list */}
        {isVariantGroup && expanded && (
          <div className="px-3 pb-2.5 space-y-1.5">
            {product.variants?.map((v) => {
              const variantOut = v.stock <= 0;
              return (
                <button
                  key={v.id}
                  type="button"
                  disabled={variantOut}
                  onClick={() => onAddVariant(product, v)}
                  className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-left ${
                    variantOut ? "opacity-40 cursor-not-allowed" : "bg-surface active:scale-[0.99] transition-transform"
                  }`}
                >
                  <div className="min-w-0">
                    <p className="text-[12px] font-semibold text-foreground truncate">{attrLabel(v.attributes)}</p>
                    {v.sku && <p className="text-[10px] text-muted font-mono truncate">{v.sku}</p>}
                  </div>
                  <div className="flex items-center gap-2 flex-shrink-0">
                    <span className="text-[11px] text-muted">{v.stock} left</span>
                    <CardPrice regular={v.price} pricing={variantPricing?.[v.id]} currencySymbol={currencySymbol} fmt={fmt} />
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>
    );
  }

  return (
    <div
      className={`bg-card border rounded-lg text-left transition-colors relative min-w-0 overflow-hidden flex flex-col self-start ${
        disabled
          ? "opacity-40 border-border"
          : inCartQty > 0
          ? "border-accent ring-1 ring-accent/15"
          : "border-border hover:border-accent/60"
      } ${bumping ? "scale-[0.96]" : ""}`}
    >
      {/* Cart qty badge */}
      {inCartQty > 0 && (
        <span className="absolute top-2 right-2 z-10 min-w-[24px] h-6 px-1 bg-accent text-white text-[12px] font-bold flex items-center justify-center rounded-full shadow-md ring-2 ring-card">
          {inCartQty}
        </span>
      )}

      {/* Image or icon — acts as the add/toggle button */}
      <button
        type="button"
        onClick={() => (isVariantGroup ? onToggle(product.id) : onAdd(product))}
        aria-disabled={outOfStock}
        className={`flex w-full flex-col text-left group focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${isVariantGroup ? "cursor-pointer" : "active:scale-[0.97] transition-transform"}`}
      >
        <div className="w-full h-16 shrink-0 relative overflow-hidden flex items-center justify-center bg-surface/30">
          {hasImage ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={imageSrc ?? undefined}
              alt={product.name}
              className="w-full h-full object-contain p-1.5"
              loading="lazy" decoding="async" onError={() => setFailedImage(imageSrc ?? "")}
            />
          ) : (
            <div
              className="w-full h-full relative flex items-center justify-center"
              style={{ background: `linear-gradient(145deg, ${accent}1F 0%, ${accent}08 60%, transparent 100%)` }}
            >
              <div
                className="absolute -top-5 -right-5 w-16 h-16 rounded-full"
                style={{ backgroundColor: `${accent}14` }}
              />
              <div
                className="absolute -bottom-6 -left-4 w-20 h-20 rounded-full"
                style={{ backgroundColor: `${accent}0F` }}
              />
              <div
                className="relative w-10 h-10 rounded-xl flex items-center justify-center shadow-sm"
                style={{ backgroundColor: `${accent}1A`, border: `1px solid ${accent}33` }}
              >
                <IconBadge
                  Icon={getProductIcon(product)}
                  size={20}
                  color={accent}
                  rounded="rounded-2xl"
                />
              </div>
            </div>
          )}
          {!!offers.length && <span className="absolute left-1 right-9 top-1 max-w-full"><ProductDiscountBadge offers={offers} currencySymbol={currencySymbol} fmt={fmt} /></span>}
          {outOfStock && (
            <div className="absolute inset-0 bg-background/70 backdrop-blur-[1px] flex items-center justify-center">
              <span className="text-[10px] font-bold text-white bg-red-500/90 px-2 py-0.5 rounded-full shadow-sm">{outLabel}</span>
            </div>
          )}
        </div>

        {/* Info: compact, three short lines */}
        <div className="flex w-full flex-1 flex-col gap-0.5 p-2">
          <p className="line-clamp-3 min-h-[2.2em] text-[12px] font-semibold leading-tight text-foreground" title={fullTitle}>{product.name}</p>
          {details && <p className="truncate text-[10px] font-medium text-muted" title={details}>{details}</p>}
          {code && !isVariantGroup && <p className="truncate font-mono text-[10px] text-muted" title={code}>{code}</p>}
          {shortText && <p className="truncate text-[10px] font-semibold text-amber-700 dark:text-amber-400" title={shortText}>{shortText}</p>}
          {!options && <><div className="flex items-center justify-between gap-1">
            {isVariantGroup ? <p className="min-h-8 text-xs text-muted">Choose a variant</p> : <CardPrice regular={product.price} pricing={pricing} currencySymbol={currencySymbol} fmt={fmt} />}
            {lowStock && !isVariantGroup && !made && (
              <span className="flex flex-shrink-0 items-center gap-0.5 rounded-md bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-bold text-amber-700 dark:text-amber-400"><AlertTriangle size={9} /> {product.stock}</span>
            )}
          </div>
          <div className="flex items-center justify-between gap-1 text-[10px]">
            <span className="truncate text-muted">
              {isVariantGroup ? <span className="inline-flex items-center gap-0.5 font-semibold text-accent">{product.variants?.length} variants <ChevronDown size={10} className={`transition-transform ${expanded ? "rotate-180" : ""}`} /></span> : <span title={stockText}>{stockText}</span>}
            </span>
            <span className="inline-flex shrink-0 items-center gap-0.5 font-semibold text-accent">{isVariantGroup ? "Choose" : inCartQty > 0 ? "Add more" : "Add"}<Plus size={11} /></span>
          </div></>}
        </div>
      </button>
      {options && <div className="px-2 pb-2"><OptionButtons product={product} options={options} onAdd={onAddOption!} currencySymbol={currencySymbol} fmt={fmt} /></div>}

      {/* Variant sub-grid */}
      {isVariantGroup && expanded && (
        <div className="border-t border-border p-2 space-y-1.5 bg-surface/40">
          {product.variants?.map((v) => {
            const variantOut = v.stock <= 0;
            return (
              <button
                key={v.id}
                type="button"
                disabled={variantOut}
                onClick={() => onAddVariant(product, v)}
                className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-left transition-all ${
                  variantOut
                    ? "opacity-40 cursor-not-allowed"
                    : "bg-card border border-border hover:border-accent/50 active:scale-[0.98]"
                }`}
              >
                <div className="min-w-0">
                  <p className="text-[12px] font-semibold text-foreground truncate">{attrLabel(v.attributes)}</p>
                  {v.sku && <p className="text-[10px] text-muted font-mono truncate">{v.sku}</p>}
                </div>
                <div className="flex flex-col items-end flex-shrink-0">
                  <CardPrice regular={v.price} pricing={variantPricing?.[v.id]} currencySymbol={currencySymbol} fmt={fmt} />
                  <span className={`text-[10px] ${v.stock <= LOW_STOCK_THRESHOLD ? "text-amber-600 font-semibold" : "text-muted"}`}>{v.stock} left</span>
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}


function CardPrice({ regular, pricing, currencySymbol, fmt }: { regular: number; pricing?: CatalogProductPrice; currencySymbol: string; fmt: (value: number) => string }) {
  const discounted = !!pricing && !pricing.blocked && Number(pricing.savings) > 0;
  return <span className="flex min-h-8 min-w-0 flex-col" title={pricing ? `${pricing.price_context}${pricing.price_approximate ? "; rounded average per unit; the cart shows the exact line amount" : ""}; checkout revalidates promotions` : undefined}>
    <span className={`text-xs text-muted ${discounted ? "line-through" : "invisible"}`} aria-hidden={!discounted}>{currencySymbol} {fmt(Number(pricing?.original_unit_price ?? regular))}</span>
    <span className={`font-mono text-sm font-semibold ${discounted ? "text-accent" : "text-foreground"}`}>{discounted && pricing.price_approximate ? "≈ " : ""}{currencySymbol} {fmt(discounted ? Number(pricing.unit_price) : Number(pricing?.original_unit_price ?? regular))}</span>
  </span>;
}
