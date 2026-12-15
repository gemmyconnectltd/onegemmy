"use client";
import Link from "next/link";
import { useState } from "react";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useMfgReport } from "@/lib/api/hooks";
import { WorkflowOff, qty, useMfgFlags, useMoney } from "@/components/manufacturing/workflow";

type Row = { id: string; order_number: string; product_name: string | null; batch_number: string | null; quantity: number; saved: number; not_saved: number;
  status: string; reason: string | null; rework_cost: string; created_at: string };

/** Rework orders: batches that failed inspection and are being fixed, what was saved and what reworking cost (kept apart from what the
 *  batch cost to make). A rework order is started from Quality on a batch sent for rework, and recorded like any work order. */
export default function ReworkPage() {
  const { on, loading } = useMfgFlags();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const q = useMfgReport("rework", page, pageSize, {}, { enabled: on("rework_orders") });
  const money = useMoney();
  if (!loading && !on("rework_orders")) {
    return <WorkflowOff name="Rework orders" help="Rework a rejected or held batch as its own order, with extra materials and costs, then inspect it again." />;
  }
  const rows = (q.data?.items ?? []) as unknown as Row[];
  return (
    <div className="space-y-6">
      <div>
        <h1 className="pesaa-page-title text-foreground">Rework</h1>
        <p className="mt-0.5 text-sm text-muted">
          Batches being fixed after failing inspection. Start one from <Link href="/manufacturing/quality" className="font-semibold text-accent hover:underline">Quality</Link> on a
          batch sent for rework, then submit and record it in <Link href="/manufacturing/work-orders" className="font-semibold text-accent hover:underline">Production orders</Link>.
        </p>
      </div>
      <div className="overflow-hidden rounded-xl border border-border bg-card">
        {q.isLoading || (q.isError && !q.data) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : rows.length === 0 ? (
          <TableState empty title="No rework orders" hint="Rework orders created from Quality appear here." />
        ) : (
          <TableScroll mobileLayout="cards" label="Rework orders"><table className="w-full min-w-[820px]">
            <thead><tr className="text-left"><th className="px-4 py-3">Rework order</th><th className="px-4 py-3">Batch</th><th className="px-4 py-3">Reason</th>
              <th className="px-4 py-3 text-right">Reworked</th><th className="px-4 py-3 text-right">Saved</th><th className="px-4 py-3 text-right">Not saved</th>
              <th className="px-4 py-3">Status</th><th className="px-4 py-3 text-right">Rework cost</th></tr></thead>
            <tbody className="divide-y divide-border">
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="px-4 py-3 text-sm"><p className="font-mono font-semibold">{r.order_number}</p><p className="text-muted">{r.product_name}</p></td>
                  <td className="px-4 py-3 font-mono text-sm">{r.batch_number ?? "—"}</td>
                  <td className="px-4 py-3 text-sm">{r.reason ?? "—"}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(r.quantity)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(r.saved)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(r.not_saved)}</td>
                  <td className="px-4 py-3 text-sm">{r.status.replace("_", " ")}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{money(r.rework_cost)}</td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
        <Pagination page={page} pageSize={pageSize} total={q.data?.total ?? 0} onPageChange={setPage}
          onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} itemLabel="rework orders" className="border-t border-border" />
      </div>
    </div>
  );
}
