"use client";
import { apiErrorMessage } from "@/lib/api/errors";
import { SelfApprovedBadge } from "@/components/manufacturing/BatchStatusBadge";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";

import { returnBaseRefund } from "@/lib/baseMoney";
import { fmtMoney } from "@/lib/config";
import { RotateCcw, CheckCircle2, Clock, XCircle, Plus, Edit2, Trash2, AlertCircle } from "lucide-react";
import { useMemo, useState } from "react";
import { ExportButton } from "@/components/ui/ExportButton";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { fetchEvery } from "@/lib/exportTable";
import { salesApi } from "@/lib/api";
import { ALL_TIME, periodLabel, periodRange, type PeriodValue } from "@/lib/period";
import { useAppConfig } from "@/lib/appConfig";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, FormFooter, Textarea } from "@/components/ui/Form";
import { Button } from "@/components/ui/Button";
import { useReturns, useCustomers, useOrders, useCreateReturn, useUpdateReturn, useDeleteReturn } from "@/lib/api/hooks";
import type { ApiReturn } from "@/lib/api";
import { BulkActionBar } from "@/components/ui/BulkActionBar";
import { useBulkSelection } from "@/lib/useBulkSelection";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { TableState } from "@/components/ui/TableState";

const STATUS_STYLE: Record<string, string> = {
  Approved: "bg-emerald-100 text-emerald-700",
  Pending:  "bg-amber-100 text-amber-700",
  Rejected: "bg-red-100 text-red-600",
};
const STATUS_ICON: Record<string, React.ElementType> = {
  Approved: CheckCircle2, Pending: Clock, Rejected: XCircle,
};

const EMPTY_FORM = { order_id: "", customer_id: "", reason: "", status: "Pending", refund_method: "credit_note", return_date: new Date().toISOString().slice(0, 10) };

