// A whole page from the CMS (header, published sections, footer) and its search-engine metadata.
import type { Metadata } from "next";
import { Footer } from "@/components/layout/Footer";
import { LandingHeader } from "@/components/marketing/LandingHeader";
import { Navbar } from "@/components/ui/Navbar";
import { CmsSections } from "@/components/cms/CmsSections";
import { type CmsPage, getCmsSettings, mediaUrl } from "@/lib/cms";

export function CmsPageView({ page, home = false }: { page: CmsPage; home?: boolean }) {
  return <div className={`pesaa-landing ${home ? "" : "marketing-page "}min-h-screen bg-white text-foreground`}>
    {home ? <LandingHeader /> : <Navbar />}
    <main><CmsSections page={page} /></main>
    {home ? <Footer appearance="light" compact /> : <Footer />}
  </div>;
}

/** A page has CMS content worth showing instead of the built-in page. */
export const hasSections = (page: CmsPage | null): page is CmsPage => !!page?.sections.length;

/** Metadata from the page's SEO fields, then its title and description, then the site defaults, then the built-in values. */
export async function cmsMetadata(page: CmsPage | null, fallback: Metadata = {}): Promise<Metadata> {
  if (!page) return fallback;
  const defaults = (await getCmsSettings())?.default_seo;
  const title = page.seo.title || page.title || defaults?.title;
  const description = page.seo.description || page.description || defaults?.description || undefined;
  const image = mediaUrl(page.seo.og_image, page) || mediaUrl(defaults?.og_image, page);
  return {
    ...fallback,
    ...(title ? { title: page.path === "/" ? { absolute: title } : title } : {}),
    ...(description ? { description } : {}),
    alternates: { canonical: page.seo.canonical || page.path },
    ...(page.seo.index === false ? { robots: { index: false, follow: true } } : {}),
    openGraph: { title: page.seo.og_title || title, description: page.seo.og_description || description, url: page.path, ...(image ? { images: [image] } : {}) },
  };
}
