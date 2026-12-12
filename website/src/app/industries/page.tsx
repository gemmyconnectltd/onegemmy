import { CmsPageView, cmsMetadata, hasSections } from "@/components/cms/CmsPage";
import { getCmsPage } from "@/lib/cms";
import type { Metadata } from "next";
import { MarketingDirectory } from "@/components/marketing/MarketingDetailPage";
const builtInMetadata: Metadata = { title: "Industries | Pesaa", description: "Explore Pesaa workflows for retail, wholesale, manufacturing and service businesses." };
function BuiltInPage() { return <MarketingDirectory industry />; }

// Super Admin › Website: the published page replaces the built-in one; until then (or when the API is unreachable) the built-in page shows.
export async function generateMetadata(): Promise<Metadata> {
  return cmsMetadata(await getCmsPage("/industries"), builtInMetadata);
}

export default async function Page() {
  const page = await getCmsPage("/industries");
  return hasSections(page) ? <CmsPageView page={page} /> : <BuiltInPage />;
}
