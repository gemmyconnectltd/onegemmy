// Product and industry pages keep their designed layout; the CMS supplies the title and words (a "steps" section).
import type { Metadata } from "next";
import type { MarketingDetail } from "@/lib/marketing-details";
import { products, industries, type MarketingNavItem } from "@/lib/navigation";
import { getCmsPage, type CmsPage } from "@/lib/cms";
import { cmsMetadata } from "@/components/cms/CmsPage";

interface Steps { headline: string; intro?: string; steps?: { title: string; description: string }[]; related?: string[]; note?: string }

export async function cmsDetail(item: MarketingNavItem, detail: MarketingDetail): Promise<{ item: MarketingNavItem; detail: MarketingDetail; page: CmsPage | null }> {
  const page = await getCmsPage(item.href);
  const body = page?.sections.find(s => s.type === "steps")?.content as Steps | undefined;
  if (!page || !body) return { item, detail, page };
  const all = [...products, ...industries];
  const related = (body.related ?? []).flatMap(path => all.filter(p => p.href === path).map(p => p.id));
  return {
    page,
    item: { ...item, title: page.title || item.title, description: page.description || item.description },
    detail: {
      headline: body.headline || detail.headline, intro: body.intro ?? detail.intro, note: body.note ?? detail.note,
      steps: body.steps?.length ? body.steps.map(s => [s.title, s.description] as [string, string]) : detail.steps,
      related: body.related ? related : detail.related,
    },
  };
}

export async function cmsDetailMetadata(item: MarketingNavItem, detail: MarketingDetail): Promise<Metadata> {
  const fallback: Metadata = { title: `${item.title} | Pesaa`, description: detail.intro, alternates: { canonical: item.href } };
  const page = await getCmsPage(item.href);
  return page ? cmsMetadata(page, fallback) : fallback;
}
