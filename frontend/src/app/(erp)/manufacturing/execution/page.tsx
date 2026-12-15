"use client";
import Link from "next/link";
import { useState } from "react";
import { AlertCircle, Pause, Play, PlayCircle } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Textarea } from "@/components/ui/Form";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import { usePauseOrder, useProductionOrderAction, useProductionOrders, useResumeOrder } from "@/lib/api/hooks";
import type { ApiProductionOrder } from "@/lib/api/manufacturing";
import { toast } from "@/lib/feedback";
import { WorkOrderDetail } from "@/components/manufacturing/WorkOrderDetail";
import { errorText, qty, useMfgFlags } from "@/components/manufacturing/workflow";

/** The shop floor: approved and running work orders, how far each has got, and the actions an operator or supervisor takes on them.
 *  Recording output opens the same form as Production Orders, so there is one way to record production. */
export default function ProductionExecutionPage() {
  const { hasPermission } = useAuth();
  const { on } = useMfgFlags();
  const ordersQ = useProductionOrders(1, 500);
  const action = useProductionOrderAction();
  const pause = usePauseOrder();
  const resume = useResumeOrder();
  const [viewing, setViewing] = useState<ApiProductionOrder | null>(null);
  const [pausing, setPausing] = useState<ApiProductionOrder | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const orders = (ordersQ.data?.items ?? []).filter((o) => o.status === "approved" || o.status === "in_progress");
  const canRun = hasPermission("work_orders:update");
  const fail = (err: unknown) => setError(errorText(err, "That didn't work"));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="pesaa-page-title text-foreground">Production execution</h1>
        <p className="mt-0.5 text-sm text-muted">Approved and running work orders: start them, record what was made, pause and resume.</p>
      </div>
      {error && <p role="alert" className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-600"><AlertCircle size={15} aria-hidden /> {error}</p>}
      {ordersQ.isLoading || (ordersQ.isError && !ordersQ.data) ? (
        <TableState loading={ordersQ.isLoading} error={ordersQ.isError ? ordersQ.error : undefined} onRetry={() => void ordersQ.refetch()} />
      ) : orders.length === 0 ? (
        <TableState empty title="Nothing on the floor" hint="Approved work orders appear here, ready to start." />
      ) : (
        <ul className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {orders.map((o) => {
            const made = (o.produced_good_qty ?? 0) + (o.produced_rejected_qty ?? 0);
            const left = Math.max(o.quantity - made - (o.cancelled_qty ?? 0), 0);
            const pct = o.quantity ? Math.min(100, Math.round((made * 100) / o.quantity)) : 0;
            return (
              <li key={o.id} className="space-y-3 rounded-xl border border-border bg-card p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <button className="font-mono text-sm font-semibold hover:underline" onClick={() => setViewing(o)}>{o.order_number}</button>
                    <p className="text-sm text-foreground">{o.product_name}</p>
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {o.priority && o.priority !== "normal" && <span className="pesaa-badge pesaa-badge-warning">{o.priority}</span>}
                    {o.paused_at ? <span className="pesaa-badge pesaa-badge-error">Paused</span>
                      : <span className="pesaa-badge pesaa-badge-neutral">{o.status === "approved" ? "Ready" : "Running"}</span>}
                  </div>
                </div>
                <div>
                  <div className="h-2 overflow-hidden rounded-full bg-surface" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={`${o.order_number} progress`}>
                    <div className="h-full bg-accent" style={{ width: `${pct}%` }} />
                  </div>
                  <p className="mt-1 text-xs text-muted">
                    {qty(made)} of {qty(o.quantity)} made ({qty(o.produced_good_qty ?? 0)} good, {qty(o.produced_rejected_qty ?? 0)} rejected) · {qty(left)} to go
                    {o.started_at ? ` · started ${new Date(o.started_at).toLocaleString()}` : ""}
                  </p>
                  {o.paused_at && <p className="mt-1 text-xs text-red-600">Paused: {o.pause_reason}</p>}
                </div>
                {canRun && (
                  <div className="flex flex-wrap gap-2">
                    {o.status === "approved" && <Button size="sm" variant="secondary" disabled={action.isPending}
                      onClick={() => action.mutate({ id: o.id, action: "start" }, { onSuccess: () => toast(`${o.order_number} started`, "success"), onError: fail })}>
                      <Play size={13} aria-hidden /> Start</Button>}
                    {!o.paused_at && (
                      <Link href={`/manufacturing/work-orders?record=${o.id}`} className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent px-3 text-sm font-medium text-white">
                        <PlayCircle size={14} aria-hidden /> {on("partial_production") ? "Record output" : "Complete"}
                      </Link>
                    )}
                    {o.status === "in_progress" && !o.paused_at && <Button size="sm" variant="secondary" onClick={() => { setReason(""); setError(null); setPausing(o); }}>
                      <Pause size={13} aria-hidden /> Pause</Button>}
                    {o.paused_at && <Button size="sm" variant="secondary" disabled={resume.isPending}
                      onClick={() => resume.mutate(o.id, { onSuccess: () => toast(`${o.order_number} resumed`, "success"), onError: fail })}>
                      <Play size={13} aria-hidden /> Resume</Button>}
                    <Button size="sm" variant="ghost" onClick={() => setViewing(o)}>Materials, runs and stages</Button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}

      <WorkOrderDetail order={viewing ? (ordersQ.data?.items ?? []).find((o) => o.id === viewing.id) ?? viewing : null} onClose={() => setViewing(null)} />
      <Drawer open={!!pausing} onClose={() => setPausing(null)} side="center" size="md" title={pausing ? `Pause ${pausing.order_number}` : "Pause"}
        description="Nothing can be recorded on it until it resumes; the pause counts as downtime.">
        <form className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); if (!pausing) return;
          pause.mutate({ id: pausing.id, reason }, { onSuccess: () => { toast(`${pausing.order_number} paused`, "success"); setPausing(null); }, onError: fail }); }}>
          <Field label="Why" required><Textarea rows={3} required value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Filler breakdown" /></Field>
          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
          <FormFooter submitLabel="Pause" busy={pause.isPending} onCancel={() => setPausing(null)} disabled={!reason.trim()} />
        </form>
      </Drawer>
    </div>
  );
}
