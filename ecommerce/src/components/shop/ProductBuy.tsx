"use client";

import { useMemo, useState } from "react";
import { money, type ProductDetail } from "@/lib/api";
import { AddToCart } from "./AddToCart";
import { Availability } from "./Availability";
import { QuantityInput } from "./QuantityInput";
import { useShop } from "./ShopContext";

/** Price, options (variants, or packages such as a carton), quantity and Add to cart. Only options the business sells are offered. */
export function ProductBuy({ product }: { product: ProductDetail }) {
  const { shop } = useShop();
  const variants = product.variants.filter((v) => v.price != null);
  const packages = product.packages_detail.filter((p) => p.price != null);
  const [variantId, setVariantId] = useState<string | null>(variants.find((v) => v.available !== 0)?.id ?? variants[0]?.id ?? null);
  // A product with no single-unit price is sold by its package only: the first package is chosen.
  const [packId, setPackId] = useState<string>(product.price == null && !product.has_variants ? packages[0]?.id ?? "" : "");
  const [quantity, setQuantity] = useState(1);

  const state = useMemo(() => {
    if (product.has_variants) {
      const v = variants.find((x) => x.id === variantId);
      if (!v) return null;
      return { price: v.price!, available: v.available, option: v.name, variant: v.id, pack: null as string | null, whole: product.whole_units, sku: v.sku };
    }
    const pack = packages.find((p) => p.id === packId);
    if (pack) {
      const fits = product.available == null ? null : Math.floor(product.available / pack.units_per_package);
      return { price: pack.price!, available: fits, option: `${pack.name} of ${pack.units_per_package}`, variant: null, pack: pack.id, whole: true, sku: product.sku };
    }
    if (product.price == null) return null;
    return { price: product.price, available: product.available, option: null, variant: null, pack: null, whole: product.whole_units, sku: product.sku };
  }, [product, variants, packages, variantId, packId]);

  const purchasable = state != null && (state.available == null || state.available > 0);
  const max = state?.available ?? null;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-2xl font-semibold tracking-tight">{state ? money(state.price, shop.currency) : "Not for sale online"}</p>
        <Availability available={state?.available ?? 0} purchasable={purchasable} />
      </div>
      {shop.vat_added && <p className="-mt-2 text-xs text-muted">VAT is added at checkout.</p>}
      {(state?.sku || product.barcode) && <p className="-mt-2 text-xs text-muted">{[state?.sku ? `SKU ${state.sku}` : null, product.barcode ? `Barcode ${product.barcode}` : null].filter(Boolean).join(" · ")}</p>}

      {product.has_variants && variants.length > 0 && (
        <fieldset>
          <legend className="pesaa-label">Option</legend>
          <div className="flex flex-wrap gap-2">
            {variants.map((v) => (
              <label key={v.id} className={`cursor-pointer rounded-lg border px-3 py-2 text-sm has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring ${variantId === v.id ? "border-primary bg-[var(--primary-light)] text-foreground" : "border-border"} ${v.available === 0 ? "text-muted line-through" : ""}`}>
                <input type="radio" name="variant" value={v.id} checked={variantId === v.id} className="sr-only"
                  onChange={() => { setVariantId(v.id); setQuantity(1); }} />
                {v.name}
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {!product.has_variants && packages.length > 0 && (
        <div>
          <label htmlFor="pack" className="pesaa-label">Sold as</label>
          <select id="pack" className="pesaa-control max-w-xs" value={packId} onChange={(e) => { setPackId(e.target.value); setQuantity(1); }}>
            {product.price != null && <option value="">Single {product.unit ?? "unit"} · {money(product.price, shop.currency)}</option>}
            {packages.map((p) => <option key={p.id} value={p.id}>{p.name} of {p.units_per_package} · {money(p.price, shop.currency)}</option>)}
          </select>
        </div>
      )}

      {purchasable && (
        <div className="flex flex-wrap items-center gap-3">
          <QuantityInput value={quantity} onChange={setQuantity} max={max} whole={state!.whole} />
          <AddToCart size="lg" quantity={quantity} item={{
            product_id: product.id, variant_id: state!.variant, packaging_id: state!.pack, name: product.name, option: state!.option,
            price: state!.price, image_url: product.image_url, max, whole: state!.whole,
          }} />
        </div>
      )}
      {!purchasable && state && <p className="text-sm text-muted">This item is out of stock. Check back soon.</p>}
    </div>
  );
}
