"use client";
import Link from "next/link";
import { useState } from "react";
import { AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import {
  useIssueMaterials, useOrderActivity, useOrderBatches, usePauseOrder, useProductionOrderAction, useProductionRuns, useReleaseReservations, useResumeOrder,
  useReturnMaterials, useStageAction, useStages,
} from "@/lib/api/hooks";
import type { ApiProductionOrder } from "@/lib/api/manufacturing";
import { toast } from "@/lib/feedback";
import { errorText, qty, useMfgFlags, useMoney } from "./workflow";
import { useMfgTerms } from "@/lib/manufacturing/terms";

const MOVE_LABEL: Record<string, string> = { issue: "Issued", return: "Returned", consume: "Used", wastage: "Wasted", damage: "Damaged" };
const BATCH_LABEL: Record<string, string> = { pending_inspection: "Waiting for inspection", released: "Released to stock", quarantined: "On hold", rework: "Rework", rejected: "Rejected" };
const ACTIVE = new Set(["approved", "in_progress"]);
const TABS = ["overview", "materials", "execution", "quality", "finished", "costing", "activity"] as const;
const TAB_LABEL: Record<(typeof TABS)[number], string> = { overview: "Overview", materials: "Materials", execution: "Production", quality: "Quality",
  finished: "Finished goods", costing: "Costing", activity: "Activity" };

/** A work order in full: its plan against what happened, materials (issued, used, wasted, returned), production (runs, stages, pause),
 *  quality and finished-goods batches, estimated against actual cost, and everything recorded about it. */
export function WorkOrderDetail({ order, onClose }: { order: ApiProductionOrder | null; onClose: () => void }) {
  const T = useMfgTerms();
  const { on } = useMfgFlags();
  const { hasPermission } = useAuth();
  const money = useMoney();
  const [tab, setTab] = useState<(typeof TABS)[number]>("overview");
  const runsQ = useProductionRuns(order?.id ?? null);
  const stagesQ = useStages(on("routing") && order ? order.id : null);
  const batchesQ = useOrderBatches(order && (tab === "quality" || tab === "finished") ? order.id : null);
  const activityQ = useOrderActivity(order && (tab === "activity" || tab === "overview") ? order.id : null);
  const issue = useIssueMaterials();
  const giveBack = useReturnMaterials();
  const release = useReleaseReservations();
  const stageAction = useStageAction();
  const action = useProductionOrderAction();
  const pause = usePauseOrder();
  const resume = useResumeOrder();
  const [mode, setMode] = useState<"issue" | "return" | "release" | "pause" | null>(null);
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const [damaged, setDamaged] = useState<Record<string, boolean>>({});
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  if (!order) return null;
  const runs = runsQ.data;
  const active = ACTIVE.has(order.status);
  const canUpdate = hasPermission("work_orders:update");
  const made = (order.produced_good_qty || order.good_qty || 0) + (order.produced_rejected_qty || order.rejected_qty || 0);
  const pct = order.quantity ? Math.min(100, Math.round((made * 100) / order.quantity)) : 0;
  const unused = (id: string) => {
    const i = order.items.find((x) => x.id === id);
    return i ? Number(i.issued_qty ?? 0) - Number(i.actual_quantity ?? 0) - Number(i.returned_quantity ?? 0) : 0;
  };
  const fail = (err: unknown) => setError(errorText(err, "That didn't work"));
  const openMode = (m: "issue" | "return" | "release" | "pause") => { setError(null); setAmounts({}); setDamaged({}); setNote(""); setMode(m); };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const lines = Object.entries(amounts).map(([item_id, v]) => ({ item_id, quantity: Number(v) })).filter((l) => l.quantity > 0);
    const done = (msg: string) => () => { toast(msg, "success"); setMode(null); };
    if (mode === "issue") issue.mutate({ id: order.id, lines, note: note.trim() || null }, { onSuccess: done("Materials issued"), onError: fail });
    if (mode === "return") giveBack.mutate({ id: order.id, lines: lines.map((l) => ({ ...l, condition: damaged[l.item_id] ? "damaged" : "good", reason: note.trim() || null })) },
      { onSuccess: done("Materials returned"), onError: fail });
    if (mode === "release") release.mutate({ orderId: order.id, reason: note }, { onSuccess: done("Reserved materials released"), onError: fail });
    if (mode === "pause") pause.mutate({ id: order.id, reason: note }, { onSuccess: done("Production paused"), onError: fail });
  };
  const busy = issue.isPending || giveBack.isPending || release.isPending || pause.isPending;
  const totalCost = order.total_cost ?? order.material_cost;
  const good = order.produced_good_qty || order.good_qty || 0;

  return (
    <>
      <Drawer open={!!order && !mode} onClose={onClose} side="center" size="wide" title={`${order.order_number} · ${order.product_name ?? ""}`}
        description={order.kind === "rework" ? "Rework order: its costs are kept apart as rework cost, and the batch goes back to inspection." : undefined}>
        <div className="space-y-4 p-5">
          <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
            {[["Status", order.paused_at ? `Paused (${order.pause_reason})` : order.status.replace("_", " ")], ["Planned", qty(order.quantity)],
              ["Made", `${qty(made)} (${qty(good)} good)`], ["Priority", order.priority ?? "normal"]].map(([label, value]) => (
              <div key={label} className="rounded-lg border border-border bg-surface px-3 py-2"><p className="text-xs text-muted">{label}</p><p className="font-semibold text-foreground">{value}</p></div>
            ))}
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-surface" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Progress">
            <div className="h-full bg-accent" style={{ width: `${pct}%` }} />
          </div>

          <div role="tablist" aria-label="Work order" className="flex flex-wrap gap-1 border-b border-border">
            {TABS.map((t) => (
              <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${tab === t ? "border-accent text-accent" : "border-transparent text-muted hover:text-foreground"}`}>{t === "finished" ? T.word("finished_product", true) : t === "materials" ? T.word("components", true) : TAB_LABEL[t]}</button>
            ))}
          </div>

          {tab === "overview" && (
            <div className="space-y-3 text-sm">
              <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {[[T.word("bom"), order.bom_name ? `${order.bom_name} v${order.bom_version}` : "—"], ["Scheduled", order.planned_start_at ? new Date(order.planned_start_at).toLocaleString() : order.scheduled_date ?? "—"],
                  ["Started", order.started_at ? new Date(order.started_at).toLocaleString() : "—"], ["Completed", order.completed_at ? new Date(order.completed_at).toLocaleString() : "—"],
                  ["Still to make", runs ? qty(runs.remaining) : "—"], ["Not produced", qty(order.cancelled_qty ?? 0)]].map(([k, v]) => (
                  <div key={k}><dt className="text-xs text-muted">{k}</dt><dd className="text-foreground">{v}</dd></div>
                ))}
              </dl>
              {order.notes && <p className="whitespace-pre-line text-muted">{order.notes}</p>}
              <NextStep order={order} />
              {(activityQ.data ?? []).slice(0, 5).map((a, i) => <p key={i} className="text-xs text-muted">{new Date(a.at).toLocaleString()} · {a.summary}{a.by ? ` · ${a.by}` : ""}</p>)}
            </div>
          )}

          {tab === "materials" && (
            <section className="space-y-2">
              <div className="flex flex-wrap justify-end gap-2">
                {on("material_issuance") && active && canUpdate && <Button size="sm" variant="secondary" onClick={() => openMode("issue")}>Issue materials</Button>}
                {on("material_issuance") && canUpdate && order.items.some((i) => unused(i.id) > 0) && <Button size="sm" variant="secondary" onClick={() => openMode("return")}>Return unused</Button>}
                {order.status === "approved" && hasPermission("work_orders:approve") && <Button size="sm" variant="ghost" onClick={() => openMode("release")}>Release reserved materials</Button>}
              </div>
              <TableScroll label="Materials"><table className="w-full min-w-[640px]">
                <thead><tr className="text-left"><th className="px-3 py-2">Material</th><th className="px-3 py-2 text-right">Planned</th><th className="px-3 py-2 text-right">+ Wastage</th>
                  <th className="px-3 py-2 text-right">Issued</th><th className="px-3 py-2 text-right">Used</th><th className="px-3 py-2 text-right">Damaged</th>
                  <th className="px-3 py-2 text-right">Returned</th><th className="px-3 py-2 text-right">Cost</th></tr></thead>
                <tbody className="divide-y divide-border">
                  {order.items.map((i) => (
                    <tr key={i.id}>
                      <td className="px-3 py-2 text-sm">{i.product_name}{i.unit_of_measure ? ` (${i.unit_of_measure})` : ""}
                        {i.is_variance && <span className="pesaa-badge pesaa-badge-warning ml-2">Changed from {T.lower("bom")}</span>}</td>
                      <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(i.quantity_required)}</td>
                      <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(i.wastage_quantity ?? 0)}</td>
                      <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(i.issued_qty ?? 0)}</td>
                      <td className="px-3 py-2 text-right text-sm tabular-nums">{i.actual_quantity == null ? "—" : qty(i.actual_quantity)}</td>
                      <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(i.damaged_qty ?? 0)}</td>
                      <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(i.returned_quantity ?? 0)}</td>
                      <td className="px-3 py-2 text-right text-sm tabular-nums">{money(i.issued_cost)}</td>
                    </tr>
                  ))}
                </tbody>
              </table></TableScroll>
              {runs && runs.moves.length > 0 && (
                <details className="rounded-lg border border-border"><summary className="cursor-pointer px-3 py-2 text-sm font-semibold">Material movements ({runs.moves.length})</summary>
                  <ul className="divide-y divide-border text-sm">{runs.moves.map((m) => (
                    <li key={m.id} className="flex flex-wrap justify-between gap-2 px-3 py-2"><span>{MOVE_LABEL[m.kind]} {qty(m.quantity)} {m.material}{m.reason ? ` · ${m.reason}` : ""}</span>
                      <span className="tabular-nums text-muted">{money(m.cost)} · {new Date(m.created_at).toLocaleString()}</span></li>))}</ul></details>
              )}
            </section>
          )}

          {tab === "execution" && (
            <section className="space-y-3">
              {canUpdate && (
                <div className="flex flex-wrap gap-2">
                  {order.status === "approved" && <Button size="sm" variant="secondary" disabled={action.isPending}
                    onClick={() => action.mutate({ id: order.id, action: "start" }, { onSuccess: () => toast("Production started", "success"), onError: fail })}>Start production</Button>}
                  {active && !order.paused_at && <Link href={`/manufacturing/work-orders?record=${order.id}`} onClick={onClose}
                    className="inline-flex h-8 items-center rounded-lg bg-accent px-3 text-sm font-medium text-white">{on("partial_production") ? "Record output" : "Complete production"}</Link>}
                  {order.status === "in_progress" && !order.paused_at && <Button size="sm" variant="secondary" onClick={() => openMode("pause")}>Pause</Button>}
                  {order.paused_at && <Button size="sm" variant="secondary" disabled={resume.isPending}
                    onClick={() => resume.mutate(order.id, { onSuccess: () => toast("Production resumed", "success"), onError: fail })}>Resume</Button>}
                </div>
              )}
              <p className="text-sm text-muted">Downtime so far: {qty(order.downtime_minutes ?? 0)} min.</p>
              {runs && runs.runs.length > 0 ? (
                <TableScroll label="Output runs"><table className="w-full min-w-[560px]">
                  <thead><tr className="text-left"><th className="px-3 py-2">Run</th><th className="px-3 py-2 text-right">Good</th><th className="px-3 py-2 text-right">Rejected</th>
                    <th className="px-3 py-2">Batch</th><th className="px-3 py-2 text-right">Downtime</th><th className="px-3 py-2">When</th></tr></thead>
                  <tbody className="divide-y divide-border">{runs.runs.map((r) => (
                    <tr key={r.id}><td className="px-3 py-2 text-sm">{r.run_number}{r.is_final && " (last)"}</td><td className="px-3 py-2 text-right text-sm tabular-nums">{qty(r.good_qty)}</td>
                      <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(r.rejected_qty)}</td><td className="px-3 py-2 font-mono text-sm">{r.batch_number ?? "—"}</td>
                      <td className="px-3 py-2 text-right text-sm tabular-nums">{r.downtime_minutes ? `${r.downtime_minutes} min` : "—"}</td>
                      <td className="px-3 py-2 text-sm">{new Date(r.created_at).toLocaleString()}</td></tr>))}</tbody>
                </table></TableScroll>
              ) : <p className="text-sm text-muted">Nothing recorded yet.</p>}
              {on("routing") && (stagesQ.data?.length ?? 0) > 0 && (
                <ol className="divide-y divide-border rounded-lg border border-border">
                  {stagesQ.data!.map((s) => (
                    <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                      <span><span className="font-semibold">{s.sequence}. {s.name}</span><span className="ml-2 text-muted">{s.status.replace("_", " ")} · planned {Math.round(Number(s.planned_minutes))} min{s.actual_minutes != null ? ` · took ${s.actual_minutes} min` : ""}</span></span>
                      {active && hasPermission("shop_floor:update") && (
                        <span className="flex gap-1">
                          {s.status === "pending" && <Button size="sm" variant="secondary" onClick={() => stageAction.mutate({ stageId: s.id, action: "start" }, { onError: fail })}>Start</Button>}
                          {s.status === "in_progress" && <Button size="sm" variant="secondary" onClick={() => stageAction.mutate({ stageId: s.id, action: "finish", data: {} }, { onError: fail })}>Finish</Button>}
                        </span>
                      )}
                    </li>
                  ))}
                </ol>
              )}
            </section>
          )}

          {(tab === "quality" || tab === "finished") && (batchesQ.isLoading ? <TableState loading /> : !batchesQ.data?.length ? (
            <p className="text-sm text-muted">{order.kind === "rework" ? "A rework order sends its batch back to inspection." : "No batches yet: they are made when output is recorded (for batch-tracked products)."}</p>
          ) : tab === "quality" ? (
            <ul className="space-y-3">
              {batchesQ.data.map((b) => (
                <li key={b.id} className="rounded-lg border border-border p-3 text-sm">
                  <p className="flex flex-wrap justify-between gap-2"><span className="font-mono font-semibold">{b.batch_number}</span><span>{BATCH_LABEL[b.status] ?? b.status}</span></p>
                  <p className="text-muted">{qty(b.quantity)} made · {qty(b.released)} accepted · {qty(b.on_hold)} on hold · {qty(b.rejected)} rejected</p>
                  {b.checks.length ? <ul className="mt-2 space-y-1">{b.checks.map((c) => (
                    <li key={c.id} className="flex flex-wrap justify-between gap-2"><span>{c.name} <span className="text-muted">({c.stage.replace("_", " ")}{c.acceptable_range ? `, expected ${c.acceptable_range}` : ""})</span></span>
                      <span className={c.result === "pass" ? "pesaa-badge pesaa-badge-success" : c.result === "fail" ? "pesaa-badge pesaa-badge-error" : "pesaa-badge pesaa-badge-warning"}>
                        {c.result_value ? `${c.result_value} · ` : ""}{c.result}</span></li>))}</ul> : <p className="mt-1 text-muted">No checks recorded yet.</p>}
                  <Link href="/manufacturing/quality" className="mt-2 inline-block text-sm font-semibold text-accent hover:underline">Inspect in Quality</Link>
                </li>
              ))}
            </ul>
          ) : (
            <TableScroll label={T.word("finished_product", true)}><table className="w-full min-w-[560px]">
              <thead><tr className="text-left"><th className="px-3 py-2">Batch</th><th className="px-3 py-2 text-right">Made</th><th className="px-3 py-2 text-right">In stock</th>
                <th className="px-3 py-2 text-right">Unit cost</th><th className="px-3 py-2">Made on</th><th className="px-3 py-2">Expires</th></tr></thead>
              <tbody className="divide-y divide-border">{batchesQ.data.map((b) => (
                <tr key={b.id}><td className="px-3 py-2 font-mono text-sm">{b.batch_number}</td><td className="px-3 py-2 text-right text-sm tabular-nums">{qty(b.quantity)}</td>
                  <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(b.released)}</td><td className="px-3 py-2 text-right text-sm tabular-nums">{money(b.unit_cost)}</td>
                  <td className="px-3 py-2 text-sm">{b.manufactured_date ?? "—"}</td><td className="px-3 py-2 text-sm">{b.expiry_date ?? "—"}</td></tr>))}</tbody>
            </table></TableScroll>
          ))}

          {tab === "costing" && (
            <dl className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
              {([["Estimated", order.estimated_cost], ["Actual total", totalCost], ["Materials", order.material_cost], ["Labour", order.labour_cost],
                ["Machines", order.machine_cost], ["Overheads", order.overhead_cost], ["By-products", order.byproduct_credit],
                ["Variance", order.estimated_cost != null && totalCost != null ? String(Number(totalCost) - Number(order.estimated_cost)) : null],
                ["Cost per good unit", good && totalCost != null ? String(Number(totalCost) / good) : null], ["Work in progress", runs?.wip_value]] as const).map(([k, v]) => (
                <div key={k} className="rounded-lg border border-border bg-surface px-3 py-2"><dt className="text-xs text-muted">{k}</dt>
                  <dd className={`font-semibold tabular-nums ${k === "Variance" && Number(v) > 0 ? "text-red-600" : "text-foreground"}`}>{money(v)}</dd></div>
              ))}
              {order.kind === "rework" && <p className="col-span-full text-xs text-muted">This order&apos;s cost is rework cost, kept apart from what the batch cost to make.</p>}
            </dl>
          )}

          {tab === "activity" && (activityQ.isLoading ? <TableState loading /> : (
            <ul className="divide-y divide-border text-sm">{(activityQ.data ?? []).map((a, i) => (
              <li key={i} className="flex flex-wrap justify-between gap-2 py-2"><span className="text-foreground">{a.summary}</span>
                <span className="text-xs text-muted">{a.by ? `${a.by} · ` : ""}{new Date(a.at).toLocaleString()}</span></li>))}
              {!activityQ.data?.length && <li className="py-6 text-center text-muted">Nothing recorded yet.</li>}</ul>
          ))}
          {error && <p role="alert" className="flex items-center gap-2 text-sm text-red-600"><AlertCircle size={14} aria-hidden /> {error}</p>}
        </div>
      </Drawer>

      <Drawer open={!!mode} onClose={() => setMode(null)} side="center" size="lg"
        title={mode === "issue" ? `Issue materials to ${order.order_number}` : mode === "return" ? "Return unused materials" : mode === "pause" ? `Pause ${order.order_number}` : `Release ${order.order_number}'s materials`}
        description={mode === "issue" ? "Out of the warehouse into work in progress." : mode === "return" ? "Good material goes back into stock at its issue cost; damaged material is a production loss."
          : mode === "pause" ? "Nothing can be recorded until it resumes; the pause counts as downtime." : "The order stays approved but no longer holds its materials."}>
        <form onSubmit={submit} className="space-y-4 p-5">
          {(mode === "issue" || mode === "return") && order.items.map((i) => {
            const left = Number(i.quantity_required) + Number(i.wastage_quantity ?? 0) - Number(i.issued_qty ?? 0) + Number(i.returned_quantity ?? 0);
            const max = mode === "return" ? unused(i.id) : undefined;
            if (mode === "return" && (max ?? 0) <= 0) return null;
            return (
              <div key={i.id} className="flex flex-wrap items-center gap-2">
                <span className="min-w-40 flex-1 text-sm">{i.product_name}<span className="block text-xs text-muted">{mode === "issue" ? `${qty(Math.max(left, 0))} still to issue` : `${qty(max)} issued and unused`}</span></span>
                <Input type="number" min={0} step="any" max={max} className="w-28 text-right" aria-label={`Quantity of ${i.product_name}`}
                  value={amounts[i.id] ?? ""} placeholder={mode === "issue" ? String(Math.max(left, 0)) : ""} onChange={(e) => setAmounts((a) => ({ ...a, [i.id]: e.target.value }))} />
                {mode === "return" && (
                  <Select aria-label={`Condition of ${i.product_name}`} className="w-32" value={damaged[i.id] ? "damaged" : "good"}
                    onChange={(e) => setDamaged((d) => ({ ...d, [i.id]: e.target.value === "damaged" }))}><option value="good">Good</option><option value="damaged">Damaged</option></Select>
                )}
              </div>
            );
          })}
          <Field label={mode === "release" || mode === "pause" ? "Reason" : "Note"} required={mode === "release" || mode === "pause"} hint={mode === "issue" ? "Needed when issuing more than planned" : undefined}>
            <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} required={mode === "release" || mode === "pause"} />
          </Field>
          {error && <p role="alert" className="flex items-center gap-2 text-sm text-red-600"><AlertCircle size={14} aria-hidden /> {error}</p>}
          <FormFooter submitLabel={mode === "issue" ? "Issue" : mode === "return" ? "Return" : mode === "pause" ? "Pause" : "Release"} busy={busy} onCancel={() => setMode(null)}
            disabled={mode === "release" || mode === "pause" ? !note.trim() : !Object.values(amounts).some((v) => Number(v) > 0)} />
        </form>
      </Drawer>
    </>
  );
}

/** What has to happen next, in plain words. */
function NextStep({ order }: { order: ApiProductionOrder }) {
  const T = useMfgTerms();
  const text = order.paused_at ? "Production is paused. Resume it to carry on."
    : order.status === "draft" ? "Next: check the materials and submit the order for approval."
    : order.status === "submitted" ? "Next: a supervisor approves it, which reserves the materials."
    : order.status === "approved" ? "Next: issue the materials (if your business issues them) and start production."
    : order.status === "in_progress" ? `Next: record what was made. Good output of batch-tracked ${T.lower("finished_product", true)} waits for quality inspection before it can be sold.`
    : order.status === "completed" ? "Next: a supervisor reconciles the plan against what happened, then closes the order."
    : order.status === "reconciled" ? "Next: close the order." : null;
  return text ? <p className="rounded-lg border border-border bg-surface px-3 py-2 text-sm text-foreground">{text}</p> : null;
}
