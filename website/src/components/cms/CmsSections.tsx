// Renders published CMS sections with the website's own components and markup (the design stays the code's; the words, images,
// links, order and visibility come from Super Admin › Website). Text is rendered as React text, never as HTML.
import type { ReactNode } from "react";
import Image from "next/image";
import Link from "next/link";
import { ArrowRight, Check, ChevronRight, CircleCheck, Receipt, ShoppingCart, TrendingUp, Truck } from "lucide-react";
import { BusinessProductImage } from "@/components/marketing/BusinessProductImage";
import { CallToAction } from "@/components/marketing/CallToAction";
import { ContactForm } from "@/components/marketing/ContactForm";
import { FeatureShowcaseTabs } from "@/components/marketing/FeatureShowcaseTabs";
import { GlobalReach } from "@/components/marketing/GlobalReach";
import { IndustryShowcase } from "@/components/marketing/IndustryShowcase";
import { PlanComparison } from "@/components/marketing/PlanComparison";
import { PricingPlans } from "@/components/marketing/PricingPlans";
import { ProductDemo } from "@/components/marketing/ProductDemo";
import { TrustBadges } from "@/components/marketing/TrustBadges";
import { type CmsBlock, type CmsLink, type CmsMedia, type CmsPage, type CmsSection, cmsHref, isExternal, mediaAlt, mediaUrl } from "@/lib/cms";
import { cmsIcon } from "@/lib/cmsIcons";
import { createElement } from "react";
import type { LucideProps } from "lucide-react";

/** An icon chosen in the CMS by name (unknown names show a neutral arrow). */
function CmsIcon({ icon, ...props }: { icon?: string | null } & LucideProps) {
  return createElement(cmsIcon(icon), props);
}
import { fetchPricing } from "@/lib/pricing";
import { getPlatformStats, MIN_BUSINESSES_TO_SHOW } from "@/lib/publicStats";
import { industries, products } from "@/lib/navigation";

/* eslint-disable @typescript-eslint/no-explicit-any */
type Content = Record<string, any>;

// ── Text ─────────────────────────────────────────────────────────────────────

/** **bold**, *italic* and [label](link) inside a line of text, as React elements. */
export function InlineText({ text }: { text: string }) {
  const parts: ReactNode[] = [];
  const pattern = /\*\*([^*]+)\*\*|\*([^*]+)\*|\[([^\]]+)\]\(([^)\s]+)\)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(text))) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    if (match[1]) parts.push(<strong key={match.index}>{match[1]}</strong>);
    else if (match[2]) parts.push(<em key={match.index}>{match[2]}</em>);
    else parts.push(<CmsAnchor key={match.index} href={match[4]} className="font-medium text-accent underline underline-offset-2">{match[3]}</CmsAnchor>);
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return <>{parts}</>;
}

/** Line breaks typed in a heading ("Run, grow and\nsimplify…"), shown from small screens up, as the design does. */
function Lines({ text }: { text: string }) {
  const lines = (text || "").split("\n");
  return <>{lines.map((line, i) => <span key={i}>{line}{i < lines.length - 1 && <br className="hidden sm:block" />}{i < lines.length - 1 && " "}</span>)}</>;
}

export function RichText({ blocks, className = "" }: { blocks: CmsBlock[]; className?: string }) {
  return <div className={className}>{(blocks || []).map((block, i) => {
    if (block.type === "heading") return <h2 key={i}><InlineText text={block.text} /></h2>;
    if (block.type === "list") return <ul key={i}>{block.items.map((item, j) => <li key={j}><InlineText text={item} /></li>)}</ul>;
    if (block.type === "quote") return <blockquote key={i} className="border-l-4 border-primary/40 pl-4 italic"><InlineText text={block.text} /></blockquote>;
    return <p key={i}><InlineText text={block.text} /></p>;
  })}</div>;
}

export function CmsAnchor({ href, className, children }: { href: string; className?: string; children: ReactNode }) {
  return isExternal(href)
    ? <a href={cmsHref(href)} className={className} {...(/^https?:/.test(href) ? { target: "_blank", rel: "noopener noreferrer" } : {})}>{children}</a>
    : <Link href={href} className={className}>{children}</Link>;
}

