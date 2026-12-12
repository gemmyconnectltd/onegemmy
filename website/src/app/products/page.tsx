import { CmsPageView, cmsMetadata, hasSections } from "@/components/cms/CmsPage";
import { getCmsPage } from "@/lib/cms";
import type { Metadata } from "next";
import { MarketingDirectory } from "@/components/marketing/MarketingDetailPage";
const builtInMetadata: Metadata = { title: "Products | Pesaa", description: "Explore Pesaa products for sales, inventory, purchasing, expenses and business operations." };
function BuiltInPage() { return <MarketingDirectory />; }

// Super Admin › Website: the published page replaces the built-in one; until then (or when the API is unreachable) the built-in page shows.
export async function generateMetadata(): Promise<Metadata> {
  return cmsMetadata(await getCmsPage("/products"), builtInMetadata);
}

export default async function Page() {
  const page = await getCmsPage("/products");
  return hasSections(page) ? <CmsPageView page={page} /> : <BuiltInPage />;
}
