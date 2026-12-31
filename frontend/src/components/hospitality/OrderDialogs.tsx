"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Banknote, CreditCard, Landmark, Minus, Plus, Smartphone } from "lucide-react";
import { money } from "@/components/hospitality/shared";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
import {
  WASTE_REASONS, hospitalityApi, newKey, useFloor, useHospitalityRefresh,
  type ItemInput, type MenuItem, type ModifierGroup, type Order, type OrderItem, type PaymentMethod, type PayResult, type WasteReason,
} from "@/lib/api/hospitality";
import { toast } from "@/lib/feedback";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

/** A line waiting on the order screen before it is sent. `label` and `price` are what the screen shows; the server prices it again. */
export type Pending = ItemInput & { key: string; label: string; price: number };

function Choice({ on, onClick, children, disabled }: { on: boolean; onClick: () => void; children: React.ReactNode; disabled?: boolean }) {
  return <button type="button" aria-pressed={on} disabled={disabled} onClick={onClick}
    className={cn("min-h-11 rounded-lg border px-3 text-left text-[13.5px] font-semibold transition-colors disabled:opacity-40",
      on ? "border-transparent bg-[var(--primary)] text-white" : "border-border hover:border-[var(--primary)]/60")}>{children}</button>;
}

/** Size, option and choices for one menu item, then how many. */
export function ItemDialog({ item, groups, onAdd, onClose }: {
  item: MenuItem; groups: ModifierGroup[]; onAdd: (line: Pending) => void; onClose: () => void;
}) {
  const mine = groups.filter((g) => item.modifier_group_ids.includes(g.id));
  const [size, setSize] = useState(item.sizes.length && item.price == null ? item.sizes[0].id : "");
  const [variant, setVariant] = useState(item.variants[0]?.id ?? "");
  const [picked, setPicked] = useState<string[]>([]);
  const [qty, setQty] = useState(1);
  const [notes, setNotes] = useState("");
  const [tried, setTried] = useState(false);
  const toggle = (g: ModifierGroup, id: string) => setPicked((now) => {
    if (now.includes(id)) return now.filter((x) => x !== id);
    const inGroup = g.options.map((o) => o.id);
    const kept = g.max_choices === 1 ? now.filter((x) => !inGroup.includes(x)) : now;
    return kept.filter((x) => inGroup.includes(x)).length >= g.max_choices ? now : [...kept, id];
  });
  const sizeRow = item.sizes.find((s) => s.id === size);
  const variantRow = item.variants.find((v) => v.id === variant);
  const base = sizeRow ? sizeRow.price : variantRow ? variantRow.price : item.price;
  const extras = mine.flatMap((g) => g.options).filter((o) => picked.includes(o.id)).reduce((n, o) => n + o.price, 0);
  const problems = mine.map((g) => {
    const n = g.options.filter((o) => picked.includes(o.id)).length;
    return n < g.min_choices ? `Choose ${g.min_choices === 1 ? "one" : g.min_choices} for ${g.name.toLowerCase()}.` : null;
  }).filter((p): p is string => !!p);
  if (base == null) problems.push("This item has no price yet. Set its price in Products.");
  const add = () => {
    setTried(true);
    if (problems.length) return;
    const names = mine.flatMap((g) => g.options).filter((o) => picked.includes(o.id)).map((o) => o.name);
    const label = [item.name, sizeRow?.name ?? variantRow?.name].filter(Boolean).join(" · ") + (names.length ? ` (${names.join(", ")})` : "");
    onAdd({ key: newKey(), product_id: item.id, packaging_id: sizeRow ? sizeRow.id : null, variant_id: variantRow ? variantRow.id : null,
      quantity: qty, option_ids: picked, notes: notes.trim() || null, label, price: (base ?? 0) + extras });
    onClose();
  };
  return (
    <Drawer open side="center" size="lg" onClose={onClose} title={item.name} description={item.description ?? item.category ?? undefined}
      footer={<div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" aria-label="One less" disabled={qty <= 1} onClick={() => setQty(qty - 1)}><Minus aria-hidden /></Button>
          <span className="w-8 text-center text-lg font-extrabold" aria-live="polite">{qty}</span>
          <Button variant="outline" size="sm" aria-label="One more" onClick={() => setQty(qty + 1)}><Plus aria-hidden /></Button>
        </div>
        <Button onClick={add}>Add {qty} · {money(((base ?? 0) + extras) * qty)}</Button>
      </div>}>
      <div className="space-y-5 p-4 sm:p-5">
        <FormErrorSummary errors={tried ? problems : []} />
        {item.sizes.length > 0 && (
          <fieldset><legend className="mb-2 text-[13px] font-bold">Size</legend>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {item.price != null && <Choice on={!size} onClick={() => setSize("")}>Standard<span className="block text-[12px] font-normal opacity-80">{money(item.price)}</span></Choice>}
              {item.sizes.map((s) => <Choice key={s.id} on={size === s.id} onClick={() => setSize(s.id)}>{s.name}<span className="block text-[12px] font-normal opacity-80">{money(s.price)}</span></Choice>)}
            </div>
          </fieldset>
        )}
        {item.variants.length > 0 && (
          <fieldset><legend className="mb-2 text-[13px] font-bold">Option</legend>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {item.variants.map((v) => <Choice key={v.id} on={variant === v.id} onClick={() => setVariant(v.id)}>{v.name}<span className="block text-[12px] font-normal opacity-80">{money(v.price)}</span></Choice>)}
            </div>
          </fieldset>
        )}
        {mine.map((g) => (
          <fieldset key={g.id}>
            <legend className="mb-2 text-[13px] font-bold">{g.name}
              <span className="ml-2 font-normal text-muted">{g.min_choices ? "Required" : "Optional"}{g.max_choices > 1 ? `, up to ${g.max_choices}` : ""}</span></legend>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {g.options.filter((o) => o.is_active).map((o) => <Choice key={o.id} on={picked.includes(o.id)} onClick={() => toggle(g, o.id)}>
                {o.name}{o.price > 0 && <span className="block text-[12px] font-normal opacity-80">+ {money(o.price)}</span>}</Choice>)}
            </div>
          </fieldset>
        ))}
        <Field label="Note for the kitchen or bar" name="notes" hint="For example: no ice, sauce on the side.">
          <Input maxLength={300} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
      </div>
    </Drawer>
  );
}