function Eyebrow({ children }: { children: ReactNode }) {
  return <p className="mb-3 inline-flex rounded-lg bg-primary/10 px-3 py-1 text-[11px] font-semibold uppercase leading-none text-accent">{children}</p>;
}

function Button({ link, className = "landing-button" }: { link?: CmsLink | null; className?: string }) {
  if (!link) return null;
  return <CmsAnchor href={link.href} className={className}>{link.icon && <CmsIcon icon={link.icon} size={17} />}{link.label} <ArrowRight size={16} /></CmsAnchor>;
}

function Img({ media, page, ...rest }: { media?: CmsMedia | null; page: CmsPage } & Omit<React.ComponentProps<typeof Image>, "src" | "alt">) {
  const src = mediaUrl(media, page);
  return src ? <Image src={src} alt={mediaAlt(media, page)} {...rest} unoptimized={src.startsWith("http")} /> : null;
}

// ── Sections ─────────────────────────────────────────────────────────────────

function HomeHero({ c, page }: { c: Content; page: CmsPage }) {
  const photo = mediaUrl(c.image, page);
  return <section aria-labelledby="hero-title" className="overflow-hidden bg-white">
    <div className="landing-container grid items-center gap-4 pb-8 pt-4 lg:min-h-[460px] lg:grid-cols-[1fr_1.05fr] lg:gap-0 lg:py-0">
      <div className="relative z-10 py-5 lg:py-10">
        {c.eyebrow && <Eyebrow>{c.eyebrow}</Eyebrow>}
        <h1 id="hero-title" className="max-w-[560px] text-[clamp(36px,4vw,52px)] font-bold leading-[1.08] tracking-[-0.045em]"><Lines text={c.heading} />{c.subtitle && <> <span className="text-accent">{c.subtitle}</span></>}</h1>
        {c.description && <p className="mt-5 max-w-[440px] text-[15px] leading-relaxed text-muted">{c.description}</p>}
        <div className="mt-6 flex flex-wrap gap-3"><Button link={c.primary_cta} />{c.secondary_cta && <Button link={c.secondary_cta} className="landing-secondary" />}</div>
        {c.note && <p className="mt-6 flex items-center gap-2 text-xs text-muted"><CircleCheck size={17} className="text-accent" />{c.note}</p>}
      </div>
      {photo && <div className="relative mx-auto h-[340px] w-full max-w-[650px] sm:h-[420px] lg:h-[480px]">
        <div className="absolute inset-y-0 left-0 -right-4 overflow-hidden rounded-lg lg:-right-20 lg:rounded-none"><BusinessProductImage screen={mediaUrl(c.screen, page) ?? undefined} src={photo} alt={mediaAlt(c.image, page)} fill priority sizes="(min-width: 1024px) 55vw, 100vw" className="object-cover object-center" /><div className="absolute inset-0 bg-gradient-to-r from-white/75 via-transparent to-transparent" /></div>
        <div aria-label="Illustrative sales example" className="absolute left-0 top-5 w-40 rounded-lg border border-border bg-white/95 p-4 shadow-lg sm:top-12 sm:w-48"><p className="text-xs text-muted">Total sales <span className="text-[10px]">· example</span></p><p className="mt-1 text-base font-bold">RWF 1,250,000</p><div className="mt-4 flex items-end justify-between"><span className="text-[11px] font-semibold text-accent">↑ 12% this week</span><span aria-hidden className="flex items-end gap-1">{[12, 19, 26, 34].map(height => <span key={height} style={{ height }} className="w-2 rounded-sm bg-primary" />)}</span></div></div>
        <div aria-label="Illustrative business totals" className="absolute bottom-5 right-0 w-44 space-y-3 rounded-lg border border-border bg-white/95 p-4 shadow-lg sm:bottom-14 sm:w-52">{[{ label: "Purchases", value: "660,000", icon: Truck }, { label: "Expenses", value: "68,000", icon: Receipt }, { label: "Profit", value: "522,000", icon: TrendingUp }].map(item => <div key={item.label} className="flex items-center gap-3"><span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-accent"><item.icon size={20} /></span><div><p className="text-[11px] text-muted">{item.label}</p><p className="text-xs font-bold">RWF {item.value}</p></div></div>)}<p className="text-[10px] text-muted">Illustrative example</p></div>
      </div>}
    </div>
  </section>;
}

function PageHeroSection({ c, page, first }: { c: Content; page: CmsPage; first: boolean }) {
  const image = mediaUrl(c.image, page);
  const Heading = first ? "h1" : "h2";
  return <section className="border-b border-border bg-gradient-to-b from-white to-[var(--brand-mint)]">
    <div className={`landing-container landing-section ${image ? "grid items-center gap-10 lg:grid-cols-[1.15fr_1fr]" : "text-center"}`}>
      <div className={image ? "" : "mx-auto max-w-3xl text-center"}>
        {c.eyebrow && <p className={`landing-eyebrow ${image ? "" : "justify-center"}`}><span aria-hidden className="h-1.5 w-1.5 rounded-sm bg-current" />{c.eyebrow}</p>}
        <Heading className="text-[clamp(2rem,3.8vw,3.25rem)] font-extrabold leading-[1.12] tracking-[-0.045em] text-[var(--foreground)] text-balance"><Lines text={c.heading} />{c.subtitle && <> <span className="text-accent">{c.subtitle}</span></>}</Heading>
        {c.description && <p className={`mt-5 max-w-2xl text-[16px] leading-[1.75] text-slate-500 ${image ? "" : "mx-auto"}`}>{c.description}</p>}
        {(c.primary_cta || c.secondary_cta) && <div className={`mt-6 flex flex-wrap gap-3 ${image ? "" : "justify-center"}`}><Button link={c.primary_cta} />{c.secondary_cta && <Button link={c.secondary_cta} className="landing-secondary" />}</div>}
        {c.note && <p className="mt-4 text-xs text-muted">{c.note}</p>}
      </div>
      {image && <div className="relative aspect-[4/3] overflow-hidden rounded-lg bg-surface"><Img media={c.image} page={page} fill priority={first} sizes="(min-width: 1240px) 525px, (min-width: 1024px) 45vw, 100vw" className="object-cover" /></div>}
    </div>
  </section>;
}

function MediaSplit({ c, page }: { c: Content; page: CmsPage }) {
  const checklist = !!c.bullets?.length && c.bullets.every((b: Content) => !b.description);
  const text = <div><>{c.eyebrow && <Eyebrow>{c.eyebrow}</Eyebrow>}</><h2 className="landing-title max-w-[370px]"><Lines text={c.heading} /></h2>{c.description && <p className="landing-description max-w-[380px]">{c.description}</p>}{checklist && c.variant !== "phones" && <ul className="mt-5 space-y-3">{c.bullets.map((b: Content) => <li key={b.title} className="flex items-center gap-2.5 text-sm text-foreground/80"><Check size={18} className="shrink-0 text-accent" aria-hidden />{b.title}</li>)}</ul>}{c.cta && <div className="mt-6 flex flex-wrap items-center gap-3"><Button link={c.cta} /></div>}{c.note && <p className="mt-3 text-xs text-muted">{c.note}</p>}</div>;
  if (c.variant === "phones") {
    const [left, right] = c.images || [];
    return <section className="overflow-hidden bg-primary/5 py-8 lg:py-10"><div className="landing-container grid items-center gap-8 lg:grid-cols-[1fr_0.85fr_0.7fr]">
      {text}
      <div className="relative mx-auto h-[350px] w-full max-w-[350px]"><div className="absolute inset-10 rounded-lg bg-primary/10 blur-2xl" />
        {left && <div className="absolute left-[5%] top-0 z-10 w-[49%] -rotate-[8deg] overflow-hidden rounded-[28px] border-[5px] border-slate-900 bg-white shadow-xl"><Img media={left} page={page} width={390} height={844} sizes="(min-width: 1024px) 170px, 44vw" className="h-auto w-full" /></div>}
        {right && <div className="absolute right-[4%] top-8 w-[48%] rotate-[9deg] overflow-hidden rounded-[26px] border-[5px] border-slate-900 bg-white shadow-xl"><Img media={right} page={page} width={390} height={844} sizes="(min-width: 1024px) 165px, 44vw" className="h-auto w-full" /></div>}
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1">{(c.bullets || []).map((b: Content) => { return <div key={b.title} className="flex items-center gap-3 rounded-lg bg-white/85 p-4"><span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-accent"><CmsIcon icon={b.icon} size={25} /></span><div><h3 className="text-xs font-semibold">{b.title}</h3><p className="mt-1 text-xs leading-relaxed text-muted">{b.description}</p></div></div>; })}</div>
    </div></section>;
  }
  const picture = c.variant === "device"
    ? <div className="relative mx-auto w-full max-w-[720px] pb-4"><div className="relative overflow-hidden rounded-lg border-[5px] border-slate-900 bg-slate-900 shadow-xl"><Img media={c.image} page={page} width={1440} height={900} sizes="(min-width: 1024px) 58vw, 100vw" className="h-auto w-full rounded-md" /></div><div aria-hidden className="absolute bottom-1 -left-3 -right-3 h-3 rounded-b-[50%] bg-gradient-to-b from-slate-200 to-slate-400 shadow-sm" /></div>
    : <div className="relative aspect-[4/3] overflow-hidden rounded-lg bg-surface"><Img media={c.image} page={page} fill sizes="(min-width: 1024px) 50vw, 100vw" className="object-cover" /></div>;
  return <section className="landing-container grid scroll-mt-6 items-center gap-8 py-10 lg:grid-cols-[0.8fr_1.2fr] lg:gap-12 lg:py-12">
    {c.image_side === "left" ? <>{picture}{text}</> : <>{text}{picture}</>}
    {!!c.bullets?.length && !checklist && <ul className="grid gap-3 sm:grid-cols-2 lg:col-span-2">{c.bullets.map((b: Content) => { return <li key={b.title} className="landing-card flex items-start gap-3 p-4"><CmsIcon icon={b.icon} size={20} className="mt-0.5 shrink-0 text-accent" /><div><p className="text-sm font-semibold">{b.title}</p><p className="mt-1 text-sm text-muted">{b.description}</p></div></li>; })}</ul>}
  </section>;
}

