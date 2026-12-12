"use client";

import Link from "next/link";
import { RotateCcw } from "lucide-react";
import type { WebRevision } from "@/lib/api";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { when } from "./shared";

const KIND: Record<WebRevision["entity_type"], string> = { page: "Page", menus: "Navigation", settings: "Global content" };

export function RevisionRow({ r, onRestore, busy }: { r: WebRevision; onRestore?: (r: WebRevision) => void; busy?: boolean }) {
  const name = r.entity_type === "page" ? (r.title || r.path || "Page") : KIND[r.entity_type];
  const href = r.entity_type === "page" ? `/website/pages/${r.entity_key}` : r.entity_type === "menus" ? "/website/navigation" : "/website/content";
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2.5">
      <div className="min-w-0">
        <p className="truncate text-[13px] font-semibold"><Link href={href} className="hover:text-accent">{name}</Link>{r.entity_type === "page" && r.path && <span className="ml-2 text-[11.5px] font-normal text-muted">{r.path}</span>}</p>
        <p className="text-[11.5px] text-muted">Version {r.version} · {when(r.published_at)}{r.restored_from ? ` · restored from version ${r.restored_from}` : ""}{r.note ? ` · ${r.note}` : ""}</p>
      </div>
      <div className="flex items-center gap-2">
        <Badge tone="slate">{KIND[r.entity_type]}</Badge>
        {r.live && <Badge tone="green" dot>Live</Badge>}
        {onRestore && !r.live && <Button size="sm" variant="outline" disabled={busy} onClick={() => onRestore(r)}><RotateCcw size={13} /> Restore</Button>}
      </div>
    </li>
  );
}
