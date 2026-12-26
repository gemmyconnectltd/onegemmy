"use client";
import { apiErrorMessage } from "@/lib/api/errors";
import { useState } from "react";
import { CheckCircle2, PackageCheck, Plus, Truck, TriangleAlert } from "lucide-react";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { Drawer } from "@/components/ui/Drawer";
import { Button } from "@/components/ui/Button";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { useAppConfig } from "@/lib/appConfig";
import { useCompanyUsers, useCreateDelivery, useDeliveries, useDeliveryAction, useOrders } from "@/lib/api/hooks";
import type { ApiDelivery } from "@/lib/api/deliveries";

// order → load → dispatch → delivered with proof, or an exception someone else authorises → close. The server enforces every step.
const STATUSES = ["planned", "loaded", "dispatched", "delivered", "exception", "closed", "cancelled"];
const LABEL: Record<string, string> = {
  planned: "Planned", loaded: "Loaded", dispatched: "Dispatched", delivered: "Delivered", exception: "Exception", closed: "Closed", cancelled: "Cancelled",
};
const BADGE: Record<string, string> = {
  planned: "bg-surface text-muted border border-border", loaded: "bg-blue-100 text-blue-700", dispatched: "bg-indigo-100 text-indigo-700",
  delivered: "bg-emerald-100 text-emerald-700", exception: "bg-amber-100 text-amber-700", closed: "bg-surface text-muted border border-border",
  cancelled: "bg-red-100 text-red-600",
};
type Dialog = { kind: "plan" } | { kind: "dispatch"; d: ApiDelivery } | { kind: "deliver"; d: ApiDelivery } | null;
const detail = (err: unknown, fallback: string) => apiErrorMessage(err, fallback);

