"use client";
import Link from "next/link";
import { useState } from "react";
import { AlertCircle, Plus, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { useAuth } from "@/lib/auth";
import { useBoms, useDemand, usePlanAction, usePlanCheck, usePlans, useSavePlan, useWorkCentres } from "@/lib/api/hooks";
import type { ApiPlan, ApiPlanLine } from "@/lib/api/manufacturing";
import { toast } from "@/lib/feedback";
import { errorText, qty, useMfgFlags } from "@/components/manufacturing/workflow";
import { useMfgTerms } from "@/lib/manufacturing/terms";

const STATUS: Record<ApiPlan["status"], string> = {
  draft: "pesaa-badge pesaa-badge-neutral", approved: "pesaa-badge pesaa-badge-warning", generated: "pesaa-badge pesaa-badge-success", cancelled: "pesaa-badge pesaa-badge-error",
};
type Line = ApiPlanLine & { key: string };
const blank = (product_id = ""): Line => ({ key: crypto.randomUUID(), product_id, quantity: 1, start_date: null, due_date: null, work_centre_id: null, priority: "normal" });

/** What to make and when: demand from open sales and reorder levels, plans checked for materials and capacity, then (once approved)
 *  draft work orders. Nothing is bought here: shortages go to Material planning, which raises requisitions for approval. */
export default function ProductionPlanningPage() {
  const T = useMfgTerms();
  const { hasPermission } = useAuth();
  const { on } = useMfgFlags();
  const demandQ = useDemand();
  const plansQ = usePlans(1, 50);
  const bomsQ = useBoms(1, 500, { status: "Approved" });
  const centresQ = useWorkCentres(true, { enabled: on("scheduling") });
  const save = useSavePlan();
  const action = usePlanAction();
  const { confirm, dialog } = useConfirmDialog();
  const [picked, setPicked] = useState<Record<string, number>>({});
  const [editing, setEditing] = useState<ApiPlan | "new" | null>(null);
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const [checking, setChecking] = useState<ApiPlan | null>(null);
  const checkQ = usePlanCheck(checking?.id ?? null);
  const [error, setError] = useState<string | null>(null);
  const makeable = (bomsQ.data?.items ?? []).filter((b) => b.product_id);

  const openNew = (fromDemand = false) => {
    setError(null);
    setName(`Plan ${new Date().toLocaleDateString()}`);
    setNotes("");
    const demand = demandQ.data ?? [];
    setLines(fromDemand ? Object.entries(picked).filter(([, n]) => n > 0).map(([pid, n]) => {
      const d = demand.find((x) => x.product_id === pid);
      return { ...blank(pid), quantity: n, due_date: d?.earliest_due ?? null, source: d?.source ?? "manual" };
    }) : [blank(makeable[0]?.product_id ?? "")]);
    setEditing("new");
  };
  const openEdit = (p: ApiPlan) => {
    setError(null);
    setName(p.name);
    setNotes(p.notes ?? "");
    setLines(p.lines.map((l) => ({ ...l, key: l.id ?? crypto.randomUUID() })));
    setEditing(p);
  };
  const setLine = (key: string, patch: Partial<Line>) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    save.mutate({ id: editing === "new" ? undefined : editing?.id, data: { name, notes: notes || null,
      lines: lines.filter((l) => l.product_id).map((l) => { const { key, ...rest } = l; void key; return rest; }) } }, {
      onSuccess: () => { toast("Plan saved", "success"); setEditing(null); setPicked({}); },
      onError: (err) => setError(errorText(err, "Couldn't save the plan")),
    });
  };
  const run = (p: ApiPlan, act: "approve" | "generate" | "cancel") => {
    const labels = { approve: "Approve", generate: "Create work orders", cancel: "Cancel plan" };
    confirm({
      title: `${labels[act]}: ${p.reference}`,
      message: act === "generate" ? "Creates one draft work order per line; each is then submitted and approved as usual."
        : act === "approve" ? "Approve this plan so its work orders can be created." : "The plan is cancelled; no work orders are created from it.",
      confirmLabel: labels[act], danger: act === "cancel",
      onConfirm: () => action.mutateAsync({ id: p.id, action: act, reason: act === "cancel" ? "Cancelled from planning" : undefined }, {
        onSuccess: () => toast(act === "generate" ? "Draft work orders created" : act === "approve" ? "Plan approved" : "Plan cancelled", "success"),
        onError: (err) => setError(errorText(err, "That didn't work")),
      }),
    });
  };
  const demand = demandQ.data ?? [];
  const plans = plansQ.data?.items ?? [];

  return (
    <div className="space-y-6">
      {dialog}
      <div className="pesaa-responsive-toolbar flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="pesaa-page-title text-foreground">Production planning</h1>
          <p className="mt-0.5 text-sm text-muted">Decide what to make and when, check materials and capacity, then create the work orders.</p>
        </div>
        {hasPermission("work_orders:create") && <Button onClick={() => openNew(false)}><Plus size={15} aria-hidden /> New plan</Button>}
      </div>
      {error && <p role="alert" className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-600"><AlertCircle size={15} aria-hidden /> {error}</p>}

      <section className="overflow-hidden rounded-xl border border-border bg-card">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
          <div>
            <h2 className="pesaa-card-title text-foreground">Demand</h2>
            <p className="text-xs text-muted">Open sales orders and products below their minimum stock, less stock and what is already in production.</p>
          </div>
          {hasPermission("work_orders:create") && Object.values(picked).some((n) => n > 0) && <Button size="sm" onClick={() => openNew(true)}>Plan the selected</Button>}
        </div>
        {demandQ.isLoading ? <TableState loading /> : demand.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-muted">Nothing needs making: stock covers open sales and minimum levels.</p>
        ) : (
          <TableScroll label="Demand"><table className="w-full min-w-[760px]">
            <thead><tr className="text-left"><th className="px-4 py-3">Product</th><th className="px-4 py-3">Why</th><th className="px-4 py-3 text-right">On hand</th>
              <th className="px-4 py-3 text-right">In production</th><th className="px-4 py-3 text-right">Sold, not delivered</th><th className="px-4 py-3">Due</th>
              <th className="px-4 py-3 text-right">To make</th></tr></thead>
            <tbody className="divide-y divide-border">
              {demand.map((d) => (
                <tr key={d.product_id}>
                  <td className="px-4 py-3 text-sm"><p className="font-medium">{d.name}</p><p className="text-xs text-muted">{d.bom}</p></td>
                  <td className="px-4 py-3 text-sm">{d.source === "sales" ? `${d.sales_orders} sales order(s)` : `Below minimum (${qty(d.min_stock)})`}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(d.on_hand)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(d.in_production)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(d.sales_demand)}</td>
                  <td className="px-4 py-3 text-sm">{d.earliest_due ?? "—"}</td>
                  <td className="px-4 py-3 text-right">
                    <Input type="number" min={0} className="ml-auto w-24 text-right" aria-label={`Quantity of ${d.name} to plan`}
                      value={picked[d.product_id] ?? ""} placeholder={String(d.suggested)}
                      onChange={(e) => setPicked((p) => ({ ...p, [d.product_id]: Number(e.target.value) || 0 }))}
                      onFocus={() => setPicked((p) => (d.product_id in p ? p : { ...p, [d.product_id]: d.suggested }))} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </section>

      <section className="overflow-hidden rounded-xl border border-border bg-card">
        <h2 className="pesaa-card-title border-b border-border px-4 py-3 text-foreground">Plans</h2>
        {plansQ.isLoading ? <TableState loading /> : plans.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-muted">No plans yet.</p>
        ) : (
          <TableScroll mobileLayout="cards" label="Plans"><table className="w-full min-w-[720px]">
            <thead><tr className="text-left"><th className="px-4 py-3">Plan</th><th className="px-4 py-3">Lines</th><th className="px-4 py-3">Status</th><th className="px-4 py-3" /></tr></thead>
            <tbody className="divide-y divide-border">
              {plans.map((p) => (
                <tr key={p.id}>
                  <td className="px-4 py-3 text-sm"><p className="font-mono font-semibold">{p.reference}</p><p className="text-muted">{p.name}</p></td>
                  <td className="px-4 py-3 text-sm">{p.lines.map((l) => `${l.product_name} × ${qty(l.quantity)}${l.start_date ? ` (${l.start_date})` : ""}`).join(", ")}</td>
                  <td className="px-4 py-3 text-sm"><span className={STATUS[p.status]}>{p.status}</span></td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap justify-end gap-1.5">
                      <Button size="sm" variant="secondary" onClick={() => setChecking(p)}>Check</Button>
                      {p.status === "draft" && hasPermission("work_orders:update") && <Button size="sm" variant="secondary" onClick={() => openEdit(p)}>Edit</Button>}
                      {p.status === "draft" && hasPermission("work_orders:approve") && <Button size="sm" variant="secondary" onClick={() => run(p, "approve")}>Approve</Button>}
                      {p.status === "approved" && hasPermission("work_orders:create") && <Button size="sm" onClick={() => run(p, "generate")}>Create work orders</Button>}
                      {p.status === "generated" && <Link className="text-sm font-semibold text-accent hover:underline" href="/manufacturing/work-orders">Work orders</Link>}
                      {(p.status === "draft" || p.status === "approved") && hasPermission("work_orders:update") && <Button size="sm" variant="ghost" onClick={() => run(p, "cancel")}>Cancel</Button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </section>

      <Drawer open={!!editing} onClose={() => setEditing(null)} side="center" size="wide" title={editing === "new" ? "New production plan" : `Edit ${editing ? (editing as ApiPlan).reference : ""}`}
        description={`${T.word("finished_product", true)} with an approved ${T.lower("bom")}, how many and when.`}>
        <form onSubmit={submit} className="space-y-4 p-5">
          <Field label="Name" required><Input required maxLength={150} value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <div className="space-y-2">
            {lines.map((l) => (
              <div key={l.key} className="flex flex-wrap items-end gap-2 rounded-lg border border-border p-2">
                <Field label="Product" className="min-w-48 flex-1">
                  <Select value={l.product_id} onChange={(e) => setLine(l.key, { product_id: e.target.value })}>
                    <option value="">Select…</option>
                    {makeable.map((b) => <option key={b.id} value={b.product_id!}>{b.product_name}</option>)}
                  </Select>
                </Field>
                <Field label="Quantity" className="w-28"><Input type="number" min={1} value={l.quantity} onChange={(e) => setLine(l.key, { quantity: Number(e.target.value) || 1 })} /></Field>
                <Field label="Start" className="w-40"><Input type="date" value={l.start_date ?? ""} onChange={(e) => setLine(l.key, { start_date: e.target.value || null })} /></Field>
                <Field label="Due" className="w-40"><Input type="date" value={l.due_date ?? ""} onChange={(e) => setLine(l.key, { due_date: e.target.value || null })} /></Field>
                <Field label="Priority" className="w-32">
                  <Select value={l.priority} onChange={(e) => setLine(l.key, { priority: e.target.value })}>
                    {["low", "normal", "high", "urgent"].map((p) => <option key={p} value={p}>{p}</option>)}
                  </Select>
                </Field>
                {on("scheduling") && (
                  <Field label="Work centre" className="w-44">
                    <Select value={l.work_centre_id ?? ""} onChange={(e) => setLine(l.key, { work_centre_id: e.target.value || null })}>
                      <option value="">—</option>
                      {(centresQ.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                    </Select>
                  </Field>
                )}
                <Button type="button" variant="ghost" size="sm" aria-label="Remove line" onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}><X size={14} aria-hidden /></Button>
              </div>
            ))}
            <Button type="button" variant="secondary" size="sm" onClick={() => setLines((ls) => [...ls, blank(makeable[0]?.product_id ?? "")])}><Plus size={13} aria-hidden /> Add product</Button>
          </div>
          <Field label="Notes"><Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
          {error && <p role="alert" className="flex items-center gap-2 text-sm text-red-600"><AlertCircle size={14} aria-hidden /> {error}</p>}
          <FormFooter submitLabel="Save plan" busy={save.isPending} onCancel={() => setEditing(null)} disabled={!name.trim() || !lines.some((l) => l.product_id)} />
        </form>
      </Drawer>

      <Drawer open={!!checking} onClose={() => setChecking(null)} side="center" size="wide" title={checking ? `Check ${checking.reference}` : "Check"}
        description="Materials against stock not already needed by other open work orders, and work-centre capacity over the plan's dates.">
        <div className="space-y-4 p-5">
          {checkQ.isLoading ? <TableState loading /> : checkQ.isError ? <p role="alert" className="text-sm text-red-600">{errorText(checkQ.error, "Couldn't check the plan")}</p> : checkQ.data && (
            <>
              <p className="text-sm">{checkQ.data.short_materials ? `${checkQ.data.short_materials} material(s) short` : "Materials are covered"}
                {checkQ.data.capacity.length > 0 && (checkQ.data.over_capacity ? ` · ${checkQ.data.over_capacity} work centre(s) over capacity` : " · capacity is enough")}
                {checkQ.data.short_materials > 0 && <> · <Link href="/manufacturing/mrp" className="font-semibold text-accent hover:underline">Material planning</Link></>}</p>
              <TableScroll label="Materials"><table className="w-full min-w-[560px]">
                <thead><tr className="text-left"><th className="px-3 py-2">Material</th><th className="px-3 py-2 text-right">Needed</th><th className="px-3 py-2 text-right">Free</th>
                  <th className="px-3 py-2 text-right">Short</th></tr></thead>
                <tbody className="divide-y divide-border">
                  {checkQ.data.materials.map((m) => (
                    <tr key={m.product_id}><td className="px-3 py-2 text-sm">{m.name}</td><td className="px-3 py-2 text-right text-sm tabular-nums">{qty(m.needed)}</td>
                      <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(m.free)}</td>
                      <td className={`px-3 py-2 text-right text-sm font-semibold tabular-nums ${Number(m.short) > 0 ? "text-red-600" : ""}`}>{Number(m.short) > 0 ? qty(m.short) : "—"}</td></tr>
                  ))}
                </tbody>
              </table></TableScroll>
              {checkQ.data.capacity.map((c) => (
                <p key={c.work_centre_id} className="text-sm">{c.name}: {c.hours_needed ? `${qty(c.hours_needed)} h needed` : "no capacity set"}
                  {c.hours_available ? ` of ${qty(c.hours_available)} h available` : ""}{c.over && <span className="pesaa-badge pesaa-badge-error ml-2">Over</span>}</p>
              ))}
            </>
          )}
        </div>
      </Drawer>
    </div>
  );
}
