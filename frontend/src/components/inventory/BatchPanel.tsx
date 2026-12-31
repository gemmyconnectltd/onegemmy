"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeftRight, RotateCcw, ShieldAlert, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { useWideScreen } from "@/components/ui/ListFilters";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { useInventoryRefresh } from "@/lib/api/inventoryManagement";
import { useWarehouses } from "@/lib/api/hooks";
import { lotsApi, useLot, type Lot, type LotDetail } from "@/lib/api/lots";
import { useCan } from "@/lib/can";
import { fmtDate, fmtDateTime } from "@/lib/date";
import { askConfirm, toast } from "@/lib/feedback";
import { useSubmit } from "@/lib/useSubmit";
import { DisposalForm, QuarantineForm } from "./BatchActions";
import { Notice, Pill, TimeLeft, qty, timeLeft, useCostMoney } from "./batchParts";

/** A list of batches with the chosen one beside it, on the same page (like Products). Phones and small screens have no room for both:
 *  there it opens over the list. `aside` is what stands beside the list while no batch is chosen. */
export function WithBatch({ id, onClose, onOpen, aside, children }: { id: string | null; onClose: () => void; onOpen: (id: string) => void; aside?: ReactNode; children: ReactNode }) {
  const wide = useWideScreen();
  const query = useLot(id);
  const lot = query.data?.id === id ? query.data : undefined;
  const title = lot ? `Batch ${lot.batch_number}` : "Batch";
  const body = query.error ? <div className="p-4"><LoadError error={query.error} title="Could not load this batch" onRetry={() => void query.refetch()} /></div>
    : lot ? <Content key={lot.id} lot={lot} onOpen={onOpen} />
    : <div className="space-y-3 p-4"><Skeleton className="h-16" /><Skeleton className="h-64" /></div>;
  const beside = wide && !!id;
  return (
    <div className={`grid items-start gap-4 ${beside ? "grid-cols-[minmax(0,1fr)_380px]" : aside ? "xl:grid-cols-[minmax(0,1fr)_300px]" : ""}`}>
      <div className="min-w-0 space-y-4">{children}</div>
      {beside ? (
        <section aria-label={title} className="sticky top-20 max-h-[calc(100dvh-6rem)] min-w-0 overflow-y-auto rounded-xl border border-border bg-card">
          <header className="flex items-start justify-between gap-3 border-b border-border px-4 py-3">
            <div className="min-w-0"><h2 className="break-words pesaa-card-title">{title}</h2>{lot && <p className="truncate text-sm text-muted">{lot.product_name}</p>}</div>
            <Button variant="ghost" size="icon" aria-label="Close batch details" onClick={onClose}><X size={16} aria-hidden /></Button>
          </header>
          {body}
        </section>
      ) : aside}
      {!wide && <Drawer open={!!id} onClose={onClose} size="xl" title={title} description={lot?.product_name}>{body}</Drawer>}
    </div>
  );
}

function Advice({ lot }: { lot: LotDetail }) {
  const days = lot.days_left;
  if (lot.disposal_requested_at)
    return <Notice tone="warning"><b>Disposal waiting for approval.</b> {lot.disposal_method_label}: {lot.disposal_note}. Asked by {lot.disposal_requested_by ?? "someone"} on {fmtDateTime(lot.disposal_requested_at)}.</Notice>;
  if (lot.remaining > 0 && days !== null && days < 0)
    return <Notice tone="error"><b>{timeLeft(days)}, still in stock.</b> The till already blocks it. Quarantine it to take it out of your stock.</Notice>;
  if (lot.remaining > 0 && days !== null && days <= 90)
    return <Notice tone="warning"><b>Expires {fmtDate(lot.expiry_date)}.</b> {timeLeft(days)}. The till sells it first.</Notice>;
  if (lot.on_hold > 0)
    return <Notice tone="warning"><b>{qty(lot.on_hold, lot.unit)} in quarantine.</b> Not sellable until it is returned to stock or disposed of.</Notice>;
  return null;
}

