"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Archive, ArrowDown, Download, ArrowLeft, ArrowUp, CircleDot, Copy, ExternalLink, Eye, EyeOff, GripVertical, Lock, Monitor, PanelRightClose, Plus, RefreshCw, RotateCcw, Send, Smartphone, Trash2, Undo2 } from "lucide-react";
import { websiteApi, type JsonSchema, type WebPage, type WebRevision, type WebSection } from "@/lib/api";
import { errorText, usePageRevisions, useSectionTypes, useWebPage, useWebsiteMutation } from "@/lib/website/hooks";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { Button, buttonVariants } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Field, Input, Textarea } from "@/components/ui/Form";
import { TabStrip } from "@/components/ui/TabStrip";
import { SchemaForm, emptyValue } from "@/components/website/SchemaForm";
import { MediaField } from "@/components/website/MediaPicker";
import { RevisionRow } from "@/components/website/History";
import { PublishDialog } from "@/components/website/PublishDialog";
import { SECTION_TYPES, sectionLabel, sectionSummary } from "@/components/website/sectionTypes";
import { Flash, GROUP_LABEL, StatusBadge, websiteLink, when } from "@/components/website/shared";
import { siteConfig } from "@/lib/config";

type Tab = "sections" | "details" | "versions";
type Confirm = { title: string; message: string; label: string; danger?: boolean; run: () => Promise<unknown> } | null;
type Run = (fn: () => Promise<unknown>, done?: string) => Promise<void>;

