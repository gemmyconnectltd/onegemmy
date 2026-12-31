"use client";
import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/Button";
import { Input, Field, FieldErrors } from "@/components/ui/Form";
import { FormErrorSummary } from "@/components/ui/FormKit";
import { BatchLines, MONTH_ONLY_HINT } from "@/components/inventory/BatchLines";
import { batchProblems, newBatch, toBatchInput, type BatchDraft } from "@/lib/batches";
import { fieldErrorsOf } from "@/lib/api/errors";
import { TableWrap } from "@/components/ui/Table";
import { PurchaseHeader } from "./PurchaseShared";
import { useConfirmGoodsReceipt, useMyBranch } from "@/lib/api/hooks";
import { purchaseQuantity } from "@/lib/quantity";
import type { PurchaseOrder } from "@/lib/api";
import { scaled } from "@/lib/purchaseAmounts";

export function ReceivePurchase({order}: {order: PurchaseOrder}) {
  const router = useRouter();
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [dueDate, setDueDate] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [batches, setBatches] = useState<Record<string, BatchDraft[]>>({});
  const [blank] = useState(() => Object.fromEntries(order.items.map(item => [item.id, [newBatch()]])));
  const [problems, setProblems] = useState<Record<string, string>>({});
  const mutation = useConfirmGoodsReceipt();
  const branch = useMyBranch(order.branch_id ?? undefined, { enabled: !!order.branch_id });
  const inFlight = useRef(false), reference = useRef("");
  const eligible = ["Approved", "Sent", "PartiallyReceived"].includes(order.status);
  const receiving = order.items.filter(item => (scaled(quantities[item.id] || "0", 3) || BigInt(0)) > BigInt(0));
  const batchesOf = (id: string) => batches[id] ?? blank[id];
  const medicines = order.items.some(item => item.needs_batch && item.quantity > Number(item.received_quantity || 0));
  // Anything changed after a refused save is a new request, and its old messages no longer apply.
  const changed = () => {reference.current = ""; setProblems({}); setError(null);};
  async function submit(event: React.FormEvent) {
    event.preventDefault(); if (inFlight.current) return;
    setError(null);
    const lines = receiving.map(item => ({purchase_item_id: item.id, quantity: quantities[item.id], ...(item.needs_batch ? {batches: toBatchInput(batchesOf(item.id), quantities[item.id])} : {})}));
    if (!lines.length || Object.values(quantities).some(value => value !== "" && scaled(value, 3) === null)) {setError({detail: "Enter a valid positive quantity for at least one item (up to three decimal places)."}); return;}
    const missing = Object.assign({}, ...receiving.map((item, i) => item.needs_batch ? batchProblems(batchesOf(item.id), quantities[item.id], `lines.${i}.batches`) : {})) as Record<string, string>;
    setProblems(missing);
    if (Object.keys(missing).length) {setError({detail: "Check the batches above: each medicine needs its batch number, its expiry date and quantities that add up."}); return;}
    if (!reference.current) reference.current = crypto.randomUUID();
    inFlight.current = true;
    try {await mutation.mutateAsync({id: order.id, data: {client_reference: reference.current, due_date: dueDate || null, lines}}); router.push(`/procurement/orders/${order.id}`);} catch (cause) {setError(cause);} finally {inFlight.current = false;}
  }
  return <form onSubmit={submit} className="space-y-5"><PurchaseHeader title={`Receive ${order.reference}`} description="Confirm only quantities delivered in this receipt. Stock and supplier liability are posted once." actions={<Button variant="outline" onClick={() => router.push(`/procurement/orders/${order.id}`)}>Back to order</Button>} />
    {!eligible ? <p role="alert">This order cannot receive goods in its current state.</p> : <fieldset disabled={mutation.isPending} className="space-y-4">
      <p className="text-sm text-muted">Supplier: {order.supplier?.name || "Not specified"} · Receiving branch: {branch.data?.name || (order.branch_id ? "Loading…" : "Main branch")}. Inventory balances are held across the business.</p>
      <TableWrap><table className="w-full min-w-[640px] text-left text-sm"><thead><tr>{["Item", "Ordered", "Received", "Remaining", "Receive now"].map(label => <th key={label} className="p-4">{label}</th>)}</tr></thead><tbody className="divide-y divide-border">{order.items.map(item => {
        const received = Number(item.received_quantity || 0), remaining = item.quantity - received;
        return <tr key={item.id}><td className="p-4">{item.product_name}<span className="block text-xs text-muted">{item.sku}</span></td><td className="p-4">{purchaseQuantity(item.quantity, item)}</td><td className="p-4">{purchaseQuantity(received, item)}</td><td className="p-4">{purchaseQuantity(remaining, item)}</td><td className="p-4"><Input aria-label={`Receive ${item.product_name}${item.unit_name ? ` (${item.unit_name})` : ""}`} type="number" min="0" max={remaining} step="0.001" disabled={remaining <= 0} value={quantities[item.id] || ""} placeholder="0" onChange={event => {changed(); setQuantities(previous => ({...previous, [item.id]: event.target.value}));}} />{item.unit_name && <span className="mt-1 block text-xs text-muted">{item.unit_name}{Number(item.stock_factor ?? 1) !== 1 ? ` of ${Number(item.stock_factor)}` : ""}</span>}</td></tr>;
      })}</tbody></table></TableWrap>
      {medicines && <section aria-label="Batches and expiry dates" className="rounded-xl border border-border bg-card">
        <div className="border-b border-border px-4 py-3"><h2 className="pesaa-card-title">Batches and expiry dates</h2><p className="mt-0.5 text-xs text-muted">Every medicine is received with the batch number and expiry date on its box. {MONTH_ONLY_HINT}</p></div>
        <FieldErrors errors={{...fieldErrorsOf(error), ...problems}}><div className="divide-y divide-border">
          {receiving.map((item, i) => item.needs_batch && <div key={item.id} className="space-y-3 p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2"><p className="min-w-0 text-sm font-semibold">{item.product_name}</p><p className="text-xs text-muted">Receiving {purchaseQuantity(Number(quantities[item.id]), item)}</p></div>
            <BatchLines name={item.product_name} rows={batchesOf(item.id)} received={quantities[item.id]} unit={item.unit_name} prefix={`lines.${i}.batches`} problem={problems[`lines.${i}.batches`]}
              onChange={rows => {changed(); setBatches(previous => ({...previous, [item.id]: rows}));}} />
          </div>)}
          {!receiving.some(item => item.needs_batch) && <p className="p-4 text-sm text-muted">Enter a quantity under “Receive now” to add its batch.</p>}
        </div></FieldErrors>
      </section>}
      <div className="max-w-sm"><Field label="Supplier bill due date" hint="Leave blank to use the order’s payment terms. A bill is created for this delivery only."><Input type="date" value={dueDate} onChange={event => {changed(); setDueDate(event.target.value);}} /></Field></div>
      {error ? <FormErrorSummary error={error} /> : null}<Button type="submit" disabled={mutation.isPending}>{mutation.isPending ? "Confirming…" : "Confirm receipt & supplier bill"}</Button>
    </fieldset>}
  </form>;
}