const METHODS: { value: PaymentMethod; label: string; icon: typeof Banknote }[] = [
  { value: "cash", label: "Cash", icon: Banknote }, { value: "mobile", label: "Mobile money", icon: Smartphone },
  { value: "card", label: "Card", icon: CreditCard }, { value: "bank", label: "Bank", icon: Landmark },
];

/** Pay all or part of the bill. Untick or lower items to split it: each payment becomes its own sale and receipt. */
export function PayDialog({ order, onClose, onPaid }: { order: Order; onClose: () => void; onPaid: (r: PayResult) => void }) {
  const refresh = useHospitalityRefresh();
  const open = order.items.filter((i) => i.status !== "cancelled" && i.quantity - i.paid_quantity > 0);
  const [qty, setQty] = useState<Record<string, number>>(() => Object.fromEntries(open.map((i) => [i.id, i.quantity - i.paid_quantity])));
  const [method, setMethod] = useState<PaymentMethod>("cash");
  const [given, setGiven] = useState("");
  const [reference, setReference] = useState("");
  const [key] = useState(newKey);
  const [tried, setTried] = useState(false);
  const unit = (id: string) => { const i = open.find((x) => x.id === id)!; return i.line_total / i.quantity; };
  const total = useMemo(() => Math.round(open.reduce((n, i) => n + unit(i.id) * (qty[i.id] ?? 0), 0) * 100) / 100,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [qty]);
  const everything = open.every((i) => (qty[i.id] ?? 0) === i.quantity - i.paid_quantity);
  const cash = method === "cash" && given.trim() ? Number(given) : null;
  const pay = useSubmit(() => hospitalityApi.pay(order.id, {
    request_key: key, lines: everything ? null : open.filter((i) => (qty[i.id] ?? 0) > 0).map((i) => ({ item_id: i.id, quantity: qty[i.id] })),
    // amount_paid left out: the sale is paid in full at the server's own total (tax included).
    payment_method: method, amount_paid: null, amount_tendered: cash, payment_reference: reference.trim() || null,
  }), { onSuccess: (r) => { refresh(true); onPaid(r); } });
  const problems = [
    total <= 0 ? "Choose at least one item to pay." : null,
    cash != null && !(cash >= total) ? "The cash given is less than the amount to pay." : null,
  ].filter((p): p is string => !!p);
  const set = (id: string, n: number, max: number) => setQty((q) => ({ ...q, [id]: Math.max(0, Math.min(max, n)) }));
  return (
    <Drawer open side="center" size="wide" onClose={() => !pay.busy && onClose()} title={`Pay order #${order.number}`}
      description="Everything is selected. To split the bill, lower or untick what this guest is not paying for; the rest stays on the order."
      footer={<div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[13px] text-muted">{everything ? (order.paid > 0 ? "Everything left" : "The whole bill") : "Part of the bill"}: <span className="text-lg font-extrabold tracking-tight text-foreground">{money(total)}</span>
          {cash != null && cash >= total && <span className="ml-3">Change {money(cash - total)}</span>}</p>
        <div className="flex gap-2">
          <Button variant="ghost" disabled={pay.busy} onClick={onClose}>Cancel</Button>
          <Button disabled={pay.busy} onClick={() => { setTried(true); if (!problems.length) void pay.submit(); }}>{pay.busy ? "Paying…" : `Take ${money(total)}`}</Button>
        </div>
      </div>}>
      <div className="grid gap-5 p-4 sm:p-5 lg:grid-cols-[1fr_300px]">
        <div className="space-y-3">
          <FormErrorSummary errors={tried ? problems : []} error={pay.error} />
          <ul className="divide-y divide-border rounded-xl border border-border">
            {open.map((i) => {
              const left = i.quantity - i.paid_quantity;
              const n = qty[i.id] ?? 0;
              return <li key={i.id} className={cn("flex items-center gap-3 px-3 py-2.5", !n && "opacity-55")}>
                <input type="checkbox" className="h-4 w-4 accent-[var(--primary)]" aria-label={`Pay ${i.name}`} checked={n > 0} onChange={(e) => set(i.id, e.target.checked ? left : 0, left)} />
                <span className="min-w-0 flex-1"><span className="block truncate text-[13.5px] font-semibold">{i.name}{i.size_name ? ` · ${i.size_name}` : ""}</span>
                  {i.modifiers.length > 0 && <span className="block truncate text-[12px] text-muted">{i.modifiers.map((m) => m.name).join(", ")}</span>}</span>
                {left > 1 && <span className="flex items-center gap-1">
                  <Button variant="outline" size="sm" aria-label={`One less ${i.name}`} disabled={n <= 0} onClick={() => set(i.id, n - 1, left)}><Minus aria-hidden /></Button>
                  <span className="w-12 text-center text-[13px] font-bold">{n} / {left}</span>
                  <Button variant="outline" size="sm" aria-label={`One more ${i.name}`} disabled={n >= left} onClick={() => set(i.id, n + 1, left)}><Plus aria-hidden /></Button>
                </span>}
                <span className="w-24 text-right text-[13px] font-semibold">{money(unit(i.id) * n)}</span>
              </li>;
            })}
          </ul>
        </div>
        <FieldErrors errors={pay.fieldErrors}>
          <div className="space-y-3">
            <div role="group" aria-label="Payment method" className="grid grid-cols-2 gap-2">
              {METHODS.map((m) => <Choice key={m.value} on={method === m.value} onClick={() => setMethod(m.value)}>
                <m.icon size={16} className="mb-1" aria-hidden />{m.label}</Choice>)}
            </div>
            {method === "cash" ? (
              <Field label="Cash given" name="amount_tendered" hint="Optional: shows the change.">
                <Input inputMode="decimal" value={given} onChange={(e) => setGiven(e.target.value)} />
              </Field>
            ) : (
              <Field label="Transaction reference" name="payment_reference" hint="Optional.">
                <Input maxLength={100} value={reference} onChange={(e) => setReference(e.target.value)} />
              </Field>
            )}
          </div>
        </FieldErrors>
      </div>
    </Drawer>
  );
}

