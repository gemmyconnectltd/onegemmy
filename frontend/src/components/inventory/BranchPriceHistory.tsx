"use client";

import { useState } from "react";
import { Pagination } from "@/components/ui/Pagination";
import { TableState } from "@/components/ui/TableState";
import { useBranchPriceHistory } from "@/lib/api/hooks";
import type { ApiPriceHistoryItem } from "@/lib/api";
import { fmtDateTime } from "@/lib/date";

type Side = ApiPriceHistoryItem["changes"][number]["before"];

/** Branch price and availability changes, newest first: what, where, before → after, who, when and from where.
 *  Read from the audit log, so nothing here is ever rewritten. `productId` narrows it to one product. */
export function BranchPriceHistory({ productId, fmt }: { productId?: string; fmt: (n: number) => string }) {
  const [page, setPage] = useState(1);
  const q = useBranchPriceHistory(page, productId);
  const items = q.data?.data.items ?? [];
  const show = (side: Side) => (!side.sold ? "Not sold" : side.price === "default" ? "Default" : fmt(side.price));
  if (q.isLoading || q.error || !items.length) return <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={!items.length}
    title="No price changes yet" hint="Every change to a branch price or availability is listed here, with who made it and when." rows={3} />;
  return (
    <div className="space-y-3">
      <ol className="divide-y divide-border rounded-xl border border-border bg-card">
        {items.map((item) => (
          <li key={item.id} className="px-4 py-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="font-semibold text-foreground">{item.product}</p>
              <p className="text-xs text-muted">{item.by ?? "System"} · {item.at ? fmtDateTime(item.at) : "—"} · {item.source}</p>
            </div>
            <ul className="mt-1.5 space-y-0.5 text-sm">
              {item.changes.map((c, i) => (
                <li key={i} className="flex flex-wrap items-center gap-x-2 text-muted">
                  <span className="text-foreground">{c.branch}{c.variant ? ` · ${c.variant}` : ""}</span>
                  <span className="tabular-nums">{show(c.before)}</span><span aria-hidden>→</span>
                  <span className="font-semibold tabular-nums text-foreground">{show(c.after)}</span>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
      <Pagination page={page} pageSize={20} total={q.data?.data.total ?? 0} onPageChange={setPage} itemLabel="changes" className="rounded-xl border border-border bg-card" />
    </div>
  );
}