export default function WebsitePageEditor() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data: page, isLoading, isError, refetch } = useWebPage(id);
  const [tab, setTab] = useState<Tab>("sections");
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");
  const [confirm, setConfirm] = useState<Confirm>(null);
  const [publishing, setPublishing] = useState(false);
  const [showPreview, setShowPreview] = useState(false);
  const act = useWebsiteMutation((fn: () => Promise<unknown>) => fn());
  const run: Run = async (fn, done) => {
    setError(""); setOk("");
    try { await act.mutateAsync(fn); if (done) setOk(done); } catch (e) { setError(errorText(e)); }
  };

  if (isLoading) return <PageLoader variant="compact" />;
  if (isError || !page) return <ErrorState message="Could not load this page." onRetry={() => void refetch()} />;
  const system = page.kind === "system";
  const archived = page.status === "archived";
  const needsPublish = !archived && (page.pending_changes || page.status !== "published");

  const openPreviewTab = async () => {
    setError("");
    // Open the tab on the click (pop-up blockers allow only that), then point it at the signed preview link.
    const win = window.open("about:blank", "_blank");
    try {
      const url = await previewUrl(page.id);
      if (win) { win.opener = null; win.location.href = url; } else window.location.href = url;
    } catch (e) { win?.close(); setError(errorText(e, "Could not open the preview.")); }
  };

  const pageActions = {
    unpublish: () => setConfirm({ title: "Unpublish this page?", message: "It disappears from the website until you publish it again. Its versions are kept.", label: "Unpublish", run: () => websiteApi.pageAction(page.id, "unpublish") }),
    archive: () => setConfirm({ title: "Archive this page?", message: "It is removed from the website and hidden from the list. You can restore it later.", label: "Archive", run: () => websiteApi.pageAction(page.id, "archive") }),
    remove: () => setConfirm({ title: "Delete this page?", message: "It has never been published. The draft and its sections are deleted permanently.", label: "Delete", danger: true, run: async () => { await websiteApi.deletePage(page.id); router.push("/website/pages"); } }),
  };

  const editor = (
    <div className="min-w-0 flex-1 space-y-4">
      <TabStrip label="Page editor" items={([["sections", `Sections (${page.sections.length})`], ["details", "Details & SEO"], ["versions", "Versions"]] as const).map(([k, l]) => ({ key: k, label: l, active: tab === k, onSelect: () => setTab(k) }))} />
      {tab === "sections" && <SectionsEditor page={page} run={run} busy={act.isPending} onDelete={(s) => setConfirm({ title: "Delete this section?", message: `"${s.title || sectionLabel(s.type)}" is removed from the draft. The live page keeps it until you publish.`, label: "Delete", danger: true, run: () => websiteApi.deleteSection(page.id, s.id) })} />}
      {tab === "details" && <DetailsEditor key={page.updated_at} page={page} run={run} busy={act.isPending} actions={pageActions} />}
      {tab === "versions" && <Versions page={page} onRestore={(r) => setConfirm({ title: `Restore version ${r.version}?`, message: "That version is published again as a new version. Your current draft is replaced by it.", label: "Restore and publish", run: () => websiteApi.restoreRevision(page.id, r.version, true) })} />}
    </div>
  );

  return (
    <div className="space-y-4">
      <PageHeader
        back={<Link href="/website/pages" aria-label="Back to pages" className={buttonVariants({ variant: "ghost", size: "icon" })}><ArrowLeft size={16} /></Link>}
        title={page.title}
        subtitle={<span className="inline-flex flex-wrap items-center gap-2">{system && <Lock size={12} aria-label="Built-in page" />}<span>{page.path}</span><span aria-hidden>·</span><span>{GROUP_LABEL[page.group]}</span><StatusBadge status={page.status} pending={page.pending_changes} /></span>}
        actions={archived
          ? <Button onClick={() => run(() => websiteApi.pageAction(page.id, "restore"), "Page restored as a draft.")}><RotateCcw size={14} /> Restore page</Button>
          : <>
            {page.status === "published" && <a href={websiteLink(page.path)} target="_blank" rel="noopener noreferrer" className={buttonVariants({ variant: "ghost" })}><ExternalLink size={14} /> View live</a>}
            <Button variant="outline" className="hidden xl:inline-flex" aria-pressed={showPreview} onClick={() => setShowPreview((v) => !v)}>{showPreview ? <><PanelRightClose size={14} /> Hide preview</> : <><Monitor size={14} /> Live preview</>}</Button>
            <Button variant="outline" className={showPreview ? "xl:hidden" : ""} onClick={openPreviewTab}><Eye size={14} /> Preview</Button>
            <Button disabled={!needsPublish || act.isPending} onClick={() => setPublishing(true)}><Send size={14} /> Publish</Button>
          </>} />

      {needsPublish && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-amber-500/30 bg-amber-500/5 px-4 py-2.5 text-[13px]">
          <CircleDot size={15} className="text-amber-600" aria-hidden />
          <p className="min-w-0 flex-1">{page.status === "published" ? "You have changes that visitors don't see yet." : page.published_version ? "This page is not on the website. Publish to put it back." : system ? "Not published here yet: the website shows its built-in version." : "This page is a draft. Visitors can't see it yet."}</p>
          <Button size="sm" onClick={() => setPublishing(true)}><Send size={13} /> Publish{page.status === "published" ? " changes" : ""}</Button>
        </div>
      )}
      {error && <Flash tone="error">{error}</Flash>}
      {ok && <Flash tone="ok">{ok}</Flash>}

      {showPreview ? <div className="flex items-start gap-4">{editor}<PreviewPane page={page} onClose={() => setShowPreview(false)} /></div> : editor}

      <ConfirmDialog open={!!confirm} title={confirm?.title ?? ""} message={confirm?.message ?? ""} confirmLabel={confirm?.label} danger={confirm?.danger}
        onCancel={() => setConfirm(null)} onConfirm={() => { const c = confirm; setConfirm(null); if (c) void run(c.run, "Done."); }} />
      <PublishDialog open={publishing} onClose={() => setPublishing(false)} onPublish={(note) => { setPublishing(false); void run(() => websiteApi.pageAction(page.id, "publish", note), "Published. Visitors see it within a minute."); }} />
    </div>
  );
}

async function previewUrl(pageId: string) {
  const { data } = await websiteApi.previewToken(pageId);
  return `${siteConfig.websiteUrl}/preview?token=${encodeURIComponent(data.token)}`;
}