function Content({ lot, onOpen }: { lot: LotDetail; onOpen: (id: string) => void }) {
  const money = useCostMoney();
  const can = useCan();
  const router = useRouter();
  const warehouses = useWarehouses().data;
  const refresh = useInventoryRefresh();
  const [form, setForm] = useState<"quarantine" | "dispose" | "release" | "refuse" | null>(null);
  const approve = useSubmit(lotsApi.approve, { success: "Disposal approved", onSuccess: refresh, errorToast: true });
  const works = can("stock", "update") || lot.can_approve;
  const late = lot.days_left !== null && lot.days_left < 0;
  const canMove = lot.remaining > 0 && !late && !!warehouses?.enabled && (warehouses.items?.length ?? 0) > 1 && can("stock", "create");
  const facts: [string, React.ReactNode][] = [
    ["Expiry date", <span key="e" className="inline-flex flex-wrap items-center gap-2">{fmtDate(lot.expiry_date)} <TimeLeft days={lot.days_left} /></span>],
    ["Supplier", lot.supplier_name], ["Purchase", lot.purchase_reference ?? lot.received_note], ["Received", lot.received_at && fmtDate(lot.received_at)],
    ["Manufactured", lot.manufactured_date && fmtDate(lot.manufactured_date)], ["Quantity received", qty(lot.quantity, lot.unit)], ["In stock", qty(lot.remaining, lot.unit)],
    ["In quarantine", lot.on_hold > 0 ? `${qty(lot.on_hold, lot.unit)}${lot.hold_reason_label ? ` · ${lot.hold_reason_label}` : ""}` : null],
    ["Disposed of", lot.disposed > 0 ? qty(lot.disposed, lot.unit) : null], ["Unit cost", money(lot.unit_cost)], ["Value at cost", money(lot.cost_value)], ["Branch", lot.branch_name],
  ];
  const confirmApproval = async () => {
    if (await askConfirm({ title: "Approve this disposal?", message: `${qty(lot.on_hold, lot.unit)} of ${lot.product_name}, batch ${lot.batch_number}, is written off. This can't be undone.`, confirmLabel: "Approve disposal", danger: true })) void approve.submit(lot.id);
  };
  return (
    <div className="space-y-5 p-4">
      <Advice lot={lot} />
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
        {facts.filter(([, v]) => v).map(([label, value]) => (
          <div key={label} className="min-w-0"><dt className="text-xs text-muted">{label}</dt><dd className="mt-0.5 break-words font-medium">{value}</dd></div>
        ))}
      </dl>

      {works && (lot.remaining > 0 || lot.on_hold > 0) && (
        <div className="flex flex-wrap gap-2">
          {canMove && <Button variant="outline" onClick={() => router.push(`/inventory/transfers?create=1&product=${lot.product_id}&qty=${lot.remaining}${lot.branch_id ? `&from_branch=${lot.branch_id}` : ""}`)}><ArrowLeftRight size={15} aria-hidden />Transfer</Button>}
          {lot.remaining > 0 && !lot.disposal_requested_at && <Button variant="destructive" onClick={() => setForm("quarantine")}><ShieldAlert size={15} aria-hidden />Quarantine</Button>}
          {lot.on_hold > 0 && !lot.disposal_requested_at && <>
            {lot.can_approve && !late && <Button variant="outline" onClick={() => setForm("release")}><RotateCcw size={15} aria-hidden />Return to stock</Button>}
            <Button variant="destructive" onClick={() => setForm("dispose")}><Trash2 size={15} aria-hidden />Record disposal</Button>
          </>}
          {lot.disposal_requested_at && lot.can_approve && <>
            <Button variant="outline" disabled={approve.busy} onClick={() => setForm("refuse")}>Refuse</Button>
            <Button variant="destructive" disabled={approve.busy} onClick={() => void confirmApproval()}>{approve.busy ? "Saving…" : "Approve disposal"}</Button>
          </>}
        </div>
      )}

      {lot.other_branches.length > 0 && (
        <section aria-label="Other branches"><h3 className="pesaa-card-title">Also in other branches</h3>
          <ul className="mt-2 divide-y divide-border rounded-xl border border-border text-sm">{lot.other_branches.map((o) => (
            <li key={o.id}><button type="button" className="flex min-h-11 w-full items-center justify-between gap-3 px-4 py-2 text-left hover:bg-surface/60 focus-visible:outline-2 focus-visible:outline-accent" onClick={() => onOpen(o.id)}>
              <span>{o.branch_name ?? "Shared warehouse"}</span><span className="font-medium tabular-nums">{qty(o.remaining + o.on_hold, o.unit)}</span></button></li>))}</ul>
        </section>
      )}

      <section aria-label="Movements"><h3 className="pesaa-card-title">Movements</h3>
        {lot.movements.length === 0 ? <p className="mt-2 text-sm text-muted">Nothing recorded yet.</p> : (
          <ol className="ml-1 mt-3 space-y-4 border-l border-border text-sm">{lot.movements.map((m) => (
            <li key={m.id} className="relative flex items-start justify-between gap-4 pl-5">
              <span aria-hidden className="absolute -left-[5px] top-1.5 size-2.5 rounded-full bg-accent ring-4 ring-card" />
              <div className="min-w-0"><p className="font-medium">{m.label}</p>{m.reason && <p className="break-words text-xs text-muted">{m.reason}</p>}<p className="text-xs text-muted">{fmtDateTime(m.at)}{m.by && ` · ${m.by}`}</p></div>
              {m.change !== 0 && <span className="shrink-0 font-semibold tabular-nums">{m.change > 0 ? "+" : "−"}{qty(Math.abs(m.change))}</span>}
            </li>))}</ol>
        )}
      </section>
      <Link href={`/inventory/products/${lot.product_id}?tab=batches`} className="inline-flex min-h-11 items-center text-sm font-semibold text-accent hover:underline">Open {lot.product_name}</Link>

      {form === "quarantine" && <QuarantineForm lot={lot} onClose={() => setForm(null)} />}
      {form === "dispose" && <DisposalForm lot={lot} approves={lot.can_approve} onClose={() => setForm(null)} />}
      <ReasonDialog open={form === "release"} title="Return to stock" message={`${qty(lot.on_hold, lot.unit)} of batch ${lot.batch_number} can be sold again. Say what was checked.`} confirmLabel="Return to stock"
        onConfirm={async (reason) => { await lotsApi.release(lot.id, reason); refresh(); toast("Returned to stock"); }} onClose={() => setForm(null)} />
      <ReasonDialog open={form === "refuse"} title="Refuse this disposal" message="The batch stays in quarantine. Say why, for the person who asked." confirmLabel="Refuse"
        onConfirm={async (reason) => { await lotsApi.refuse(lot.id, reason); refresh(); toast("Disposal refused"); }} onClose={() => setForm(null)} />
    </div>
  );
}

/** Where a batch stands, in words. */
export function StatePill({ lot }: { lot: Lot }) {
  if (lot.disposal_requested_at) return <Pill tone="warn">Disposal to approve</Pill>;
  if (lot.state === "expired") return <Pill tone="bad">Not quarantined</Pill>;
  if (lot.state === "quarantined") return <Pill tone="plain">Quarantined{lot.hold_reason_label && lot.hold_reason !== "other" ? ` · ${lot.hold_reason_label}` : ""}</Pill>;
  if (lot.state === "finished") return <Pill tone="plain">Finished</Pill>;
  if (lot.state === "active") return <Pill tone="good">In stock</Pill>;
  const days = lot.days_left ?? 0;
  return days <= 30 ? <Pill tone="bad">Sell first</Pill> : days <= 60 && lot.supplier_id ? <Pill tone="warn">Return to supplier?</Pill> : <Pill tone="warn">Watch</Pill>;
}
