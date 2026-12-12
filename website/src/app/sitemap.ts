import type { MetadataRoute } from "next";
import { getCmsSitemap } from "@/lib/cms";
import { products, industries } from "@/lib/navigation";
import { blogPosts } from "@/lib/blogPosts";
import { siteConfig } from "@/lib/site";

// The built-in routes plus pages published in Super Admin › Website (with their publish dates).
const BUILT_IN = ["/", "/pricing", "/products", "/industries", "/solutions", "/company", "/impact", "/careers", "/security", "/contact", "/resources", "/privacy", "/terms",
  ...products.map(p => p.href), ...industries.map(i => i.href), ...blogPosts.map(p => `/resources/${p.slug}`)];

export const revalidate = 3600;

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const base = siteConfig.url.replace(/\/+$/, "");
  const cms = await getCmsSitemap();
  const updated = new Map((cms ?? []).map(p => [p.path, p.updated_at]));
  return [...new Set([...BUILT_IN, ...updated.keys()])].filter(p => !p.includes("#"))
    .map(p => ({ url: `${base}${p === "/" ? "" : p}`, ...(updated.get(p) ? { lastModified: updated.get(p) } : {}) }));
}
