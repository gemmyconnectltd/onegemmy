"use client";

import Link from "next/link";
import { money, type ProductCard } from "@/lib/api";
import { buttonVariants } from "@/components/ui/Button";
import { AddToCart } from "./AddToCart";
import { Availability } from "./Availability";
import { ProductImage } from "./ProductImage";
import { useShop } from "./ShopContext";

function Price({ p }: { p: ProductCard }) {
  const { shop } = useShop();
  if (p.price == null) return <span className="text-sm text-muted">Price on request</span>;
  return <span className="text-base font-semibold">{p.has_variants && <span className="text-xs font-normal text-muted">From </span>}{money(p.price, shop.currency)}</span>;
}

/** Quick add for a simple product; "Choose options" for one with variants (the option must be chosen first). */
function Action({ p, full = false }: { p: ProductCard; full?: boolean }) {
  const { href } = useShop();
  if (p.has_variants) return <Link href={href(`/products/${p.id}`)} className={buttonVariants({ variant: "outline", size: "sm", className: full ? "w-full" : "" })}>Choose options</Link>;
  return (
    <AddToCart size="sm" className={full ? "w-full" : ""} disabled={!p.purchasable} item={p.purchasable && p.price != null ? {
      product_id: p.id, variant_id: null, packaging_id: null, name: p.name, option: null, price: p.price, image_url: p.image_url,
      max: p.available, whole: p.whole_units,
    } : null} />
  );
}

function Detail({ p }: { p: ProductCard }) {
  const bits = [p.has_variants ? `${p.variant_count} options` : null, p.packages.length ? `Also by the ${p.packages.join(", ")}` : null].filter(Boolean);
  return bits.length ? <p className="text-xs text-muted">{bits.join(" · ")}</p> : null;
}

export function ProductGrid({ products, view = "grid" }: { products: ProductCard[]; view?: "grid" | "list" }) {
  const { href } = useShop();
  if (view === "list") {
    return (
      <ul className="divide-y divide-border rounded-xl border border-border bg-card">
        {products.map((p) => {
          const link = href(`/products/${p.id}`);
          return (
            <li key={p.id} className="flex gap-3 p-3 sm:gap-4">
              <Link href={link} tabIndex={-1} aria-hidden className="shrink-0"><ProductImage src={p.image_url} alt="" className="size-20 rounded-lg sm:size-24" /></Link>
              <div className="flex min-w-0 flex-1 flex-col gap-1 sm:flex-row sm:items-center sm:gap-4">
                <div className="min-w-0 flex-1">
                  <Link href={link} className="text-sm font-medium hover:text-primary">{p.name}</Link>
                  <p className="text-xs text-muted">{[p.category?.name, p.sku ? `SKU ${p.sku}` : null].filter(Boolean).join(" · ")}</p>
                  <Detail p={p} />
                </div>
                <div className="flex items-center gap-3 sm:flex-col sm:items-end">
                  <Price p={p} />
                  <Availability available={p.available} purchasable={p.purchasable} />
                </div>
                <div className="sm:w-36"><Action p={p} full /></div>
              </div>
            </li>
          );
        })}
      </ul>
    );
  }
  return (
    <ul className="grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-3 lg:grid-cols-4">
      {products.map((p) => {
        const link = href(`/products/${p.id}`);
        return (
          <li key={p.id} className="flex flex-col overflow-hidden rounded-xl border border-border bg-card">
            <Link href={link} tabIndex={-1} aria-hidden><ProductImage src={p.image_url} alt="" className="aspect-square" /></Link>
            <div className="flex flex-1 flex-col gap-1.5 p-3">
              <Link href={link} className="line-clamp-2 text-sm font-medium hover:text-primary">{p.name}</Link>
              <Detail p={p} />
              <Price p={p} />
              <Availability available={p.available} purchasable={p.purchasable} />
              <div className="mt-auto pt-1.5"><Action p={p} full /></div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/** A titled row of products on the home page (only when there is something to show). */
export function ProductSection({ title, products, more }: { title: string; products: ProductCard[]; more?: string }) {
  const { href } = useShop();
  if (!products.length) return null;
  return (
    <section aria-label={title}>
      <div className="mb-3 flex items-end justify-between gap-2">
        <h2 className="pesaa-section-title">{title}</h2>
        {more && <Link href={href(more)} className="text-sm font-medium text-primary hover:underline">View all</Link>}
      </div>
      <ProductGrid products={products} />
    </section>
  );
}
