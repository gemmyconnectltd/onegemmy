"use client";

import { useState, type ReactNode } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select } from "@/components/ui/Form";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
import { useWideScreen } from "@/components/ui/ListFilters";
import { LoadError } from "@/components/ui/LoadState";
import { Pagination } from "@/components/ui/Pagination";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { batchesApi } from "@/lib/api";
import { fieldErrorsOf } from "@/lib/api/errors";
import { useInventoryRefresh } from "@/lib/api/inventoryManagement";
import { useProductStockByBranch, useWarehouses } from "@/lib/api/hooks";
import { useLots, useProductLots, type ProductLots } from "@/lib/api/lots";
import { useAppConfig } from "@/lib/appConfig";
import { useAuth } from "@/lib/auth";
import { fmtMoney } from "@/lib/config";
import { useCan } from "@/lib/can";
import { fmtDate } from "@/lib/date";
import { useSubmit } from "@/lib/useSubmit";
import { WithBatch } from "./BatchPanel";
import { QuarantineBatch } from "./BatchActions";
import { MONTH_ONLY_HINT } from "./BatchLines";
import { Remaining, TimeLeft, qty } from "./batchParts";

export interface VariantChoice { id: string; label: string }

/** The Batches tab of a medicine: what can be sold, what expires first, and each batch it is held in. */
export function ProductBatches({ productId, name, unit, branch, variants }: { productId: string; name: string; unit?: string | null; branch?: string; variants: VariantChoice[] }) {
  const can = useCan();
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const [recording, setRecording] = useState(false);
  const [holding, setHolding] = useState(false);
  const figures = useProductLots(productId);
  const query = useLots(page, 20, { product_id: productId, status: "in_stock" });
  const f = figures.data;
  const rows = query.data?.items ?? [];
  const notes = f ? [f.expired > 0 && `${qty(f.expired, unit)} expired, blocked at the till`, f.quarantined > 0 && `${qty(f.quarantined, unit)} in quarantine`,
    f.no_batch > 0 && `${qty(f.no_batch, unit)} with no batch recorded`].filter(Boolean) : [];
  const narrow = useWideScreen() && !!open;
  return (
    <div className="space-y-4">
      {figures.error && <LoadError compact error={figures.error} title="Could not load the figures" onRetry={() => void figures.refetch()} />}
      <WithBatch id={open} onClose={() => setOpen(null)} onOpen={setOpen} aside={f ? <Beside productId={productId} figures={f} unit={unit} /> : undefined}>
      <section aria-label="Batches" className="rounded-xl border border-border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div className="min-w-0 flex-1 basis-60"><h2 className="pesaa-card-title">{branch ? `Batches at ${branch}` : "Batches"}</h2><p className="text-xs text-muted">Sold first-expiry-first-out (FEFO) · quarantined batches cannot be sold</p>{notes.length > 0 && <p className="text-sm font-medium text-(--warning)">{notes.join(" · ")}</p>}</div>
        <div className="flex flex-wrap items-center gap-2">
          {f && f.on_hand > 0 && can("stock", "update") && <Button variant="outline" onClick={() => setHolding(true)}>Quarantine batch</Button>}
          {f && f.tracked && f.no_batch > 0 && can("items", "create") && <Button variant="outline" onClick={() => setRecording(true)}><Plus size={15} aria-hidden />Record a batch</Button>}
        </div>
      </div>
      {query.isLoading || query.error || rows.length === 0 ? <TableState loading={query.isLoading} error={query.error} onRetry={() => void query.refetch()} empty title="No batches in stock" hint="Batches appear here when this medicine is received." /> : (
        <>
          <TableScroll mobileLayout="cards" label={`Batches of ${name}`}>
            <table className={`w-full text-left text-sm ${narrow ? "" : "min-w-[680px]"}`}>
              <thead className="text-xs text-muted"><tr>{["Batch", ...(variants.length ? ["Variant"] : []), ...(narrow ? [] : ["Supplier", "Received"]), "Expiry date", "Time left"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}
                <th className="px-4 py-2.5 text-right font-medium">Remaining</th>{!narrow && <th className="px-4 py-2.5 font-medium">Location</th>}</tr></thead>
              <tbody className="divide-y divide-border">{rows.map((r) => (
                <tr key={r.id} aria-selected={r.id === open} className={`cursor-pointer align-top ${r.id === open ? "bg-primary/10" : "hover:bg-surface/50"}`} onClick={() => setOpen(r.id)}>
                  <td className="px-4 py-3"><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={(e) => { e.stopPropagation(); setOpen(r.id); }}>{r.batch_number}</button></td>
                  {variants.length > 0 && <td className="px-4 py-3">{variants.find((v) => v.id === r.variant_id)?.label ?? "—"}</td>}
                  {!narrow && <><td className="px-4 py-3">{r.supplier_name ?? "—"}</td>
                    <td className="whitespace-nowrap px-4 py-3">{r.received_at ? fmtDate(r.received_at) : "—"}</td></>}
                  <td className="whitespace-nowrap px-4 py-3">{fmtDate(r.expiry_date)}</td>
                  <td className="px-4 py-3"><TimeLeft days={r.days_left} /></td>
                  <td className="px-4 py-3 text-right font-semibold"><Remaining lot={r} /></td>
                  {!narrow && <td className="px-4 py-3">{r.disposal_requested_at ? "Quarantine, disposal to approve" : r.remaining > 0 ? (!branch && r.branch_name) || "Shelf" : r.on_hold > 0 ? "Quarantine" : "—"}</td>}
                </tr>))}</tbody>
            </table>
          </TableScroll>
          {(query.data?.total ?? 0) > 20 && <Pagination page={page} pageSize={20} total={query.data?.total ?? 0} onPageChange={setPage} itemLabel="batches" />}
        </>
      )}
      </section>
      </WithBatch>
      {holding && <QuarantineBatch productId={productId} name={name} onClose={() => setHolding(false)} />}
      {recording && f && <RecordBatch productId={productId} name={name} unit={unit} most={f.no_batch} variants={variants} onClose={() => setRecording(false)} />}
    </div>
  );
}

/** Beside the batches: what the other branches hold, and how the medicine moved in the last 30 days. */
function Beside({ productId, figures, unit }: { productId: string; figures: ProductLots; unit?: string | null }) {
  const { activeBranchId } = useAuth();
  const perBranch = !!useWarehouses().data?.enabled;  // without warehouses every branch sells from one stock
  const branches = useProductStockByBranch(productId, { enabled: perBranch });
  const others = (branches.data?.items ?? []).filter((b) => !b.shared && b.branch_id !== activeBranchId);
  const m = figures.last_30, last = m.last_purchase;
  const { currencySymbol } = useAppConfig();
  const facts: [string, ReactNode][] = [
    ["Sold", m.sold !== null && qty(m.sold, unit)], ["Received", m.received !== null && qty(m.received, unit)], ["Avg daily sale", m.daily !== null && qty(m.daily, unit)],
    ["Days of stock", m.sold !== null && (m.days_of_stock === null ? "No sales yet" : `~${m.days_of_stock.toLocaleString()} ${m.days_of_stock === 1 ? "day" : "days"}`)],
  ];
  return (
    <aside className="min-w-0 space-y-4">
      {perBranch && others.length > 0 && (
        <section aria-label="Other branches" className="rounded-xl border border-border bg-card"><h3 className="pesaa-card-title border-b border-border px-4 py-3">{activeBranchId ? "Other branches" : "Branches"}</h3>
          <ul className="divide-y divide-border px-4 text-sm">{others.map((b) => (
            <li key={b.branch_id ?? b.name} className="flex items-center justify-between gap-3 py-2.5"><span className="min-w-0 break-words">{b.name}</span><span className="shrink-0 font-semibold tabular-nums">{qty(b.on_hand, unit)}</span></li>))}</ul></section>
      )}
      <section aria-label="Last 30 days" className="rounded-xl border border-border bg-card p-4"><h3 className="pesaa-card-title">Last 30 days</h3>
        <dl className="mt-3 grid grid-cols-2 gap-3 text-sm">
          {facts.filter(([, v]) => v !== false).map(([label, value]) => <div key={label} className="min-w-0"><dt className="text-xs text-muted">{label}</dt><dd className="mt-0.5 break-words font-semibold">{value}</dd></div>)}
          {last && <div className={`min-w-0 ${m.price_change ? "" : "col-span-2"}`}><dt className="text-xs text-muted">Last purchase</dt><dd className="mt-0.5 break-words font-semibold">
            {last.unit_cost !== null && `${fmtMoney(last.unit_cost, last.currency ?? currencySymbol)}${unit ? ` / ${unit}` : ""} · `}{last.supplier ?? last.reference}</dd></div>}
          {m.price_change && <div className="min-w-0"><dt className="text-xs text-muted">Price change</dt><dd className="mt-0.5 font-semibold">{m.price_change.percent === 0 ? "Same price" : `${m.price_change.percent > 0 ? "+" : "−"}${Math.abs(m.price_change.percent)}%`} since {fmtDate(m.price_change.since).replace(/^\d+ /, "")}</dd></div>}
        </dl></section>
    </aside>
  );
}

/** Stock that was here before batches were recorded: say which batch it is. The stock figure doesn't change. */
function RecordBatch({ productId, name, unit, most, variants, onClose }: { productId: string; name: string; unit?: string | null; most: number; variants: VariantChoice[]; onClose: () => void }) {
  const [v, setV] = useState({ variant: "", number: "", expiry: "", quantity: variants.length ? "" : String(most) });
  const [problems, setProblems] = useState<Record<string, string>>({});
  const refresh = useInventoryRefresh();
  const save = useSubmit(batchesApi.create, { success: "Batch recorded", onSuccess: () => { refresh(); onClose(); } });
  const submit = () => {
    const found: Record<string, string> = {};
    if (variants.length && !v.variant) found.variant_id = "Choose the variant.";
    if (!v.number.trim()) found.batch_number = "Enter the batch number.";
    if (!v.expiry) found.expiry_date = "Enter the expiry date.";
    if (!(Number(v.quantity) > 0)) found.quantity = "Enter how many are in this batch.";
    else if (Number(v.quantity) > most) found.quantity = `Only ${qty(most)} in stock has no batch.`;
    setProblems(found);
    if (!Object.keys(found).length) void save.submit({ product_id: productId, variant_id: v.variant || null, batch_number: v.number.trim(), expiry_date: v.expiry, quantity: Number(v.quantity) });
  };
  return (
    <Drawer open onClose={onClose} side="center" size="md" title="Record a batch" description={`${qty(most, unit)} of ${name} in stock has no batch yet. This only says which batch it is; the stock doesn't change.`}>
      <form noValidate className="space-y-4 p-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <FieldErrors errors={{ ...fieldErrorsOf(save.error), ...problems }}>
          {variants.length > 0 && <Field label="Variant" required name="variant_id"><Select value={v.variant} onChange={(e) => setV({ ...v, variant: e.target.value })}><option value="">Select…</option>{variants.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</Select></Field>}
          <Field label="Batch number" required name="batch_number"><Input className="font-mono" maxLength={100} autoComplete="off" placeholder="As printed on the box" value={v.number} onChange={(e) => setV({ ...v, number: e.target.value })} /></Field>
          <Field label="Expiry date" required name="expiry_date" hint={MONTH_ONLY_HINT}><Input type="date" value={v.expiry} onChange={(e) => setV({ ...v, expiry: e.target.value })} /></Field>
          <Field label={unit ? `Quantity (${unit})` : "Quantity"} required name="quantity"><Input type="number" min="0" step="any" inputMode="decimal" value={v.quantity} onChange={(e) => setV({ ...v, quantity: e.target.value })} /></Field>
        </FieldErrors>
        <FormErrorSummary error={save.error} />
        <FormActions onCancel={onClose} submitLabel="Record batch" busyLabel="Saving…" busy={save.busy} />
      </form>
    </Drawer>
  );
}
