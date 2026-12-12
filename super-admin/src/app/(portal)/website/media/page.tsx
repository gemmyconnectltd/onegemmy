"use client";

import { useRef, useState } from "react";
import { ImageIcon, RefreshCw, Trash2, Upload } from "lucide-react";
import { websiteApi, resolveUploadUrl, type WebMediaItem } from "@/lib/api";
import { errorText, useWebMedia, useWebsiteMutation } from "@/lib/website/hooks";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Field, Input } from "@/components/ui/Form";
import { Pagination, SearchBox } from "@/components/ui/DataTable";
import { ACCEPT } from "@/components/website/MediaPicker";
import { Flash, bytes, when } from "@/components/website/shared";

const PAGE_SIZE = 48;

export default function WebsiteMediaPage() {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<WebMediaItem | null>(null);
  const [error, setError] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const { data, isLoading, isError, refetch } = useWebMedia({ page, page_size: PAGE_SIZE, search: search || undefined });
  const upload = useWebsiteMutation((f: File) => websiteApi.upload(f));
  return (
    <div className="space-y-4">
      <PageHeader title="Media library" subtitle="Images for the website: PNG, JPEG, WEBP or GIF, up to 5 MB. Images in use can't be deleted."
        actions={<><input ref={file} type="file" accept={ACCEPT} multiple className="hidden" onChange={async (e) => {
          const files = [...(e.target.files ?? [])]; e.target.value = ""; setError("");
          for (const f of files) { try { await upload.mutateAsync(f); } catch (err) { setError(`${f.name}: ${errorText(err, "Upload failed")}`); } }
        }} /><Button disabled={upload.isPending} onClick={() => file.current?.click()}><Upload size={14} /> {upload.isPending ? "Uploading…" : "Upload images"}</Button></>} />
      <SearchBox value={search} onChange={(v) => { setSearch(v); setPage(1); }} placeholder="Search by file name or alt text" />
      {error && <Flash tone="error">{error}</Flash>}
      {isLoading ? <PageLoader variant="compact" /> : isError || !data ? <ErrorState message="Could not load images." onRetry={() => void refetch()} /> : !data.items.length ? (
        <div className="rounded-xl border border-border bg-card"><EmptyState icon={ImageIcon} title="No images" description="Upload images to use them on the website." /></div>
      ) : (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
          {data.items.map((m) => (
            <li key={m.id}><button type="button" onClick={() => setOpen(m)} className="block w-full overflow-hidden rounded-xl border border-border bg-card text-left hover:border-accent focus-visible:outline-2 focus-visible:outline-accent">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={resolveUploadUrl(m.url) ?? ""} alt={m.alt} loading="lazy" className="aspect-[4/3] w-full bg-surface object-cover" />
              <span className="block truncate px-2.5 pt-2 text-[12px] font-medium">{m.filename}</span>
              <span className="block px-2.5 pb-2 text-[11px] text-muted">{m.width}×{m.height} · {bytes(m.size)}{!m.alt && " · no alt text"}</span>
            </button></li>
          ))}
        </ul>
      )}
      {data && data.total > PAGE_SIZE && <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onPage={setPage} noun="image" />}
      {open && <MediaDialog key={open.id} media={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

function MediaDialog({ media, onClose }: { media: WebMediaItem; onClose: () => void }) {
  const [alt, setAlt] = useState(media.alt);
  const [error, setError] = useState("");
  const [usage, setUsage] = useState<string[] | null>(null);
  const [confirm, setConfirm] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const save = useWebsiteMutation(() => websiteApi.updateMedia(media.id, alt));
  const replace = useWebsiteMutation((f: File) => websiteApi.replaceMedia(media.id, f));
  const remove = useWebsiteMutation(() => websiteApi.deleteMedia(media.id));
  const wrap = async (fn: () => Promise<unknown>, close = false) => { setError(""); try { await fn(); if (close) onClose(); } catch (e) { setError(errorText(e)); } };
  const url = resolveUploadUrl(media.url) ?? "";
  return (
    <Drawer open onClose={onClose} side="center" size="wide" title={media.filename} description={`${media.width}×${media.height} · ${bytes(media.size)} · uploaded ${when(media.created_at)}`} dirty={alt !== media.alt}
      footer={<div className="flex flex-wrap items-center justify-end gap-2">
        <Button variant="ghost" onClick={() => setConfirm(true)}><Trash2 size={14} /> Delete</Button>
        <input ref={file} type="file" accept={ACCEPT} className="hidden" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void wrap(() => replace.mutateAsync(f), true); }} />
        <Button variant="outline" disabled={replace.isPending} onClick={() => file.current?.click()}><RefreshCw size={14} /> Replace file</Button>
        <Button disabled={alt === media.alt || save.isPending} onClick={() => wrap(() => save.mutateAsync(undefined as never), true)}>Save</Button>
      </div>}>
      <div className="grid gap-4 p-5 md:grid-cols-[1.3fr_1fr]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={url} alt={media.alt} className="max-h-[50vh] w-full rounded-lg border border-border bg-surface object-contain" />
        <div className="space-y-3">
          {error && <Flash tone="error">{error}</Flash>}
          <Field label="Alt text" hint="Describe the image for screen readers and search engines."><Input maxLength={200} value={alt} onChange={(e) => setAlt(e.target.value)} /></Field>
          <p className="break-all text-[11.5px] text-muted">{url}</p>
          <Button size="sm" variant="outline" onClick={() => wrap(async () => setUsage((await websiteApi.mediaUsage(media.id)).data))}>Where is it used?</Button>
          {usage && (usage.length ? <ul className="list-disc space-y-0.5 pl-5 text-[12.5px]">{usage.map((u) => <li key={u}>{u}</li>)}</ul> : <p className="text-[12.5px] text-muted">Not used anywhere.</p>)}
          <p className="text-[11.5px] text-muted">Replacing the file keeps the same image everywhere it is used.</p>
        </div>
      </div>
      <ConfirmDialog open={confirm} danger title="Delete this image?" message="It is deleted permanently. Images used on a page, menu or global content can't be deleted." confirmLabel="Delete"
        onCancel={() => setConfirm(false)} onConfirm={() => { setConfirm(false); void wrap(() => remove.mutateAsync(undefined as never), true); }} />
    </Drawer>
  );
}
