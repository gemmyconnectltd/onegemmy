"use client";

import type { ReactNode } from "react";
import { Badge, type Tone } from "@/components/ui/Badge";
import type { PageGroup, PageStatus, WebMedia } from "@/lib/api";
import { resolveUploadUrl } from "@/lib/api";
import { siteConfig } from "@/lib/config";

export const PAGE_STATUS: Record<PageStatus, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "slate" },
  published: { label: "Published", tone: "green" },
  unpublished: { label: "Unpublished", tone: "amber" },
  archived: { label: "Archived", tone: "red" },
};
export const GROUP_LABEL: Record<PageGroup, string> = { page: "Page", product: "Product", industry: "Industry", post: "Article (Resources)", legal: "Legal" };
/** Where pages of each group live on the website (system pages keep their own address). */
export const GROUP_PREFIX: Record<PageGroup, string> = { page: "/p/", product: "/products/", industry: "/industries/", post: "/resources/", legal: "/p/" };

export const StatusBadge = ({ status, pending }: { status: PageStatus; pending?: boolean }) => (
  <span className="inline-flex flex-wrap items-center gap-1">
    <Badge tone={PAGE_STATUS[status].tone} dot>{PAGE_STATUS[status].label}</Badge>
    {pending && status !== "archived" && <Badge tone="blue">Unpublished changes</Badge>}
  </span>
);

export const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—");
export const bytes = (n: number) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);

export function Flash({ tone, children }: { tone: "ok" | "error"; children: ReactNode }) {
  return <p role={tone === "error" ? "alert" : "status"} className={`rounded-lg border px-3 py-2 text-[13px] ${tone === "error" ? "border-red-500/30 bg-red-500/5 text-red-700 dark:text-red-400" : "border-accent/30 bg-accent/5 text-accent"}`}>{children}</p>;
}

/** The image an editor picked: an upload (by id, looked up in the library) or a file the website ships (src). */
export function mediaPreviewUrl(media: WebMedia | null | undefined, uploads: Record<string, string>): string | null {
  if (!media) return null;
  if (media.media_id) return resolveUploadUrl(uploads[media.media_id]) ?? null;
  if (media.src) return `${siteConfig.websiteUrl}${media.src}`;
  return null;
}

export const websiteLink = (path: string) => `${siteConfig.websiteUrl}${path === "/" ? "" : path}`;
