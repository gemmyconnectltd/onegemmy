// Resources articles: the ones published in Super Admin › Website, or the built-in articles until any are published.
import type { LucideIcon } from "lucide-react";
import { blogPosts } from "@/lib/blogPosts";
import { type CmsPage, getCmsMedia, getCmsPages, mediaAlt, mediaUrl } from "@/lib/cms";
import { cmsIcon } from "@/lib/cmsIcons";

export interface PostCard { slug: string; title: string; category: string; readTime: string; excerpt: string; image: string | null; imageAlt: string; icon: LucideIcon }

export async function getPostCards(): Promise<PostCard[]> {
  const pages = await getCmsPages("post");
  if (!pages.length) return blogPosts.map(p => ({ slug: p.slug, title: p.title, category: p.category, readTime: p.readTime, excerpt: p.excerpt, image: p.image, imageAlt: p.title, icon: p.icon }));
  const media = await getCmsMedia(pages.map(p => p.meta.image?.media_id ?? ""));
  return pages.map(p => {
    const holder = { media } as CmsPage;
    return {
      slug: p.path.replace(/^\/resources\//, ""), title: p.title, category: p.meta.category ?? "", readTime: p.meta.read_time ?? "",
      excerpt: p.meta.excerpt || p.description || "", image: mediaUrl(p.meta.image, holder), imageAlt: mediaAlt(p.meta.image, holder) || p.title,
      icon: cmsIcon(p.meta.icon),
    };
  });
}
