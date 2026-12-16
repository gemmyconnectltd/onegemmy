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
import { useProductionOrders, useProducts, useCreateProductionOrder, useCompleteProductionOrder, useDeleteProductionOrder, useProductionOrderAction, useCostRates, useRecordOutput } from "@/lib/api/hooks";
import { WorkOrderDetail } from "@/components/manufacturing/WorkOrderDetail";
import { CreateOrderWizard } from "@/components/manufacturing/CreateOrderWizard";
import { Pagination } from "@/components/ui/Pagination";
import { useSearchParams } from "next/navigation";
import { qty, useMfgFlags } from "@/components/manufacturing/workflow";
import { useMfgTerms } from "@/lib/manufacturing/terms";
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
type CompletionForm = { good_qty: number; rejected_qty: number; damaged: Record<string, number>; actual_water_litres: string; downtime_minutes: string; variance_reason: string;
  // Newer workflows (shown only when switched on in Manufacturing › Settings)
  used: Record<string, string>; wastage: Record<string, string>; hours: Record<string, string>; finish: boolean; cancel_reason: string };
const EMPTY_EXTRA = { used: {}, wastage: {}, hours: {}, finish: true, cancel_reason: "" };

export default function WorkOrdersPage() {
  const T = useMfgTerms();
  const waterOn = T.field("water_source") === "show";  // water-source fields; still shown wherever a value was already recorded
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
  const recordOutput = useRecordOutput();
  const { on } = useMfgFlags();
  const ratesQ = useCostRates({ enabled: on("conversion_costing") });
  const hourlyRates = (ratesQ.data ?? []).filter((r) => r.is_active && r.basis === "per_hour");
  const [viewing, setViewing] = useState<ApiProductionOrder | null>(null);
  const deleteOrder = useDeleteProductionOrder();
  const orderAction = useProductionOrderAction();
  const saving = createOrder.isPending;
  const completing = completeOrder.isPending || recordOutput.isPending;
  // The completion dialog: its own form and error, reset every time it opens (never another order's message).
  const [completingOrder, setCompletingOrder] = useState<ApiProductionOrder | null>(null);
  const [completion, setCompletion] = useState<CompletionForm>({ good_qty: 0, rejected_qty: 0, damaged: {}, actual_water_litres: "", downtime_minutes: "", variance_reason: "", ...EMPTY_EXTRA });
  const [completionError, setCompletionError] = useState<string | null>(null);

  const unitsProduced = orders.reduce((s, o) => s + (o.produced_good_qty || (DONE.has(o.status) ? (o.good_qty ?? o.quantity) : 0)), 0);
  const inProgress = orders.filter((o) => o.status === "in_progress" || o.status === "approved").length;

  // KPI cards double as filters: one click shows those orders below.
  const today = new Date().toISOString().slice(0, 10);
  const isDelayed = (o: ApiProductionOrder) => CANCELLABLE.has(o.status) && (o.planned_end_at ? o.planned_end_at.slice(0, 10) < today : !!o.scheduled_date && o.scheduled_date < today);
  const KPI: { key: string; label: string; icon: typeof Factory; test: (o: ApiProductionOrder) => boolean; tone?: "warning" | "danger" }[] = [
    { key: "All", label: "Total orders", icon: Factory, test: () => true },
    { key: "draft", label: "Draft", icon: Layers, test: (o) => o.status === "draft" },
    { key: "submitted", label: "Pending approval", icon: Calendar, test: (o) => o.status === "submitted" },
    { key: "approved", label: "Ready to start", icon: Boxes, test: (o) => o.status === "approved" },
    { key: "in_progress", label: "In progress", icon: PlayCircle, test: (o) => o.status === "in_progress" },
    { key: "done", label: "Completed", icon: CheckCircle2, test: (o) => DONE.has(o.status) },
    { key: "delayed", label: "Delayed", icon: AlertCircle, test: isDelayed, tone: "warning" },
    { key: "cancelled", label: "Cancelled", icon: X, test: (o) => o.status === "cancelled" },
  ];
  const [search, setSearch] = useState("");
  const [productFilter, setProductFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [sort, setSort] = useState<{ key: "order_number" | "planned" | "start" | "priority" | "progress"; dir: 1 | -1 }>({ key: "order_number", dir: -1 });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [wizard, setWizard] = useState(false);
  const madeOf = (o: ApiProductionOrder) => (o.produced_good_qty || o.good_qty || 0) + (o.produced_rejected_qty || o.rejected_qty || 0);
  const progressOf = (o: ApiProductionOrder) => (o.quantity ? Math.min(100, Math.round((madeOf(o) * 100) / o.quantity)) : 0);
  const PRIORITY_RANK: Record<string, number> = { urgent: 0, high: 1, normal: 2, low: 3 };
  const kpiTest = KPI.find((k) => k.key === filter)?.test ?? (() => true);
  const term = search.trim().toLowerCase();
  const matching = orders.filter((o) => kpiTest(o) && (!productFilter || o.product_id === productFilter) && (!priorityFilter || (o.priority ?? "normal") === priorityFilter)
    && (!term || `${o.order_number} ${o.product_name ?? ""} ${o.bom_name ?? ""}`.toLowerCase().includes(term)));
  const sortValue = (o: ApiProductionOrder): string | number => sort.key === "planned" ? o.quantity : sort.key === "start" ? (o.planned_start_at ?? o.scheduled_date ?? "")
    : sort.key === "priority" ? PRIORITY_RANK[o.priority ?? "normal"] : sort.key === "progress" ? progressOf(o) : o.order_number;
  const sorted = [...matching].sort((a, b) => (sortValue(a) > sortValue(b) ? 1 : sortValue(a) < sortValue(b) ? -1 : 0) * sort.dir);
  const displayed = sorted.slice((page - 1) * pageSize, page * pageSize);
  const sortBy = (key: typeof sort.key) => setSort((s0) => ({ key, dir: s0.key === key ? (s0.dir === 1 ? -1 : 1) : 1 }));
  const sortMark = (key: typeof sort.key) => (sort.key === key ? (sort.dir === 1 ? " ↑" : " ↓") : "");
  // Arriving from Execution or an order's detail with ?record=<id>: open its record-output form once.
  const params = useSearchParams();
  const [recordHandled, setRecordHandled] = useState<string | null>(null);
  const recordId = params.get("record");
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
  const remainingOf = (o: ApiProductionOrder) => Math.max(o.quantity - (o.produced_good_qty ?? 0) - (o.produced_rejected_qty ?? 0) - (o.cancelled_qty ?? 0), 0);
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
      setFormError(`Select the ${T.lower("finished_product")} for this work order.`);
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
    const left = remainingOf(o);
    setCompletion({ good_qty: left || o.quantity, rejected_qty: 0, damaged: {}, actual_water_litres: o.planned_litres ? String(Number(o.planned_litres)) : "",
      downtime_minutes: "", variance_reason: "", ...EMPTY_EXTRA, finish: !on("partial_production") });
    setCompletingOrder(o);
  };
  if (recordId && recordId !== recordHandled && orders.length) {
    setRecordHandled(recordId);
    const target = orders.find((o) => o.id === recordId);
    if (target && (target.status === "approved" || target.status === "in_progress")) openComplete(target);
  }

  const submitCompletion = (e: React.FormEvent) => {
    e.preventDefault();
    if (!completingOrder) return;
    setCompletionError(null);
    const data = {
      good_qty: completion.good_qty, rejected_qty: completion.rejected_qty,
      damaged: Object.entries(completion.damaged).filter(([, q]) => q > 0).map(([item_id, quantity]) => ({ item_id, quantity })),
      actual_water_litres: completion.actual_water_litres ? Number(completion.actual_water_litres) : null,
      downtime_minutes: completion.downtime_minutes ? Number(completion.downtime_minutes) : null,
      variance_reason: completion.variance_reason.trim() || null,
      // Only sent when the business switched these workflows on (the server refuses them otherwise).
      ...(on("actual_consumption") ? { materials: completingOrder.items.filter((i) => completion.used[i.id] !== undefined || completion.wastage[i.id] !== undefined)
        .map((i) => ({ item_id: i.id, used: Number(completion.used[i.id] ?? 0), wastage: Number(completion.wastage[i.id] ?? 0) })) } : {}),  // damage goes in `damaged` above, once
      ...(on("conversion_costing") ? (() => {
        const entries = hourlyRates.filter((r) => Number(completion.hours[r.id]) > 0).map((r) => ({ kind: r.kind, input: { rate_id: r.id, quantity: Number(completion.hours[r.id]) } }));
        return { labour: entries.filter((e) => e.kind === "labour").map((e) => e.input), machine: entries.filter((e) => e.kind === "machine").map((e) => e.input),
          overhead: entries.filter((e) => e.kind === "overhead").map((e) => e.input) };
      })() : {}),
    };
    const onError = (err: Error) => setCompletionError((err as { detail?: string })?.detail ?? "Failed to record production");
    if (on("partial_production")) {
      recordOutput.mutate({ id: completingOrder.id, data: { ...data, finish: completion.finish, cancel_reason: completion.cancel_reason.trim() || null } },
        { onSuccess: () => setCompletingOrder(null), onError });
    } else {
      completeOrder.mutate({ id: completingOrder.id, data }, { onSuccess: () => setCompletingOrder(null), onError });
    }
  };

  const runAction = (o: ApiProductionOrder, action: WorkOrderAction, label: string) => {
    const needsReason = action === "cancel";
    confirm({
      title: `${label} ${o.order_number}`,
      message: action === "approve"
        ? `Approving checks materials${waterOn ? ", approved water" : ""} and quality holds on the line, then reserves the ${T.lower("components", true)}.`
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
          <h1 className="pesaa-page-title text-foreground">Production orders</h1>
          <p className="text-sm text-muted mt-0.5">{loading ? "Loading..." : `${orders.length} orders · ${unitsProduced.toLocaleString()} units produced · ${inProgress} active`}</p>
        </div>
        <Button color={COLOR} onClick={() => setWizard(true)}><Plus size={15} /> New production order</Button>
      </div>

      {error && (
        <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3">
          <AlertCircle size={15} /> {error}
          <button className="ml-auto text-xs underline" onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
        {KPI.map((k) => (
          <button key={k.key} type="button" onClick={() => { setFilter(k.key); setPage(1); }} aria-pressed={filter === k.key}
            className={`rounded-xl text-left outline-none focus-visible:ring-2 focus-visible:ring-accent ${filter === k.key ? "ring-2 ring-accent" : ""}`}>
            <StatCard label={k.label} value={orders.filter(k.test).length} icon={k.icon} loading={loading}
              tone={k.tone && orders.some(k.test) ? k.tone : "default"} />
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-end gap-2">
        <Field label="Search"><Input value={search} placeholder={`Order, ${T.lower("finished_product")} or ${T.lower("bom")}`} onChange={(e) => { setSearch(e.target.value); setPage(1); }} /></Field>
        <Field label="Product">
          <Select value={productFilter} onChange={(e) => { setProductFilter(e.target.value); setPage(1); }}>
            <option value="">All products</option>
            {[...new Map(orders.filter((o) => o.product_id).map((o) => [o.product_id!, o.product_name])).entries()].map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </Select>
        </Field>
        <Field label="Priority">
          <Select value={priorityFilter} onChange={(e) => { setPriorityFilter(e.target.value); setPage(1); }}>
            <option value="">Any priority</option><option value="urgent">Urgent</option><option value="high">High</option><option value="normal">Normal</option><option value="low">Low</option>
          </Select>
        </Field>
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
            <p className="text-xs text-muted mt-1 mb-4">Create a work order to make {T.lower("finished_product", true)} from {T.lower("components", true)}</p>
            <Button color={COLOR} size="sm" onClick={() => setWizard(true)}><Plus size={13} /> New production order</Button>
          </div>
        ) : (
          <TableScroll mobileLayout="cards"><table className="w-full min-w-[1080px]">
            <thead>
              <tr className="border-b border-border text-left">
                <th className="px-4 py-3 w-10">
                  <input type="checkbox" checked={bulk.allSelected} ref={(el) => { if (el) el.indeterminate = bulk.someSelected; }} onChange={bulk.toggleAll} className="w-4 h-4 rounded" disabled={deletableIds.length === 0} />
                </th>
                <th className="px-4 py-3"><button onClick={() => sortBy("order_number")}>Order{sortMark("order_number")}</button></th>
                <th className="px-4 py-3">Product</th>
                <th className="px-4 py-3 text-right"><button onClick={() => sortBy("planned")}>Planned{sortMark("planned")}</button></th>
                <th className="px-4 py-3 text-right">Made</th>
                <th className="px-4 py-3 text-right">Good / rejected</th>
                <th className="px-4 py-3"><button onClick={() => sortBy("start")}>Start{sortMark("start")}</button></th>
                <th className="px-4 py-3"><button onClick={() => sortBy("priority")}>Priority{sortMark("priority")}</button></th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3"><button onClick={() => sortBy("progress")}>Progress{sortMark("progress")}</button></th>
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
                  <td className="px-4 py-3 text-sm font-bold text-foreground">
                    <button className="font-mono underline-offset-2 hover:underline" onClick={() => setViewing(o)}>{o.order_number}</button>
                    {o.kind === "rework" && <span className="pesaa-badge pesaa-badge-warning ml-2">Rework</span>}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <Package size={13} className="text-muted" />
                      <span className="text-sm font-medium text-foreground">{o.product_name ?? "—"}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right text-sm font-semibold text-foreground tabular-nums">{qty(o.quantity)}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(madeOf(o))}</td>
                  <td className="px-4 py-3 text-right text-sm tabular-nums">{qty(o.produced_good_qty || o.good_qty || 0)} / {qty(o.produced_rejected_qty || o.rejected_qty || 0)}</td>
                  <td className="px-4 py-3">
                    <span className="inline-flex items-center gap-1.5 text-sm text-muted">
                      <Calendar size={12} /> {o.planned_start_at ? new Date(o.planned_start_at).toLocaleDateString() : o.scheduled_date ?? "—"}
                    </span>
                    {isDelayed(o) && <span className="pesaa-badge pesaa-badge-error ml-1">Late</span>}
                  </td>
                  <td className="px-4 py-3 text-sm capitalize">{o.priority && o.priority !== "normal" ? <span className="pesaa-badge pesaa-badge-warning">{o.priority}</span> : "Normal"}</td>
                  <td className="px-4 py-3">
                    <span className={`inline-block text-[11px] font-semibold px-2.5 py-1 rounded-full ${statusBadge[o.status] ?? "bg-surface text-muted"}`}>
                      {STATUS_LABEL[o.status] ?? o.status}
                    </span>
                    {o.paused_at && <span className="pesaa-badge pesaa-badge-error ml-1">Paused</span>}
                    {o.status === "in_progress" && (o.completion_count ?? 0) > 0 && <span className="pesaa-badge pesaa-badge-neutral ml-1">Partly made</span>}
                    {o.self_approved && <span className="ml-1"><SelfApprovedBadge show /></span>}
                    {o.good_qty != null && (
                      <p className="text-[11px] text-muted mt-1">{o.good_qty} good · {o.rejected_qty ?? 0} rejected
                        {o.status === "in_progress" && (o.completion_count ?? 0) > 0 ? ` · ${remainingOf(o)} to go` : ""}</p>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <div className="h-2 w-24 overflow-hidden rounded-full bg-surface" role="progressbar" aria-valuenow={progressOf(o)} aria-valuemin={0} aria-valuemax={100} aria-label={`${o.order_number} progress`}>
                      <div className="h-full bg-accent" style={{ width: `${progressOf(o)}%` }} />
                    </div>
                    <span className="text-xs text-muted">{progressOf(o)}%</span>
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
                          <PlayCircle size={14} /> {on("partial_production") ? "Record output" : "Complete"}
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
        <Pagination page={page} pageSize={pageSize} total={sorted.length} onPageChange={setPage} onPageSizeChange={(n) => { setPageSize(n); setPage(1); }}
          itemLabel="orders" className="border-t border-border" />
      </div>

      <CreateOrderWizard open={wizard} onClose={() => setWizard(false)} onCustom={openAdd} />

      <Drawer open={showAdd} onClose={closeDrawer} side="center" size="wide"
        title="New Work Order"
        description={`Make ${T.lower("finished_product", true)} from ${T.lower("components", true)} in stock`}
       >
        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={T.word("finished_product")} required>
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
              <Input value={form.line_equipment} maxLength={120} placeholder="e.g. Line 1"
                onChange={(e) => setForm((f) => ({ ...f, line_equipment: e.target.value }))} />
            </Field>
            {(waterOn || form.water_allocation_litres !== "") && <Field label="Water allocation (litres)">
              <Input type="number" min={0} value={form.water_allocation_litres}
                onChange={(e) => setForm((f) => ({ ...f, water_allocation_litres: e.target.value }))} />
            </Field>}
          </div>

          <div>
            <div className="flex items-center justify-between mb-2">
              <p className="text-[12px] font-semibold text-muted">{T.word("components", true)}: total quantity for the whole order</p>
              <button type="button" onClick={addComponent}
                className="text-[12px] font-semibold flex items-center gap-1 hover:opacity-80 transition-opacity"
                style={{ color: COLOR }}>
                <Plus size={13} /> Add {T.lower("components")}
              </button>
            </div>
            {form.components.length === 0 ? (
              <p className="text-[12px] text-muted bg-surface border border-dashed border-border rounded-lg px-3 py-2.5">
                Leave empty to load the approved default {T.lower("bom")} (quantity per unit × units to produce). Rows you add or change are recorded as a variance from the {T.lower("bom")}.
              </p>
            ) : (
              <div className="space-y-2">
                {form.components.map((c, i) => (
                  <div key={c.id} className="flex items-center gap-2">
                    <Select value={c.product_id}
                      onChange={(e) => setComponent(i, { product_id: e.target.value })} className="flex-1">
                      <option value="">Select {T.lower("components")}...</option>
                      {products.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.stock} in stock)</option>)}
                    </Select>
                    <Input type="number" min={0} step="any" value={c.quantity_required}
                      onChange={(e) => setComponent(i, { quantity_required: Number(e.target.value) || 0 })}
                      aria-label="Total quantity for the order" title="Total for the whole order (not per unit)" className="w-24 text-center" />
                    <Input type="number" min={0} step="any" value={c.wastage_quantity} aria-label="Additional wastage quantity" title="Additional raw material wasted"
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

      <WorkOrderDetail order={viewing ? orders.find((o) => o.id === viewing.id) ?? viewing : null} onClose={() => setViewing(null)} />

      <Drawer open={!!completingOrder} onClose={() => setCompletingOrder(null)} side="center" size="wide"
        title={completingOrder ? `${on("partial_production") ? "Record output of" : "Complete"} ${completingOrder.order_number}` : "Complete work order"}
        description="Record what the line actually produced. Good output goes to a batch waiting for quality release, never straight to saleable stock.">
        {completingOrder && (
          <form onSubmit={submitCompletion} className="p-5 space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Field label={T.word("good_units", true)} required>
                <Input type="number" min={0} value={completion.good_qty}
                  onChange={(e) => setCompletion((c) => ({ ...c, good_qty: Number(e.target.value) || 0 }))} />
              </Field>
              <Field label="Rejected units">
                <Input type="number" min={0} value={completion.rejected_qty}
                  onChange={(e) => setCompletion((c) => ({ ...c, rejected_qty: Number(e.target.value) || 0 }))} />
              </Field>
              {(waterOn || completion.actual_water_litres !== "") && <Field label="Actual water used (litres)">
                <Input type="number" min={0} value={completion.actual_water_litres}
                  onChange={(e) => setCompletion((c) => ({ ...c, actual_water_litres: e.target.value }))} />
              </Field>}
              <Field label="Downtime (minutes)">
                <Input type="number" min={0} value={completion.downtime_minutes}
                  onChange={(e) => setCompletion((c) => ({ ...c, downtime_minutes: e.target.value }))} />
              </Field>
            </div>
            {on("actual_consumption") ? (
              <div>
                <p className="text-[12px] font-semibold text-muted mb-2">What each material really used (leave empty to use the plan)</p>
                <div className="space-y-2">
                  {completingOrder.items.map((i) => (
                    <div key={i.id} className="flex flex-wrap items-center gap-2">
                      <span className="min-w-40 flex-1 text-sm text-foreground">{i.product_name} <span className="text-muted">(planned {qty(i.quantity_required)} + {qty(i.wastage_quantity ?? 0)} wastage)</span></span>
                      <Input type="number" min={0} step="any" className="w-24 text-center" aria-label={`Used ${i.product_name ?? "material"}`} placeholder="Used"
                        value={completion.used[i.id] ?? ""} onChange={(e) => setCompletion((c) => ({ ...c, used: { ...c.used, [i.id]: e.target.value } }))} />
                      <Input type="number" min={0} step="any" className="w-24 text-center" aria-label={`Wasted ${i.product_name ?? "material"}`} placeholder="Wasted"
                        value={completion.wastage[i.id] ?? ""} onChange={(e) => setCompletion((c) => ({ ...c, wastage: { ...c.wastage, [i.id]: e.target.value } }))} />
                      <Input type="number" min={0} step="any" className="w-24 text-center" aria-label={`Damaged ${i.product_name ?? "material"}`} placeholder="Damaged"
                        value={completion.damaged[i.id] ?? ""} onChange={(e) => setCompletion((c) => ({ ...c, damaged: { ...c.damaged, [i.id]: Number(e.target.value) || 0 } }))} />
                    </div>
                  ))}
                </div>
              </div>
            ) : (
            <div>
              <p className="text-[12px] font-semibold text-muted mb-2">Materials damaged on top of the plan</p>
              <div className="space-y-2">
                {completingOrder.items.map((i) => (
                  <div key={i.id} className="flex items-center gap-2">
                    <span className="flex-1 text-sm text-foreground">{i.product_name} <span className="text-muted">(planned {qty(i.quantity_required)})</span></span>
                    <Input type="number" min={0} step="any" className="w-24 text-center" aria-label={`Damaged ${i.product_name ?? "material"}`}
                      value={completion.damaged[i.id] ?? 0}
                      onChange={(e) => setCompletion((c) => ({ ...c, damaged: { ...c.damaged, [i.id]: Number(e.target.value) || 0 } }))} />
                  </div>
                ))}
              </div>
            </div>
            )}
            {on("conversion_costing") && hourlyRates.length > 0 && (
              <div>
                <p className="text-[12px] font-semibold text-muted mb-2">Hours worked (labour and machines; rates applied automatically are added too)</p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {hourlyRates.map((r) => (
                    <Field key={r.id} label={`${r.name} (hours)`}>
                      <Input type="number" min={0} step="any" value={completion.hours[r.id] ?? ""}
                        onChange={(e) => setCompletion((c) => ({ ...c, hours: { ...c.hours, [r.id]: e.target.value } }))} />
                    </Field>
                  ))}
                </div>
              </div>
            )}
            {on("partial_production") && (
              <div className="space-y-2 rounded-lg border border-border bg-surface p-3">
                <label className="flex items-center gap-2 text-sm font-medium text-foreground">
                  <input type="checkbox" checked={completion.finish} onChange={(e) => setCompletion((c) => ({ ...c, finish: e.target.checked }))} />
                  This is the last run: complete the work order
                </label>
                <p className="text-xs text-muted">{remainingOf(completingOrder)} of {completingOrder.quantity} still to make before this run.</p>
                {completion.finish && remainingOf(completingOrder) > completion.good_qty + completion.rejected_qty && (
                  <Field label="Why the rest won't be made" required>
                    <Input value={completion.cancel_reason} onChange={(e) => setCompletion((c) => ({ ...c, cancel_reason: e.target.value }))} />
                  </Field>
                )}
              </div>
            )}
            <Field label="Variance reason">
              <Textarea rows={2} value={completion.variance_reason}
                onChange={(e) => setCompletion((c) => ({ ...c, variance_reason: e.target.value }))}
                placeholder="Why actual differs from plan (rejects, damage, downtime)…" />
            </Field>
            {completionError && (
              <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{completionError}</p>
            )}
            <FormFooter submitLabel={on("partial_production") && !completion.finish ? "Record run" : "Complete"} busy={completing} busyLabel="Saving…" onCancel={() => setCompletingOrder(null)}
              disabled={completing || completion.good_qty + completion.rejected_qty <= 0} color={COLOR} />
          </form>
        )}
      </Drawer>
    </div>
  );
}