/** The draft as it will look, beside the editor; it reloads after every saved change. */
function PreviewPane({ page, onClose }: { page: WebPage; onClose: () => void }) {
  const [url, setUrl] = useState("");
  const [device, setDevice] = useState<"desktop" | "mobile">("desktop");
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => { previewUrl(page.id).then((u) => { setUrl(u); setFailed(false); }).catch(() => setFailed(true)); }, [page.id]);
  const stamp = `${page.updated_at}|${page.sections.map((s) => `${s.id}:${s.updated_at}:${s.visible}`).join(",")}`;
  useEffect(load, [load, stamp]);
  return (
    <aside aria-label="Live preview" className="sticky top-20 hidden w-[44%] flex-shrink-0 overflow-hidden rounded-xl border border-border bg-card xl:block">
      <div className="flex items-center gap-1 border-b border-border px-3 py-2">
        <p className="mr-auto text-[12.5px] font-semibold">Preview <span className="font-normal text-muted">· draft</span></p>
        <Button size="icon-sm" variant={device === "desktop" ? "secondary" : "ghost"} aria-label="Desktop width" aria-pressed={device === "desktop"} onClick={() => setDevice("desktop")}><Monitor size={13} /></Button>
        <Button size="icon-sm" variant={device === "mobile" ? "secondary" : "ghost"} aria-label="Phone width" aria-pressed={device === "mobile"} onClick={() => setDevice("mobile")}><Smartphone size={13} /></Button>
        <Button size="icon-sm" variant="ghost" aria-label="Reload preview" onClick={load}><RefreshCw size={13} /></Button>
        <Button size="icon-sm" variant="ghost" aria-label="Close preview" onClick={onClose}><PanelRightClose size={13} /></Button>
      </div>
      <div className="flex h-[calc(100vh-11rem)] justify-center overflow-hidden bg-surface">
        {failed ? <p className="self-center px-6 text-center text-[12.5px] text-muted">The preview could not load. Check that the website is running at {siteConfig.websiteUrl}.</p>
          : url ? <iframe key={url} src={url} title="Page preview" className={`h-full border-0 bg-white ${device === "mobile" ? "w-[390px] border-x border-border" : "w-full"}`} />
          : <PageLoader variant="compact" />}
      </div>
    </aside>
  );
}

