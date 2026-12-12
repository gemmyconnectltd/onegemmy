// Pages added in Super Admin › Website (e.g. a landing page): pesaa.io/p/<slug>.
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { CmsPageView, cmsMetadata, hasSections } from "@/components/cms/CmsPage";
import { getCmsPage, getCmsPages } from "@/lib/cms";

type Props = { params: Promise<{ slug: string }> };

export async function generateStaticParams() {
  return (await getCmsPages("page")).filter(p => p.path.startsWith("/p/")).map(p => ({ slug: p.path.slice(3) }));
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return cmsMetadata(await getCmsPage(`/p/${(await params).slug}`));
}

export default async function Page({ params }: Props) {
  const page = await getCmsPage(`/p/${(await params).slug}`);
  if (!hasSections(page)) notFound();
  return <CmsPageView page={page} />;
}