export default function DeliveriesPage() {
  const { brandColor: COLOR } = useAppConfig();
  const [filter, setFilter] = useState("all");
  const [dialog, setDialog] = useState<Dialog>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [plan, setPlan] = useState({ order_id: "", route: "" });
  const [dispatch, setDispatch] = useState({ vehicle: "", driver_id: "", route: "", delivery_note: "" });
  const [pod, setPod] = useState({ delivered: {} as Record<string, string>, received_by: "", signature_url: "", photo_url: "", exception_type: "",
    exception_reason: "", empties_collected: "0", payment_collected: "0" });

  const listQ = useDeliveries(filter === "all" ? undefined : filter);
  const allQ = useDeliveries();
  const ordersQ = useOrders(1, 100, "Completed", undefined, undefined, { enabled: dialog?.kind === "plan" });
  const usersQ = useCompanyUsers({ pageSize: 200, isActive: true }, { enabled: dialog?.kind === "dispatch" });
  const create = useCreateDelivery();
  const action = useDeliveryAction();
  const rows = listQ.data?.items ?? [];
  const all = allQ.data?.items ?? [];
  const count = (s: string) => all.filter((d) => d.status === s).length;

  const open = (next: Dialog) => {
    create.reset();
    action.reset();
    setFormError(null);
    if (next?.kind === "plan") setPlan({ order_id: "", route: "" });
    if (next?.kind === "dispatch") setDispatch({ vehicle: next.d.vehicle ?? "", driver_id: next.d.driver_id ?? "", route: next.d.route ?? "", delivery_note: next.d.delivery_note ?? "" });
    if (next?.kind === "deliver") setPod({ delivered: Object.fromEntries(next.d.lines.map((l) => [l.id, String(Number(l.quantity))])), received_by: "", signature_url: "",
      photo_url: "", exception_type: "", exception_reason: "", empties_collected: "0", payment_collected: "0" });
    setDialog(next);
  };
  const done = { onSuccess: () => setDialog(null), onError: (err: unknown) => setFormError(detail(err, "Couldn't save")) };
  const quick = (d: ApiDelivery, a: "load" | "authorise" | "close" | "cancel") =>
    action.mutate({ id: d.id, action: a, data: a === "cancel" ? { reason: "Cancelled from deliveries" } : undefined },
      { onSuccess: () => setError(null), onError: (err) => setError(detail(err, "Couldn't update the delivery")) });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <div>
          <h1 className="pesaa-page-title text-foreground">Deliveries</h1>
          <p className="text-sm text-muted mt-0.5">Load, dispatch and deliver completed sales. A delivery closes only with proof of delivery or an authorised exception.</p>
        </div>
        <Button color={COLOR} onClick={() => open({ kind: "plan" })}><Plus size={15} /> Plan delivery</Button>
      </div>
      {error && <p className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3">{error}</p>}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard label="To load" value={count("planned") + count("loaded")} icon={PackageCheck} color={COLOR} />
        <StatCard label="On the road" value={count("dispatched")} icon={Truck} color="#0284c7" />
        <StatCard label="Exceptions" value={count("exception")} icon={TriangleAlert} color="#b45309" />
        <StatCard label="Delivered" value={count("delivered") + count("closed")} icon={CheckCircle2} color="#10b981" />
      </div>

      <div className="flex items-center gap-1 bg-surface border border-border rounded-xl p-1 w-fit flex-wrap">
        {["all", ...STATUSES].map((t) => (
          <button key={t} onClick={() => setFilter(t)}
            className={`px-3 py-1.5 text-[12px] font-semibold rounded-lg transition-colors ${filter === t ? "text-white" : "text-foreground/50 hover:text-foreground"}`}
            style={filter === t ? { backgroundColor: COLOR } : undefined}>{t === "all" ? "All" : LABEL[t]}</button>
        ))}
      </div>

      <div className="bg-card border border-border rounded-xl overflow-hidden"><div className="overflow-x-auto">
        {listQ.isLoading || (listQ.isError && !listQ.data) ? (
          <TableState loading={listQ.isLoading} error={listQ.isError ? listQ.error : undefined} onRetry={() => void listQ.refetch()} />
        ) : rows.length === 0 ? (
          <div className="py-20 text-center"><Truck size={32} className="text-border mx-auto mb-3" /><p className="text-sm font-semibold text-muted">No deliveries</p></div>
        ) : (
          <TableScroll mobileLayout="cards"><table className="w-full min-w-[760px]">
            <thead><tr className="border-b border-border text-left">
              {["Delivery", "Items", "Vehicle / route", "Proof", "Status", ""].map((h) => (
                <th key={h} className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">{h}</th>
              ))}
            </tr></thead>
            <tbody className="divide-y divide-border">
              {rows.map((d) => (
                <tr key={d.id} className="hover:bg-surface/50 transition-colors">
                  <td className="px-4 py-3 text-sm font-bold text-foreground font-mono">{d.delivery_number}</td>
                  <td className="px-4 py-3 text-sm text-muted">
                    {d.lines.map((l) => `${l.product_name} ×${Number(l.quantity)}${l.batch_number ? ` (${l.batch_number})` : ""}`).join(", ")}
                  </td>
                  <td className="px-4 py-3 text-sm text-muted">{[d.vehicle, d.route, d.delivery_note].filter(Boolean).join(" · ") || "—"}</td>
                  <td className="px-4 py-3 text-sm text-muted">
                    {d.pod_received_by ? `Received by ${d.pod_received_by}` : "—"}
                    {d.exception_type && <span className="block text-[11px] text-amber-700">{d.exception_type}: {d.exception_reason}{d.exception_approved_by ? " (authorised)" : ""}</span>}
                  </td>
                  <td className="px-4 py-3"><span className={`inline-block text-[11px] font-semibold px-2.5 py-1 rounded-full ${BADGE[d.status]}`}>{LABEL[d.status]}</span></td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1.5 justify-end">
                      {d.status === "planned" && <Button size="sm" variant="secondary" disabled={action.isPending} onClick={() => quick(d, "load")}>Load</Button>}
                      {d.status === "loaded" && <Button size="sm" variant="secondary" onClick={() => open({ kind: "dispatch", d })}>Dispatch</Button>}
                      {d.status === "dispatched" && <Button size="sm" variant="secondary" onClick={() => open({ kind: "deliver", d })}>Record delivery</Button>}
                      {d.status === "exception" && !d.exception_approved_by && <Button size="sm" variant="secondary" disabled={action.isPending} onClick={() => quick(d, "authorise")}>Authorise exception</Button>}
                      {(d.status === "delivered" || (d.status === "exception" && d.exception_approved_by)) &&
                        <Button size="sm" variant="secondary" disabled={action.isPending} onClick={() => quick(d, "close")}>Close</Button>}
                      {(d.status === "planned" || d.status === "loaded") && <Button size="sm" variant="ghost" disabled={action.isPending} onClick={() => quick(d, "cancel")}>Cancel</Button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div></div>

      <Drawer open={dialog?.kind === "plan"} onClose={() => setDialog(null)} side="center" size="wide" title="Plan delivery"
        description="Choose a completed sale. Its lines and the batches they came from are loaded for the driver.">
        <form className="p-5 space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate({ order_id: plan.order_id, route: plan.route || null }, done); }}>
          <Field label="Sale" required>
            <Select value={plan.order_id} onChange={(e) => setPlan((p) => ({ ...p, order_id: e.target.value }))}>
              <option value="">Select a completed sale…</option>
              {(ordersQ.data?.items ?? []).map((o) => <option key={o.id} value={o.id}>{o.order_number}{o.customer?.name ? ` · ${o.customer.name}` : ""}</option>)}
            </Select>
          </Field>
          <Field label="Route"><Input value={plan.route} maxLength={120} onChange={(e) => setPlan((p) => ({ ...p, route: e.target.value }))} /></Field>
          {formError && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formError}</p>}
          <FormFooter submitLabel="Plan delivery" busy={create.isPending} busyLabel="Saving…" onCancel={() => setDialog(null)} disabled={!plan.order_id} color={COLOR} />
        </form>
      </Drawer>

      <Drawer open={dialog?.kind === "dispatch"} onClose={() => setDialog(null)} side="center" size="wide" title="Dispatch delivery"
        description="A dispatch needs the vehicle, the driver and the delivery note number. The driver sees only deliveries assigned to them.">
        {dialog?.kind === "dispatch" && (
          <form className="p-5 space-y-4" onSubmit={(e) => { e.preventDefault(); action.mutate({ id: dialog.d.id, action: "dispatch", data: { ...dispatch, driver_id: dispatch.driver_id || null } }, done); }}>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Field label="Vehicle" required><Input value={dispatch.vehicle} maxLength={60} onChange={(e) => setDispatch((x) => ({ ...x, vehicle: e.target.value }))} /></Field>
              <Field label="Driver" required>
                <Select value={dispatch.driver_id} onChange={(e) => setDispatch((x) => ({ ...x, driver_id: e.target.value }))}>
                  <option value="">Select driver…</option>
                  {(usersQ.data?.items ?? []).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                </Select>
              </Field>
              <Field label="Route"><Input value={dispatch.route} maxLength={120} onChange={(e) => setDispatch((x) => ({ ...x, route: e.target.value }))} /></Field>
              <Field label="Delivery note number" required><Input value={dispatch.delivery_note} maxLength={60} onChange={(e) => setDispatch((x) => ({ ...x, delivery_note: e.target.value }))} /></Field>
            </div>
            {formError && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formError}</p>}
            <FormFooter submitLabel="Dispatch" busy={action.isPending} busyLabel="Saving…" onCancel={() => setDialog(null)} color={COLOR} />
          </form>
        )}
      </Drawer>

      <Drawer open={dialog?.kind === "deliver"} onClose={() => setDialog(null)} side="center" size="wide" title="Record delivery"
        description="Quantities delivered and proof (who received it, signature or photo). Anything short is an exception with its reason.">
        {dialog?.kind === "deliver" && (
          <form className="p-5 space-y-4" onSubmit={(e) => {
            e.preventDefault();
            action.mutate({ id: dialog.d.id, action: "delivered", data: {
              lines: dialog.d.lines.map((l) => ({ line_id: l.id, delivered_qty: Number(pod.delivered[l.id] ?? l.quantity) })),
              received_by: pod.received_by || null, signature_url: pod.signature_url || null, photo_url: pod.photo_url || null,
              exception_type: pod.exception_type || null, exception_reason: pod.exception_reason || null,
              empties_collected: Number(pod.empties_collected) || 0, payment_collected: Number(pod.payment_collected) || 0,
            } }, done);
          }}>
            <div className="space-y-2">
              {dialog.d.lines.map((l) => (
                <div key={l.id} className="flex items-center gap-2">
                  <span className="flex-1 text-sm text-foreground">{l.product_name}{l.batch_number ? ` · ${l.batch_number}` : ""} <span className="text-muted">(loaded {Number(l.quantity)})</span></span>
                  <Input type="number" min={0} max={Number(l.quantity)} className="w-24 text-center" aria-label={`Delivered ${l.product_name}`}
                    value={pod.delivered[l.id] ?? ""} onChange={(e) => setPod((p) => ({ ...p, delivered: { ...p.delivered, [l.id]: e.target.value } }))} />
                </div>
              ))}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Field label="Received by"><Input value={pod.received_by} maxLength={120} onChange={(e) => setPod((p) => ({ ...p, received_by: e.target.value }))} /></Field>
              <Field label="Signature link"><Input value={pod.signature_url} onChange={(e) => setPod((p) => ({ ...p, signature_url: e.target.value }))} /></Field>
              <Field label="Photo link"><Input value={pod.photo_url} onChange={(e) => setPod((p) => ({ ...p, photo_url: e.target.value }))} /></Field>
              <Field label="Exception">
                <Select value={pod.exception_type} onChange={(e) => setPod((p) => ({ ...p, exception_type: e.target.value }))}>
                  <option value="">None</option><option value="short">Short</option><option value="refused">Refused</option>
                  <option value="damaged">Damaged</option><option value="failed">Failed</option>
                </Select>
              </Field>
              <Field label="Empties collected"><Input type="number" min={0} value={pod.empties_collected} onChange={(e) => setPod((p) => ({ ...p, empties_collected: e.target.value }))} /></Field>
              <Field label="Payment collected"><Input type="number" min={0} value={pod.payment_collected} onChange={(e) => setPod((p) => ({ ...p, payment_collected: e.target.value }))} /></Field>
            </div>
            {pod.exception_type && (
              <Field label="Exception reason" required>
                <Textarea rows={2} value={pod.exception_reason} onChange={(e) => setPod((p) => ({ ...p, exception_reason: e.target.value }))} />
              </Field>
            )}
            {formError && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formError}</p>}
            <FormFooter submitLabel="Save delivery" busy={action.isPending} busyLabel="Saving…" onCancel={() => setDialog(null)} color={COLOR} />
          </form>
        )}
      </Drawer>
    </div>
  );
}
