"use client";

import Link from "next/link";
import { ArrowRight, CircleDot, EyeOff, Files, Globe, History, Image as ImageIcon, Menu, PenLine, Settings } from "lucide-react";
import { useWebMenus, useWebPages, useWebSettings, useWebsiteOverview } from "@/lib/website/hooks";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { ErrorState, EmptyState } from "@/components/ui/EmptyState";
import { buttonVariants } from "@/components/ui/Button";
import { Section, StatCard } from "@/components/traffic/shared";
import { RevisionRow } from "@/components/website/History";
import { StatusBadge, bytes, when, websiteLink } from "@/components/website/shared";

const AREAS = [
  { href: "/website/pages", icon: Files, title: "Pages", text: "Sections, text, images, SEO and versions of every page." },
  { href: "/website/navigation", icon: Menu, title: "Navigation", text: "Header menus and footer columns." },
  { href: "/website/media", icon: ImageIcon, title: "Media library", text: "Upload and manage the website's images." },
  { href: "/website/content", icon: Settings, title: "Global content", text: "Company and contact details, social links, announcement bar." },
  { href: "/website/history", icon: History, title: "Publishing history", text: "Everything published, with restore." },
];

export default function WebsiteOverviewPage() {
  const { data, isLoading, isError, refetch } = useWebsiteOverview();
  const pages = useWebPages({});
  const menus = useWebMenus();
  const settings = useWebSettings();
  const waiting = (pages.data ?? []).filter((p) => p.status !== "archived" && (p.pending_changes && (p.status === "published" || p.published_version)));
  const drafts = (pages.data ?? []).filter((p) => p.status === "draft" && p.kind === "custom");
  return (
    <div className="space-y-4">
      <PageHeader title="Website" subtitle="Edit and publish the content of pesaa.io. Changes stay drafts until you publish them."
        actions={<><a href={websiteLink("/")} target="_blank" rel="noopener noreferrer" className={buttonVariants({ variant: "outline" })}><Globe size={14} /> Open website</a><Link href="/website/pages" className={buttonVariants()}><Files size={14} /> Edit pages</Link></>} />
      {isLoading ? <PageLoader variant="compact" /> : isError || !data ? <ErrorState message="Could not load the website overview." onRetry={() => void refetch()} /> : <>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard label="Published pages" icon={Globe} color="#16a34a" href="/website/pages" value={data.published} sub={`${data.pages} pages in total`} />
          <StatCard label="Drafts" icon={PenLine} color="#0284c7" href="/website/pages" value={data.draft} sub={`${data.unpublished} unpublished · ${data.archived} archived`} />
          <StatCard label="Waiting to publish" icon={CircleDot} color="#d97706" href="/website/pages" value={data.pending_changes} sub="Pages, menus or global content" />
          <StatCard label="Images" icon={ImageIcon} color="#8b5cf6" href="/website/media" value={data.media.count} sub={`${bytes(data.media.bytes)} in the media library`} />
        </div>

        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {AREAS.map((a) => (
            <li key={a.href}><Link href={a.href} className="group flex h-full flex-col rounded-xl border border-border bg-card p-4 transition-colors hover:border-accent focus-visible:outline-2 focus-visible:outline-accent">
              <span className="mb-3 flex h-9 w-9 items-center justify-center rounded-lg bg-accent/10 text-accent"><a.icon size={17} aria-hidden /></span>
              <span className="flex items-center justify-between gap-2 text-[13.5px] font-bold">{a.title}<ArrowRight size={14} className="text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-accent" aria-hidden /></span>
              <span className="mt-1 text-[12px] text-muted">{a.text}</span>
            </Link></li>
          ))}
        </ul>

        <div className="grid gap-4 lg:grid-cols-2">
          <Section title="Waiting to publish" subtitle="Saved changes visitors don't see yet.">
            {!waiting.length && !menus.data?.pending_changes && !settings.data?.pending_changes && !drafts.length
              ? <EmptyState title="Everything is published" description="The website shows the latest version of everything." />
              : <ul className="divide-y divide-border">
                {menus.data?.pending_changes && <PendingRow href="/website/navigation" title="Navigation" detail="Menu changes" />}
                {settings.data?.pending_changes && <PendingRow href="/website/content" title="Global content" detail="Company, contact or announcement changes" />}
                {waiting.map((p) => <PendingRow key={p.id} href={`/website/pages/${p.id}`} title={p.title} detail={p.path} badge={<StatusBadge status={p.status} pending />} />)}
                {drafts.map((p) => <PendingRow key={p.id} href={`/website/pages/${p.id}`} title={p.title} detail={`${p.path} · new page`} badge={<StatusBadge status="draft" />} />)}
              </ul>}
          </Section>
          <Section title="Recently published" subtitle="Every publish is kept and can be restored." href="/website/history">
            {data.recent.length ? <ul className="divide-y divide-border">{data.recent.slice(0, 6).map((r) => <RevisionRow key={r.id} r={r} />)}</ul> : <EmptyState title="Nothing published yet" />}
            <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 border-t border-border pt-3 text-[12px] text-muted"><span>Last edit: {when(data.last_update)}</span><span className="inline-flex items-center gap-1"><EyeOff size={12} aria-hidden /> {data.hidden_sections} hidden section{data.hidden_sections === 1 ? "" : "s"}</span></p>
          </Section>
        </div>
      </>}
    </div>
  );
}

function PendingRow({ href, title, detail, badge }: { href: string; title: string; detail: string; badge?: React.ReactNode }) {
  return (
    <li><Link href={href} className="group flex items-center gap-3 py-2.5 focus-visible:outline-2 focus-visible:outline-accent">
      <CircleDot size={14} className="flex-shrink-0 text-amber-600" aria-hidden />
      <span className="min-w-0 flex-1"><span className="block truncate text-[13px] font-semibold group-hover:text-accent">{title}</span><span className="block truncate text-[11.5px] text-muted">{detail}</span></span>
      {badge}<ArrowRight size={14} className="text-muted" aria-hidden />
    </Link></li>
  );
}