/** Paid: the sale it became, and what is left on the order. */
export function PaidDialog({ result, onClose }: { result: PayResult; onClose: () => void }) {
  return (
    <Drawer open side="center" size="md" onClose={onClose} title="Paid" description={result.order.status === "closed" ? "The order is closed and the table is free." : `${money(result.order.due)} is still to pay on this order.`}>
      <div className="space-y-4 p-4 sm:p-5">
        <p className="text-sm">Recorded as sale <span className="font-mono font-semibold">{result.sale_number}</span>.{result.sale_status && result.sale_status !== "Completed" ? " It is waiting for a manager's approval in Sales." : ""}</p>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Link href={`/sales/${result.sales_order_id}`}><Button variant="outline">Open the sale and receipt</Button></Link>
          <Button onClick={onClose}>{result.order.status === "closed" ? "Back to the floor" : "Done"}</Button>
        </div>
      </div>
    </Drawer>
  );
}

/** Move the order to another free table, or merge it into another open order. */
export function MoveDialog({ order, onClose }: { order: Order; onClose: () => void }) {
  const floor = useFloor();
  const refresh = useHospitalityRefresh();
  const [mode, setMode] = useState<"move" | "merge">("move");
  const [target, setTarget] = useState("");
  const act = useSubmit(() => (mode === "move" ? hospitalityApi.move(order.id, target) : hospitalityApi.merge(order.id, target)), {
    success: (o) => (mode === "move" ? `Moved to table ${o.table}.` : `Merged into order #${o.number}.`),
    onSuccess: () => { refresh(); onClose(); },
  });
  const free = (floor.data?.tables ?? []).filter((t) => t.status === "available" && t.branch_id === order.branch_id);
  const others = [...(floor.data?.tables ?? []).filter((t) => t.order && t.order.id !== order.id).map((t) => ({ id: t.order!.id, label: `Table ${t.name} · #${t.order!.number}` })),
    ...(floor.data?.orders ?? []).filter((o) => !o.table_id && o.id !== order.id).map((o) => ({ id: o.id, label: `#${o.number} · ${o.name || o.channel_label}` }))];
  const options = mode === "move" ? free.map((t) => ({ id: t.id, label: `Table ${t.name} (${t.seats} seats)` })) : others;
  return (
    <Drawer open side="center" size="lg" onClose={() => !act.busy && onClose()} title={`Move or merge order #${order.number}`}
      description="Move the guests to another table, or put this order together with another one (the other order keeps everything).">
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); if (target) void act.submit(); }}>
        <FormErrorSummary error={act.error} />
        <div role="group" aria-label="Move or merge" className="inline-flex rounded-lg border border-border p-0.5">
          {(["move", "merge"] as const).map((m) => <button key={m} type="button" aria-pressed={mode === m} onClick={() => { setMode(m); setTarget(""); }}
            className={cn("min-h-9 rounded-md px-4 text-[13px] font-semibold", mode === m ? "bg-[var(--primary)] text-white" : "text-muted")}>{m === "move" ? "Move to a table" : "Merge with an order"}</button>)}
        </div>
        {options.length === 0 ? <p className="text-sm text-muted">{mode === "move" ? "No table is free right now." : "There is no other open order."}</p> : (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {options.map((o) => <Choice key={o.id} on={target === o.id} onClick={() => setTarget(o.id)}>{o.label}</Choice>)}
          </div>
        )}
        <FormActions onCancel={onClose} busy={act.busy} disabled={!target} submitLabel={mode === "move" ? "Move" : "Merge"} />
      </form>
    </Drawer>
  );
}

