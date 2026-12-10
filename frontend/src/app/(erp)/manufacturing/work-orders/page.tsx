"use client";
import { SelfApprovedBadge } from "@/components/manufacturing/BatchStatusBadge";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { useAppConfig } from "@/lib/appConfig";
import { useState } from "react";
import {
  Factory, Plus, Layers, CheckCircle2, Boxes, Trash2, AlertCircle,
  PlayCircle, Package, Calendar, X,
} from "lucide-react";
import { useProductionOrders, useProducts, useCreateProductionOrder, useCompleteProductionOrder, useDeleteProductionOrder, useProductionOrderAction } from "@/lib/api/hooks";
import type { WorkOrderAction } from "@/lib/api/manufacturing";
import type { ApiProductionOrder } from "@/lib/api/manufacturing";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, Textarea, FormFooter } from "@/components/ui/Form";
import { Button } from "@/components/ui/Button";
import { BulkActionBar } from "@/components/ui/BulkActionBar";
import { useBulkSelection } from "@/lib/useBulkSelection";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { TableState } from "@/components/ui/TableState";

// draft → submitted → approved → in_progress → completed → reconciled → closed (or cancelled). The server enforces every step.
const STATUS_OPTS = ["draft", "submitted", "approved", "in_progress", "completed", "reconciled", "closed", "cancelled"];
const STATUS_LABEL: Record<string, string> = {
  draft: "Draft", submitted: "Submitted", approved: "Approved", in_progress: "In progress", completed: "Completed",
  reconciled: "Reconciled", closed: "Closed", cancelled: "Cancelled",
};
const statusBadge: Record<string, string> = {
  draft: "bg-surface text-muted border border-border",
  submitted: "bg-blue-100 text-blue-700",
  approved: "bg-indigo-100 text-indigo-700",
  in_progress: "bg-amber-100 text-amber-700",
  completed: "bg-emerald-100 text-emerald-700",
  reconciled: "bg-emerald-100 text-emerald-700",
  closed: "bg-surface text-muted border border-border",
  cancelled: "bg-red-100 text-red-600",
};
// The next step from each status, and who may take it (checked again by the server).
const NEXT: Record<string, { action: WorkOrderAction; label: string } | undefined> = {
  draft: { action: "submit", label: "Submit" },
  submitted: { action: "approve", label: "Approve" },
  approved: { action: "start", label: "Start" },
  completed: { action: "reconcile", label: "Reconcile" },
  reconciled: { action: "close", label: "Close" },
};
const CANCELLABLE = new Set(["draft", "submitted", "approved", "in_progress"]);
const DONE = new Set(["completed", "reconciled", "closed"]);

type ComponentRow = { id: string; product_id: string; quantity_required: number; wastage_quantity: number };
const EMPTY_FORM = { product_id: "", quantity: 1, scheduled_date: "", notes: "", shift: "", line_equipment: "", water_allocation_litres: "",
  components: [] as ComponentRow[] };
type CompletionForm = { good_qty: number; rejected_qty: number; damaged: Record<string, number>; actual_water_litres: string; downtime_minutes: string; variance_reason: string };

