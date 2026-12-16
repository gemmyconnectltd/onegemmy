"use client";
import { TableScroll } from "@/components/ui/TableScroll";
import { useAppConfig } from "@/lib/appConfig";
import { useState } from "react";
import { Layers, Plus, Trash2, Edit2, Package, AlertCircle, X, CheckCircle } from "lucide-react";
import { useBoms, useProducts, useCreateBom, useUpdateBom, useDeleteBom, useApproveBom, useBomCost } from "@/lib/api/hooks";
import { qty, useMfgFlags, useMoney } from "@/components/manufacturing/workflow";
import { useMfgTerms } from "@/lib/manufacturing/terms";
import type { ApiBom } from "@/lib/api/manufacturing";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, Textarea, FormFooter } from "@/components/ui/Form";
import { Button } from "@/components/ui/Button";
import { BulkActionBar } from "@/components/ui/BulkActionBar";
import { useBulkSelection } from "@/lib/useBulkSelection";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { TableState } from "@/components/ui/TableState";

type ComponentRow = { id: string; product_id: string; quantity_required: number; packaging_id: string; wastage_percent: string; is_optional: boolean;
  alternative_group: string; is_alternative: boolean };
type OperationRow = { id: string; name: string; minutes_per_unit: string; setup_minutes: string };
type OutputRow = { id: string; product_id: string; kind: "by_product" | "co_product"; quantity: string; cost_share_percent: string };
type FormState = { name: string; product_id: string; notes: string; output_quantity: string; yield_percent: string; components: ComponentRow[];
  operations: OperationRow[]; outputs: OutputRow[] };
const EMPTY_FORM: FormState = { name: "", product_id: "", notes: "", output_quantity: "1", yield_percent: "", components: [], operations: [], outputs: [] };
const newComponent = (product_id: string): ComponentRow => ({ id: crypto.randomUUID(), product_id, quantity_required: 1, packaging_id: "", wastage_percent: "",
  is_optional: false, alternative_group: "", is_alternative: false });

