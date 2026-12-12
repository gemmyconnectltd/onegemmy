"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CircleDot, ExternalLink, Files, Lock, Pencil, Plus } from "lucide-react";
import { websiteApi, type PageGroup } from "@/lib/api";
import { errorText, useWebPages, useWebsiteMutation } from "@/lib/website/hooks";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { Button, buttonVariants } from "@/components/ui/Button";
import { TabStrip } from "@/components/ui/TabStrip";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { SearchBox, thClass } from "@/components/ui/DataTable";
import { TableScroll } from "@/components/ui/TableScroll";
import { Flash, GROUP_LABEL, GROUP_PREFIX, PAGE_STATUS, StatusBadge, websiteLink, when } from "@/components/website/shared";

const GROUP_PLURAL: Record<PageGroup, string> = { page: "Pages", product: "Products", industry: "Industries", post: "Articles", legal: "Legal" };

const GROUPS = Object.keys(GROUP_LABEL) as PageGroup[];

export default function WebsitePagesPage() {
  const router = useRouter();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [group, setGroup] = useState<PageGroup | "">("");
  const [creating, setCreating] = useState(false);
  const { data, isLoading, isError, refetch } = useWebPages({ search: search || undefined, status: status || undefined });
  const counts = useMemo(() => Object.fromEntries(GROUPS.map((g) => [g, (data ?? []).filter((p) => p.group === g).length])) as Record<PageGroup, number>, [data]);
  const rows = (data ?? []).filter((p) => !group || p.group === group);
  const pending = (data ?? []).filter((p) => p.pending_changes && p.status !== "archived").length;
  return (
    <div className="space-y-4">
      <PageHeader title="Pages" subtitle="Every page of pesaa.io. Click a page to edit its sections, details and SEO."
        actions={<Button onClick={() => setCreating(true)}><Plus size={14} /> New page</Button>} />
      <TabStrip label="Page types" items={[{ key: "", label: `All (${data?.length ?? 0})`, active: !group, onSelect: () => setGroup("") }, ...GROUPS.filter((g) => counts[g]).map((g) => ({ key: g, label: `${GROUP_PLURAL[g]} (${counts[g]})`, active: group === g, onSelect: () => setGroup(g) }))]} />
      <div className="flex flex-wrap items-center gap-2">
        <SearchBox value={search} onChange={setSearch} placeholder="Search by title or address" />
        <Select aria-label="Status" className="w-auto!" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option>{Object.entries(PAGE_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</Select>
        {pending > 0 && <p className="ml-auto flex items-center gap-1.5 text-[12.5px] text-amber-700 dark:text-amber-400"><CircleDot size={13} aria-hidden /> {pending} page{pending === 1 ? " has" : "s have"} unpublished changes</p>}
      </div>
      {isLoading ? <PageLoader variant="compact" /> : isError || !data ? <ErrorState message="Could not load pages." onRetry={() => void refetch()} /> : !rows.length ? (
        <div className="rounded-xl border border-border bg-card"><EmptyState icon={Files} title="No pages match" description="Try another search or filter, or create a new page." /></div>
      ) : (
        <div className="overflow-hidden rounded-xl border border-border bg-card">
          <TableScroll>
            <table className="w-full min-w-[760px] text-left text-[13px]">
              <thead className="border-b border-border bg-surface/50"><tr><th className={thClass}>Page</th><th className={thClass}>Type</th><th className={thClass}>Status</th><th className={thClass}>Last edited</th><th className={`${thClass} text-right`}><span className="sr-only">Actions</span></th></tr></thead>
              <tbody className="divide-y divide-border">
                {rows.map((p) => (
                  <tr key={p.id} onClick={() => router.push(`/website/pages/${p.id}`)} className="cursor-pointer transition-colors hover:bg-surface/50">
                    <td className="px-4 py-3">
                      <Link href={`/website/pages/${p.id}`} onClick={(e) => e.stopPropagation()} className="font-semibold hover:text-accent focus-visible:outline-2 focus-visible:outline-accent">{p.title}</Link>
                      <p className="flex items-center gap-1 text-[11.5px] text-muted">{p.kind === "system" && <Lock size={11} aria-label="Built-in page" />}{p.path} · {p.sections.length} section{p.sections.length === 1 ? "" : "s"}</p>
                    </td>
                    <td className="px-4 py-3 text-muted">{GROUP_LABEL[p.group]}</td>
                    <td className="px-4 py-3"><StatusBadge status={p.status} pending={p.pending_changes} /></td>
                    <td className="px-4 py-3 text-muted">{when(p.updated_at)}</td>
                    <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                      <span className="inline-flex gap-1">
                        {p.status === "published" && <a href={websiteLink(p.path)} target="_blank" rel="noopener noreferrer" aria-label={`View ${p.title} on the website`} title="View live" className={buttonVariants({ variant: "ghost", size: "icon-sm" })}><ExternalLink size={13} /></a>}
                        <Link href={`/website/pages/${p.id}`} className={buttonVariants({ variant: "outline", size: "sm" })}><Pencil size={13} /> Edit</Link>
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
        </div>
      )}
      <NewPageDialog open={creating} onClose={() => setCreating(false)} />
    </div>
  );
}

function NewPageDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [group, setGroup] = useState<PageGroup>("page");
  const [title, setTitle] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState("");
  const create = useWebsiteMutation(() => websiteApi.createPage({ path: GROUP_PREFIX[group] + slug, group, title, description: description || null }).then((r) => r.data));
  const autoSlug = (t: string) => t.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 80);
  return (
    <Drawer open={open} onClose={onClose} side="center" size="wide" title="New page" description="It starts as a draft. Add sections, preview it, then publish."
      dirty={!!title} footer={<div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!title || !slug || create.isPending} onClick={async () => {
        setError("");
        try { const page = await create.mutateAsync(undefined as never); router.push(`/website/pages/${page.id}`); } catch (e) { setError(errorText(e)); }
      }}>{create.isPending ? "Creating…" : "Create page"}</Button></div>}>
      <div className="grid gap-4 p-5 sm:grid-cols-2">
        {error && <div className="sm:col-span-2"><Flash tone="error">{error}</Flash></div>}
        <Field label="Type" required><Select value={group} onChange={(e) => setGroup(e.target.value as PageGroup)}>{GROUPS.map((g) => <option key={g} value={g}>{GROUP_LABEL[g]}</option>)}</Select></Field>
        <Field label="Title" required><Input maxLength={200} value={title} onChange={(e) => { if (!slug || slug === autoSlug(title)) setSlug(autoSlug(e.target.value)); setTitle(e.target.value); }} /></Field>
        <Field label={`Address: pesaa.io${GROUP_PREFIX[group]}${slug || "…"}`} required hint="Lowercase letters, numbers and dashes." className="sm:col-span-2">
          <Input value={slug} maxLength={80} onChange={(e) => setSlug(e.target.value.toLowerCase())} />
        </Field>
        <Field label="Short description" hint="Used in listings and as the search-engine description." className="sm:col-span-2"><Textarea rows={3} maxLength={600} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
      </div>
    </Drawer>
  );
}
