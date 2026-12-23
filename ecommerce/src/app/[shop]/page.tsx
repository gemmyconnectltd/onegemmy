import Link from "next/link";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { Store, Truck } from "lucide-react";
import { money, serverGet, type Home } from "@/lib/api";
import { getShop } from "@/lib/shop";
import { ProductSection } from "@/components/shop/ProductGrid";
import { buttonVariants } from "@/components/ui/Button";

export default async function ShopHome({ params }: { params: Promise<{ shop: string }> }) {
  const { shop: slug } = await params;
  const shop = await getShop(slug);
  if (!shop) notFound();
  const base = (await headers()).get("x-shop-base") ?? `/${shop.slug}`;
  const home = await serverGet<Home>(`${encodeURIComponent(shop.slug)}/home`);
  const empty = !home || (!home.featured.length && !home.latest.length && !home.best_sellers.length);

  return (
    <div className="flex flex-col gap-10">
      <section className="grid gap-4 rounded-xl border border-border bg-[var(--primary-light)] px-5 py-6 sm:px-8 md:grid-cols-[1fr_auto] md:items-center">
        <div>
          <h1 className="pesaa-page-title">{shop.banner?.title || shop.name}</h1>
          <p className="mt-1 max-w-2xl text-sm text-muted">
            {shop.banner?.text || shop.description || `Shop online at ${shop.name}. Choose your products and we'll confirm your order, delivery and payment with you.`}
          </p>
          <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
            {shop.delivery.enabled && <span className="inline-flex items-center gap-1.5"><Truck className="size-3.5" aria-hidden />Delivery{shop.delivery.fee > 0 ? ` · ${money(shop.delivery.fee, shop.currency)}` : ""}</span>}
            {shop.pickup.enabled && <span className="inline-flex items-center gap-1.5"><Store className="size-3.5" aria-hidden />Pickup at {shop.pickup.branch}</span>}
          </div>
        </div>
        <Link href={`${base}/products`} className={buttonVariants({ size: "lg" })}>Shop all products</Link>
      </section>

      {shop.categories.length > 0 && (
        <section aria-label="Categories">
          <h2 className="pesaa-section-title mb-3">Shop by category</h2>
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            {shop.categories.map((c) => (
              <li key={c.id}>
                <Link href={`${base}/products?category=${c.id}`} className="flex h-full flex-col rounded-lg border border-border bg-card px-3 py-2.5 hover:border-primary">
                  <span className="text-sm font-medium">{c.name}</span>
                  <span className="text-xs text-muted">{c.products} product{c.products === 1 ? "" : "s"}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {empty ? (
        <div className="rounded-xl border border-dashed border-border px-6 py-12 text-center">
          <p className="pesaa-card-title">No products yet</p>
          <p className="mt-1 text-sm text-muted">{shop.name} hasn&apos;t added products to the shop yet. Check back soon.</p>
        </div>
      ) : (
        <>
          <ProductSection title="Featured" products={home!.featured} more="/products?featured=1" />
          <ProductSection title="Best sellers" products={home!.best_sellers} />
          <ProductSection title="New arrivals" products={home!.latest} more="/products" />
        </>
      )}
    </div>
  );
}
