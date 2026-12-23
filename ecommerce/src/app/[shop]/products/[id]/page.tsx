import type { Metadata } from "next";
import Link from "next/link";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { ChevronLeft } from "lucide-react";
import { imageUrl, serverGet, type ProductDetail } from "@/lib/api";
import { getShop } from "@/lib/shop";
import { ProductBuy } from "@/components/shop/ProductBuy";
import { ProductGallery } from "@/components/shop/ProductGallery";
import { ProductSection } from "@/components/shop/ProductGrid";

type Params = Promise<{ shop: string; id: string }>;
const UUID = /^[0-9a-f-]{36}$/i;

async function load(slug: string, id: string) {
  return UUID.test(id) ? serverGet<ProductDetail>(`${encodeURIComponent(slug)}/products/${id}`) : null;
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { shop, id } = await params;
  const product = await load(shop, id).catch(() => null);
  if (!product) return { title: "Product not found" };
  return { title: product.name, description: product.description?.slice(0, 160) || `${product.name}${product.category ? ` · ${product.category.name}` : ""}`,
           openGraph: { title: product.name, images: product.image_url ? [imageUrl(product.image_url)!] : undefined } };
}

export default async function ProductPage({ params }: { params: Params }) {
  const { shop: slug, id } = await params;
  const [shop, product] = await Promise.all([getShop(slug), load(slug, id)]);
  if (!shop || !product) notFound();
  const base = (await headers()).get("x-shop-base") ?? `/${shop.slug}`;
  const back = product.category ? `${base}/products?category=${product.category.id}` : `${base}/products`;
  return (
    <div>
      <Link href={back} className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-foreground">
        <ChevronLeft className="size-4" aria-hidden /> {product.category ? product.category.name : "All products"}
      </Link>
      <div className="grid gap-6 md:grid-cols-2 md:gap-10">
        <ProductGallery images={product.images.length ? product.images : product.image_url ? [product.image_url] : []} name={product.name} />
        <div className="flex flex-col gap-4">
          <div>
            {product.category && <p className="text-sm text-muted">{product.category.name}</p>}
            <h1 className="pesaa-page-title">{product.name}</h1>
          </div>
          <ProductBuy product={product} />
          {product.description && (
            <div className="border-t border-border pt-4">
              <h2 className="pesaa-card-title mb-1">Description</h2>
              <p className="whitespace-pre-line text-sm leading-relaxed text-muted">{product.description}</p>
            </div>
          )}
        </div>
      </div>
      {product.related.length > 0 && <div className="mt-10"><ProductSection title="Related products" products={product.related} /></div>}
    </div>
  );
}
