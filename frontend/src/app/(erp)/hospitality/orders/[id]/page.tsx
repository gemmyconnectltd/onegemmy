"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, ArrowRightLeft, Ban, Check, Clock, CreditCard, Pencil, Search, Send, Trash2, Users } from "lucide-react";
import { CancelItemDialog, DetailsDialog, ItemDialog, MoveDialog, PaidDialog, PayDialog, type Pending } from "@/components/hospitality/OrderDialogs";
import { ItemBadge, elapsed, money } from "@/components/hospitality/shared";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Form";
import { FormErrorSummary } from "@/components/ui/FormKit";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import {
  hospitalityApi, minutesSince, useHospitalityOrder, useHospitalityRefresh, useMenu,
  type MenuItem, type OrderItem, type PayResult,
} from "@/lib/api/hospitality";
import { askConfirm } from "@/lib/feedback";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

/** One order: the menu on the left, the order on the right. New items wait here until "Send"; then the kitchen and bar see them. */
export default function OrderPage() {
  const { id } = useParams<{ id: string }>();
  const order = useHospitalityOrder(id);
  const menu = useMenu();
  const router = useRouter();
  const refresh = useHospitalityRefresh();
  const { hasPermission } = useAuth();
  const manager = hasPermission("hospitality:approve");
  const [pending, setPending] = useState<Pending[]>([]);
  const [picking, setPicking] = useState<MenuItem | null>(null);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [paying, setPaying] = useState(false);
  const [paid, setPaid] = useState<PayResult | null>(null);
  const [moving, setMoving] = useState(false);
  const [editing, setEditing] = useState(false);
  const [cancelling, setCancelling] = useState<OrderItem | "order" | null>(null);

  const o = order.data;
  const live = o?.status === "open";
  const items = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (menu.data?.items ?? []).filter((i) => (!category || i.category === category) && (!term || i.name.toLowerCase().includes(term)));
  }, [menu.data, search, category]);

  const send = useSubmit((sendNow: boolean) => hospitalityApi.addItems(id, pending.map((p) => ({ product_id: p.product_id, variant_id: p.variant_id ?? null, packaging_id: p.packaging_id ?? null, quantity: p.quantity, option_ids: p.option_ids, notes: p.notes ?? null })), sendNow), {
    success: (order) => {
      const n = pending.length === 1 ? "1 item" : `${pending.length} items`;
      return order.items.some((i) => i.status === "new") ? `${n} held, not sent yet.` : `${n} sent to the kitchen and bar.`;
    },
    onSuccess: () => { setPending([]); refresh(); },
  });
  const sendSaved = useSubmit(() => hospitalityApi.sendItems(id), { success: "Sent to the kitchen and bar.", onSuccess: () => refresh() });
  const serve = useSubmit((ids: string[]) => hospitalityApi.setStatus(ids, "served"), { onSuccess: () => refresh() });
  const remove = useSubmit((itemId: string) => hospitalityApi.cancelItem(itemId, null), { success: "Removed.", onSuccess: () => refresh() });

  const tap = (item: MenuItem) => {
    if (!item.available) return;
    const simple = !item.sizes.length && !item.variants.length && !item.modifier_group_ids.length && item.price != null;
    if (!simple) { setPicking(item); return; }
    setPending((p) => {
      const same = p.find((x) => x.product_id === item.id && !x.option_ids.length && !x.notes && !x.packaging_id && !x.variant_id);
      return same ? p.map((x) => (x === same ? { ...x, quantity: x.quantity + 1 } : x))
        : [...p, { key: crypto.randomUUID(), product_id: item.id, quantity: 1, option_ids: [], label: item.name, price: item.price ?? 0 }];
    });
  };

  if (order.isLoading || order.error || !o) {
    return <TableState loading={order.isLoading} error={order.error} onRetry={() => void order.refetch()} empty={false} title="" />;
  }

  const unsent = o.items.filter((i) => i.status === "new");
  const ready = o.items.filter((i) => i.status === "ready");
  const pendingTotal = pending.reduce((n, p) => n + p.price * p.quantity, 0);
  const where = o.table ? `Table ${o.table}` : o.name || o.channel_label;

  const leave = async () => {
    if (pending.length && !(await askConfirm({ title: "Leave without sending?", message: `${pending.length} new item(s) are not on the order yet and will be lost.`, confirmLabel: "Leave", danger: true }))) return;
    router.push("/hospitality");
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_400px]">
      {/* Menu */}
      <section aria-label="Menu" className="min-w-0 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="ghost" size="sm" onClick={() => void leave()}><ArrowLeft aria-hidden />Floor</Button>
          <div className="relative min-w-[200px] flex-1">
            <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
            <Input aria-label="Search the menu" placeholder="Search the menu" className="pl-8" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
        </div>
        {(menu.data?.categories.length ?? 0) > 1 && (
          <div role="group" aria-label="Category" className="flex gap-1.5 overflow-x-auto pb-1">
            {["", ...(menu.data?.categories ?? [])].map((c) => (
              <button key={c || "all"} type="button" aria-pressed={category === c} onClick={() => setCategory(c)}
                className={cn("min-h-9 shrink-0 rounded-full border px-3.5 text-[13px] font-semibold transition-colors",
                  category === c ? "border-transparent bg-[var(--primary)] text-white" : "border-border text-muted hover:text-foreground")}>{c || "Everything"}</button>
            ))}
          </div>
        )}
        <TableState loading={menu.isLoading} error={menu.error} onRetry={() => void menu.refetch()} empty={!menu.isLoading && items.length === 0}
          title={search ? "Nothing matches" : "No menu items yet"} hint={search ? "Try another word." : "Add the dishes and drinks you sell in Products; they appear here."} />
        <ul className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 xl:grid-cols-4">
          {items.map((i) => (
            <li key={i.id}>
              <button type="button" disabled={!live || !i.available} onClick={() => tap(i)}
                className="flex min-h-[92px] w-full flex-col rounded-xl border border-border bg-card p-3 text-left transition-colors hover:border-[var(--primary)]/60 disabled:cursor-not-allowed disabled:opacity-50">
                <span className="line-clamp-2 text-[13.5px] font-semibold">{i.name}</span>
                <span className="mt-auto flex items-end justify-between gap-2 pt-2">
                  <span className="text-[13px] font-bold">{i.price != null ? money(i.price) : i.sizes[0] ? `from ${money(i.sizes[0].price)}` : "—"}</span>
                  <span className="text-[11px] text-muted">{!i.available ? "Sold out" : i.station ?? ""}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      {/* Order */}
      <aside aria-label={`Order ${o.number}`} className="flex max-h-[calc(100vh-140px)] flex-col rounded-xl border border-border bg-card lg:sticky lg:top-4">
        <header className="border-b border-border px-4 py-3">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h1 className="text-[17px] font-extrabold tracking-tight">{where} <span className="text-muted">#{o.number}</span></h1>
              <p className="flex flex-wrap gap-x-3 text-[12px] text-muted">
                <span>{o.channel_label}</span>
                {o.guests && <span className="inline-flex items-center gap-1"><Users size={11} aria-hidden />{o.guests}</span>}
                <span className="inline-flex items-center gap-1"><Clock size={11} aria-hidden />{elapsed(minutesSince(o.opened_at))}</span>
                {o.waiter && <span>{o.waiter}</span>}
              </p>
            </div>
            {live && <div className="flex gap-1">
              <Button variant="ghost" size="sm" aria-label="Edit guests and notes" onClick={() => setEditing(true)}><Pencil aria-hidden /></Button>
              <Button variant="ghost" size="sm" aria-label="Move or merge" onClick={() => setMoving(true)}><ArrowRightLeft aria-hidden /></Button>
            </div>}
          </div>
          {!live && <p className="mt-2 rounded-lg bg-surface px-3 py-2 text-[12.5px]">This order is {o.status}.</p>}
        </header>

        <div className="flex-1 space-y-3 overflow-y-auto px-4 py-3">
          <FormErrorSummary error={send.error ?? sendSaved.error ?? serve.error ?? remove.error} />
          {pending.length > 0 && (
            <section aria-label="New, not sent yet" className="rounded-lg border border-dashed border-[var(--primary)]/50 p-2">
              <h2 className="px-1 pb-1 text-[12px] font-bold text-[var(--primary)]">New, not sent yet</h2>
              <ul className="space-y-1">
                {pending.map((p) => (
                  <li key={p.key} className="flex items-center gap-2 rounded-md px-1 py-1">
                    <span className="flex items-center gap-1">
                      <button type="button" aria-label={`One less ${p.label}`} className="h-8 w-8 rounded-md border border-border text-[15px] font-bold"
                        onClick={() => setPending((all) => all.flatMap((x) => (x.key !== p.key ? [x] : x.quantity > 1 ? [{ ...x, quantity: x.quantity - 1 }] : [])))}>−</button>
                      <span className="w-6 text-center text-[13px] font-bold">{p.quantity}</span>
                      <button type="button" aria-label={`One more ${p.label}`} className="h-8 w-8 rounded-md border border-border text-[15px] font-bold"
                        onClick={() => setPending((all) => all.map((x) => (x.key === p.key ? { ...x, quantity: x.quantity + 1 } : x)))}>+</button>
                    </span>
                    <span className="min-w-0 flex-1"><span className="block truncate text-[13px]">{p.label}</span>{p.notes && <span className="block truncate text-[11.5px] text-muted">{p.notes}</span>}</span>
                    <span className="text-[13px] font-semibold">{money(p.price * p.quantity)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {o.items.length === 0 && pending.length === 0 && <p className="py-8 text-center text-[13px] text-muted">Tap dishes and drinks to add them.</p>}
          <ul className="divide-y divide-border">
            {o.items.map((i) => <OrderLine key={i.id} item={i} live={live} manager={manager} busy={serve.busy}
              onServe={() => void serve.submit([i.id])} onCancel={() => setCancelling(i)} onRemove={() => void remove.submit(i.id)} />)}
          </ul>
        </div>

        <footer className="space-y-2 border-t border-border px-4 py-3">
          <div className="flex items-baseline justify-between">
            <span className="text-[13px] text-muted">{o.paid > 0 ? `Paid ${money(o.paid)} · to pay` : "To pay"}</span>
            <span className="text-lg sm:text-xl font-extrabold tracking-tight">{money(o.due + pendingTotal)}</span>
          </div>
          {live && pending.length > 0 && (
            <div className="grid grid-cols-[1fr_auto] gap-2">
              <Button disabled={send.busy} onClick={() => void send.submit(true)}><Send aria-hidden />{send.busy ? "Sending…" : `Send ${pending.reduce((n, p) => n + p.quantity, 0)} to kitchen & bar`}</Button>
              <Button variant="outline" disabled={send.busy} onClick={() => void send.submit(false)} title="Add to the order without sending (e.g. a course for later)">Hold</Button>
            </div>
          )}
          {live && pending.length === 0 && (
            <div className="grid grid-cols-2 gap-2">
              {unsent.length > 0 ? <Button variant="outline" disabled={sendSaved.busy} onClick={() => void sendSaved.submit()}><Send aria-hidden />Send {unsent.length} held</Button>
                : ready.length > 0 ? <Button variant="outline" disabled={serve.busy} onClick={() => void serve.submit(ready.map((r) => r.id))}><Check aria-hidden />Serve {ready.length} ready</Button>
                : <Button variant="outline" disabled={!manager && o.items.some((i) => i.status !== "new" && i.status !== "cancelled")} onClick={() => setCancelling("order")}><Ban aria-hidden />Cancel order</Button>}
              <Button disabled={o.due <= 0} onClick={() => setPaying(true)}><CreditCard aria-hidden />Pay</Button>
            </div>
          )}
          {!live && <Link href="/hospitality"><Button variant="outline" className="w-full"><ArrowLeft aria-hidden />Back to the floor</Button></Link>}
        </footer>
      </aside>

      {picking && menu.data && <ItemDialog item={picking} groups={menu.data.modifier_groups} onAdd={(line) => setPending((p) => [...p, line])} onClose={() => setPicking(null)} />}
      {paying && <PayDialog order={o} onClose={() => setPaying(false)} onPaid={(r) => { setPaying(false); setPaid(r); }} />}
      {paid && <PaidDialog result={paid} onClose={() => { const closed = paid.order.status === "closed"; setPaid(null); if (closed) router.push("/hospitality"); }} />}
      {moving && <MoveDialog order={o} onClose={() => setMoving(false)} />}
      {editing && <DetailsDialog order={o} onClose={() => setEditing(false)} />}
      <ReasonDialog open={cancelling === "order"} danger confirmLabel="Cancel order" title={`Cancel order #${o.number}?`}
        message="The kitchen or bar already has some of it. Nothing is charged; the reason is kept in the audit log. Record anything already made as waste in Recipes & waste."
        onClose={() => setCancelling(null)}
        onConfirm={async (reason) => { await hospitalityApi.cancel(o.id, reason); refresh(); router.push("/hospitality"); }} />
      {cancelling && cancelling !== "order" && <CancelItemDialog item={cancelling} onClose={() => setCancelling(null)} />}
    </div>
  );
}

function OrderLine({ item: i, live, manager, busy, onServe, onCancel, onRemove }: {
  item: OrderItem; live: boolean; manager: boolean; busy: boolean; onServe: () => void; onCancel: () => void; onRemove: () => void;
}) {
  const cancelled = i.status === "cancelled";
  const paidAll = i.paid_quantity >= i.quantity && !cancelled;
  return (
    <li className={cn("flex items-start gap-2 py-2", cancelled && "opacity-50")}>
      <span className="w-7 pt-0.5 text-[13px] font-bold">{i.quantity}×</span>
      <span className="min-w-0 flex-1">
        <span className={cn("block text-[13.5px] font-semibold", cancelled && "line-through")}>{i.name}{i.size_name ? ` · ${i.size_name}` : ""}</span>
        {i.modifiers.length > 0 && <span className="block text-[12px] text-muted">{i.modifiers.map((m) => m.name).join(", ")}</span>}
        {i.notes && <span className="block text-[12px] italic text-muted">“{i.notes}”</span>}
        <span className="mt-1 flex flex-wrap items-center gap-1.5">
          <ItemBadge status={i.status} />
          {i.paid_quantity > 0 && <span className="text-[11.5px] text-muted">{paidAll ? "Paid" : `${i.paid_quantity} paid`}</span>}
          {cancelled && i.cancel_reason && <span className="text-[11.5px] text-muted">{i.cancel_reason}</span>}
        </span>
      </span>
      <span className="flex flex-col items-end gap-1">
        <span className="text-[13px] font-semibold">{money(i.line_total)}</span>
        {live && !cancelled && i.paid_quantity === 0 && (
          <span className="flex gap-1">
            {i.status === "ready" && <Button size="sm" variant="outline" disabled={busy} onClick={onServe}><Check aria-hidden />Served</Button>}
            {i.status === "new" ? <Button size="sm" variant="ghost" aria-label={`Remove ${i.name}`} onClick={onRemove}><Trash2 aria-hidden /></Button>
              : manager && <Button size="sm" variant="ghost" aria-label={`Cancel ${i.name}`} onClick={onCancel}><Ban aria-hidden /></Button>}
          </span>
        )}
      </span>
    </li>
  );
}

