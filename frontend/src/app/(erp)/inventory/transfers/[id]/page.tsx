"use client";
import { Suspense, use, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, ArrowDown, ArrowLeft, ArrowRight, CheckCircle2, Circle, Info, PackageCheck, Truck, XCircle } from "lucide-react";
import type { ApiStockTransfer } from "@/lib/api";
import { useDeleteTransfer, useStockTransfer, useUpdateTransfer } from "@/lib/api/hooks";
import { Button } from "@/components/ui/Button";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Form";
import { LoadError } from "@/components/ui/LoadState";
import { PageLoader } from "@/components/ui/PageLoader";
import { TableScroll } from "@/components/ui/TableScroll";
import { TransferStatusBadge, failText, fmtQty, placeOf, transferUnits, useTransferRights } from "@/components/inventory/transfers";

const when = (v?: string | null) => (v ? new Date(v).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : null);

/** Created → Dispatched → Received, or Cancelled. Times come from the transfer itself. */
function Timeline({ t }: { t: ApiStockTransfer }) {
  const cancelled = t.status === "cancelled";
  const steps = [
    { label: "Created", at: when(t.created_at), by: t.created_by_name, done: true, icon: Circle },
    { label: "Dispatched", at: when(t.dispatched_at), done: !!t.dispatched_at, icon: Truck, hint: t.status === "pending" ? "Stock leaves the source" : undefined },
    cancelled
      ? { label: "Cancelled", at: when(t.updated_at), done: true, icon: XCircle, hint: t.dispatched_at ? "What was on its way went back to the source" : "Nothing moved" }
      : { label: "Received", at: when(t.completed_at), done: t.status === "completed", icon: PackageCheck, hint: t.status !== "completed" ? "Stock becomes available at the destination" : undefined },
  ];
  return (
    <ol className="space-y-0">
      {steps.map((s, i) => (
        <li key={s.label} className="relative flex gap-3 pb-5 last:pb-0">
          {i < steps.length - 1 && <span aria-hidden className={`absolute left-[11px] top-6 h-[calc(100%-1.25rem)] w-px ${steps[i + 1].done ? "bg-accent" : "bg-border"}`} />}
          <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${s.done ? (s.label === "Cancelled" ? "bg-surface text-muted" : "bg-accent text-accent-foreground") : "border border-border bg-card text-muted"}`}>
            <s.icon size={13} aria-hidden />
          </span>
          <div className="min-w-0 text-sm">
            <p className={`font-semibold ${s.done ? "text-foreground" : "text-muted"}`}>{s.label}{!s.done && <span className="sr-only"> (not yet)</span>}</p>
            {s.at && <p className="text-xs text-muted">{s.at}{"by" in s && s.by ? ` · ${s.by}` : ""}</p>}
            {s.hint && <p className="text-xs text-muted">{s.hint}</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}

function Details({ id }: { id: string }) {
  const router = useRouter();
  const params = useSearchParams();
  const query = useStockTransfer(id);
  const update = useUpdateTransfer();
  const del = useDeleteTransfer();
  const rights = useTransferRights();
  const { confirm, dialog } = useConfirmDialog();
  const [problem, setProblem] = useState<string | null>(null);
  const [receiving, setReceiving] = useState(params.get("receive") === "1");
  const [arrived, setArrived] = useState<Record<string, string>>({});
  const created = params.get("created");

  if (query.isLoading) return <PageLoader variant="page" />;
  if (query.error || !query.data) return <LoadError title="Could not load this transfer" error={query.error ?? "Transfer not found"} onRetry={() => void query.refetch()} />;
  const t = query.data;
  const from = placeOf(t, "from");
  const to = placeOf(t, "to");
  const byLocation = !!(t.from_warehouse_id && t.to_warehouse_id);
  const canReceive = rights.canReceive(t);
  const busy = update.isPending || del.isPending;

  // Returns the request so the confirm dialog shows progress; a refusal (an approval still open, too little stock) is shown on the page.
  const move = (status: string) => { setProblem(null); return update.mutateAsync({ id: t.id, data: { status } }).then(() => { setReceiving(false); }, (e) => setProblem(failText(e))); };
  const list = t.items.map((i) => `${fmtQty(Number(i.quantity))} × ${i.product_name}`).join(", ");
  const short = t.items.map((i) => ({ item: i, got: arrived[i.id] === undefined ? Number(i.quantity) : Number(arrived[i.id]) }))
    .filter(({ item, got }) => Number.isFinite(got) && got !== Number(item.quantity));

  const dispatch = () => confirm({ title: `Dispatch ${t.transfer_number}?`, message: `${list} leave ${from.name} now and are on their way to ${to.name}.`, confirmLabel: "Dispatch", onConfirm: () => move("in_transit") });
  const dispatchAndReceive = () => confirm({ title: `Dispatch and receive ${t.transfer_number}?`, message: `${list} move from ${from.name} to ${to.name} in one step. Use this when the stock is handed over on the spot. A mistake is fixed with a transfer back.`, confirmLabel: "Dispatch and receive", onConfirm: () => move("completed") });
  const receive = () => confirm({
    title: `Receive ${t.transfer_number} at ${to.name}?`,
    message: short.length ? `The full ${list} will be added to ${to.name}. Afterwards record the difference you counted with a stock count at ${to.name}.` : `${list} will be available at ${to.name}.`,
    confirmLabel: "Receive", onConfirm: () => move("completed"),
  });
  const cancel = () => confirm({ title: `Cancel ${t.transfer_number}?`, message: t.status === "in_transit" && byLocation ? `What is on its way goes back to ${from.name}.` : "Nothing has moved, so no stock changes.", confirmLabel: "Cancel transfer", danger: true, onConfirm: () => move("cancelled") });
  const remove = () => confirm({ title: `Delete ${t.transfer_number}?`, message: "It never moved, so no stock changes. This can't be undone.", confirmLabel: "Delete", danger: true,
    onConfirm: () => del.mutateAsync(t.id).then(() => router.push("/inventory/transfers"), (e) => setProblem(failText(e))) });

  return (
    <div className="space-y-4">
      {dialog}
      <Link href="/inventory/transfers" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-foreground"><ArrowLeft size={14} aria-hidden /> Transfers</Link>

      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2"><h1 className="pesaa-page-title font-mono">{t.transfer_number}</h1><TransferStatusBadge status={t.status} /></div>
          <p className="text-sm text-muted">{t.items.length} product{t.items.length === 1 ? "" : "s"} · {fmtQty(transferUnits(t))} units{t.created_by_name ? ` · requested by ${t.created_by_name}` : ""}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {t.status === "pending" && rights.canManage && <>
            <Button variant="outline" disabled={busy} onClick={remove}>Delete</Button>
            <Button variant="outline" disabled={busy} onClick={cancel}>Cancel</Button>
            {byLocation && <Button variant="outline" disabled={busy} onClick={dispatchAndReceive}>Dispatch and receive</Button>}
            <Button disabled={busy} onClick={byLocation ? dispatch : dispatchAndReceive}><Truck size={15} aria-hidden /> {byLocation ? "Dispatch" : "Mark received"}</Button>
          </>}
          {t.status === "in_transit" && rights.canManage && <Button variant="outline" disabled={busy} onClick={cancel}>Cancel</Button>}
          {canReceive && !receiving && <Button disabled={busy} onClick={() => setReceiving(true)}><PackageCheck size={15} aria-hidden /> Receive</Button>}
        </div>
      </header>

      {created && <p role="status" className="flex items-start gap-2 rounded-lg border border-border bg-surface px-3 py-2 text-sm">
        {created === "approval" ? <><Info size={15} className="mt-0.5 shrink-0 text-muted" aria-hidden /> Transfer created and sent for approval. It can be dispatched once it is approved.</>
          : <><CheckCircle2 size={15} className="mt-0.5 shrink-0 text-(--success)" aria-hidden /> Transfer created. Dispatch it when the stock leaves {from.name}.</>}
      </p>}
      {problem && <p role="alert" className="flex items-start gap-2 rounded-lg border border-(--error)/30 bg-(--error)/5 px-3 py-2 text-sm text-(--error)"><AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden /> {problem}</p>}

      <div className="grid gap-4 lg:grid-cols-[1fr_18rem]">
        <div className="min-w-0 space-y-4">
          {/* Route */}
          <section aria-label="Route" className="grid items-center gap-3 rounded-xl border border-border bg-card p-4 sm:grid-cols-[1fr_auto_1fr]">
            <div><p className="text-xs font-semibold uppercase tracking-wide text-muted">From</p><p className="text-base font-semibold text-foreground">{from.name}</p>{from.branch && <p className="text-sm text-muted">{from.branch}</p>}</div>
            <span className="text-accent" aria-hidden><ArrowRight size={20} className="hidden sm:block" /><ArrowDown size={20} className="sm:hidden" /></span>
            <div><p className="text-xs font-semibold uppercase tracking-wide text-muted">To</p><p className="text-base font-semibold text-foreground">{to.name}</p>{to.branch && <p className="text-sm text-muted">{to.branch}</p>}</div>
          </section>

          {/* Products, and receiving */}
          <section aria-labelledby="transfer-items" className="rounded-xl border border-border bg-card">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
              <h2 id="transfer-items" className="pesaa-card-title">{receiving ? `Receive at ${to.name}` : "Products"}</h2>
              {receiving && <p className="text-xs text-muted">Check what arrived against what was sent.</p>}
            </div>
            <TableScroll mobileLayout="cards" label="Products in this transfer">
              <table className="w-full min-w-[480px] text-left text-sm">
                <thead className="text-xs text-muted"><tr>
                  <th scope="col" className="px-4 py-2.5 font-medium">Product</th>
                  <th scope="col" className="px-4 py-2.5 text-right font-medium">{t.status === "pending" ? "Quantity" : "Sent"}</th>
                  {receiving && <th scope="col" className="w-36 px-4 py-2.5 text-right font-medium">Arrived</th>}
                </tr></thead>
                <tbody className="divide-y divide-border">{t.items.map((i) => {
                  const value = arrived[i.id] ?? String(Number(i.quantity));
                  const differs = receiving && Number(value) !== Number(i.quantity);
                  return (
                    <tr key={i.id} className={differs ? "bg-(--warning)/5" : undefined}>
                      <td className="px-4 py-3"><span className="font-medium text-foreground">{i.product_name}</span>{i.sku && <span className="block text-xs text-muted">{i.sku}</span>}</td>
                      <td className="px-4 py-3 text-right font-semibold tabular-nums">{fmtQty(Number(i.quantity))}</td>
                      {receiving && <td className="px-4 py-2"><Input aria-label={`Arrived of ${i.product_name}`} inputMode="decimal" value={value} onChange={(e) => setArrived((a) => ({ ...a, [i.id]: e.target.value }))}
                        className={`text-right tabular-nums ${differs ? "border-(--warning)" : ""}`} />{differs && <span className="mt-1 block text-right text-xs text-(--warning)">{Number(value) < Number(i.quantity) ? `${fmtQty(Number(i.quantity) - Number(value))} short` : `${fmtQty(Number(value) - Number(i.quantity))} extra`}</span>}</td>}
                    </tr>);
                })}</tbody>
              </table>
            </TableScroll>
            {receiving && (
              <div className="space-y-3 border-t border-border px-4 py-3">
                {short.length > 0 && <p role="status" className="flex items-start gap-2 rounded-lg bg-(--warning)/10 px-3 py-2 text-sm">
                  <AlertTriangle size={15} className="mt-0.5 shrink-0 text-(--warning)" aria-hidden />
                  <span>{short.length} product{short.length === 1 ? "" : "s"} arrived different from what was sent. Transfers are received in full: receive it, then record what you counted with a <Link href="/inventory/counts?create=1" className="font-semibold text-accent underline">stock count</Link> at {to.name}, so the difference is reviewed and approved.</span>
                </p>}
                <div className="flex flex-wrap justify-end gap-2">
                  <Button variant="secondary" disabled={busy} onClick={() => { setReceiving(false); setArrived({}); }}>Not now</Button>
                  <Button disabled={busy} loading={update.isPending} onClick={receive}><PackageCheck size={15} aria-hidden /> Receive {fmtQty(transferUnits(t))} units</Button>
                </div>
              </div>
            )}
          </section>
          {t.notes && <section className="rounded-xl border border-border bg-card px-4 py-3"><h2 className="text-xs font-semibold uppercase tracking-wide text-muted">Note</h2><p className="mt-1 whitespace-pre-line text-sm text-foreground">{t.notes}</p></section>}
        </div>

        <aside className="space-y-4">
          <section aria-labelledby="transfer-timeline" className="rounded-xl border border-border bg-card p-4">
            <h2 id="transfer-timeline" className="pesaa-card-title mb-3">Timeline</h2>
            <Timeline t={t} />
          </section>
          <p className="flex items-start gap-2 px-1 text-xs text-muted"><Info size={13} className="mt-0.5 shrink-0" aria-hidden />
            {byLocation ? "While in transit the stock is counted in neither place's available stock, and the business total stays the same." : "Your business keeps one stock figure, so this transfer is a record of the move: quantities don't change."}</p>
        </aside>
      </div>
    </div>
  );
}

export default function TransferDetails({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <Suspense fallback={<PageLoader variant="page" />}><Details id={id} /></Suspense>;
}