/** Guests, waiter note and the order's name. */
export function DetailsDialog({ order, onClose }: { order: Order; onClose: () => void }) {
  const refresh = useHospitalityRefresh();
  const [guests, setGuests] = useState(order.guests ? String(order.guests) : "");
  const [name, setName] = useState(order.name ?? "");
  const [notes, setNotes] = useState(order.notes ?? "");
  const [tried, setTried] = useState(false);
  const save = useSubmit(() => hospitalityApi.updateOrder(order.id, { guests: guests.trim() ? Number(guests) : null, name: name.trim() || null, notes: notes.trim() || null }), {
    success: "Order saved.", onSuccess: () => { refresh(); onClose(); },
  });
  const n = Number(guests);
  const problem = guests.trim() && !(Number.isInteger(n) && n >= 1) ? "Enter a whole number of guests." : null;
  return (
    <Drawer open side="center" size="md" onClose={() => !save.busy && onClose()} title={`Order #${order.number}`}>
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!problem) void save.submit(); }}>
        <FormErrorSummary errors={tried && problem ? [problem] : []} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3">
            <Field label="Guests" name="guests" error={tried ? problem : null}><Input inputMode="numeric" value={guests} onChange={(e) => setGuests(e.target.value)} /></Field>
            <Field label="Name" name="name" hint="A tab's name, or the customer to call."><Input maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label="Notes" name="notes"><Textarea rows={3} maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel="Save" />
      </form>
    </Drawer>
  );
}


