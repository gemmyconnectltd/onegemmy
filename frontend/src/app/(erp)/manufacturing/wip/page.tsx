"use client";
import { useState } from "react";
import { AlertTriangle, Boxes, Coins, Factory, Layers } from "lucide-react";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useProductionOrders, useWip } from "@/lib/api/hooks";
import type { ApiProductionOrder } from "@/lib/api/manufacturing";
import { WorkOrderDetail } from "@/components/manufacturing/WorkOrderDetail";
import { qty, useMoney } from "@/components/manufacturing/workflow";

/** Work in progress: open work orders, what they hold and what they have cost so far. The value in progress is materials issued to
 *  orders and not yet used or returned, the same figure the month-close check compares with account 1220 Work in Progress. */
export default function WipPage() {
  const q = useWip();
  const ordersQ = useProductionOrders(1, 500);
  const money = useMoney();
  const [viewing, setViewing] = useState<ApiProductionOrder | null>(null);
  const d = q.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="pesaa-page-title text-foreground">Work in progress</h1>
        <p className="mt-0.5 text-sm text-muted">Open work orders, the materials they hold and their cost so far.</p>
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <StatCard label="Open work orders" value={d?.active_orders ?? 0} icon={Factory} loading={q.isLoading} />
        <StatCard label="Units still to make" value={qty(d?.units_in_progress)} icon={Boxes} loading={q.isLoading} />
        <StatCard label="Value in progress" value={money(d?.wip_value)} icon={Coins} loading={q.isLoading} />
        <StatCard label="Stages running" value={d?.stages_in_progress ?? 0} icon={Layers} loading={q.isLoading} />
        <StatCard label="Delayed" value={d?.delayed ?? 0} icon={AlertTriangle} loading={q.isLoading} tone={d?.delayed ? "warning" : "default"} />
      </div>
      <div className="overflow-hidden rounded-xl border border-border bg-card">
        {q.isLoading || (q.isError && !d) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : !d?.orders.length ? (
          <TableState empty title="Nothing in progress" hint="Approved and running work orders appear here." />
        ) : (
          <TableScroll label="Work in progress"><table className="w-full min-w-[960px]">
            <thead><tr className="text-left">
              <th className="px-4 py-3">Order</th><th className="px-4 py-3">Stage</th><th className="px-4 py-3 text-right">Made</th><th className="px-4 py-3 text-right">To make</th>
              <th className="px-4 py-3 text-right">Issued</th><th className="px-4 py-3 text-right">Used</th><th className="px-4 py-3 text-right">In progress</th>
              <th className="px-4 py-3 text-right">Cost so far</th><th className="px-4 py-3">Last activity</th>
            </tr></thead>
            <tbody className="divide-y divide-border">
              {d.orders.map((o) => (
                <tr key={o.id}>
                  <td className="px-4 py-3 text-sm">
                    <button className="font-mono font-semibold hover:underline" onClick={() => setViewing((ordersQ.data?.items ?? []).find((x) => x.id === o.id) ?? null)}>{o.order_number}</button>
                    <p className="text-muted">{o.product_name}</p>
                    {o.paused && <span className="pesaa-badge pesaa-badge-error">Paused</span>}{o.delayed && <span className="pesaa-badge pesaa-badge-warning ml-1">Late</span>}
                  </td>
                  <td className="px-4 py-3 text-sm">{o.stage ?? (o.status === "approved" ? "Not started" : "—")}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(o.completed)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(o.remaining)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{money(o.materials_issued)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{money(o.materials_used)}</td>
                  <td className="px-4 py-3 text-right text-sm font-semibold tabular-nums">{money(o.wip_value)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{money(o.accumulated_cost)}</td>
                  <td className="px-4 py-3 text-sm">{o.last_activity ? new Date(o.last_activity).toLocaleString() : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div>
      <WorkOrderDetail order={viewing} onClose={() => setViewing(null)} />
    </div>
  );
}
