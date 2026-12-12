"use client";

import { useMemo, useRef, useState } from "react";
import { ImageIcon, Upload, X } from "lucide-react";
import { websiteApi, resolveUploadUrl, type WebMedia, type WebMediaItem } from "@/lib/api";
import { errorText, useWebMedia, useWebsiteMutation } from "@/lib/website/hooks";
import { Drawer } from "@/components/ui/Drawer";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Form";
import { SearchBox } from "@/components/ui/DataTable";
import { PageLoader } from "@/components/ui/PageLoader";
import { EmptyState } from "@/components/ui/EmptyState";
import { Flash, mediaPreviewUrl } from "./shared";

export const ACCEPT = "image/png,image/jpeg,image/webp,image/gif";

/** Uploaded images by id → URL, for previews (the library's first 100 images). */
export function useUploadUrls(): Record<string, string> {
  const { data } = useWebMedia({ page: 1, page_size: 100 });
  return useMemo(() => Object.fromEntries((data?.items ?? []).map((m) => [m.id, m.url])), [data]);
}

/** Choose an image from the Media library (or upload one) in a large centred window. */
export function MediaLibraryDialog({ open, onClose, onPick }: { open: boolean; onClose: () => void; onPick: (m: WebMediaItem) => void }) {
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const { data, isLoading } = useWebMedia({ page: 1, page_size: 100, search: search || undefined });
  const upload = useWebsiteMutation((f: File) => websiteApi.upload(f));
  return (
    <Drawer open={open} onClose={onClose} side="center" size="wide" title="Choose an image" description="PNG, JPEG, WEBP or GIF, up to 5 MB.">
      <div className="space-y-3 p-5">
        <div className="flex flex-wrap items-center gap-2">
          <SearchBox value={search} onChange={setSearch} placeholder="Search images" />
          <input ref={file} type="file" accept={ACCEPT} className="hidden" onChange={async (e) => {
            const f = e.target.files?.[0]; e.target.value = "";
            if (!f) return;
            setError("");
            try { onPick(await upload.mutateAsync(f)); } catch (err) { setError(errorText(err, "Upload failed")); }
          }} />
          <Button onClick={() => file.current?.click()} disabled={upload.isPending}><Upload size={14} /> {upload.isPending ? "Uploading…" : "Upload new"}</Button>
        </div>
        {error && <Flash tone="error">{error}</Flash>}
        {isLoading ? <PageLoader variant="compact" /> : !data?.items.length ? <EmptyState icon={ImageIcon} title="No images yet" description="Upload an image to use it on the website." /> : (
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            {data.items.map((m) => (
              <li key={m.id}>
                <button type="button" onClick={() => onPick(m)} className="group block w-full overflow-hidden rounded-lg border border-border bg-card text-left hover:border-accent focus-visible:outline-2 focus-visible:outline-accent">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={resolveUploadUrl(m.url) ?? ""} alt={m.alt} className="aspect-[4/3] w-full bg-surface object-cover" />
                  <span className="block truncate px-2 py-1.5 text-[11.5px] text-muted">{m.filename}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Drawer>
  );
}

/** An image field: preview, choose from the library, or a file the website already ships (/path), plus its alt text. */
export function MediaField({ value, onChange, label }: { value: WebMedia | null | undefined; onChange: (v: WebMedia | null) => void; label: string }) {
  const [open, setOpen] = useState(false);
  const uploads = useUploadUrls();
  const url = mediaPreviewUrl(value, uploads);
  return (
    <div className="space-y-2 rounded-lg border border-border p-3">
      <p className="text-[13px] font-medium">{label}</p>
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex h-20 w-28 flex-shrink-0 items-center justify-center overflow-hidden rounded-md border border-border bg-surface">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {url ? <img src={url} alt="" className="h-full w-full object-cover" /> : <ImageIcon size={20} className="text-muted" aria-hidden />}
        </div>
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={() => setOpen(true)}><ImageIcon size={13} /> {value ? "Change image" : "Choose image"}</Button>
            {value && <Button size="sm" variant="ghost" onClick={() => onChange(null)}><X size={13} /> Remove</Button>}
          </div>
          {value && !value.media_id && <Input aria-label="Website file path" placeholder="/marketing/photo.webp" value={value.src ?? ""} onChange={(e) => onChange({ ...value, src: e.target.value || null })} />}
          {value && <Input aria-label="Alt text" placeholder="Describe the image (for screen readers and search engines)" value={value.alt ?? ""} maxLength={200} onChange={(e) => onChange({ ...value, alt: e.target.value })} />}
        </div>
      </div>
      <MediaLibraryDialog open={open} onClose={() => setOpen(false)} onPick={(m) => { onChange({ media_id: m.id, src: null, alt: value?.alt || m.alt }); setOpen(false); }} />
    </div>
  );
}