export default function BomPage() {
  const T = useMfgTerms();
  const { brandColor } = useAppConfig();
  const COLOR = brandColor;
  const [error, setError] = useState<string | null>(null);
  const [shownLoadError, setShownLoadError] = useState<string | null>(null);
  const [editing, setEditing] = useState<ApiBom | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);

  const bomsQ = useBoms(1, 500);
  const productsQ = useProducts(1, 500);
  const loading = bomsQ.isLoading || productsQ.isLoading;
  const listFailed = bomsQ.isError && !bomsQ.data;  // shown in place of the list, with a retry — never as "no records"
  const boms = bomsQ.data?.items ?? [];
  const products = productsQ.data?.items ?? [];

  const loadError = bomsQ.error ?? productsQ.error;
  const loadErrorMessage = loadError ? (loadError as { detail?: string })?.detail ?? "Failed to load bills of materials" : null;
  if (loadErrorMessage !== shownLoadError) {
    setShownLoadError(loadErrorMessage);
    if (loadErrorMessage !== null) setError(loadErrorMessage);
  }

  const createBom = useCreateBom();
  const updateBom = useUpdateBom();
  const approveBom = useApproveBom();
  const deleteBom = useDeleteBom();
  const saving = createBom.isPending || updateBom.isPending;
  const canEdit = (bom: ApiBom) => bom.status === "Draft";
  const { on } = useMfgFlags();
  const money = useMoney();
  const [costing, setCosting] = useState<ApiBom | null>(null);
  const [costQty, setCostQty] = useState(1);
  const costQ = useBomCost(costing?.id ?? null, costQty);

  const openAdd = () => {
    setEditing(null);
    setForm({ ...EMPTY_FORM, components: [] });
    setFormError(null);
    setShowForm(true);
  };

  const openEdit = (bom: ApiBom) => {
    setEditing(bom);
    setForm({
      name: bom.name,
      product_id: bom.product_id ?? "",
      notes: bom.notes ?? "",
      output_quantity: String(Number(bom.output_quantity ?? 1)),
      yield_percent: bom.yield_percent != null ? String(Number(bom.yield_percent)) : "",
      components: bom.items.map((i) => ({
        id: i.id,
        product_id: i.component_product_id ?? "",
        quantity_required: Number(i.quantity_required),
        packaging_id: i.packaging_id ?? "",
        wastage_percent: i.wastage_percent != null ? String(Number(i.wastage_percent)) : "",
        is_optional: !!i.is_optional,
        alternative_group: i.alternative_group ?? "",
        is_alternative: !!i.is_alternative,
      })),
      operations: (bom.operations ?? []).map((o) => ({ id: o.id, name: o.name, minutes_per_unit: String(Number(o.minutes_per_unit)), setup_minutes: String(Number(o.setup_minutes)) })),
      outputs: (bom.outputs ?? []).map((o) => ({ id: o.id, product_id: o.product_id ?? "", kind: o.kind, quantity: String(Number(o.quantity)),
        cost_share_percent: o.cost_share_percent != null ? String(Number(o.cost_share_percent)) : "" })),
    });
    setFormError(null);
    setShowForm(true);
  };

  const closeForm = () => setShowForm(false);

  const addComponent = () =>
    setForm((f) => ({ ...f, components: [...f.components, newComponent(products[0]?.id ?? "")] }));
  const setComponent = (i: number, patch: Partial<ComponentRow>) =>
    setForm((f) => ({ ...f, components: f.components.map((c, idx) => (idx === i ? { ...c, ...patch } : c)) }));
  const removeComponent = (i: number) =>
    setForm((f) => ({ ...f, components: f.components.filter((_, idx) => idx !== i) }));

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!form.name.trim()) {
      setFormError(`Give this ${T.lower("bom")} a name.`);
      return;
    }
    const product = products.find((p) => p.id === form.product_id);
    const items = form.components
      .filter((c) => c.product_id)
      .map((c) => {
        const p = products.find((x) => x.id === c.product_id);
        return { component_product_id: c.product_id, component_product_name: p?.name ?? null, quantity_required: c.quantity_required,
          packaging_id: c.packaging_id || null, wastage_percent: c.wastage_percent ? Number(c.wastage_percent) : null, is_optional: c.is_optional,
          is_alternative: c.is_alternative, alternative_group: c.alternative_group.trim() || null };
      });
    const payload = {
      name: form.name.trim(),
      product_id: form.product_id || null,
      product_name: product?.name ?? null,
      notes: form.notes.trim() || null,
      items,
      output_quantity: Number(form.output_quantity) || 1,
      yield_percent: form.yield_percent ? Number(form.yield_percent) : null,
      // Stages and by-products only when "Production stages and by-products" is on (the server refuses them otherwise).
      ...(on("routing") ? {
        operations: form.operations.filter((o) => o.name.trim()).map((o) => ({ name: o.name.trim(), minutes_per_unit: Number(o.minutes_per_unit) || 0, setup_minutes: Number(o.setup_minutes) || 0 })),
        outputs: form.outputs.filter((o) => o.product_id).map((o) => ({ product_id: o.product_id, kind: o.kind, quantity: Number(o.quantity) || 0,
          cost_share_percent: o.kind === "co_product" && o.cost_share_percent ? Number(o.cost_share_percent) : null })),
      } : {}),
    };
    if (editing) {
      updateBom.mutate({ id: editing.id, data: payload }, {
        onSuccess: () => { setError(null); closeForm(); },
        onError: (err: Error) => setFormError((err as { detail?: string })?.detail ?? `Failed to update ${T.lower("bom")}`),
      });
    } else {
      createBom.mutate(payload, {
        onSuccess: () => { setError(null); closeForm(); },
        onError: (err: Error) => setFormError((err as { detail?: string })?.detail ?? `Failed to create ${T.lower("bom")}`),
      });
    }
  };

  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const bulk = useBulkSelection(boms.map((b) => b.id));
  const [bulkDeleting, setBulkDeleting] = useState(false);

  const handleDelete = (bom: ApiBom) => {
    confirm({
      title: `Delete ${T.lower("bom")}`,
      message: `Delete "${bom.name}"? This cannot be undone.`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: () => deleteBom.mutateAsync(bom.id, {
        onError: (err: Error) => setError((err as { detail?: string })?.detail ?? `Failed to delete ${T.lower("bom")}`),
      }),
    });
  };

  const handleApprove = (bom: ApiBom) => {
    confirm({
      title: `Approve ${T.lower("bom")}`,
      message: `Approve "${bom.name}" v${bom.version}? An approved ${T.lower("bom")} can no longer be edited — create a new version to make changes.`,
      confirmLabel: "Approve",
      onConfirm: () => approveBom.mutateAsync(bom.id, {
        onError: (err: Error) => setError((err as { detail?: string })?.detail ?? `Failed to approve ${T.lower("bom")}`),
      }),
    });
  };

  const statusBadge = (status: string) => {
    const tone = status === "Approved" ? "bg-emerald-500/10 text-emerald-600 border-emerald-500/20"
      : status === "Archived" ? "bg-surface text-muted border-border"
      : "bg-amber-500/10 text-amber-600 border-amber-500/20";
    return <span className={`inline-flex items-center px-2 py-0.5 rounded-full border text-[11px] font-semibold ${tone}`}>{status}</span>;
  };

  function confirmBulkDelete() {
    confirm({
      title: `Delete ${T.lower("bom", true)}`,
      message: `Delete ${bulk.count} selected ${T.lower("bom", bulk.count !== 1)}? This cannot be undone.`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: async () => {
        setBulkDeleting(true);
        await Promise.allSettled(Array.from(bulk.selected).map((id) => deleteBom.mutateAsync(id)));
        setBulkDeleting(false);
        bulk.clear();
      },
    });
  }

  return (
    <div className="space-y-6">
      {confirmDialog}
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <div>
          <h1 className="pesaa-page-title text-foreground">{T.word("bom", true)}</h1>
          <p className="text-sm text-muted mt-0.5">{loading ? "Loading..." : `${boms.length} ${T.lower("bom", boms.length !== 1)}`}</p>
        </div>
        <Button color={COLOR} onClick={openAdd}><Plus size={15} /> New {T.lower("bom")}</Button>
      </div>

      {error && (
        <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3">
          <AlertCircle size={15} /> {error}
          <button className="ml-auto text-xs underline" onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}

      {bulk.count > 0 && (
        <BulkActionBar count={bulk.count} label={T.word("bom")} onDelete={confirmBulkDelete} onClear={bulk.clear} deleting={bulkDeleting} />
      )}

      <div className="bg-card border border-border rounded-xl overflow-hidden"><div className="overflow-x-auto">
        {loading || listFailed ? (
          <TableState loading={loading} error={listFailed ? bomsQ.error : undefined} onRetry={() => void bomsQ.refetch()} />
        ) : boms.length === 0 ? (
          <div className="py-20 text-center">
            <Layers size={32} className="text-border mx-auto mb-3" />
            <p className="text-sm font-semibold text-muted">No {T.lower("bom", true)} yet</p>
            <p className="text-xs text-muted mt-1 mb-4">Save what {T.a("finished_product")} is made of, to reuse for every production order</p>
            <Button color={COLOR} size="sm" onClick={openAdd}><Plus size={13} /> New {T.lower("bom")}</Button>
          </div>
        ) : (
          <TableScroll><table className="w-full min-w-[640px]">
            <thead>
              <tr className="border-b border-border text-left">
                <th className="px-4 py-3 w-10">
                  <input type="checkbox" checked={bulk.allSelected} ref={(el) => { if (el) el.indeterminate = bulk.someSelected; }} onChange={bulk.toggleAll} className="w-4 h-4 rounded" disabled={boms.length === 0} />
                </th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Name</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">{T.word("finished_product")}</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">{T.word("components", true)}</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide">Status</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {boms.map((b) => (
                <tr key={b.id} className="hover:bg-surface/50 transition-colors group">
                  <td className="px-4 py-3">
                    <input type="checkbox" checked={bulk.selected.has(b.id)} onChange={() => bulk.toggle(b.id)} className="w-4 h-4 rounded" />
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-foreground">{b.name}</span>
                      <span className="text-[11px] font-semibold text-muted bg-surface border border-border rounded px-1.5 py-0.5">v{b.version}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <Package size={13} className="text-muted" />
                      <span className="text-sm font-medium text-foreground">{b.product_name ?? "—"}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-sm text-muted">
                    {b.items.length > 0
                      ? b.items.filter((i) => !i.is_alternative).map((i) => `${i.component_product_name ?? "?"} ×${qty(i.quantity_required)}`).join(", ")
                        + (Number(b.output_quantity ?? 1) !== 1 ? ` (makes ${qty(b.output_quantity)})` : "")
                      : "—"}
                  </td>
                  <td className="px-4 py-3">{statusBadge(b.status)}</td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1.5 justify-end">
                      <button onClick={() => { setCostQty(1); setCosting(b); }}
                        className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-accent hover:bg-accent/10 transition-colors text-[12px] font-semibold">
                        Cost
                      </button>
                      {b.status === "Draft" && (
                        <button onClick={() => handleApprove(b)}
                          className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-emerald-500/10 text-emerald-600 hover:bg-emerald-500/20 transition-colors text-[12px] font-semibold">
                          <CheckCircle size={13} /> Approve
                        </button>
                      )}
                      {canEdit(b) && (
                        <button onClick={() => openEdit(b)}
                          className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-accent hover:bg-accent/10 transition-colors text-[12px] font-semibold">
                          <Edit2 size={13} /> Edit
                        </button>
                      )}
                      {b.status !== "Approved" && (
                        <button onClick={() => handleDelete(b)}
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

      <Drawer open={showForm} onClose={closeForm} side="center" size="wide"
        title={editing ? `Edit ${T.lower("bom")}` : `New ${T.lower("bom")}`}
        description={`What ${T.a("finished_product")} is made of, reused for every production order`}
       >
        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <Field label="Name" required>
            <Input value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} placeholder={`e.g. Standard ${T.lower("bom")}`} />
          </Field>
          <Field label={T.word("finished_product")}>
            <Select value={form.product_id} onChange={(e) => setForm((f) => ({ ...f, product_id: e.target.value }))}>
              <option value="">Select product...</option>
              {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label={`${T.word("bom")} makes`} hint="Quantities below are for this many units (1 = per unit)">
              <Input type="number" min={0} step="any" value={form.output_quantity} onChange={(e) => setForm((f) => ({ ...f, output_quantity: e.target.value }))} />
            </Field>
            <Field label="Expected yield (%)" hint="Share of the output expected to pass (optional)">
              <Input type="number" min={0} max={100} step="any" value={form.yield_percent} onChange={(e) => setForm((f) => ({ ...f, yield_percent: e.target.value }))} />
            </Field>
          </div>

          <div>
            <div className="flex items-center justify-between mb-2">
              <p className="text-[12px] font-semibold text-muted">{T.word("components", true)}</p>
              <button type="button" onClick={addComponent}
                className="text-[12px] font-semibold flex items-center gap-1 hover:opacity-80 transition-opacity"
                style={{ color: COLOR }}>
                <Plus size={13} /> Add {T.lower("components")}
              </button>
            </div>
            {form.components.length === 0 ? (
              <p className="text-[12px] text-muted bg-surface border border-dashed border-border rounded-lg px-3 py-2.5">
                No {T.lower("components", true)} yet.
              </p>
            ) : (
              <div className="space-y-2">
                {form.components.map((c, i) => {
                  const packages = products.find((p) => p.id === c.product_id)?.packages ?? [];
                  return (
                  <div key={c.id} className="space-y-2 rounded-lg border border-border p-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Select value={c.product_id} aria-label={T.word("components")}
                        onChange={(e) => setComponent(i, { product_id: e.target.value, packaging_id: "" })} className="min-w-48 flex-1">
                        <option value="">Select {T.lower("components")}...</option>
                        {products.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.stock} in stock)</option>)}
                      </Select>
                      <Input type="number" min={0} step="any" value={c.quantity_required} aria-label="Quantity"
                        onChange={(e) => setComponent(i, { quantity_required: Number(e.target.value) || 0 })}
                        className="w-24 text-center" />
                      {packages.length > 0 && (
                        <Select value={c.packaging_id} aria-label="Measured in" className="w-40" onChange={(e) => setComponent(i, { packaging_id: e.target.value })}>
                          <option value="">Base unit</option>
                          {packages.map((pk) => <option key={pk.id} value={pk.id}>{pk.name} ({qty(pk.units_per_package)})</option>)}
                        </Select>
                      )}
                      <button type="button" onClick={() => removeComponent(i)}
                        className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-red-500 hover:bg-red-500/10 transition-colors text-[12px] font-semibold flex-shrink-0">
                        <X size={14} /> Remove
                      </button>
                    </div>
                    <div className="flex flex-wrap items-center gap-3 text-sm">
                      <label className="flex items-center gap-1.5">Wastage %
                        <Input type="number" min={0} max={99} step="any" className="w-20 text-center" value={c.wastage_percent}
                          onChange={(e) => setComponent(i, { wastage_percent: e.target.value })} /></label>
                      <label className="flex items-center gap-1.5"><input type="checkbox" checked={c.is_optional} onChange={(e) => setComponent(i, { is_optional: e.target.checked })} /> Optional</label>
                      <label className="flex items-center gap-1.5">Substitute group
                        <Input className="w-32" maxLength={40} value={c.alternative_group} placeholder="e.g. sweetener"
                          onChange={(e) => setComponent(i, { alternative_group: e.target.value })} /></label>
                      {c.alternative_group.trim() && (
                        <label className="flex items-center gap-1.5"><input type="checkbox" checked={c.is_alternative} onChange={(e) => setComponent(i, { is_alternative: e.target.checked })} /> Substitute only</label>
                      )}
                    </div>
                  </div>
                  );
                })}
              </div>
            )}
          </div>

          {on("routing") && (
            <div className="space-y-3 rounded-lg border border-border p-3">
              <div className="flex items-center justify-between">
                <p className="text-[12px] font-semibold text-muted">Production stages, in order</p>
                <button type="button" className="text-[12px] font-semibold text-accent"
                  onClick={() => setForm((f) => ({ ...f, operations: [...f.operations, { id: crypto.randomUUID(), name: "", minutes_per_unit: "0", setup_minutes: "0" }] }))}>
                  <Plus size={13} className="inline" /> Add stage
                </button>
              </div>
              {form.operations.map((o, i) => (
                <div key={o.id} className="flex flex-wrap items-center gap-2">
                  <span className="w-6 text-sm text-muted">{i + 1}.</span>
                  <Input className="min-w-40 flex-1" aria-label="Stage name" placeholder="e.g. Mixing" value={o.name}
                    onChange={(e) => setForm((f) => ({ ...f, operations: f.operations.map((x) => (x.id === o.id ? { ...x, name: e.target.value } : x)) }))} />
                  <Input type="number" min={0} step="any" className="w-28" aria-label="Minutes per unit" title="Minutes per unit" value={o.minutes_per_unit}
                    onChange={(e) => setForm((f) => ({ ...f, operations: f.operations.map((x) => (x.id === o.id ? { ...x, minutes_per_unit: e.target.value } : x)) }))} />
                  <Input type="number" min={0} step="any" className="w-28" aria-label="Setup minutes" title="Setup minutes" value={o.setup_minutes}
                    onChange={(e) => setForm((f) => ({ ...f, operations: f.operations.map((x) => (x.id === o.id ? { ...x, setup_minutes: e.target.value } : x)) }))} />
                  <button type="button" className="text-sm text-muted hover:text-red-500" onClick={() => setForm((f) => ({ ...f, operations: f.operations.filter((x) => x.id !== o.id) }))}>Remove</button>
                </div>
              ))}
              <div className="flex items-center justify-between pt-2">
                <p className="text-[12px] font-semibold text-muted">By-products and co-products (per {T.lower("bom")} output)</p>
                <button type="button" className="text-[12px] font-semibold text-accent"
                  onClick={() => setForm((f) => ({ ...f, outputs: [...f.outputs, { id: crypto.randomUUID(), product_id: "", kind: "by_product", quantity: "1", cost_share_percent: "" }] }))}>
                  <Plus size={13} className="inline" /> Add output
                </button>
              </div>
              {form.outputs.map((o) => (
                <div key={o.id} className="flex flex-wrap items-center gap-2">
                  <Select className="min-w-40 flex-1" aria-label="Product" value={o.product_id}
                    onChange={(e) => setForm((f) => ({ ...f, outputs: f.outputs.map((x) => (x.id === o.id ? { ...x, product_id: e.target.value } : x)) }))}>
                    <option value="">Select product...</option>
                    {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </Select>
                  <Select className="w-36" aria-label="Kind" value={o.kind}
                    onChange={(e) => setForm((f) => ({ ...f, outputs: f.outputs.map((x) => (x.id === o.id ? { ...x, kind: e.target.value as OutputRow["kind"] } : x)) }))}>
                    <option value="by_product">By-product</option><option value="co_product">Co-product</option>
                  </Select>
                  <Input type="number" min={0} step="any" className="w-24" aria-label="Quantity" value={o.quantity}
                    onChange={(e) => setForm((f) => ({ ...f, outputs: f.outputs.map((x) => (x.id === o.id ? { ...x, quantity: e.target.value } : x)) }))} />
                  {o.kind === "co_product" && (
                    <Input type="number" min={0} max={99} step="any" className="w-28" aria-label="Cost share %" placeholder="Cost share %" value={o.cost_share_percent}
                      onChange={(e) => setForm((f) => ({ ...f, outputs: f.outputs.map((x) => (x.id === o.id ? { ...x, cost_share_percent: e.target.value } : x)) }))} />
                  )}
                  <button type="button" className="text-sm text-muted hover:text-red-500" onClick={() => setForm((f) => ({ ...f, outputs: f.outputs.filter((x) => x.id !== o.id) }))}>Remove</button>
                </div>
              ))}
            </div>
          )}

          <Field label="Notes">
            <Textarea rows={2} value={form.notes}
              onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))}
              placeholder="Production notes..." />
          </Field>

          {formError && (
            <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formError}</p>
          )}

          <FormFooter
            submitLabel={editing ? "Save Changes" : `Create ${T.lower("bom")}`} busy={saving} busyLabel="Saving…"
            onCancel={closeForm}
            disabled={saving || !form.name.trim()}
            color={COLOR}
          />
        </form>
      </Drawer>

      <Drawer open={!!costing} onClose={() => setCosting(null)} side="center" size="wide" title={costing ? `Cost of ${costing.name} v${costing.version}` : "Cost"}
        description="Material cost at today's costs, rolled up through sub-assemblies.">
        {costing && (
          <div className="space-y-4 p-5">
            <Field label="For how many units">
              <Input type="number" min={1} step="any" value={costQty} onChange={(e) => setCostQty(Number(e.target.value) || 1)} />
            </Field>
            {costQ.isLoading ? <TableState loading /> : costQ.isError ? (
              <p role="alert" className="text-sm text-red-600">{(costQ.error as { detail?: string })?.detail ?? "Couldn't work out the cost"}</p>
            ) : costQ.data && (
              <>
                <p className="text-sm text-foreground">Materials {money(costQ.data.material_cost)} · per unit {money(costQ.data.unit_cost)}
                  {costQ.data.cost_per_good_unit && costQ.data.cost_per_good_unit !== costQ.data.unit_cost ? ` · per good unit ${money(costQ.data.cost_per_good_unit)}` : ""}</p>
                <TableScroll label="Materials"><table className="w-full min-w-[520px]">
                  <thead><tr className="text-left"><th className="px-3 py-2">Material</th><th className="px-3 py-2 text-right">Quantity</th>
                    <th className="px-3 py-2 text-right">Unit cost</th><th className="px-3 py-2 text-right">Cost</th></tr></thead>
                  <tbody className="divide-y divide-border">
                    {costQ.data.lines.map((l) => (
                      <tr key={l.product_id}>
                        <td className="px-3 py-2 text-sm">{l.name}{l.via.length > 1 && <span className="block text-xs text-muted">via {l.via.slice(1).join(" › ")}</span>}
                          {l.missing_cost && <span className="pesaa-badge pesaa-badge-warning ml-2">No cost</span>}</td>
                        <td className="px-3 py-2 text-right text-sm tabular-nums">{qty(l.quantity)}</td>
                        <td className="px-3 py-2 text-right text-sm tabular-nums">{money(l.unit_cost)}</td>
                        <td className="px-3 py-2 text-right text-sm tabular-nums">{money(l.cost)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></TableScroll>
              </>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}
