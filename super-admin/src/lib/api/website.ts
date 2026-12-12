import { request, qs, API_BASE, getStoredToken } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

// Website CMS (backend: /admin/website/*). Platform admins only; the server re-checks every call.

export type PageStatus = "draft" | "published" | "unpublished" | "archived";
export type PageGroup = "page" | "product" | "industry" | "post" | "legal";
export interface WebMedia { media_id?: string | null; src?: string | null; alt?: string }
export interface WebLink { label: string; href: string; icon?: string | null }
export interface WebSection { id: string; type: string; title: string; content: Record<string, unknown>; position: number; visible: boolean; updated_at: string | null }
export interface WebSeo { title?: string; description?: string; canonical?: string | null; og_title?: string; og_description?: string; og_image?: WebMedia | null; index?: boolean }
export interface WebMeta { category?: string; read_time?: string; excerpt?: string; image?: WebMedia | null; icon?: string | null }
export interface WebPage {
  id: string; path: string; kind: "system" | "custom"; group: PageGroup; title: string; description: string | null; status: PageStatus;
  seo: WebSeo; meta: WebMeta; published_at: string | null; archived_at: string | null; created_at: string | null; updated_at: string | null;
  pending_changes: boolean; published_version: number | null; sections: WebSection[];
}
export interface WebRevision { id: string; entity_type: "page" | "menus" | "settings"; entity_key: string; version: number; note: string | null; restored_from: number | null; published_by: string | null; published_at: string; live: boolean; path?: string | null; title?: string | null; snapshot?: Record<string, unknown> }
export interface WebOverview {
  pages: number; draft: number; published: number; unpublished: number; archived: number; hidden_sections: number; pending_changes: number;
  last_update: string | null; media: { count: number; bytes: number }; recent: WebRevision[];
}
export interface WebMenuItem { label: string; href: string; description?: string; icon?: string | null; image?: WebMedia | null; visible?: boolean; children?: WebMenuItem[] }
export interface WebMenu { key: string; title: string; items: WebMenuItem[]; updated_at: string | null }
export interface SiteStatus { published_version: number | null; published_at: string | null; pending_changes: boolean }
export interface WebSettings {
  company_name: string; tagline: string; description: string; logo: WebMedia | null; favicon: WebMedia | null; email: string; phone: string; address: string;
  socials: { network: string; url: string }[]; default_cta: WebLink | null; copyright: string;
  announcement: { enabled: boolean; text: string; link: WebLink | null; tone: "info" | "success" | "warning" };
  default_seo: { title: string; description: string; og_image: WebMedia | null };
}
export interface WebMediaItem { id: string; url: string; filename: string; mime: string; size: number; width: number | null; height: number | null; alt: string; created_at: string; updated_at: string | null }
/** JSON schema of a section type, as Pydantic emits it. */
export interface JsonSchema { type?: string; title?: string; description?: string; properties?: Record<string, JsonSchema>; items?: JsonSchema; enum?: string[]; const?: string; default?: unknown; maxLength?: number; maxItems?: number; anyOf?: JsonSchema[]; $ref?: string; $defs?: Record<string, JsonSchema>; required?: string[] }

const B = "/admin/website";
const body = (d: unknown, method = "POST"): RequestInit => ({ method, body: JSON.stringify(d) });

async function upload(path: string, method: "POST" | "PUT", file: File, alt?: string): Promise<WebMediaItem> {
  const form = new FormData();
  form.append("file", file);
  if (alt !== undefined) form.append("alt", alt);
  const res = await fetch(`${API_BASE}${B}${path}`, { method, body: form, headers: { Authorization: `Bearer ${getStoredToken() ?? ""}` } });
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw { status: res.status, detail: json.detail || json.message || "Upload failed" };
  return json.data;
}

