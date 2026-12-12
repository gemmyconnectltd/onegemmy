import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { products as items } from "@/lib/navigation";
import { marketingDetails } from "@/lib/marketing-details";
import { cmsDetail, cmsDetailMetadata } from "@/lib/cmsDetail";
import { CmsPageView, cmsMetadata, hasSections } from "@/components/cms/CmsPage";
import { getCmsPage } from "@/lib/cms";
import { MarketingDetailPage } from "@/components/marketing/MarketingDetailPage";
export function generateStaticParams() { return items.map(item => ({ slug: item.href.split("/").at(-1)! })); }
type Props = { params: Promise<{ slug: string }> };
export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const item = items.find(item => item.href === "/products/" + slug);
  if (!item) return cmsMetadata(await getCmsPage("/products/" + slug));
  return cmsDetailMetadata(item, marketingDetails[item.id]);
}
export default async function Page({ params }: Props) {
  const { slug } = await params;
  const item = items.find(item => item.href === "/products/" + slug);
  if (!item) { // a page added in Super Admin › Website
    const page = await getCmsPage("/products/" + slug);
    if (!hasSections(page)) notFound();
    return <CmsPageView page={page} />;
  }
  const view = await cmsDetail(item, marketingDetails[item.id]);
  return <MarketingDetailPage item={view.item} detail={view.detail} industry={false} />;
}