function FeatureGrid({ c, page }: { c: Content; page: CmsPage }) {
  const items = (c.items || []).filter((i: Content) => i.visible !== false);
  if (c.variant === "home") {
    return <section className="border-t border-border/50 py-8 lg:py-10"><div className="landing-container">{c.eyebrow && <Eyebrow>{c.eyebrow}</Eyebrow>}{c.heading && <h2 className="landing-title">{c.heading}</h2>}
      <div className="mt-5 grid items-center gap-5 lg:grid-cols-[1fr_1fr_0.5fr]">{items.map((item: Content) => { const card = <><span className="flex h-16 w-16 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-accent"><CmsIcon icon={item.icon} size={32} /></span><div className="min-w-0 flex-1"><h3 className="text-sm font-semibold">{item.title}</h3><p className="mt-1 text-sm leading-snug text-muted">{item.description}</p></div><span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-border bg-white text-foreground transition-colors group-hover:border-primary group-hover:text-accent"><ChevronRight size={18} /></span></>; return item.href ? <CmsAnchor key={item.title} href={item.href} className="landing-card group flex h-full items-center gap-4 p-4 transition-colors hover:border-primary/40">{card}</CmsAnchor> : <div key={item.title} className="landing-card group flex h-full items-center gap-4 p-4">{card}</div>; })}
        <div aria-hidden className="relative hidden h-40 items-center justify-center rounded-lg bg-gradient-to-br from-primary/5 to-primary/15 lg:flex"><div className="relative w-28 rotate-[18deg] rounded-lg bg-primary p-3 shadow-lg"><div className="mx-auto -mt-10 mb-3 w-20 rounded-t-lg border border-border bg-white p-3"><Receipt size={20} className="mx-auto text-muted" /><div className="mt-2 space-y-1">{[1, 2, 3].map(n => <div key={n} className="h-1 rounded bg-surface" />)}</div></div><div className="rounded-lg bg-white/95 p-2 text-center text-accent"><ShoppingCart size={22} className="mx-auto" /></div><div className="mt-2 grid grid-cols-3 gap-1">{Array.from({ length: 9 }, (_, n) => <span key={n} className="h-2 rounded-sm bg-white/70" />)}</div></div></div>
      </div>
      {!!c.links?.length && <div className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-xs font-medium text-muted">{c.links.map((link: CmsLink) => { return <CmsAnchor key={link.label} href={link.href} className="inline-flex items-center gap-2 hover:text-accent"><CmsIcon icon={link.icon} size={15} />{link.label}<ChevronRight size={13} /></CmsAnchor>; })}</div>}
    </div></section>;
  }
  return <section className="landing-container landing-section">
    {(c.eyebrow || c.heading || c.description) && <div className="mx-auto mb-8 max-w-3xl text-center">{c.eyebrow && <Eyebrow>{c.eyebrow}</Eyebrow>}{c.heading && <h2 className="landing-title">{c.heading}</h2>}{c.description && <p className="landing-description mx-auto">{c.description}</p>}</div>}
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{items.map((item: Content) => { const body = <>{item.image ? <div className="relative mb-4 aspect-[16/10] overflow-hidden rounded-lg bg-surface"><Img media={item.image} page={page} fill sizes="(min-width: 1024px) 33vw, 100vw" className="object-cover" /></div> : <CmsIcon icon={item.icon} size={24} className="mb-4 text-accent" />}<h3 className="text-base font-semibold text-foreground">{item.title}</h3>{item.description && <p className="mt-2 text-sm leading-6 text-muted">{item.description}</p>}</>; return item.href ? <CmsAnchor key={item.title} href={item.href} className="landing-card block p-6 transition-colors hover:border-primary">{body}</CmsAnchor> : <div key={item.title} className="landing-card p-6">{body}</div>; })}</div>
    {!!c.links?.length && <div className="mt-6 flex flex-wrap justify-center gap-3">{c.links.map((link: CmsLink) => <Button key={link.label} link={link} className="landing-secondary" />)}</div>}
  </section>;
}

/** A figure set to "live:<key>" shows the platform's real count; the business count stays hidden until it is meaningful. */
async function Stats({ c }: { c: Content }) {
  const live = (c.items || []).some((s: Content) => String(s.source ?? "").startsWith("live:")) ? await getPlatformStats() : null;
  const items = (c.items || []).flatMap((s: Content) => {
    const key = String(s.source ?? "").startsWith("live:") ? String(s.source).slice(5) : null;
    if (!key) return [s];
    const value = live?.[key as keyof typeof live];
    if (typeof value !== "number" || (key === "businesses" && value < MIN_BUSINESSES_TO_SHOW)) return [];
    return [{ ...s, value: value.toLocaleString("en-US") }];
  });
  if (!items.length) return null;
  return <section className="landing-container landing-section">{c.heading && <h2 className="landing-title mb-2 text-center">{c.heading}</h2>}{c.description && <p className="landing-description mx-auto mb-8 text-center">{c.description}</p>}
    <dl className={`grid gap-4 sm:grid-cols-2 ${items.length === 3 ? "lg:grid-cols-3" : "lg:grid-cols-4"}`}>{items.map((s: Content) => <div key={s.label} className="landing-card p-6 text-center"><dt className="text-sm font-semibold text-foreground">{s.label}</dt><dd className="mt-2 text-3xl font-extrabold tracking-tight text-accent">{s.value}</dd>{s.description && <dd className="mt-2 text-sm text-muted">{s.description}</dd>}</div>)}</dl>
  </section>;
}

function Testimonials({ c, page }: { c: Content; page: CmsPage }) {
  const items = (c.items || []).filter((t: Content) => t.visible !== false);
  if (!items.length) return null;
  return <section className="bg-surface py-12"><div className="landing-container">{c.heading && <h2 className="landing-title mb-8 text-center">{c.heading}</h2>}
    <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">{items.map((t: Content) => <figure key={t.name + t.quote.slice(0, 20)} className="landing-card p-6"><blockquote className="text-sm leading-6 text-foreground">“{t.quote}”</blockquote><figcaption className="mt-4 flex items-center gap-3">{t.image && <span className="relative h-10 w-10 overflow-hidden rounded-full bg-surface"><Img media={t.image} page={page} fill sizes="40px" className="object-cover" /></span>}<span><span className="block text-sm font-semibold">{t.name}</span><span className="block text-xs text-muted">{[t.role, t.company].filter(Boolean).join(", ")}</span></span></figcaption></figure>)}</div>
  </div></section>;
}

function Faq({ c }: { c: Content }) {
  const items = (c.items || []).filter((f: Content) => f.visible !== false);
  return <section className="landing-container pb-10 pt-4"><h2 className="mb-2 text-2xl font-bold text-foreground">{c.heading || "Frequently asked questions"}</h2>{c.description && <p className="mb-5 text-sm text-muted">{c.description}</p>}
    <div className="divide-y divide-border rounded-lg border border-border bg-white">{items.map((f: Content) => <details key={f.question} className="px-5 py-4"><summary className="cursor-pointer rounded-lg text-sm font-semibold text-foreground focus-visible:outline-2 focus-visible:outline-primary">{f.question}</summary><RichText blocks={f.answer} className="mt-3 max-w-3xl space-y-2 text-sm leading-6 text-muted" /></details>)}</div>
  </section>;
}

function Cta({ c }: { c: Content }) {
  if (c.background === "brand" && !c.secondary_cta && (!c.primary_cta || c.primary_cta.href === "app:/register")) {
    return <CallToAction title={c.heading} description={c.description || undefined} />;
  }
  const dark = c.background !== "light";
  return <section className="landing-container pb-0 pt-7"><div className={`rounded-lg px-6 py-6 sm:px-8 lg:px-10 lg:py-7 ${dark ? "bg-[var(--primary-active)] text-white" : "border border-border bg-primary/5"}`}>
    <h2 className={`text-[clamp(1.75rem,2.7vw,2.25rem)] font-extrabold leading-tight tracking-tight ${dark ? "text-white" : "text-foreground"}`}>{c.heading}</h2>
    {c.description && <p className={`mt-2 max-w-[480px] text-sm leading-relaxed ${dark ? "text-white/80" : "text-muted"}`}>{c.description}</p>}
    <div className="mt-4 flex flex-wrap gap-3">{c.primary_cta && <CmsAnchor href={c.primary_cta.href} className={dark ? "inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-white px-6 py-3 text-sm font-bold text-[var(--primary-active)] hover:bg-surface" : "landing-button"}>{c.primary_cta.label} <ArrowRight size={16} /></CmsAnchor>}{c.secondary_cta && <CmsAnchor href={c.secondary_cta.href} className={dark ? "inline-flex min-h-11 items-center justify-center rounded-lg border border-white/40 px-6 py-3 text-sm font-bold text-white hover:bg-white/10" : "landing-secondary"}>{c.secondary_cta.label}</CmsAnchor>}</div>
  </div></section>;
}

function LogoStrip({ c, page }: { c: Content; page: CmsPage }) {
  return <section className="landing-container py-8">{c.heading && <p className="mb-5 text-center text-xs font-semibold uppercase tracking-wide text-muted">{c.heading}</p>}
    <ul className="flex flex-wrap items-center justify-center gap-8">{(c.items || []).map((logo: Content) => { const body = <>{logo.image ? <span className="relative block h-16 w-28"><Img media={logo.image} page={page} fill sizes="112px" className="object-contain" /></span> : <span className="text-sm font-semibold">{logo.name}</span>}{logo.caption && <span className="mt-2 block text-center text-xs text-muted">{logo.caption}</span>}</>; return <li key={logo.name} title={logo.name}>{logo.href ? <CmsAnchor href={logo.href}>{body}</CmsAnchor> : body}</li>; })}</ul>
  </section>;
}

export const proseClass = "space-y-5 text-[15px] leading-relaxed text-foreground/80 [&_h2]:mt-8 [&_h2]:text-xl [&_h2]:font-bold [&_h2]:text-foreground [&_li]:mb-2 [&_ul]:list-disc [&_ul]:pl-6";

function RichTextSection({ c }: { c: Content }) {
  return <section className="landing-section px-5 sm:px-8"><div className="mx-auto max-w-3xl">{c.heading && <h2 className="landing-title mb-6">{c.heading}</h2>}<RichText blocks={c.body} className={proseClass} /></div></section>;
}

function Contact({ c }: { c: Content }) {
  return <section className="landing-container landing-section grid gap-10 lg:grid-cols-[0.9fr_1.1fr]"><div>{c.heading && <h2 className="landing-title">{c.heading}</h2>}{c.description && <p className="landing-description">{c.description}</p>}
    <dl className="mt-6 space-y-3">{(c.details || []).map((d: Content) => <div key={d.label}><dt className="text-xs font-semibold uppercase tracking-wide text-muted">{d.label}</dt><dd className="mt-1 text-sm font-medium">{d.href ? <CmsAnchor href={d.href} className="text-accent hover:underline">{d.value}</CmsAnchor> : d.value}</dd></div>)}</dl></div>
    <ContactForm /></section>;
}

function StepsSection({ c }: { c: Content }) {
  return <>
    <section className="border-b border-border bg-primary/5"><div className="landing-container py-10"><h1 className="max-w-3xl text-4xl font-bold leading-tight tracking-tight text-foreground sm:text-5xl">{c.headline}</h1>{c.intro && <p className="mt-5 max-w-xl text-base leading-7 text-muted">{c.intro}</p>}</div></section>
    {!!c.steps?.length && <section className="landing-container py-10 lg:py-12"><div className="grid gap-4 md:grid-cols-3">{c.steps.map((step: Content, index: number) => <article key={step.title} className="rounded-lg border border-border bg-white p-5"><span className="mb-4 inline-flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10 text-sm font-semibold text-accent">{index + 1}</span><h2 className="text-base font-semibold text-foreground">{step.title}</h2><p className="mt-2 text-sm leading-6 text-muted">{step.description}</p></article>)}</div></section>}
    {c.note && <section className="border-y border-border bg-surface"><div className="landing-container py-10"><p className="max-w-3xl text-sm leading-6 text-muted">{c.note}</p></div></section>}
  </>;
}

async function Pricing({ c }: { c: Content }) {
  const pricing = await fetchPricing();
  const has = !!pricing?.plans.length;
  return <section className="landing-container landing-section">{(c.heading || c.description) && <div className="mx-auto mb-8 max-w-3xl text-center">{c.eyebrow && <Eyebrow>{c.eyebrow}</Eyebrow>}{c.heading && <h2 className="landing-title">{c.heading}</h2>}{c.description && <p className="landing-description mx-auto">{c.description}</p>}</div>}
    {has ? <PricingPlans pricing={pricing!} /> : <p className="text-center text-sm text-muted">Pricing is loading. Please try again shortly.</p>}
    {!!c.notes?.length && <ul className="mx-auto mt-6 max-w-3xl list-disc space-y-1 pl-6 text-sm text-muted">{c.notes.map((n: string) => <li key={n}>{n}</li>)}</ul>}
  </section>;
}

/** Every product or industry page, as cards (the built-in /products and /industries listing). */
function Directory({ industry }: { industry: boolean }) {
  return <section className="landing-container grid gap-4 py-10 sm:grid-cols-2 lg:grid-cols-3">{(industry ? industries : products).map(item => { const Icon = item.icon; return <Link key={item.id} href={item.href} className="rounded-lg border border-border bg-white p-6 transition-colors hover:border-primary"><Icon size={24} className="mb-5 text-accent" /><h2 className="text-lg font-semibold text-foreground">{item.title}</h2><p className="mt-2 text-sm leading-6 text-muted">{item.description}</p><span className="mt-5 inline-flex items-center gap-2 text-sm font-medium text-accent">Explore {industry ? "industry" : "product"}<ArrowRight size={15} /></span></Link>; })}</section>;
}

async function Component({ c }: { c: Content }) {
  switch (c.name) {
    case "industry_showcase": return <IndustryShowcase />;
    case "product_directory": case "industry_directory": return <Directory industry={c.name === "industry_directory"} />;
    case "global_reach": return <GlobalReach />;
    case "global_reach_strip": return <GlobalReach variant="strip" />;
    case "trust_badges": return <section className="landing-container py-8"><TrustBadges /></section>;
    case "feature_showcase": return <FeatureShowcaseTabs />;
    case "product_demo": return <ProductDemo />;
    case "contact_form_component": return <section className="landing-container landing-section"><ContactForm /></section>;
    case "pricing_plans": case "plan_comparison": {
      const pricing = await fetchPricing();
      if (!pricing?.plans.length) return null;
      return <section className="landing-container landing-section">{c.heading && <h2 className="landing-title mb-6 text-center">{c.heading}</h2>}{c.name === "pricing_plans" ? <PricingPlans pricing={pricing} /> : <PlanComparison pricing={pricing} currency={pricing.currencies.includes("RWF") ? "RWF" : pricing.currencies[0]} />}</section>;
    }
    case "trust_band": return <section aria-label="Global reach and security" className="bg-primary/5 py-6"><div className="landing-container grid items-center gap-6 md:grid-cols-[1.2fr_0.9fr_1fr]"><GlobalReach variant="summary" /><div className="border-border text-center md:border-x md:px-5"><Image src="/certifications/rra-logo.jpg" alt="Rwanda Revenue Authority" width={93} height={93} className="mx-auto h-20 w-20 object-contain" /><h3 className="mt-2 text-xs font-semibold">Rwanda Revenue Authority</h3><p className="mt-1 text-xs leading-relaxed text-muted">Rwanda tax calculations and reporting.</p></div><TrustBadges inline /></div><CallToAction /></section>;
    default: return null;
  }
}

export function CmsSections({ page, skip = [] }: { page: CmsPage; skip?: string[] }) {
  const sections = page.sections.filter(s => !skip.includes(s.type));
  const firstHeroId = sections.find(s => s.type === "hero")?.id;
  return <>{sections.map((section: CmsSection) => {
    const c = section.content as Content;
    const block = renderSection(section, c, page, section.id === firstHeroId);
    // An anchor lets links such as /company#about land on the section.
    return c.anchor ? <div key={section.id} id={String(c.anchor)} className="scroll-mt-20">{block}</div> : block;
  })}</>;
}

function renderSection(section: CmsSection, c: Content, page: CmsPage, firstHero: boolean): ReactNode {
    switch (section.type) {
      case "hero": return c.variant === "home" ? <HomeHero key={section.id} c={c} page={page} /> : <PageHeroSection key={section.id} c={c} page={page} first={firstHero} />;
      case "media_split": return <MediaSplit key={section.id} c={c} page={page} />;
      case "feature_grid": return <FeatureGrid key={section.id} c={c} page={page} />;
      case "stats": return <Stats key={section.id} c={c} />;
      case "testimonials": return <Testimonials key={section.id} c={c} page={page} />;
      case "faq": return <Faq key={section.id} c={c} />;
      case "cta": return <Cta key={section.id} c={c} />;
      case "logo_strip": return <LogoStrip key={section.id} c={c} page={page} />;
      case "rich_text": return <RichTextSection key={section.id} c={c} />;
      case "contact": return <Contact key={section.id} c={c} />;
      case "pricing_intro": return <Pricing key={section.id} c={c} />;
      case "component": return <Component key={section.id} c={c} />;
      case "steps": return <StepsSection key={section.id} c={c} />;
      default: return null;
    }
}