function SectionsEditor({ page, run, busy, onDelete }: { page: WebPage; run: Run; busy: boolean; onDelete: (s: WebSection) => void }) {
  const { data: types } = useSectionTypes();
  const [editing, setEditing] = useState<WebSection | null>(null);
  const [addAt, setAddAt] = useState<number | null>(null);
  const [dragged, setDragged] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const ids = page.sections.map((s) => s.id);
  const reorder = (next: string[]) => run(() => websiteApi.reorderSections(page.id, next));
  const move = (i: number, d: number) => { const next = [...ids]; [next[i], next[i + d]] = [next[i + d], next[i]]; void reorder(next); };
  const disabled = busy || page.status === "archived";
  const Insert = ({ at }: { at: number }) => disabled ? null : (
    <div className="group/insert relative flex h-3 items-center justify-center">
      <span aria-hidden className="absolute inset-x-4 top-1/2 h-px bg-accent opacity-0 transition-opacity group-hover/insert:opacity-60 group-focus-within/insert:opacity-60" />
      <button type="button" onClick={() => setAddAt(at)} className="relative z-10 inline-flex items-center gap-1 rounded-md border border-border bg-card px-2 py-0.5 text-[11px] font-medium text-muted opacity-0 transition-opacity hover:text-accent focus-visible:opacity-100 group-hover/insert:opacity-100"><Plus size={11} /> Add here</button>
    </div>
  );

  return (
    <div>
      {!page.sections.length ? (
        <div className="rounded-xl border border-dashed border-border bg-card">{page.kind === "system"
          ? <EmptyState icon={Download} title="This page still shows its built-in content" description="Load what pesaa.io shows today as editable sections. Nothing changes on the website until you publish."
            action={!disabled ? <span className="flex flex-wrap justify-center gap-2"><Button onClick={() => run(() => websiteApi.loadBuiltIn(page.id), "Built-in content loaded as a draft. Edit it, preview, then publish.")}><Download size={14} /> Load the built-in content</Button><Button variant="outline" onClick={() => setAddAt(0)}><Plus size={14} /> Start from scratch</Button></span> : undefined} />
          : <EmptyState title="This page has no sections yet" description="Sections are the blocks a page is made of: a hero, text, images, questions…" action={!disabled ? <Button onClick={() => setAddAt(0)}><Plus size={14} /> Add the first section</Button> : undefined} />}</div>
      ) : (
        <ol aria-label="Sections, in page order">
          {page.sections.map((s, i) => {
            const Icon = SECTION_TYPES[s.type]?.icon ?? Plus;
            return (
              <li key={s.id}>
                {i > 0 && <Insert at={i} />}
                <div draggable={!disabled} onDragStart={() => setDragged(s.id)} onDragEnd={() => { setDragged(null); setOver(null); }}
                  onDragOver={(e) => { if (dragged && dragged !== s.id) { e.preventDefault(); setOver(s.id); } }} onDragLeave={() => setOver((o) => (o === s.id ? null : o))}
                  onDrop={(e) => { e.preventDefault(); setOver(null); if (!dragged || dragged === s.id) return; const next = ids.filter((x) => x !== dragged); next.splice(next.indexOf(s.id) + (ids.indexOf(dragged) < i ? 1 : 0), 0, dragged); setDragged(null); void reorder(next); }}
                  className={`group flex items-center gap-3 rounded-xl border bg-card p-3 transition-colors ${dragged === s.id ? "opacity-50" : ""} ${over === s.id ? "border-accent" : "border-border hover:border-accent/50"} ${s.visible ? "" : "border-dashed"}`}>
                  <GripVertical size={16} className={`flex-shrink-0 text-muted ${disabled ? "opacity-30" : "cursor-grab"}`} aria-hidden />
                  <span className={`flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg ${s.visible ? "bg-accent/10 text-accent" : "bg-surface text-muted"}`}><Icon size={17} aria-hidden /></span>
                  <button type="button" disabled={disabled} onClick={() => setEditing(s)} className="min-w-0 flex-1 rounded-md text-left focus-visible:outline-2 focus-visible:outline-accent">
                    <span className="flex items-center gap-2"><span className="truncate text-[13px] font-semibold">{s.title || sectionLabel(s.type)}</span>{!s.visible && <span className="rounded bg-surface px-1.5 py-0.5 text-[10.5px] font-medium text-muted">Hidden</span>}</span>
                    <span className="block truncate text-[12px] text-muted">{sectionLabel(s.type)} · {sectionSummary(s)}</span>
                  </button>
                  <div className="flex flex-shrink-0 items-center gap-0.5">
                    <Button size="icon-sm" variant="ghost" aria-label="Move up" title="Move up" disabled={disabled || i === 0} onClick={() => move(i, -1)}><ArrowUp size={13} /></Button>
                    <Button size="icon-sm" variant="ghost" aria-label="Move down" title="Move down" disabled={disabled || i === ids.length - 1} onClick={() => move(i, 1)}><ArrowDown size={13} /></Button>
                    <Button size="icon-sm" variant="ghost" aria-label={s.visible ? "Hide on the website" : "Show on the website"} title={s.visible ? "Hide" : "Show"} disabled={disabled} onClick={() => run(() => websiteApi.updateSection(page.id, s.id, { visible: !s.visible }))}>{s.visible ? <EyeOff size={13} /> : <Eye size={13} />}</Button>
                    <Button size="icon-sm" variant="ghost" aria-label="Duplicate" title="Duplicate" disabled={disabled} onClick={() => run(() => websiteApi.duplicateSection(page.id, s.id), "Section duplicated. The copy is hidden until you show it.")}><Copy size={13} /></Button>
                    <Button size="icon-sm" variant="ghost" aria-label="Delete" title="Delete" disabled={disabled} onClick={() => onDelete(s)}><Trash2 size={13} /></Button>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      )}
      {!!page.sections.length && !disabled && <button type="button" onClick={() => setAddAt(page.sections.length)} className="mt-3 flex w-full items-center justify-center gap-1.5 rounded-xl border border-dashed border-border py-3 text-[13px] font-medium text-muted transition-colors hover:border-accent hover:text-accent focus-visible:outline-2 focus-visible:outline-accent"><Plus size={14} /> Add section</button>}
      {editing && types?.[editing.type] && <SectionDialog key={editing.id} page={page} section={editing} schema={types[editing.type]} onClose={() => setEditing(null)} />}
      <AddSectionDialog open={addAt !== null} types={types} onClose={() => setAddAt(null)} onAdd={(type) => {
        const at = addAt ?? page.sections.length;
        setAddAt(null);
        void run(() => websiteApi.addSection(page.id, { type, title: sectionLabel(type), position: at, content: types?.[type] ? emptyValue(types[type], types[type]) : {} }), "Section added. Click it to fill it in.");
      }} />
    </div>
  );
}

function AddSectionDialog({ open, types, onClose, onAdd }: { open: boolean; types?: Record<string, JsonSchema>; onClose: () => void; onAdd: (type: string) => void }) {
  return (
    <Drawer open={open} onClose={onClose} side="center" size="wide" title="Add a section" description="Choose a block. It is added as a draft; fill it in, then publish.">
      <ul className="grid gap-2 p-5 sm:grid-cols-2 lg:grid-cols-3">
        {Object.keys(types ?? {}).map((t) => { const Icon = SECTION_TYPES[t]?.icon ?? Plus; return (
          <li key={t}><button type="button" onClick={() => onAdd(t)} className="flex h-full w-full items-start gap-3 rounded-lg border border-border bg-card p-3 text-left transition-colors hover:border-accent hover:bg-accent/5 focus-visible:outline-2 focus-visible:outline-accent">
            <span className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg bg-accent/10 text-accent"><Icon size={17} aria-hidden /></span>
            <span><span className="block text-[13px] font-semibold">{sectionLabel(t)}</span><span className="mt-0.5 block text-[12px] text-muted">{SECTION_TYPES[t]?.help}</span></span>
          </button></li>
        ); })}
      </ul>
    </Drawer>
  );
}

function SectionDialog({ page, section, schema, onClose }: { page: WebPage; section: WebSection; schema: JsonSchema; onClose: () => void }) {
  const [title, setTitle] = useState(section.title);
  const [content, setContent] = useState<Record<string, unknown>>(section.content);
  const [error, setError] = useState("");
  const save = useWebsiteMutation(() => websiteApi.updateSection(page.id, section.id, { title, content }));
  const dirty = useMemo(() => title !== section.title || JSON.stringify(content) !== JSON.stringify(section.content), [title, content, section]);
  return (
    <Drawer open onClose={onClose} side="center" size="wide" dirty={dirty} title={`Edit: ${sectionLabel(section.type)}`} description="Saved as a draft. Publish the page to show it on the website."
      footer={<div className="flex items-center justify-end gap-2">{error && <p role="alert" className="mr-auto text-[12.5px] text-red-600">{error}</p>}<Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!dirty || save.isPending} onClick={async () => {
        setError("");
        try { await save.mutateAsync(undefined as never); onClose(); } catch (e) { setError(errorText(e, "Could not save this section.")); }
      }}>{save.isPending ? "Saving…" : "Save draft"}</Button></div>}>
      <div className="space-y-4 p-5">
        <Field label="Section name (only shown here)"><Input maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
        <SchemaForm schema={schema} value={content} onChange={setContent} />
      </div>
    </Drawer>
  );
}

function DetailsEditor({ page, run, busy, actions }: { page: WebPage; run: Run; busy: boolean; actions: { unpublish: () => void; archive: () => void; remove: () => void } }) {
  const [title, setTitle] = useState(page.title);
  const [path, setPath] = useState(page.path);
  const [description, setDescription] = useState(page.description ?? "");
  const [seo, setSeo] = useState(page.seo);
  const [meta, setMeta] = useState(page.meta);
  const card = page.group !== "page" && page.group !== "legal";
  const save = () => run(() => websiteApi.updatePage(page.id, { title, description: description || null, seo, meta, ...(page.kind === "custom" && path !== page.path ? { path } : {}) }), "Saved as a draft. Publish to show it on the website.");
  return (
    <div className="space-y-4">
      <section className="grid gap-4 rounded-xl border border-border bg-card p-5 sm:grid-cols-2">
        <h2 className="text-sm font-bold sm:col-span-2">Page</h2>
        <Field label="Title" required><Input maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
        <Field label="Address" hint={page.kind === "system" ? "Built-in pages keep their address." : "Changing it breaks links to the old address."}><Input value={path} disabled={page.kind === "system"} maxLength={200} onChange={(e) => setPath(e.target.value.toLowerCase())} /></Field>
        <Field label="Short description" className="sm:col-span-2" hint={page.group === "legal" ? "Shown under the title, e.g. “Last updated: 14 September 2026”." : "Used in listings and as the default search-engine description."}><Textarea rows={2} maxLength={600} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
      </section>
      {card && <section className="grid gap-4 rounded-xl border border-border bg-card p-5 sm:grid-cols-2">
        <h2 className="text-sm font-bold sm:col-span-2">Listing card</h2>
        {page.group === "post" && <><Field label="Category"><Input maxLength={200} value={meta.category ?? ""} onChange={(e) => setMeta({ ...meta, category: e.target.value })} /></Field>
          <Field label="Reading time" hint="e.g. 5 min read"><Input maxLength={30} value={meta.read_time ?? ""} onChange={(e) => setMeta({ ...meta, read_time: e.target.value })} /></Field></>}
        <Field label="Excerpt" className="sm:col-span-2"><Textarea rows={2} maxLength={600} value={meta.excerpt ?? ""} onChange={(e) => setMeta({ ...meta, excerpt: e.target.value })} /></Field>
        <Field label="Icon (Lucide name)" hint="e.g. ShoppingCart"><Input maxLength={41} value={meta.icon ?? ""} onChange={(e) => setMeta({ ...meta, icon: e.target.value || null })} /></Field>
        <div className="sm:col-span-2"><MediaField label="Card image" value={meta.image} onChange={(v) => setMeta({ ...meta, image: v })} /></div>
      </section>}
      <section className="grid gap-4 rounded-xl border border-border bg-card p-5 sm:grid-cols-2">
        <h2 className="text-sm font-bold sm:col-span-2">Search engines and sharing</h2>
        <Field label="SEO title" hint={`${(seo.title ?? "").length}/60 recommended. Empty: the page title.`}><Input maxLength={200} value={seo.title ?? ""} onChange={(e) => setSeo({ ...seo, title: e.target.value })} /></Field>
        <Field label="Canonical address" hint="Only if another https:// address is the original."><Input maxLength={300} value={seo.canonical ?? ""} onChange={(e) => setSeo({ ...seo, canonical: e.target.value || null })} /></Field>
        <Field label="SEO description" className="sm:col-span-2" hint={`${(seo.description ?? "").length}/160 recommended. Empty: the short description.`}><Textarea rows={2} maxLength={600} value={seo.description ?? ""} onChange={(e) => setSeo({ ...seo, description: e.target.value })} /></Field>
        <Field label="Social title"><Input maxLength={200} value={seo.og_title ?? ""} onChange={(e) => setSeo({ ...seo, og_title: e.target.value })} /></Field>
        <Field label="Social description"><Input maxLength={600} value={seo.og_description ?? ""} onChange={(e) => setSeo({ ...seo, og_description: e.target.value })} /></Field>
        <div className="sm:col-span-2"><MediaField label="Social image (1200 × 630)" value={seo.og_image} onChange={(v) => setSeo({ ...seo, og_image: v })} /></div>
        <label className="flex items-center gap-2 text-[13px] sm:col-span-2"><input type="checkbox" className="h-4 w-4 accent-[var(--primary)]" checked={seo.index !== false} onChange={(e) => setSeo({ ...seo, index: e.target.checked })} />Let search engines index this page (and list it in the sitemap)</label>
      </section>
      <div className="flex justify-end"><Button disabled={busy || !title.trim()} onClick={save}>Save draft</Button></div>
      {page.status !== "archived" && <section className="space-y-3 rounded-xl border border-border bg-card p-5">
        <h2 className="text-sm font-bold">Page status</h2>
        {page.kind === "system" ? <p className="flex items-center gap-2 text-[13px] text-muted"><Lock size={13} aria-hidden /> Built-in page: it keeps its address and stays on the website. Until it is published here, the website shows its built-in version.</p> : <>
          <p className="text-[13px] text-muted">{page.status === "published" ? `Live since ${when(page.published_at)}.` : page.published_version ? "Not on the website. Its published versions are kept." : "Never published."}</p>
          <div className="flex flex-wrap gap-2">
            {page.status === "published" && <Button variant="outline" onClick={actions.unpublish}><Undo2 size={14} /> Unpublish</Button>}
            {page.status !== "published" && <Button variant="outline" onClick={actions.archive}><Archive size={14} /> Archive</Button>}
            {!page.published_version && <Button variant="destructive" onClick={actions.remove}><Trash2 size={14} /> Delete page</Button>}
          </div>
        </>}
      </section>}
    </div>
  );
}

function Versions({ page, onRestore }: { page: WebPage; onRestore: (r: WebRevision) => void }) {
  const { data, isLoading } = usePageRevisions(page.id);
  return (
    <div className="rounded-xl border border-border bg-card px-5 py-2">
      {isLoading ? <PageLoader variant="compact" /> : !data?.length ? <EmptyState title="Not published yet" description="Each publish is kept here and can be restored." />
        : <ul className="divide-y divide-border">{data.map((r) => <RevisionRow key={r.id} r={{ ...r, entity_type: "page", title: `Version ${r.version}` }} onRestore={onRestore} />)}</ul>}
      {data?.length ? <p className="pb-2 text-[11.5px] text-muted">Last published {when(page.published_at)}.</p> : null}
    </div>
  );
}