export const websiteApi = {
  overview: () => request<SingleResponse<WebOverview>>(`${B}/overview`),
  history: (page = 1, page_size = 30) => request<PaginatedResponse<WebRevision>>(`${B}/history${qs({ page, page_size })}`),
  sectionTypes: () => request<SingleResponse<Record<string, JsonSchema>>>(`${B}/section-types`),

  pages: (q: { status?: string; group?: string; search?: string }) => request<SingleResponse<WebPage[]>>(`${B}/pages${qs(q)}`),
  page: (id: string) => request<SingleResponse<WebPage>>(`${B}/pages/${id}`),
  createPage: (d: { path: string; group: PageGroup; title: string; description?: string | null }) => request<SingleResponse<WebPage>>(`${B}/pages`, body(d)),
  updatePage: (id: string, d: Partial<Pick<WebPage, "path" | "title" | "description" | "seo" | "meta">>) => request<SingleResponse<WebPage>>(`${B}/pages/${id}`, body(d, "PATCH")),
  deletePage: (id: string) => request<SingleResponse<unknown>>(`${B}/pages/${id}`, { method: "DELETE" }),
  pageAction: (id: string, action: "publish" | "unpublish" | "archive" | "restore", note?: string) =>
    request<SingleResponse<WebPage>>(`${B}/pages/${id}/${action}`, action === "publish" ? body({ note: note || null }) : { method: "POST" }),
  revisions: (id: string) => request<SingleResponse<WebRevision[]>>(`${B}/pages/${id}/revisions`),
  revision: (id: string, version: number) => request<SingleResponse<WebRevision>>(`${B}/pages/${id}/revisions/${version}`),
  restoreRevision: (id: string, version: number, publish: boolean, note?: string) => request<SingleResponse<WebPage>>(`${B}/pages/${id}/revisions/restore`, body({ version, publish, note: note || null })),
  loadBuiltIn: (id: string) => request<SingleResponse<WebPage>>(`${B}/pages/${id}/load-built-in`, { method: "POST" }),
  previewToken: (id: string) => request<SingleResponse<{ token: string; expires_in_minutes: number }>>(`${B}/pages/${id}/preview`, { method: "POST" }),

  addSection: (pageId: string, d: { type: string; title?: string; content?: Record<string, unknown>; position?: number }) => request<SingleResponse<WebPage>>(`${B}/pages/${pageId}/sections`, body(d)),
  updateSection: (pageId: string, id: string, d: { title?: string; content?: Record<string, unknown>; visible?: boolean }) => request<SingleResponse<WebPage>>(`${B}/pages/${pageId}/sections/${id}`, body(d, "PATCH")),
  duplicateSection: (pageId: string, id: string) => request<SingleResponse<WebPage>>(`${B}/pages/${pageId}/sections/${id}/duplicate`, { method: "POST" }),
  deleteSection: (pageId: string, id: string) => request<SingleResponse<WebPage>>(`${B}/pages/${pageId}/sections/${id}`, { method: "DELETE" }),
  reorderSections: (pageId: string, section_ids: string[]) => request<SingleResponse<WebPage>>(`${B}/pages/${pageId}/sections/order`, body({ section_ids }, "PUT")),

  menus: () => request<SingleResponse<{ menus: WebMenu[] } & SiteStatus>>(`${B}/menus`),
  updateMenu: (key: string, items: WebMenuItem[]) => request<SingleResponse<unknown>>(`${B}/menus/${key}`, body({ items }, "PUT")),
  settings: () => request<SingleResponse<{ content: WebSettings } & SiteStatus>>(`${B}/settings`),
  updateSettings: (d: WebSettings) => request<SingleResponse<WebSettings>>(`${B}/settings`, body(d, "PUT")),
  publishSite: (kind: "menus" | "settings", note?: string) => request<SingleResponse<{ version: number }>>(`${B}/${kind}/publish`, body({ note: note || null })),
  siteRevisions: (kind: "menus" | "settings") => request<SingleResponse<WebRevision[]>>(`${B}/${kind}/revisions`),
  restoreSite: (kind: "menus" | "settings", version: number) => request<SingleResponse<{ version: number }>>(`${B}/${kind}/revisions/restore`, body({ version })),

  media: (q: { page?: number; page_size?: number; search?: string }) => request<PaginatedResponse<WebMediaItem>>(`${B}/media${qs(q)}`),
  upload: (file: File, alt = "") => upload("/media", "POST", file, alt),
  replaceMedia: (id: string, file: File) => upload(`/media/${id}/file`, "PUT", file),
  updateMedia: (id: string, alt: string) => request<SingleResponse<WebMediaItem>>(`${B}/media/${id}`, body({ alt }, "PATCH")),
  mediaUsage: (id: string) => request<SingleResponse<string[]>>(`${B}/media/${id}/usage`),
  deleteMedia: (id: string) => request<SingleResponse<unknown>>(`${B}/media/${id}`, { method: "DELETE" }),
};
