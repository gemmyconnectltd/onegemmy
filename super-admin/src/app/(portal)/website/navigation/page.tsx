"use client";

import { useState } from "react";
import { ArrowDown, ArrowUp, Eye, EyeOff, Plus, Send, Trash2 } from "lucide-react";
import { websiteApi, type WebMenu, type WebMenuItem } from "@/lib/api";
import { errorText, useWebMenus, useWebsiteMutation } from "@/lib/website/hooks";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { ErrorState } from "@/components/ui/EmptyState";
import { Button } from "@/components/ui/Button";
import { Badge } from "@/components/ui/Badge";
import { Input } from "@/components/ui/Form";
import { TabStrip } from "@/components/ui/TabStrip";
import { PublishDialog } from "@/components/website/PublishDialog";
import { SiteVersions } from "@/components/website/SiteVersions";
import { Flash, when } from "@/components/website/shared";

// Menus that hold groups (each group has its own links), e.g. Solutions: "By industry" and "By business need".
const GROUPED = new Set(["header_solutions"]);

export default function WebsiteNavigationPage() {
  const { data, isLoading, isError, refetch } = useWebMenus();
  const [publishing, setPublishing] = useState(false);
  const [area, setArea] = useState<"header" | "footer">("header");
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");
  const publish = useWebsiteMutation((note: string) => websiteApi.publishSite("menus", note));
  if (isLoading) return <PageLoader variant="compact" />;
  if (isError || !data) return <ErrorState message="Could not load the menus." onRetry={() => void refetch()} />;
  return (
    <div className="space-y-4">
      <PageHeader title="Navigation" subtitle="The header menus and footer columns. Built-in links keep their photo and design; save each menu, then publish them together."
        actions={<>{data.pending_changes ? <Badge tone="blue">Unpublished changes</Badge> : data.published_version ? <Badge tone="green" dot>Live: version {data.published_version}</Badge> : null}
          <Button disabled={!data.pending_changes || publish.isPending} onClick={() => setPublishing(true)}><Send size={14} /> Publish navigation</Button></>} />
      {error && <Flash tone="error">{error}</Flash>}
      {ok && <Flash tone="ok">{ok}</Flash>}
      <TabStrip label="Menus" items={[{ key: "header", label: "Header menus", active: area === "header", onSelect: () => setArea("header") }, { key: "footer", label: "Footer columns", active: area === "footer", onSelect: () => setArea("footer") }]} />
      <p className="text-[12.5px] text-muted">{area === "header" ? "The Product, Solutions and Resources menus at the top of every page. Links that match a built-in item keep its photo." : "The link columns at the bottom of every page."}</p>
      <div className="grid gap-4 xl:grid-cols-2">{data.menus.filter((m) => m.key.startsWith(area)).map((m) => <MenuCard key={`${m.key}-${m.updated_at}`} menu={m} />)}</div>
      <SiteVersions kind="menus" />
      <PublishDialog open={publishing} what="the navigation" onClose={() => setPublishing(false)} onPublish={async (note) => {
        setError(""); setOk("");
        try { await publish.mutateAsync(note); setOk("Navigation published."); } catch (e) { setError(errorText(e)); }
        setPublishing(false);
      }} />
    </div>
  );
}

function MenuCard({ menu }: { menu: WebMenu }) {
  const [items, setItems] = useState<WebMenuItem[]>(menu.items);
  const [error, setError] = useState("");
  const save = useWebsiteMutation(() => websiteApi.updateMenu(menu.key, items));
  const dirty = JSON.stringify(items) !== JSON.stringify(menu.items);
  return (
    <section className="space-y-3 rounded-xl border border-border bg-card p-4">
      <div className="flex items-center justify-between gap-2">
        <div><h2 className="text-sm font-bold">{menu.title}</h2><p className="text-[11.5px] text-muted">Last saved {when(menu.updated_at)}</p></div>
        <Button size="sm" disabled={!dirty || save.isPending} onClick={async () => { setError(""); try { await save.mutateAsync(undefined as never); } catch (e) { setError(errorText(e)); } }}>{save.isPending ? "Saving…" : "Save draft"}</Button>
      </div>
      {error && <Flash tone="error">{error}</Flash>}
      <ItemsEditor items={items} onChange={setItems} grouped={GROUPED.has(menu.key)} />
    </section>
  );
}

function ItemsEditor({ items, onChange, grouped, depth = 0 }: { items: WebMenuItem[]; onChange: (v: WebMenuItem[]) => void; grouped?: boolean; depth?: number }) {
  const set = (i: number, v: WebMenuItem) => onChange(items.map((x, j) => (j === i ? v : x)));
  const move = (i: number, d: number) => { const next = [...items]; [next[i], next[i + d]] = [next[i + d], next[i]]; onChange(next); };
  return (
    <div className="space-y-2">
      {items.map((item, i) => (
        <div key={i} className={`space-y-2 rounded-lg border border-border p-2.5 ${item.visible === false ? "bg-surface/60 opacity-75" : ""}`}>
          <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
            <Input aria-label="Label" placeholder="Label" maxLength={200} value={item.label} onChange={(e) => set(i, { ...item, label: e.target.value })} />
            <Input aria-label="Link" placeholder="/page, app:/register or https://…" value={item.href} onChange={(e) => set(i, { ...item, href: e.target.value })} />
            <div className="flex gap-0.5">
              <Button size="icon-sm" variant="ghost" aria-label="Move up" disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp size={13} /></Button>
              <Button size="icon-sm" variant="ghost" aria-label="Move down" disabled={i === items.length - 1} onClick={() => move(i, 1)}><ArrowDown size={13} /></Button>
              <Button size="icon-sm" variant="ghost" aria-label={item.visible === false ? "Show" : "Hide"} onClick={() => set(i, { ...item, visible: item.visible === false })}>{item.visible === false ? <Eye size={13} /> : <EyeOff size={13} />}</Button>
              <Button size="icon-sm" variant="ghost" aria-label="Remove" onClick={() => onChange(items.filter((_, j) => j !== i))}><Trash2 size={13} /></Button>
            </div>
          </div>
          {!grouped && <div className="grid gap-2 sm:grid-cols-[2fr_1fr]">
            <Input aria-label="Description" placeholder="Short description (header menus)" maxLength={600} value={item.description ?? ""} onChange={(e) => set(i, { ...item, description: e.target.value })} />
            <Input aria-label="Icon" placeholder="Icon, e.g. ShoppingCart" maxLength={41} value={item.icon ?? ""} onChange={(e) => set(i, { ...item, icon: e.target.value || null })} />
          </div>}
          {grouped && depth === 0 && <div className="border-l-2 border-border pl-3"><ItemsEditor items={item.children ?? []} onChange={(c) => set(i, { ...item, children: c })} depth={1} /></div>}
        </div>
      ))}
      <Button size="sm" variant="outline" onClick={() => onChange([...items, { label: "", href: "/", visible: true, ...(grouped ? { children: [] } : {}) }])}><Plus size={13} /> Add {grouped ? "group" : "link"}</Button>
    </div>
  );
}