/** Cancel an item the kitchen or bar already has (a manager): why, and whether it was already made (then it is recorded as waste). */
export function CancelItemDialog({ item, onClose }: { item: OrderItem; onClose: () => void }) {
  const refresh = useHospitalityRefresh();
  const made = item.status === "preparing" || item.status === "ready" || item.status === "served";
  const [reason, setReason] = useState("");
  const [waste, setWaste] = useState<WasteReason | "">(made ? "preparation_waste" : "");
  const [tried, setTried] = useState(false);
  const save = useSubmit(() => hospitalityApi.cancelItem(item.id, reason.trim(), waste || null), {
    success: (o) => (o.waste?.recorded ? `${item.name} cancelled and recorded as waste.` : `${item.name} cancelled.`),
    onSuccess: (o) => {
      if (o.waste && !o.waste.recorded) toast(`Cancelled, but the waste wasn't recorded: ${o.waste.error ?? "try again in Recipes & waste"}.`, "warning", 8000);
      refresh(); onClose();
    },
  });
  const problem = reason.trim().length < 3 ? "Say why it is cancelled (at least 3 characters)." : null;
  return (
    <Drawer open side="center" size="md" onClose={() => !save.busy && onClose()} title={`Cancel ${item.quantity}× ${item.name}?`}
      description="The kitchen or bar already has it. Nothing is charged for it; the reason is kept in the audit log.">
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!problem) void save.submit(); }}>
        <FormErrorSummary errors={tried && problem ? [problem] : []} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="space-y-3">
            <Field label="Why" name="reason" required error={tried ? problem : null}>
              <Input autoFocus maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. guest changed their mind" />
            </Field>
            <Field label="Was it already made?" name="waste_reason" hint="If it was, its stock (or its recipe's ingredients) is taken out as waste.">
              <Select value={waste} onChange={(e) => setWaste(e.target.value as WasteReason | "")}>
                <option value="">No, nothing was used</option>
                {WASTE_REASONS.map((r) => <option key={r.value} value={r.value}>Yes: {r.label.toLowerCase()}</option>)}
              </Select>
            </Field>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel="Cancel item" />
      </form>
    </Drawer>
  );
}