export default function SalesReturnsPage() {
  const { currencySymbol, brandColor } = useAppConfig();
  const SAL = brandColor;
  const fmt = (v: number) => fmtMoney(v, currencySymbol);

  const [error, setError] = useState<string | null>(null);
  const [shownLoadError, setShownLoadError] = useState<string | null>(null);
  const [filter, setFilter] = useState("All");
  const [showAdd, setShowAdd] = useState(false);
  const [editing, setEditing] = useState<ApiReturn | null>(null);
  const [form, setForm] = useState(EMPTY_FORM);
  // Quantity coming back for each line of the chosen sale (a new return lists what the customer returns, line by line).
  const [lines, setLines] = useState<Record<string, string>>({});

  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const range = useMemo(() => periodRange(period), [period]);
  const returnsQ = useReturns(1, 200, undefined, undefined, range);
  const customersQ = useCustomers(1, 200);
  const ordersQ = useOrders(1, 200);
  const loading = returnsQ.isLoading || customersQ.isLoading || ordersQ.isLoading;
  const listFailed = returnsQ.isError && !returnsQ.data;  // shown in place of the list, with a retry — never as "no records"
  const returns = returnsQ.data?.items ?? [];
  const customers = customersQ.data?.items ?? [];
  const orders = ordersQ.data?.items ?? [];

  const loadError = returnsQ.error ?? customersQ.error ?? ordersQ.error;
  const loadErrorMessage = loadError ? apiErrorMessage(loadError, "Failed to load returns") : null;
  if (loadErrorMessage !== shownLoadError) {
    setShownLoadError(loadErrorMessage);
    if (loadErrorMessage !== null) setError(loadErrorMessage);
  }

  const createReturn = useCreateReturn();
  const updateReturn = useUpdateReturn();
  const deleteReturn = useDeleteReturn();
  const saving = createReturn.isPending || updateReturn.isPending;

  const approved = returns.filter((r) => r.status === "Approved");
  const pending  = returns.filter((r) => r.status === "Pending");
  const totalRefunded = approved.reduce((s, r) => s + returnBaseRefund(r), 0);

  const stats = [
    { label: "Total Returns",  value: String(returns.length),  icon: RotateCcw,    color: SAL },
    { label: "Approved",       value: String(approved.length), icon: CheckCircle2, color: "#10b981" },
    { label: "Pending",        value: String(pending.length),  icon: Clock,        color: "#f59e0b" },
    { label: "Total Refunded", value: fmt(totalRefunded),      icon: RotateCcw,    color: "#3b82f6" },
  ];

  const filtered = filter === "All" ? returns : returns.filter((r) => r.status === filter);
  const bulk = useBulkSelection(filtered.map((r) => r.id));
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const [bulkDeleting, setBulkDeleting] = useState(false);

  function confirmBulkDelete() {
    confirm({
      title: "Delete Returns",
      message: `Delete ${bulk.count} selected return${bulk.count === 1 ? "" : "s"}? This cannot be undone.`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: async () => {
        setBulkDeleting(true);
        await Promise.allSettled(Array.from(bulk.selected).map((id) => deleteReturn.mutateAsync(id)));
        setBulkDeleting(false);
        bulk.clear();
      },
    });
  }

  const openAdd = () => { setForm(EMPTY_FORM); setLines({}); setShowAdd(true); };
  const openEdit = (r: ApiReturn) => {
    setEditing(r);
    setForm({ order_id: r.order_id ?? "", customer_id: r.customer_id ?? "", reason: r.reason ?? "", status: r.status, refund_method: r.refund_method ?? "credit_note", return_date: r.return_date });
  };
  const closeDrawer = () => { setShowAdd(false); setEditing(null); };

  // What can still come back from the chosen sale: sold minus what earlier, not-rejected returns already took.
  const chosenOrder = orders.find((o) => o.id === form.order_id);
  const alreadyReturned = (orderItemId: string) => returns.filter((r) => r.status !== "Rejected" && r.id !== editing?.id).flatMap((r) => r.items).filter((i) => i.order_item_id === orderItemId).reduce((n, i) => n + Number(i.quantity), 0);
  const returnLines = (chosenOrder?.items ?? []).map((item) => ({ item, remaining: Math.max(0, Number(item.quantity) - alreadyReturned(item.id)), unit: Number(item.quantity) ? Number(item.line_total) / Number(item.quantity) : 0 }));
  const picked = returnLines.filter(({ item }) => Number(lines[item.id]) > 0);
  const refundTotal = picked.reduce((n, { item, unit }) => n + unit * Number(lines[item.id]), 0);
  const overReturn = picked.some(({ item, remaining }) => Number(lines[item.id]) > remaining);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing && picked.length === 0) { setError("Choose the sale and how many of each item are coming back."); return; }
    const payload = {
      order_id: form.order_id || null,
      customer_id: form.customer_id || null,
      reason: form.reason || null,
      status: form.status,
      refund_method: form.refund_method,
      return_date: form.return_date,
      items: picked.map(({ item, unit }) => ({ order_item_id: item.id, product_id: item.product_id, product_name: item.product_name, quantity: Number(lines[item.id]), refund_per_unit: Math.round(unit * 100) / 100 })),
    };
    const onError = (err: Error) => setError(apiErrorMessage(err, "Failed to save return"));
    const onSuccess = () => { setError(null); closeDrawer(); };
    if (editing) {
      updateReturn.mutate({ id: editing.id, data: { order_id: payload.order_id, customer_id: payload.customer_id, reason: payload.reason, status: payload.status, refund_method: payload.refund_method, return_date: payload.return_date } }, { onSuccess, onError });
    } else {
      createReturn.mutate(payload, { onSuccess, onError });
    }
  };

  const handleDelete = (id: string) => {
    confirm({
      title: "Delete Return",
      message: "Delete this return? This cannot be undone.",
      confirmLabel: "Delete",
      danger: true,
      onConfirm: () => deleteReturn.mutateAsync(id, { onError: (err: Error) => setError(apiErrorMessage(err, "Failed to delete return")) }),
    });
  };

  return (
    <div className="space-y-6">
      {confirmDialog}
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <div>
          <h1 className="pesaa-page-title text-foreground">Sales Returns</h1>
          <p className="text-sm text-muted mt-0.5">{returns.length} return request{returns.length === 1 ? "" : "s"}{period.key !== "all" && <> · {periodLabel(period)}</>}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <PeriodFilter value={period} onChange={setPeriod} label="Return date" />
          <ExportButton build={async () => {
            const all = await fetchEvery((p, s) => salesApi.listReturns(p, s, undefined, range), 200);
            return { filename: "sales-returns", headers: ["Return", "Date", "Customer", "Status", "Reason", "Refund", "Currency"],
              rows: all.map((r) => [r.return_number, r.return_date, r.customer?.name ?? "", r.status, r.reason ?? "", r.refund_amount, r.currency_code ?? ""]) };
          }} />
          <Button color={SAL} onClick={openAdd}><Plus size={15} /> New Return</Button>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3">
          <AlertCircle size={15} /> {error}
          <button className="ml-auto text-xs underline" onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {stats.map((s) => <StatCard key={s.label} label={s.label} value={s.value} icon={s.icon} color={s.color} loading={loading} />)}
      </div>

      <div className="bg-card border border-border rounded-xl overflow-hidden shadow-sm">
        <div className="p-4 border-b border-border">
          <div className="flex items-center gap-1 bg-surface border border-border rounded-xl p-1 w-fit">
            {["All", "Approved", "Pending", "Rejected"].map((s) => (
              <button key={s} onClick={() => setFilter(s)}
                className={`px-3 py-1.5 text-[12px] font-semibold rounded-lg transition-colors ${filter === s ? "text-white" : "text-foreground/50 hover:text-foreground"}`}
                style={filter === s ? { backgroundColor: SAL } : undefined}>{s}</button>
            ))}
          </div>
        </div>

        {bulk.count > 0 && (
          <div className="p-4 border-b border-border">
            <BulkActionBar count={bulk.count} label="return" onDelete={confirmBulkDelete} onClear={bulk.clear} deleting={bulkDeleting} />
          </div>
        )}

        {loading || listFailed ? (
          <TableState loading={loading} error={listFailed ? returnsQ.error : undefined} onRetry={() => void returnsQ.refetch()} />
        ) : (
          <TableScroll><table className="w-full min-w-[640px]">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted">
                <th className="p-4 w-10">
                  <input type="checkbox" checked={bulk.allSelected} ref={(el) => { if (el) el.indeterminate = bulk.someSelected; }} onChange={bulk.toggleAll} className="w-4 h-4 rounded" disabled={filtered.length === 0} />
                </th>
                <th className="p-4 font-semibold">Return ID</th>
                <th className="p-4 font-semibold">Order</th>
                <th className="p-4 font-semibold">Customer</th>
                <th className="p-4 font-semibold">Reason</th>
                <th className="p-4 font-semibold">Date</th>
                <th className="p-4 font-semibold">Status</th>
                <th className="p-4 font-semibold text-right">Refund</th>
                <th className="p-4" />
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filtered.map((r) => {
                const Icon = STATUS_ICON[r.status] ?? Clock;
                const orderNum = orders.find((o) => o.id === r.order_id)?.order_number;
                return (
                  <tr key={r.id} className="hover:bg-surface/50 transition-colors group">
                    <td className="p-4">
                      <input type="checkbox" checked={bulk.selected.has(r.id)} onChange={() => bulk.toggle(r.id)} className="w-4 h-4 rounded" />
                    </td>
                    <td className="p-4">
                      <div className="flex items-center gap-2">
                        <div className="w-7 h-7 flex items-center justify-center rounded-lg" style={{ backgroundColor: `${SAL}15` }}>
                          <RotateCcw size={12} style={{ color: SAL }} />
                        </div>
                        <span className="text-sm font-mono font-bold" style={{ color: SAL }}>{r.return_number}</span>
                      </div>
                    </td>
                    <td className="p-4 text-sm font-mono text-muted">{orderNum ?? r.order_id?.slice(0, 8) ?? "—"}</td>
                    <td className="p-4 text-sm font-medium text-foreground">{r.customer?.name ?? "—"}</td>
                    <td className="p-4 text-sm text-muted max-w-[160px] truncate">{r.reason ?? "—"}</td>
                    <td className="p-4 text-sm text-muted">{r.return_date}</td>
                    <td className="p-4">
                      <span className={`inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1 rounded-full ${STATUS_STYLE[r.status] ?? "bg-slate-100 text-slate-600"}`}>
                        <Icon size={11} /> {r.status}
                      </span>
                      {r.self_approved && <span className="ml-1"><SelfApprovedBadge show /></span>}
                    </td>
                    <td className="p-4 text-right text-sm font-bold text-foreground tabular-nums">{fmt(r.refund_amount)}{Number(r.insurance_refund_amount) > 0 && <span className="block text-xs font-normal text-muted">Insurer {fmt(Number(r.insurance_refund_amount))}</span>}</td>
                    <td className="p-4">
                      <div className="flex items-center justify-end gap-1.5">
                        <button onClick={() => openEdit(r)} aria-label="Edit return" className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-accent hover:bg-accent/10 transition-colors text-[12px] font-semibold disabled:opacity-50"><Edit2 size={13} /> Edit</button>
                        <button onClick={() => handleDelete(r.id)} aria-label="Delete return" className="flex items-center gap-1.5 px-2.5 h-7 rounded-lg bg-surface text-muted hover:text-red-500 hover:bg-red-500/10 transition-colors text-[12px] font-semibold disabled:opacity-50"><Trash2 size={13} /> Delete</button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table></TableScroll>
        )}
        {!loading && filtered.length === 0 && (
          <div className="py-16 text-center">
            <RotateCcw size={32} className="text-border mx-auto mb-3" />
            <p className="text-sm font-semibold text-muted">No returns found</p>
          </div>
        )}
      </div>

      <Drawer open={showAdd || !!editing} onClose={closeDrawer} title={editing ? "Edit Return" : "New Return"} description={editing ? editing.return_number : "Record a return request"} size="md">
        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Order">
              <Select value={form.order_id} disabled={!!editing} onChange={(e) => { setForm({ ...form, order_id: e.target.value, customer_id: orders.find((o) => o.id === e.target.value)?.customer_id ?? form.customer_id }); setLines({}); }}>
                <option value="">— Select order —</option>
                {orders.map((o) => <option key={o.id} value={o.id}>{o.order_number}</option>)}
              </Select>
            </Field>
            <Field label="Customer">
              <Select value={form.customer_id} onChange={(e) => setForm({ ...form, customer_id: e.target.value })}>
                <option value="">— Select customer —</option>
                {customers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </Select>
            </Field>
          </div>
          {!editing && chosenOrder && (
            <section aria-label="Items coming back" className="space-y-2 rounded-xl border border-border p-3">
              <h3 className="text-xs font-semibold">What is coming back</h3>
              {returnLines.map(({ item, remaining, unit }) => (
                <div key={item.id} className="flex items-center gap-3">
                  <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{item.product_name}</p><p className="text-[11px] text-muted">{remaining} of {Number(item.quantity)} can still be returned · {fmt(unit)} each</p></div>
                  <Input type="number" min="0" max={remaining} inputMode="decimal" disabled={remaining === 0} aria-label={`Quantity of ${item.product_name} returned`} className="w-20 text-right tabular-nums" value={lines[item.id] ?? ""} onChange={(e) => setLines({ ...lines, [item.id]: e.target.value })} placeholder="0" />
                </div>
              ))}
              <div className="flex justify-between border-t border-border pt-2 text-sm"><span className="text-muted">Refund</span><span className="font-semibold tabular-nums">{fmt(refundTotal)}</span></div>
              {Number(chosenOrder.insurance_amount) > 0 && <p className="text-xs text-muted">This sale has insurance. The insurer&apos;s part lowers its claim; only the customer&apos;s part is refunded to them.</p>}
              {overReturn && <p role="alert" className="text-xs text-red-600">A quantity is more than can still be returned from this sale.</p>}
            </section>
          )}
          <Field label="Reason">
            <Textarea rows={2} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} placeholder="e.g. Defective item, wrong size..." />
          </Field>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Return Date" required>
              <Input type="date" value={form.return_date} onChange={(e) => setForm({ ...form, return_date: e.target.value })} />
            </Field>
            <Field label="Refund or credit note">
              <Select value={form.refund_method} onChange={(e) => setForm({ ...form, refund_method: e.target.value })}>
                <option value="credit_note">Credit note (stays on the customer&apos;s account)</option>
                <option value="cash">Refund in cash</option>
                <option value="bank">Refund to bank</option>
                <option value="mobile">Refund to mobile money</option>
              </Select>
            </Field>
            {/* A new return is always recorded as Pending: someone with return approval rights (not its creator) approves it.
                An approved return is posted history and can't be changed. */}
            {editing && editing.status !== "Approved" ? (
              <Field label="Status" hint="Approving needs return approval rights and can't be done by the person who recorded it.">
                <Select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                  <option>Pending</option><option>Approved</option><option>Rejected</option>
                </Select>
              </Field>
            ) : (
              <Field label="Status"><p className="text-sm text-muted py-2">{editing ? editing.status : "Pending (approved by someone else)"}</p></Field>
            )}
          </div>
          <FormFooter submitLabel={editing ? "Save Changes" : "Add Return"} busy={saving} busyLabel="Saving…" onCancel={closeDrawer} disabled={!form.return_date || saving || overReturn || (!editing && picked.length === 0)} color={SAL} />
        </form>
      </Drawer>
    </div>
  );
}
