"use client";

import { useState } from "react";
import { Plus, Send, Trash2 } from "lucide-react";
import { websiteApi, type WebSettings } from "@/lib/api";
import { errorText, useWebSettings, useWebsiteMutation } from "@/lib/website/hooks";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { ErrorState } from "@/components/ui/EmptyState";
import { Button } from "@/components/ui/Button";
import { Badge } from "@/components/ui/Badge";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { MediaField } from "@/components/website/MediaPicker";
import { PublishDialog } from "@/components/website/PublishDialog";
import { SiteVersions } from "@/components/website/SiteVersions";
import { Flash } from "@/components/website/shared";

const NETWORKS = ["linkedin", "x", "facebook", "instagram", "youtube", "tiktok", "github", "whatsapp"];
const NETWORK_LABEL: Record<string, string> = { linkedin: "LinkedIn", x: "X", facebook: "Facebook", instagram: "Instagram", youtube: "YouTube", tiktok: "TikTok", github: "GitHub", whatsapp: "WhatsApp" };

export default function WebsiteContentPage() {
  const { data, isLoading, isError, refetch } = useWebSettings();
  if (isLoading) return <PageLoader variant="compact" />;
  if (isError || !data) return <ErrorState message="Could not load the global content." onRetry={() => void refetch()} />;
  return <ContentForm key={JSON.stringify(data.content)} initial={data.content} pending={data.pending_changes} live={data.published_version} />;
}

