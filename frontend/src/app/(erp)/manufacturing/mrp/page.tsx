"use client";
import { useState } from "react";
import { AlertCircle, ClipboardList, PackageX, Timer } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Form";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import { useMrp, useRaiseRequisitions } from "@/lib/api/hooks";
import { toast } from "@/lib/feedback";
import { WorkflowOff, errorText, qty, useMfgFlags } from "@/components/manufacturing/workflow";

const STATUS: Record<string, { label: string; badge: string }> = {
  late: { label: "Too late", badge: "pesaa-badge pesaa-badge-error" },
  short: { label: "Short", badge: "pesaa-badge pesaa-badge-warning" },
  ok: { label: "Covered", badge: "pesaa-badge pesaa-badge-success" },
};

/** Material planning: what open work orders still need, against stock and purchases on the way; shortages become purchase
 *  requisitions for the people who approve purchases (nothing is ordered automatically). */
export default function MrpPage() {
  const { on, loading: flagsLoading } = useMfgFlags();
  const { hasPermission } = useAuth();
  const [horizon, setHorizon] = useState(30);
  const enabled = on("mrp");
  const q = useMrp(horizon, { enabled });
  const raise = useRaiseRequisitions();
  const [chosen, setChosen] = useState<Record<string, number>>({});
  const [error, setError] = useState<string | null>(null);

  if (!flagsLoading && !enabled) {
    return <WorkflowOff name="Material planning" help="See shortages across open work orders and raise purchase requisitions for them." />;
  }
  const plan = q.data;
  const toBuy = (plan?.materials ?? []).filter((m) => m.status !== "ok");
  const picked = Object.entries(chosen).filter(([, n]) => n > 0);

  const submit = () => {
    setError(null);
    raise.mutate(picked.map(([product_id, quantity]) => ({ product_id, quantity })), {
      onSuccess: (r) => { setChosen({}); toast(`${r.data.length} requisition${r.data.length === 1 ? "" : "s"} raised for approval in Purchases`, "success"); },
      onError: (err) => setError(errorText(err, "Couldn't raise the requisitions")),
    });
  };

  return (
    <div className="space-y-6">
      <div className="pesaa-responsive-toolbar flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="pesaa-page-title text-foreground">Material planning</h1>
          <p className="mt-0.5 text-sm text-muted">What open work orders still need, against stock and purchase orders on the way.</p>
        </div>
        <Field label="Plan ahead">
          <Select value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>
            {[7, 14, 30, 60, 90].map((d) => <option key={d} value={d}>{d} days</option>)}
          </Select>
        </Field>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
        <StatCard label="Open work orders" value={plan?.orders ?? 0} icon={ClipboardList} loading={q.isLoading} />
        <StatCard label="Materials short" value={plan?.shortages ?? 0} icon={PackageX} loading={q.isLoading} tone={plan?.shortages ? "warning" : "default"} />
        <StatCard label="Arriving too late" value={plan?.materials.filter((m) => m.status === "late").length ?? 0} icon={Timer} loading={q.isLoading}
          tone={plan?.materials.some((m) => m.status === "late") ? "danger" : "default"} />
      </div>

      {error && <p role="alert" className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-600"><AlertCircle size={15} aria-hidden /> {error}</p>}

      {plan && plan.make.length > 0 && (
        <section className="rounded-xl border border-border bg-card p-4">
          <h2 className="pesaa-card-title text-foreground">Sub-assemblies to make</h2>
          <p className="mt-0.5 text-sm text-muted">Stock doesn&apos;t cover these; plan a work order for each. Their materials are included below.</p>
          <ul className="mt-3 space-y-1 text-sm">
            {plan.make.map((m) => <li key={m.product_id}><span className="font-semibold">{m.name}</span>: {qty(m.quantity)} for {m.orders.join(", ")}{m.need_by ? ` (by ${m.need_by})` : ""}</li>)}
          </ul>
        </section>
      )}

      <div className="overflow-hidden rounded-xl border border-border bg-card">
        {q.isLoading || (q.isError && !plan) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : !plan?.materials.length ? (
          <TableState empty title="Nothing to plan" hint="Open work orders' materials appear here." />
        ) : (
          <TableScroll label="Material plan"><table className="w-full min-w-[960px]">
            <thead><tr className="text-left">
              <th className="px-4 py-3">Material</th><th className="px-4 py-3 text-right">Needed</th><th className="px-4 py-3 text-right">On hand</th>
              <th className="px-4 py-3 text-right">On order</th><th className="px-4 py-3 text-right">Short</th><th className="px-4 py-3">Need by</th>
              <th className="px-4 py-3">Could arrive</th><th className="px-4 py-3">Status</th><th className="px-4 py-3 text-right">Request</th>
            </tr></thead>
            <tbody className="divide-y divide-border">
              {plan.materials.map((m) => (
                <tr key={m.product_id}>
                  <td className="px-4 py-3 text-sm">
                    <p className="font-medium text-foreground">{m.name}</p>
                    <p className="text-xs text-muted">{m.orders.slice(0, 4).join(", ")}{m.via.length ? ` · via ${m.via.join(", ")}` : ""}</p>
                  </td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(m.demand)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(m.on_hand)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(m.on_order)}{m.on_order_date && <span className="block text-xs text-muted">{m.on_order_date}</span>}</td>
                  <td className="px-4 py-3 text-right text-sm font-semibold tabular-nums">{Number(m.shortage) > 0 ? qty(m.shortage) : "—"}</td>
                  <td className="px-4 py-3 text-sm">{m.need_by ?? "—"}</td>
                  <td className="px-4 py-3 text-sm">{m.expected_date ?? (m.lead_time_days == null && m.status !== "ok" ? "Lead time not set" : "—")}</td>
                  <td className="px-4 py-3 text-sm"><span className={STATUS[m.status].badge}>{STATUS[m.status].label}</span></td>
                  <td className="px-4 py-3 text-right">
                    {m.status !== "ok" && hasPermission("mrp:create") ? (
                      <Input type="number" min={0} step="any" className="ml-auto w-28 text-right" aria-label={`Quantity of ${m.name} to request`}
                        value={chosen[m.product_id] ?? Number(m.suggested_quantity)}
                        onChange={(e) => setChosen((c) => ({ ...c, [m.product_id]: Number(e.target.value) || 0 }))}
                        onFocus={() => setChosen((c) => (m.product_id in c ? c : { ...c, [m.product_id]: Number(m.suggested_quantity) }))} />
                    ) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div>

      {hasPermission("mrp:create") && toBuy.length > 0 && (
        <div className="flex flex-wrap items-center justify-end gap-3">
          <Button variant="secondary" onClick={() => setChosen(Object.fromEntries(toBuy.map((m) => [m.product_id, Number(m.suggested_quantity)])))}>
            Use suggested quantities
          </Button>
          <Button onClick={submit} disabled={!picked.length} loading={raise.isPending} loadingLabel="Raising…">
            Raise {picked.length || ""} requisition{picked.length === 1 ? "" : "s"}
          </Button>
        </div>
      )}
    </div>
  );
}
