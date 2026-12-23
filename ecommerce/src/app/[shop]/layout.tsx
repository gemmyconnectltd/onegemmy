import type { Metadata } from "next";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { getShop } from "@/lib/shop";
import { ShopProvider } from "@/components/shop/ShopContext";
import { ShopHeader } from "@/components/shop/ShopHeader";
import { ShopFooter } from "@/components/shop/ShopFooter";

export async function generateMetadata({ params }: { params: Promise<{ shop: string }> }): Promise<Metadata> {
  const shop = await getShop((await params).shop).catch(() => null);
  return shop ? { title: { default: shop.name, template: `%s | ${shop.name}` }, description: `Shop online at ${shop.name}.` } : { title: "Shop not found" };
}

export default async function ShopLayout({ children, params }: { children: React.ReactNode; params: Promise<{ shop: string }> }) {
  const { shop: slug } = await params;
  const shop = await getShop(slug);
  if (!shop) notFound();
  // On the shop's own host (fly.shop.pesaa.io) links have no prefix; otherwise the shop is served under /<slug>.
  const base = (await headers()).get("x-shop-base") ?? `/${shop.slug}`;
  return (
    <ShopProvider shop={shop} base={base}>
      <ShopHeader />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-8">{children}</main>
      <ShopFooter />
    </ShopProvider>
  );
}