function ContentForm({ initial, pending, live }: { initial: WebSettings; pending: boolean; live: number | null }) {
  const [s, setS] = useState<WebSettings>(initial);
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");
  const [publishing, setPublishing] = useState(false);
  const save = useWebsiteMutation(() => websiteApi.updateSettings(s));
  const publish = useWebsiteMutation((note: string) => websiteApi.publishSite("settings", note));
  const dirty = JSON.stringify(s) !== JSON.stringify(initial);
  const set = <K extends keyof WebSettings>(k: K, v: WebSettings[K]) => setS({ ...s, [k]: v });
  const wrap = async (fn: () => Promise<unknown>, done: string) => { setError(""); setOk(""); try { await fn(); setOk(done); } catch (e) { setError(errorText(e)); } };

  return (
    <div className="space-y-4">
      <PageHeader title="Global content" subtitle="Company details, contact information, social links, the announcement bar and the default search settings, shown across the website."
        actions={<>{pending ? <Badge tone="blue">Unpublished changes</Badge> : live ? <Badge tone="green" dot>Live: version {live}</Badge> : null}
          <Button variant="outline" disabled={!dirty || save.isPending} onClick={() => wrap(() => save.mutateAsync(undefined as never), "Saved as a draft.")}>{save.isPending ? "Saving…" : "Save draft"}</Button>
          <Button disabled={dirty || !pending} title={dirty ? "Save the draft first" : undefined} onClick={() => setPublishing(true)}><Send size={14} /> Publish</Button></>} />
      {error && <Flash tone="error">{error}</Flash>}
      {ok && <Flash tone="ok">{ok}</Flash>}

      <section className="grid gap-4 rounded-xl border border-border bg-card p-5 sm:grid-cols-2">
        <h2 className="text-sm font-bold sm:col-span-2">Company</h2>
        <Field label="Company name"><Input maxLength={200} value={s.company_name} onChange={(e) => set("company_name", e.target.value)} /></Field>
        <Field label="Tagline" hint="Under the logo in the footer."><Input maxLength={200} value={s.tagline} onChange={(e) => set("tagline", e.target.value)} /></Field>
        <Field label="Description" className="sm:col-span-2"><Textarea rows={2} maxLength={600} value={s.description} onChange={(e) => set("description", e.target.value)} /></Field>
        <Field label="Copyright line" hint="After “© year”." className="sm:col-span-2"><Input maxLength={200} value={s.copyright} onChange={(e) => set("copyright", e.target.value)} /></Field>
      </section>

      <section className="grid gap-4 rounded-xl border border-border bg-card p-5 sm:grid-cols-2">
        <h2 className="text-sm font-bold sm:col-span-2">Contact</h2>
        <Field label="Email"><Input type="email" maxLength={200} value={s.email} onChange={(e) => set("email", e.target.value)} /></Field>
        <Field label="Phone"><Input type="tel" maxLength={40} value={s.phone} onChange={(e) => set("phone", e.target.value)} /></Field>
        <Field label="Address" className="sm:col-span-2"><Input maxLength={600} value={s.address} onChange={(e) => set("address", e.target.value)} /></Field>
        <div className="space-y-2 sm:col-span-2">
          <p className="text-[13px] font-medium">Social links</p>
          {s.socials.map((so, i) => (
            <div key={i} className="grid gap-2 sm:grid-cols-[180px_1fr_auto]">
              <Select aria-label="Network" value={so.network} onChange={(e) => set("socials", s.socials.map((x, j) => (j === i ? { ...x, network: e.target.value } : x)))}>{NETWORKS.map((n) => <option key={n} value={n}>{NETWORK_LABEL[n]}</option>)}</Select>
              <Input aria-label="Profile address" placeholder="https://…" value={so.url} onChange={(e) => set("socials", s.socials.map((x, j) => (j === i ? { ...x, url: e.target.value } : x)))} />
              <Button size="icon-sm" variant="ghost" aria-label="Remove" onClick={() => set("socials", s.socials.filter((_, j) => j !== i))}><Trash2 size={13} /></Button>
            </div>
          ))}
          {s.socials.length < 10 && <Button size="sm" variant="outline" onClick={() => set("socials", [...s.socials, { network: "linkedin", url: "" }])}><Plus size={13} /> Add social link</Button>}
        </div>
      </section>

      <section className="grid gap-4 rounded-xl border border-border bg-card p-5 sm:grid-cols-2">
        <h2 className="text-sm font-bold sm:col-span-2">Announcement bar</h2>
        <label className="flex items-center gap-2 text-[13px] sm:col-span-2"><input type="checkbox" className="h-4 w-4 accent-[var(--primary)]" checked={s.announcement.enabled} onChange={(e) => set("announcement", { ...s.announcement, enabled: e.target.checked })} />Show a bar at the top of every page</label>
        <Field label="Text" className="sm:col-span-2"><Input maxLength={600} value={s.announcement.text} onChange={(e) => set("announcement", { ...s.announcement, text: e.target.value })} /></Field>
        <Field label="Link text"><Input maxLength={200} value={s.announcement.link?.label ?? ""} onChange={(e) => set("announcement", { ...s.announcement, link: e.target.value || s.announcement.link?.href ? { label: e.target.value, href: s.announcement.link?.href ?? "" } : null })} /></Field>
        <Field label="Link" hint="/page, app:/register or https://…"><Input value={s.announcement.link?.href ?? ""} onChange={(e) => set("announcement", { ...s.announcement, link: e.target.value || s.announcement.link?.label ? { label: s.announcement.link?.label ?? "", href: e.target.value } : null })} /></Field>
        <Field label="Style"><Select value={s.announcement.tone} onChange={(e) => set("announcement", { ...s.announcement, tone: e.target.value as WebSettings["announcement"]["tone"] })}><option value="info">Information (navy)</option><option value="success">Success (green)</option><option value="warning">Warning (amber)</option></Select></Field>
      </section>

      <section className="grid gap-4 rounded-xl border border-border bg-card p-5 sm:grid-cols-2">
        <h2 className="text-sm font-bold sm:col-span-2">Default search and sharing</h2>
        <p className="-mt-2 text-[12px] text-muted sm:col-span-2">Used by pages that don&apos;t set their own.</p>
        <Field label="Default title"><Input maxLength={200} value={s.default_seo.title} onChange={(e) => set("default_seo", { ...s.default_seo, title: e.target.value })} /></Field>
        <Field label="Default description"><Input maxLength={600} value={s.default_seo.description} onChange={(e) => set("default_seo", { ...s.default_seo, description: e.target.value })} /></Field>
        <div className="sm:col-span-2"><MediaField label="Default social image (1200 × 630)" value={s.default_seo.og_image} onChange={(v) => set("default_seo", { ...s.default_seo, og_image: v })} /></div>
      </section>

      <SiteVersions kind="settings" />
      <PublishDialog open={publishing} what="the global content" onClose={() => setPublishing(false)} onPublish={(note) => { setPublishing(false); void wrap(() => publish.mutateAsync(note), "Global content published."); }} />
    </div>
  );
}