export default function WorkOrdersPage() {
  const { brandColor } = useAppConfig();
  const COLOR = brandColor;
  const [error, setError] = useState<string | null>(null);
  const [shownLoadError, setShownLoadError] = useState<string | null>(null);
  const [filter, setFilter] = useState("All");
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);

  const ordersQ = useProductionOrders(1, 500);
  const productsQ = useProducts(1, 500);
  const loading = ordersQ.isLoading || productsQ.isLoading;
  const listFailed = ordersQ.isError && !ordersQ.data;  // shown in place of the list, with a retry — never as "no records"
  const orders = ordersQ.data?.items ?? [];
  const products = productsQ.data?.items ?? [];

  const loadError = ordersQ.error ?? productsQ.error;
  const loadErrorMessage = loadError ? (loadError as { detail?: string })?.detail ?? "Failed to load production orders" : null;
  if (loadErrorMessage !== shownLoadError) {
    setShownLoadError(loadErrorMessage);
    if (loadErrorMessage !== null) setError(loadErrorMessage);
  }

  const createOrder = useCreateProductionOrder();
  const completeOrder = useCompleteProductionOrder();
  const deleteOrder = useDeleteProductionOrder();
  const orderAction = useProductionOrderAction();
  const saving = createOrder.isPending;
  const completing = completeOrder.isPending;
  // The completion dialog: its own form and error, reset every time it opens (never another order's message).
  const [completingOrder, setCompletingOrder] = useState<ApiProductionOrder | null>(null);
  const [completion, setCompletion] = useState<CompletionForm>({ good_qty: 0, rejected_qty: 0, damaged: {}, actual_water_litres: "", downtime_minutes: "", variance_reason: "" });
  const [completionError, setCompletionError] = useState<string | null>(null);

  const completedOrders = orders.filter((o) => DONE.has(o.status));
  const unitsProduced = completedOrders.reduce((s, o) => s + (o.good_qty ?? o.quantity), 0);
  const inProgress = orders.filter((o) => o.status === "in_progress" || o.status === "approved").length;

  const stats = [
    { label: "Work Orders", value: orders.length, icon: Factory, color: COLOR },
    { label: "In Progress", value: inProgress, icon: Layers, color: "#0284c7" },
    { label: "Completed", value: completedOrders.length, icon: CheckCircle2, color: "#10b981" },
    { label: "Units Produced", value: unitsProduced, icon: Boxes, color: "#b45309" },
  ];

  const displayed = orders.filter((o) => filter === "All" || o.status === filter);
  const deletableIds = displayed.filter((o) => o.status === "draft").map((o) => o.id);
  const bulk = useBulkSelection(deletableIds);
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const [bulkDeleting, setBulkDeleting] = useState(false);

  function confirmBulkDelete() {
    confirm({
      title: "Delete Work Orders",
      message: `Delete ${bulk.count} selected work order${bulk.count === 1 ? "" : "s"}? This cannot be undone.`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: async () => {
        setBulkDeleting(true);
        await Promise.allSettled(Array.from(bulk.selected).map((id) => deleteOrder.mutateAsync(id)));
        setBulkDeleting(false);
        bulk.clear();
      },
    });
  }

  const openAdd = () => {
    setForm({ ...EMPTY_FORM, components: [] });
    setFormError(null);
    setShowAdd(true);
  };
  const closeDrawer = () => setShowAdd(false);

  const addComponent = () =>
    setForm((f) => ({ ...f, components: [...f.components, { id: crypto.randomUUID(), product_id: products[0]?.id ?? "", quantity_required: 1, wastage_quantity: 0 }] }));
  const setComponent = (i: number, patch: Partial<ComponentRow>) =>
    setForm((f) => ({ ...f, components: f.components.map((c, idx) => (idx === i ? { ...c, ...patch } : c)) }));
  const removeComponent = (i: number) =>
    setForm((f) => ({ ...f, components: f.components.filter((_, idx) => idx !== i) }));

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const product = products.find((p) => p.id === form.product_id);
    const items = form.components
      .filter((c) => c.product_id)
      .map((c) => {
        const p = products.find((x) => x.id === c.product_id);
        return { product_id: c.product_id, product_name: p?.name ?? null, quantity_required: c.quantity_required, wastage_quantity: c.wastage_quantity };
      });
    if (!form.product_id || !product) {
      setFormError("Select the finished product for this work order.");
      return;
    }
    const payload = {
      product_id: form.product_id,
      product_name: product.name,
      quantity: form.quantity,
      scheduled_date: form.scheduled_date || null,
      notes: form.notes.trim() || null,
      shift: form.shift.trim() || null,
      line_equipment: form.line_equipment.trim() || null,
      water_allocation_litres: form.water_allocation_litres ? Number(form.water_allocation_litres) : null,
      items,  // empty: the server loads the SKU's approved default BOM
    };
    createOrder.mutate(payload, {
      onSuccess: () => { setError(null); closeDrawer(); },
      onError: (err: Error) => setFormError((err as { detail?: string })?.detail ?? "Failed to create work order"),
    });
  };

  const openComplete = (o: ApiProductionOrder) => {
    completeOrder.reset();
    setCompletionError(null);
    setCompletion({ good_qty: o.quantity, rejected_qty: 0, damaged: {}, actual_water_litres: o.planned_litres ? String(Number(o.planned_litres)) : "",
      downtime_minutes: "", variance_reason: "" });
    setCompletingOrder(o);
  };
  const submitCompletion = (e: React.FormEvent) => {
    e.preventDefault();
    if (!completingOrder) return;
    setCompletionError(null);
    completeOrder.mutate({ id: completingOrder.id, data: {
      good_qty: completion.good_qty, rejected_qty: completion.rejected_qty,
      damaged: Object.entries(completion.damaged).filter(([, q]) => q > 0).map(([item_id, quantity]) => ({ item_id, quantity })),
      actual_water_litres: completion.actual_water_litres ? Number(completion.actual_water_litres) : null,
      downtime_minutes: completion.downtime_minutes ? Number(completion.downtime_minutes) : null,
      variance_reason: completion.variance_reason.trim() || null,
    } }, {
      onSuccess: () => setCompletingOrder(null),
      onError: (err: Error) => setCompletionError((err as { detail?: string })?.detail ?? "Failed to complete work order"),
    });
  };

  const runAction = (o: ApiProductionOrder, action: WorkOrderAction, label: string) => {
    const needsReason = action === "cancel";
    confirm({
      title: `${label} ${o.order_number}`,
      message: action === "approve"
        ? "Approving checks materials, approved water and quality holds on the line, then reserves the components."
        : action === "cancel" ? "Cancelling releases any reserved materials." : `${label} this work order?`,
      confirmLabel: label,
      danger: action === "cancel",
      onConfirm: () => orderAction.mutateAsync({ id: o.id, action, reason: needsReason ? "Cancelled from work orders" : undefined }, {
        onError: (err: Error) => setError((err as { detail?: string })?.detail ?? `Failed to ${label.toLowerCase()} work order`),
      }),
    });
  };

  const handleDelete = (o: ApiProductionOrder) => {
    confirm({
      title: "Delete Work Order",
      message: `Delete work order ${o.order_number}? This cannot be undone.`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: () => deleteOrder.mutateAsync(o.id, {
        onError: (err: Error) => setError((err as { detail?: string })?.detail ?? "Failed to delete work order"),
      }),
    });
  };

  return (
    <div className="space-y-6">
      {confirmDialog}
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <div>
          <h1 className="pesaa-page-title text-foreground">Work Orders</h1>
          <p className="text-sm text-muted mt-0.5">{loading ? "Loading..." : `${orders.length} work orders`}</p>
        </div>
        <Button color={COLOR} onClick={openAdd}><Plus size={15} /> New Work Order</Button>
      </div>

      {error && (
        <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3">
          <AlertCircle size={15} /> {error}
          <button className="ml-auto text-xs underline" onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {stats.map((s) => <StatCard key={s.label} label={s.label} value={s.value} icon={s.icon} color={s.color} />)}
      </div>

      <div className="flex items-center gap-1 bg-surface border border-border rounded-xl p-1 w-fit flex-wrap">
        {["All", ...STATUS_OPTS].map((t) => (
          <button key={t} onClick={() => setFilter(t)}
            className={`px-3 py-1.5 text-[12px] font-semibold rounded-lg transition-colors ${filter === t ? "text-white" : "text-foreground/50 hover:text-foreground"}`}
            style={filter === t ? { backgroundColor: COLOR } : undefined}>
            {t === "All" ? t : STATUS_LABEL[t]}
          </button>
        ))}
      </div>

      {bulk.count > 0 && (
        <BulkActionBar count={bulk.count} label="work order" onDelete={confirmBulkDelete} onClear={bulk.clear} deleting={bulkDeleting} />
      )}

      <div className="bg-card border border-border rounded-xl overflow-hidden"><div className="overflow-x-auto">
        {loading || listFailed ? (
          <TableState loading={loading} error={listFailed ? ordersQ.error : undefined} onRetry={() => void ordersQ.refetch()} />
        ) : displayed.length === 0 ? (
          <div className="py-20 text-center">
            <Factory size={32} className="text-border mx-auto mb-3" />
            <p className="text-sm font-semibold text-muted">No work orders yet</p>
            <p className="text-xs text-muted mt-1 mb-4">Create a work order to assemble finished goods from components</p>
            <Button color={COLOR} size="sm" onClick={openAdd}><Plus size={13} /> New Work Order</Button>
          </div>
        ) : (
          <TableScroll mobileLayout="cards"><table className="w-full min-w-[640px]">
            <thead>
              <tr className="border-b border-border text-left">
                <th className="px-4 py-3 w-10">
                  <input type="checkbox" checked={bulk.allSelected} ref={(el) => { if (el) el.indeterminate = bulk.someSelected; }} onChange={bulk.toggleAll} className="w-4 h-4 rounded" disabled={deletableIds.length === 0} />
                </th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Order</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Product</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide text-right">Qty</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Components (total)</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">BOM</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Scheduled</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Status</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {displayed.map((o) => (
                <tr key={o.id} className="hover:bg-surface/50 transition-colors group">
                  <td className="px-4 py-3">
                    {o.status === "draft" && (
                      <input type="checkbox" checked={bulk.selected.has(o.id)} onChange={() => bulk.toggle(o.id)} className="w-4 h-4 rounded" />
                    )}
                  </td>
                  <td className="px-4 py-3 text-sm font-bold text-foreground">{o.order_number}</td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <Package size={13} className="text-muted" />
                      <span className="text-sm font-medium text-foreground">{o.product_name ?? "—"}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right text-sm font-semibold text-foreground tabular-nums">{o.quantity}</td>
                  <td className="px-4 py-3 text-sm text-muted">
                    {o.items.length > 0
                      ? o.items.map((i) => `${i.product_name ?? "?"} ×${i.quantity_required}${i.is_variance ? " (changed from BOM)" : ""}`).join(", ")
                      : "—"}
                  </td>
                  <td className="px-4 py-3 text-sm text-muted">{o.bom_name ? `${o.bom_name} v${o.bom_version}` : "—"}</td>
                  <td className="px-4 py-3">
                    <span className="inline-flex items-center gap-1.5 text-sm text-muted">
                      <Calendar size={12} /> {o.scheduled_date ?? "—"}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <span className={`inline-block text-[11px] font-semibold px-2.5 py-1 rounded-full ${statusBadge[o.status] ?? "bg-surface text-muted"}`}>
                      {STATUS_LABEL[o.status] ?? o.status}
                    </span>
                    {o.self_approved && <span className="ml-1"><SelfApprovedBadge show /></span>}
                    {o.good_qty != null && (
                      <p className="text-[11px] text-muted mt-1">{o.good_qty} good · {o.rejected_qty ?? 0} rejected</p>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1.5 justify-end">
                      {NEXT[o.status] && (
                        <Button size="sm" variant="secondary" disabled={orderAction.isPending}
                          onClick={() => runAction(o, NEXT[o.status]!.action, NEXT[o.status]!.label)}>
                          {NEXT[o.status]!.label}
                        </Button>
                      )}
                      {(o.status === "in_progress" || o.status === "approved") && (
                        <button onClick={() => openComplete(o)}
                          disabled={completing}
                          className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 hover:bg-emerald-500/20 transition-colors text-[12px] font-semibold disabled:opacity-40">
                          <PlayCircle size={14} /> Complete
                        </button>
                      )}
                      {CANCELLABLE.has(o.status) && o.status !== "draft" && (
                        <button onClick={() => runAction(o, "cancel", "Cancel")}
                          className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-red-500 hover:bg-red-500/10 transition-colors text-[12px] font-semibold">
                          <X size={13} /> Cancel
                        </button>
                      )}
                      {o.status === "draft" && (
                        <button onClick={() => handleDelete(o)}
                          className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-red-500 hover:bg-red-500/10 transition-colors text-[12px] font-semibold disabled:opacity-50">
                          <Trash2 size={13} /> Delete
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
        </div>
      </div>

      <Drawer open={showAdd} onClose={closeDrawer} side="center" size="wide"
        title="New Work Order"
        description="Assemble finished goods from stock components"
       >
        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Finished Product" required>
              <Select value={form.product_id} onChange={(e) => setForm((f) => ({ ...f, product_id: e.target.value }))}>
                <option value="">Select product...</option>
                {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            </Field>
            <Field label="Quantity to Produce" required>
              <Input type="number" min={1} value={form.quantity}
                onChange={(e) => setForm((f) => ({ ...f, quantity: Number(e.target.value) || 1 }))} />
            </Field>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Scheduled Date">
              <Input type="date" value={form.scheduled_date}
                onChange={(e) => setForm((f) => ({ ...f, scheduled_date: e.target.value }))} />
            </Field>
            <Field label="Shift">
              <Input value={form.shift} maxLength={30} placeholder="e.g. A, Morning"
                onChange={(e) => setForm((f) => ({ ...f, shift: e.target.value }))} />
            </Field>
            <Field label="Line / equipment">
              <Input value={form.line_equipment} maxLength={120} placeholder="e.g. Filling line 1"
                onChange={(e) => setForm((f) => ({ ...f, line_equipment: e.target.value }))} />
            </Field>
            <Field label="Water allocation (litres)">
              <Input type="number" min={0} value={form.water_allocation_litres}
                onChange={(e) => setForm((f) => ({ ...f, water_allocation_litres: e.target.value }))} />
            </Field>
          </div>

          <div>
            <div className="flex items-center justify-between mb-2">
              <p className="text-[12px] font-semibold text-muted">Components: total quantity for the whole order</p>
              <button type="button" onClick={addComponent}
                className="text-[12px] font-semibold flex items-center gap-1 hover:opacity-80 transition-opacity"
                style={{ color: COLOR }}>
                <Plus size={13} /> Add Component
              </button>
            </div>
            {form.components.length === 0 ? (
              <p className="text-[12px] text-muted bg-surface border border-dashed border-border rounded-lg px-3 py-2.5">
                Leave empty to load the product&apos;s approved default BOM (quantity per unit × units to produce). Rows you add or change are recorded as a variance from the BOM.
              </p>
            ) : (
              <div className="space-y-2">
                {form.components.map((c, i) => (
                  <div key={c.id} className="flex items-center gap-2">
                    <Select value={c.product_id}
                      onChange={(e) => setComponent(i, { product_id: e.target.value })} className="flex-1">
                      <option value="">Select component...</option>
                      {products.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.stock} in stock)</option>)}
                    </Select>
                    <Input type="number" min={1} value={c.quantity_required}
                      onChange={(e) => setComponent(i, { quantity_required: Number(e.target.value) || 1 })}
                      aria-label="Total quantity for the order" title="Total for the whole order (not per unit)" className="w-24 text-center" />
                    <Input type="number" min={0} value={c.wastage_quantity} aria-label="Additional wastage quantity" title="Additional raw material wasted"
                      onChange={(e) => setComponent(i, { wastage_quantity: Number(e.target.value) || 0 })} className="w-24 text-center" />
                    <button type="button" onClick={() => removeComponent(i)}
                      className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-red-500 hover:bg-red-500/10 transition-colors text-[12px] font-semibold disabled:opacity-50 flex-shrink-0">
                      <X size={14} /> Remove
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <Field label="Notes">
            <Textarea rows={2} value={form.notes}
              onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))}
              placeholder="Production notes..." />
          </Field>

          {formError && (
            <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formError}</p>
          )}

          <FormFooter
            submitLabel={"Create Work Order"} busy={saving} busyLabel="Creating…"
            onCancel={closeDrawer}
            disabled={saving || !form.product_id}
            color={COLOR}
          />
        </form>
      </Drawer>

      <Drawer open={!!completingOrder} onClose={() => setCompletingOrder(null)} side="center" size="wide"
        title={completingOrder ? `Complete ${completingOrder.order_number}` : "Complete work order"}
        description="Record what the line actually produced. Good units go to a batch waiting for quality release, never straight to saleable stock.">
        {completingOrder && (
          <form onSubmit={submitCompletion} className="p-5 space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Field label="Good units" required>
                <Input type="number" min={0} value={completion.good_qty}
                  onChange={(e) => setCompletion((c) => ({ ...c, good_qty: Number(e.target.value) || 0 }))} />
              </Field>
              <Field label="Rejected units">
                <Input type="number" min={0} value={completion.rejected_qty}
                  onChange={(e) => setCompletion((c) => ({ ...c, rejected_qty: Number(e.target.value) || 0 }))} />
              </Field>
              <Field label="Actual water used (litres)">
                <Input type="number" min={0} value={completion.actual_water_litres}
                  onChange={(e) => setCompletion((c) => ({ ...c, actual_water_litres: e.target.value }))} />
              </Field>
              <Field label="Downtime (minutes)">
                <Input type="number" min={0} value={completion.downtime_minutes}
                  onChange={(e) => setCompletion((c) => ({ ...c, downtime_minutes: e.target.value }))} />
              </Field>
            </div>
            <div>
              <p className="text-[12px] font-semibold text-muted mb-2">Materials damaged on top of the plan</p>
              <div className="space-y-2">
                {completingOrder.items.map((i) => (
                  <div key={i.id} className="flex items-center gap-2">
                    <span className="flex-1 text-sm text-foreground">{i.product_name} <span className="text-muted">(planned {i.quantity_required})</span></span>
                    <Input type="number" min={0} className="w-24 text-center" aria-label={`Damaged ${i.product_name ?? "material"}`}
                      value={completion.damaged[i.id] ?? 0}
                      onChange={(e) => setCompletion((c) => ({ ...c, damaged: { ...c.damaged, [i.id]: Number(e.target.value) || 0 } }))} />
                  </div>
                ))}
              </div>
            </div>
            <Field label="Variance reason">
              <Textarea rows={2} value={completion.variance_reason}
                onChange={(e) => setCompletion((c) => ({ ...c, variance_reason: e.target.value }))}
                placeholder="Why actual differs from plan (rejects, damage, downtime)…" />
            </Field>
            {completionError && (
              <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{completionError}</p>
            )}
            <FormFooter submitLabel="Complete" busy={completing} busyLabel="Completing…" onCancel={() => setCompletingOrder(null)}
              disabled={completing || completion.good_qty + completion.rejected_qty <= 0} color={COLOR} />
          </form>
        )}
      </Drawer>
    </div>
  );
}
