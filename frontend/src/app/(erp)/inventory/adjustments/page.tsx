"use client";
import { apiErrorMessage } from "@/lib/api/errors";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Clock, Plus, Scale, TrendingDown, TrendingUp } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { ExportButton } from "@/components/ui/ExportButton";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { PageLoader } from "@/components/ui/PageLoader";
import { Pagination } from "@/components/ui/Pagination";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { useWarehousePlaces } from "@/components/inventory/WarehousePlace";
import { useAuth } from "@/lib/auth";
import { useCanSeeCost } from "@/lib/costVisibility";
import { fmtMoney } from "@/lib/config";
import { useAppConfig } from "@/lib/appConfig";
import { fmtDateTime } from "@/lib/date";
import { fetchEvery } from "@/lib/exportTable";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";
import { toast } from "@/lib/feedback";
import { useProducts, useWarehouses } from "@/lib/api/hooks";
import {
  type Adjustment, type AdjustmentInput, type AdjustmentReason, REASONS, inventoryManagementApi, useAdjustments, useInventoryRefresh, useProductPackaging,
} from "@/lib/api/inventoryManagement";

const STATUS: Record<string, { label: string; tone: string }> = {
  pending: { label: "Awaiting approval", tone: "bg-amber-100 text-amber-700" },
  posted: { label: "Posted", tone: "bg-emerald-100 text-emerald-700" },
  rejected: { label: "Rejected", tone: "bg-red-100 text-red-700" },
  cancelled: { label: "Withdrawn", tone: "bg-surface text-muted ring-1 ring-border" },
};
const TABS = [["", "All"], ["pending", "Awaiting approval"], ["posted", "Posted"], ["rejected", "Rejected"], ["cancelled", "Withdrawn"]] as const;
const errorText = (e: unknown) => apiErrorMessage(e, "That didn't work. Please try again.");

