// Published website content from the CMS (Super Admin › Website). Server-side, cached under the "cms" tag: publishing asks
// /api/revalidate to refresh it at once, and it also refreshes on its own every 5 minutes. When the API can't be reached or nothing
// is published for a page, callers fall back to the website's built-in content, so the site never breaks.
import { appUrl } from "@/lib/site";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";
export const API_ORIGIN = API_BASE.replace(/\/api\/v\d+\/?$/, "");
const REVALIDATE = 300;

export interface CmsMedia { media_id?: string | null; src?: string | null; alt?: string }
export interface CmsLink { label: string; href: string; icon?: string | null }
export interface CmsBlock { type: "paragraph" | "heading" | "list" | "quote"; text: string; items: string[] }
export interface CmsSection { id: string; type: string; title: string; content: Record<string, unknown> }
export interface CmsPage {
  path: string; group: string; kind: string; title: string; description: string | null; version?: number; published_at?: string;
  seo: { title?: string; description?: string; canonical?: string | null; og_title?: string; og_description?: string; og_image?: CmsMedia | null; index?: boolean };
  meta: { category?: string; read_time?: string; excerpt?: string; image?: CmsMedia | null; icon?: string | null };
  sections: CmsSection[];
  media?: Record<string, { url: string; alt: string; width: number | null; height: number | null }>;
}
export interface CmsMenuItem { label: string; href: string; description?: string; icon?: string | null; image?: CmsMedia | null; visible?: boolean; children?: CmsMenuItem[] }
export type CmsMenus = Record<string, CmsMenuItem[]>;
export interface CmsSettings {
  company_name?: string; tagline?: string; description?: string; email?: string; phone?: string; address?: string; copyright?: string;
  socials?: { network: string; url: string }[]; default_cta?: CmsLink | null;
  announcement?: { enabled?: boolean; text?: string; link?: CmsLink | null; tone?: "info" | "success" | "warning" };
  default_seo?: { title?: string; description?: string; og_image?: CmsMedia | null };
}

async function get<T>(path: string, cache: "default" | "none" = "default"): Promise<T | null> {
  try {
    const res = await fetch(`${API_BASE}${path}`, cache === "none" ? { cache: "no-store" } : { next: { revalidate: REVALIDATE, tags: ["cms"] } });
    if (!res.ok) return null;
    return ((await res.json()) as { data?: T }).data ?? null;
  } catch {
    return null;
  }
}

/** Uploaded images referenced by id, resolved to their URLs (one request per page). */
async function withMedia(page: CmsPage | null, cache: "default" | "none" = "default"): Promise<CmsPage | null> {
  if (!page) return page;
  const ids = [...new Set(JSON.stringify(page).match(/"media_id":"([0-9a-f-]{36})"/g)?.map((m) => m.slice(12, 48)) ?? [])];
  if (!ids.length) return page;
  return { ...page, media: (await get<CmsPage["media"]>(`/public/website/media?ids=${ids.join(",")}`, cache)) ?? {} };
}

export async function getCmsPage(path: string): Promise<CmsPage | null> {
  return withMedia(await get<CmsPage>(`/public/website/page?path=${encodeURIComponent(path)}`));
}

/** A draft, through the signed preview link Super Admin opens (never cached). */
export async function getCmsPreview(token: string): Promise<{ page: CmsPage; menus: CmsMenus; settings: CmsSettings } | null> {
  const data = await get<{ page: CmsPage; menus: CmsMenus; settings: CmsSettings }>(`/public/website/preview?token=${encodeURIComponent(token)}`, "none");
  return data ? { ...data, page: (await withMedia(data.page, "none"))! } : null;
}

export async function getCmsPages(group: "post" | "product" | "industry" | "page"): Promise<{ path: string; title: string; description: string | null; meta: CmsPage["meta"] }[]> {
  return (await get<{ path: string; title: string; description: string | null; meta: CmsPage["meta"] }[]>(`/public/website/pages?group=${group}`)) ?? [];
}

export async function getCmsMenus(): Promise<CmsMenus | null> {
  return (await get<{ content: CmsMenus | null }>("/public/website/menus"))?.content ?? null;
}

export async function getCmsSettings(): Promise<CmsSettings | null> {
  return (await get<{ content: CmsSettings | null }>("/public/website/settings"))?.content ?? null;
}

export async function getCmsSitemap(): Promise<{ path: string; updated_at: string }[] | null> {
  return get<{ path: string; updated_at: string }[]>("/public/website/sitemap");
}

/** A CMS link as a real URL: "app:/register" → the app's own domain; everything else as written. */
export function cmsHref(href: string): string {
  return href.startsWith("app:") ? appUrl(href.slice(4)) : href;
}

export function isExternal(href: string): boolean {
  return /^(https?:|mailto:|tel:|app:)/.test(href);
}

/** The URL of an image: a website file, or an upload served by the API. */
export function mediaUrl(media: CmsMedia | null | undefined, page?: CmsPage | null): string | null {
  if (!media) return null;
  if (media.media_id && page?.media?.[media.media_id]) return `${API_ORIGIN}${page.media[media.media_id].url}`;
  return media.src ?? null;
}

export function mediaAlt(media: CmsMedia | null | undefined, page?: CmsPage | null): string {
  if (!media) return "";
  return media.alt || (media.media_id ? page?.media?.[media.media_id]?.alt ?? "" : "");
}

/** Uploaded images by id, for lists that show several pages (e.g. Resources). */
export async function getCmsMedia(ids: string[]): Promise<NonNullable<CmsPage["media"]>> {
  const unique = [...new Set(ids.filter(Boolean))];
  if (!unique.length) return {};
  return (await get<NonNullable<CmsPage["media"]>>(`/public/website/media?ids=${unique.join(",")}`)) ?? {};
}