/** Stock Adjustments: reasoned corrections (damaged, expired, found…), approved when the business requires it. ?create=1 opens the form. */
function Adjustments() {
  const params = useSearchParams();
  const { hasPermission } = useAuth();
  const seeCost = useCanSeeCost();
  const { currencySymbol } = useAppConfig();
  const places = useWarehousePlaces();
  const [status, setStatus] = useState(() => (params.get("status") && STATUS[params.get("status")!] ? params.get("status")! : ""));
  const [direction, setDirection] = useState("");
  const [reason, setReason] = useState("");
  const [search, setSearch] = useState("");
  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(() => params.get("create") === "1");
  const [openId, setOpenId] = useState<string | null>(() => params.get("id"));
  const { from, to } = periodRange(period);
  const f = { status: status || undefined, direction: direction || undefined, reason: reason || undefined, search: search.trim() || undefined, from_date: from, to_date: to };
  const q = useAdjustments(page, f);
  const rows = q.data?.items ?? [];
  const summary = q.data?.summary;
  const filtered = !!(status || direction || reason || search.trim() || period.key !== "all");
  const clear = () => { setStatus(""); setDirection(""); setReason(""); setSearch(""); setPeriod(ALL_TIME); setPage(1); };
  const money = (n: number | null | undefined) => (n == null ? "—" : fmtMoney(n, currencySymbol));
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div><h1 className="pesaa-page-title">Stock adjustments</h1><p className="text-sm text-muted">Correct stock with a reason: damaged, expired, lost, found or a count correction. Every adjustment keeps the stock before and after, who raised it and who approved it.</p></div>
        <div className="flex flex-wrap items-center gap-2">
          {hasPermission("stock:create") && <Button onClick={() => setCreating(true)}><Plus size={15} aria-hidden /> New adjustment</Button>}
          <ExportButton build={async () => {
            const all = await fetchEvery((p, s) => inventoryManagementApi.adjustments(p, s, f), 200);
            return { filename: "stock-adjustments", headers: ["Number", "Date", "Product", "Warehouse", "Direction", "Quantity", "Reason", "Status", "Before", "After", ...(seeCost ? ["Value"] : []), "Raised by", "Decided by", "Note"],
              rows: all.map((a) => [a.number, fmtDateTime(a.created_at), a.product_name, places.label(a.warehouse_id, a.warehouse), a.direction === "increase" ? "Increase" : "Decrease", a.entered, a.reason_label, STATUS[a.status]?.label ?? a.status, a.stock_before ?? "", a.stock_after ?? "", ...(seeCost ? [a.cost_value ?? ""] : []), a.requested_by_name ?? "", a.decided_by_name ?? "", a.note ?? ""]) };
          }} />
        </div>
      </header>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Awaiting approval" value={summary?.pending ?? 0} icon={Clock} tone={(summary?.pending ?? 0) > 0 ? "warning" : "default"} loading={q.isLoading} />
        <StatCard label="Posted" value={summary?.posted ?? 0} icon={CheckCircle2} loading={q.isLoading} />
        {seeCost ? <>
          <StatCard label="Stock added (value)" value={money(summary?.increase_cost_value)} icon={TrendingUp} loading={q.isLoading} hint="Posted increases, at cost" />
          <StatCard label="Stock written off (value)" value={money(summary?.decrease_cost_value)} icon={TrendingDown} tone="danger" loading={q.isLoading} hint="Posted decreases, at cost" />
        </> : <>
          <StatCard label="Rejected" value={summary?.rejected ?? 0} icon={Scale} loading={q.isLoading} />
          <StatCard label="Withdrawn" value={summary?.cancelled ?? 0} icon={Scale} loading={q.isLoading} />
        </>}
      </div>
      <div role="tablist" aria-label="Adjustment status" className="flex flex-wrap gap-1">{TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={status === k} onClick={() => { setStatus(k); setPage(1); }} className={`h-8 rounded-md px-3 text-xs font-medium ${status === k ? "bg-accent text-white" : "bg-surface text-muted hover:text-foreground"}`}>{l}</button>)}</div>
      <div className="flex flex-wrap items-center gap-2">
        <Input aria-label="Search adjustments" className="w-56" placeholder="Number or product" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        <Select aria-label="Direction" className="w-auto" value={direction} onChange={(e) => { setDirection(e.target.value); setPage(1); }}><option value="">Increases and decreases</option><option value="increase">Increases</option><option value="decrease">Decreases</option></Select>
        <Select aria-label="Reason" className="w-auto" value={reason} onChange={(e) => { setReason(e.target.value); setPage(1); }}><option value="">All reasons</option>{REASONS.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}</Select>
        <PeriodFilter value={period} onChange={(v) => { setPeriod(v); setPage(1); }} label="Dates" />
      </div>
      {q.isLoading || q.error || rows.length === 0 ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={rows.length === 0} filtered={filtered} onClearFilters={clear} title="No stock adjustments yet" hint="Raise one when stock is damaged, expired, lost or found." />
        : (
          <div className="rounded-xl border border-border bg-card">
            <TableScroll mobileLayout="cards" label="Stock adjustments">
              <table className="w-full min-w-[960px] text-left text-sm">
                <thead className="text-xs text-muted"><tr><th className="px-4 py-2.5 font-medium">Number</th><th className="px-4 py-2.5 font-medium">Product</th><th className="px-4 py-2.5 font-medium">Warehouse</th><th className="px-4 py-2.5 text-right font-medium">Change</th><th className="px-4 py-2.5 font-medium">Reason</th><th className="px-4 py-2.5 text-right font-medium">Before → after</th>{seeCost && <th className="px-4 py-2.5 text-right font-medium">Value</th>}<th className="px-4 py-2.5 font-medium">Status</th><th className="px-4 py-2.5 font-medium">Raised</th></tr></thead>
                <tbody className="divide-y divide-border">{rows.map((a) => (
                  <tr key={a.id} className="cursor-pointer align-top hover:bg-surface/50" onClick={() => setOpenId(a.id)}>
                    <td className="px-4 py-3"><button className="font-mono text-xs font-semibold text-accent hover:underline" onClick={(e) => { e.stopPropagation(); setOpenId(a.id); }}>{a.number}</button></td>
                    <td className="px-4 py-3 font-medium">{a.product_name}</td>
                    <td className="px-4 py-3 text-xs">{places.label(a.warehouse_id, a.warehouse) || <span className="text-muted">Business-wide</span>}</td>
                    <td className={`px-4 py-3 text-right font-semibold tabular-nums ${a.direction === "increase" ? "text-emerald-700" : "text-red-600"}`}>{a.direction === "increase" ? "+" : "−"}{a.entered}</td>
                    <td className="px-4 py-3">{a.reason_label}</td>
                    <td className="px-4 py-3 text-right tabular-nums text-muted">{a.stock_before != null && a.stock_after != null ? `${a.stock_before.toLocaleString()} → ${a.stock_after.toLocaleString()}` : "—"}</td>
                    {seeCost && <td className="px-4 py-3 text-right tabular-nums">{money(a.cost_value)}</td>}
                    <td className="px-4 py-3"><span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${STATUS[a.status]?.tone}`}>{a.posting_failed ? "Approved, not posted" : STATUS[a.status]?.label ?? a.status}</span></td>
                    <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(a.created_at)}<span className="block">{a.requested_by_name}</span></td>
                  </tr>))}</tbody>
              </table>
            </TableScroll>
            <Pagination page={page} pageSize={25} total={q.data?.total ?? 0} onPageChange={setPage} />
          </div>
        )}
      {creating && <NewAdjustment onClose={() => setCreating(false)} onCreated={(a) => { setCreating(false); setOpenId(a.id); }} />}
      {openId && <AdjustmentDetails id={openId} onClose={() => setOpenId(null)} />}
    </div>
  );
}

/** Raise an adjustment: the product, where, which way, how much (loose or in its packages), why; with a live before/after. */
function NewAdjustment({ onClose, onCreated }: { onClose: () => void; onCreated: (a: Adjustment) => void }) {
  const seeCost = useCanSeeCost();
  const { currencySymbol } = useAppConfig();
  const refresh = useInventoryRefresh();
  const warehouses = useWarehouses();
  const places = useWarehousePlaces();
  const [query, setQuery] = useState("");
  const products = useProducts(1, 20, query.trim() || undefined, true);
  const [product, setProduct] = useState<{ id: string; label: string; variants: { id: string; label: string }[] } | null>(null);
  const [variantId, setVariantId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [direction, setDirection] = useState<"increase" | "decrease">("decrease");
  const [unit, setUnit] = useState("");
  const [quantity, setQuantity] = useState("");
  const [reason, setReason] = useState<AdjustmentReason | "">("");
  const [note, setNote] = useState("");
  const [attachment, setAttachment] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const packaging = useProductPackaging(product && product.variants.length === 0 ? product.id : null);
  const activeWarehouses = (warehouses.data?.items ?? []).filter((w) => w.is_active);
  const usesWarehouses = !!warehouses.data?.enabled && activeWarehouses.length > 0;
  // The default warehouse until another is chosen.
  const warehouse = usesWarehouses ? (warehouseId || (activeWarehouses.find((w) => w.is_default) ?? activeWarehouses[0]).id) : "";
  const reasons = REASONS.filter((r) => r.only === null || r.only === direction);
  const qty = Number(quantity);
  const input: AdjustmentInput | null = product && qty > 0 && (product.variants.length === 0 || variantId) ? {
    product_id: product.id, variant_id: variantId || null, warehouse_id: warehouse || null, direction, quantity: qty,
    packaging_id: unit || null, reason: reason || "count_correction", note: note || null, attachment_url: attachment || null,
  } : null;
  const preview = useQuery({
    queryKey: ["inventory", "management", "adjustment-preview", input && { ...input, note: null, attachment_url: null, reason: null }],
    queryFn: () => inventoryManagementApi.previewAdjustment(input!).then((r) => r.data), enabled: !!input, retry: false,
  });
  const base = packaging.data?.base_unit || "units";
  const pack = packaging.data?.packages.find((p) => p.id === unit);
  const dirty = !!(product || quantity || note || attachment);

  const submit = async () => {
    setProblem(null);
    if (!input) return setProblem(product ? "Enter a quantity above zero." : "Choose a product.");
    if (!reason) return setProblem("Choose a reason.");
    if ((reason === "other" || reason === "count_correction") && note.trim().length < 5) return setProblem("Explain the adjustment in a note of at least 5 characters.");
    setBusy(true);
    try {
      const created = (await inventoryManagementApi.createAdjustment({ ...input, reason, note: note.trim() || null, attachment_url: attachment.trim() || null })).data;
      refresh();
      toast(created.status === "posted" ? `${created.number} posted: stock is now ${created.stock_after?.toLocaleString() ?? "updated"} ${base}.` : `${created.number} is waiting for approval. Stock changes once it is approved.`);
      onCreated(created);
    } catch (e) { setProblem(errorText(e)); }
    finally { setBusy(false); }
  };

  return (
    <Drawer open onClose={onClose} side="center" size="wide" dirty={dirty} title="New stock adjustment" description="Stock changes at once, or after approval where your business requires it."
      footer={<div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button><Button onClick={() => void submit()} disabled={busy || !input}>{busy ? "Saving…" : "Save adjustment"}</Button></div>}>
      <div className="space-y-4">
        {problem && <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/5 px-3 py-2 text-sm text-red-700">{problem}</p>}
        <div className="grid gap-3 sm:grid-cols-2">
          <SearchSelect label="Product" required value={product?.id ?? ""} selectedLabel={product?.label} query={query} onQueryChange={setQuery}
            loading={products.isLoading} error={products.error} onRetry={() => void products.refetch()} placeholder="Search by name, SKU or barcode"
            items={(products.data?.items ?? []).map((p) => ({ id: p.id, label: p.name, hint: [p.sku, `${p.stock.toLocaleString()} in stock`].filter(Boolean).join(" · ") }))}
            onSelect={(id) => {
              const p = products.data?.items.find((x) => x.id === id);
              if (!p) return;
              setProduct({ id: p.id, label: p.name, variants: p.has_variants ? (p.variants ?? []).map((v) => ({ id: v.id, label: Object.values(v.attributes).join(" / ") || v.sku || "Variant" })) : [] });
              setVariantId(""); setUnit(""); setProblem(null);
            }} />
          {product && product.variants.length > 0 && (
            <Field label="Variant" required><Select value={variantId} onChange={(e) => setVariantId(e.target.value)}><option value="">Choose a variant</option>{product.variants.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}</Select></Field>
          )}
          {usesWarehouses && (
            <Field label="Warehouse" required><Select value={warehouse} onChange={(e) => setWarehouseId(e.target.value)}>{activeWarehouses.map((w) => <option key={w.id} value={w.id}>{places.label(w.id, w.name)}</option>)}</Select></Field>
          )}
          <Field label="Direction" required>
            <div role="radiogroup" aria-label="Direction" className="flex gap-1">
              {(["decrease", "increase"] as const).map((d) => <button key={d} type="button" role="radio" aria-checked={direction === d} onClick={() => { setDirection(d); if (reason && !REASONS.find((r) => r.key === reason && (r.only === null || r.only === d))) setReason(""); }}
                className={`h-9 flex-1 rounded-md border text-sm font-medium ${direction === d ? "border-accent bg-accent text-white" : "border-border bg-card text-muted hover:text-foreground"}`}>{d === "decrease" ? "Decrease (take out)" : "Increase (add)"}</button>)}
            </div>
          </Field>
          <Field label="Quantity" required hint={pack ? `= ${Number((qty * pack.units_per_package).toFixed(3)).toLocaleString() || 0} ${base}` : undefined}>
            <div className="flex gap-2">
              <Input type="number" inputMode="decimal" min={0} step="any" value={quantity} onChange={(e) => setQuantity(e.target.value)} className="flex-1" aria-label="Quantity" />
              {(packaging.data?.packages.filter((p) => p.is_active).length ?? 0) > 0 && (
                <Select aria-label="Unit" className="w-auto" value={unit} onChange={(e) => setUnit(e.target.value)}>
                  <option value="">{base}</option>{packaging.data!.packages.filter((p) => p.is_active).map((p) => <option key={p.id} value={p.id}>{p.name} ({p.units_per_package})</option>)}
                </Select>
              )}
            </div>
          </Field>
          <Field label="Reason" required><Select value={reason} onChange={(e) => setReason(e.target.value as AdjustmentReason)}><option value="">Choose a reason</option>{reasons.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}</Select></Field>
          <Field label="Evidence link" hint="Optional: a photo, count sheet or delivery note (required for manufacturers)"><Input type="url" value={attachment} onChange={(e) => setAttachment(e.target.value)} placeholder="https://…" maxLength={500} /></Field>
          <Field label="Note" className="sm:col-span-2" hint={reason === "other" || reason === "count_correction" ? "Required: at least 5 characters" : undefined}><Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} /></Field>
        </div>
        <section aria-live="polite" className="rounded-lg border border-border bg-surface px-4 py-3 text-sm">
          {!input ? <p className="text-muted">Choose a product and a quantity to see the stock before and after.</p>
            : preview.isLoading ? <p className="text-muted">Checking stock…</p>
            : preview.error ? <p role="alert" className="text-red-700">{errorText(preview.error)}</p>
            : preview.data && (
              <div className="grid gap-3 sm:grid-cols-4">
                <div><p className="text-xs text-muted">Before</p><p className="font-semibold tabular-nums">{preview.data.before.toLocaleString()} {base}</p><p className="text-xs text-muted">{preview.data.before_display}</p></div>
                <div><p className="text-xs text-muted">Change</p><p className={`font-semibold tabular-nums ${preview.data.change < 0 ? "text-red-600" : "text-emerald-700"}`}>{preview.data.change > 0 ? "+" : ""}{preview.data.change.toLocaleString()} {base}</p></div>
                <div><p className="text-xs text-muted">After</p><p className="font-semibold tabular-nums">{preview.data.after.toLocaleString()} {base}</p><p className="text-xs text-muted">{preview.data.after_display}</p></div>
                {seeCost && <div><p className="text-xs text-muted">Value at cost</p><p className="font-semibold tabular-nums">{preview.data.cost_value == null ? "—" : fmtMoney(preview.data.cost_value, currencySymbol)}</p></div>}
              </div>
            )}
        </section>
      </div>
    </Drawer>
  );
}

/** One adjustment: what changed and why, and the approve / reject / withdraw / try-again actions the person may take. */
function AdjustmentDetails({ id, onClose }: { id: string; onClose: () => void }) {
  const { user, hasPermission } = useAuth();
  const seeCost = useCanSeeCost();
  const { currencySymbol } = useAppConfig();
  const places = useWarehousePlaces();
  const refresh = useInventoryRefresh();
  const { confirm, dialog } = useConfirmDialog();
  const q = useQuery({ queryKey: ["inventory", "management", "adjustment", id], queryFn: () => inventoryManagementApi.adjustment(id).then((r) => r.data) });
  const [rejecting, setRejecting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const a = q.data;
  const canDecide = hasPermission("approvals:approve") || hasPermission("stock:approve") || !!user?.isSuperuser;
  const mine = !!a && (a.requested_by === user?.id || !!user?.isSuperuser);
  const act = async (run: () => Promise<unknown>, done: string) => {
    setProblem(null);
    try { await run(); refresh(); toast(done); } catch (e) { setProblem(errorText(e)); throw e; }
  };
  const rows: [string, React.ReactNode][] = a ? [
    ["Product", a.product_name], ["Warehouse", places.label(a.warehouse_id, a.warehouse) || "Business-wide"],
    ["Change", <span key="c" className={a.direction === "increase" ? "text-emerald-700" : "text-red-600"}>{a.direction === "increase" ? "+" : "−"}{a.entered}</span>],
    ["Reason", a.reason_label], ["Stock before → after", a.stock_before != null && a.stock_after != null ? `${a.stock_before.toLocaleString()} → ${a.stock_after.toLocaleString()} ${a.base_unit ?? ""}` : "Set when it is posted"],
    ...(seeCost ? [["Value at cost", a.cost_value == null ? "—" : fmtMoney(a.cost_value, currencySymbol)] as [string, React.ReactNode]] : []),
    ["Raised", `${fmtDateTime(a.created_at)} · ${a.requested_by_name ?? ""}`],
    ...(a.decided_at ? [["Decided", `${fmtDateTime(a.decided_at)} · ${a.decided_by_name ?? ""}`] as [string, React.ReactNode]] : []),
    ...(a.posted_at ? [["Posted", fmtDateTime(a.posted_at)] as [string, React.ReactNode]] : []),
    ...(a.note ? [["Note", a.note] as [string, React.ReactNode]] : []),
    ...(a.decision_note ? [["Decision note", a.decision_note] as [string, React.ReactNode]] : []),
    ...(a.attachment_url ? [["Evidence", <a key="e" href={a.attachment_url} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">Open the attachment</a>] as [string, React.ReactNode]] : []),
  ] : [];
  return (
    <Drawer open onClose={onClose} side="center" size="wide" title={a ? `Stock adjustment ${a.number}` : "Stock adjustment"} trackChanges={false}
      footer={a && a.status === "pending" ? (
        <div className="flex flex-wrap justify-end gap-2">
          {mine && !a.posting_failed && <Button variant="outline" onClick={() => confirm({ title: `Withdraw ${a.number}?`, message: "It will not be posted. Stock stays as it is.", confirmLabel: "Withdraw", danger: true, onConfirm: () => act(() => inventoryManagementApi.cancelAdjustment(a.id), `${a.number} withdrawn.`) })}>Withdraw</Button>}
          {canDecide && a.posting_failed && <Button onClick={() => void act(() => inventoryManagementApi.retryAdjustment(a.id), `${a.number} posted.`).catch(() => undefined)}>Try posting again</Button>}
          {canDecide && !a.posting_failed && <>
            <Button variant="outline" onClick={() => setRejecting(true)}>Reject</Button>
            <Button onClick={() => confirm({ title: `Approve ${a.number}?`, message: `Stock of ${a.product_name} changes by ${a.direction === "increase" ? "+" : "−"}${a.entered}${seeCost && a.cost_value != null ? `, worth ${fmtMoney(a.cost_value, currencySymbol)} at cost` : ""}. This is recorded in the stock history.`, confirmLabel: "Approve and post", onConfirm: () => act(() => inventoryManagementApi.approveAdjustment(a.id), `${a.number} approved.`) })}>Approve</Button>
          </>}
        </div>
      ) : undefined}>
      {dialog}
      {q.isLoading || q.error || !a ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty={!a} title="Adjustment not found" />
        : (
          <div className="space-y-3">
            <span className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ${STATUS[a.status]?.tone}`}>{a.posting_failed ? "Approved, not posted" : STATUS[a.status]?.label}</span>
            {problem && <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/5 px-3 py-2 text-sm text-red-700">{problem}</p>}
            <dl className="divide-y divide-border rounded-lg border border-border text-sm">{rows.map(([k, v]) => <div key={k} className="grid gap-1 px-3 py-2 sm:grid-cols-3"><dt className="text-muted">{k}</dt><dd className="font-medium sm:col-span-2">{v}</dd></div>)}</dl>
          </div>
        )}
      <ReasonDialog open={rejecting} onClose={() => setRejecting(false)} danger title={`Reject ${a?.number ?? "adjustment"}?`} message="Stock stays as it is. Say why, so the person who raised it knows." confirmLabel="Reject adjustment"
        onConfirm={async (note) => { if (a) await act(() => inventoryManagementApi.rejectAdjustment(a.id, note), `${a.number} rejected.`); }} />
    </Drawer>
  );
}

export default function StockAdjustmentsPage() {
  return <Suspense fallback={<PageLoader variant="page" />}><Adjustments /></Suspense>;
}
