"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { BellRing, ChefHat, Clock, Martini, Plus, ShoppingBag, Sparkles, Table2, Users, Wine } from "lucide-react";
import { Badge, HospitalityHeader, elapsed, money } from "@/components/hospitality/shared";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select } from "@/components/ui/Form";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
import { StatCard } from "@/components/ui/StatCard";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import { fmtTime } from "@/lib/date";
import {
  CHANNELS, hospitalityApi, minutesSince, useFloor, useHospitalityRefresh, useHospitalitySummary,
  type Channel, type FloorTable, type OrderSummary,
} from "@/lib/api/hospitality";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

const TILE: Record<FloorTable["status"], string> = {
  available: "border-border bg-card hover:border-[var(--primary)]/60",
  occupied: "border-[var(--primary)] bg-[var(--primary)]/[0.07]",
  cleaning: "border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-500/10",
  unavailable: "border-dashed border-border bg-surface opacity-70",
};
const STATUS_LABEL: Record<FloorTable["status"], string> = { available: "Free", occupied: "Occupied", cleaning: "Cleaning", unavailable: "Unavailable" };

/** The floor: every table and what is happening on it, plus tabs, takeaway and counter orders. Tap a table to seat guests or open its order. */
export default function FloorPage() {
  const floor = useFloor();
  const summary = useHospitalitySummary();
  const { hasPermission } = useAuth();
  const [area, setArea] = useState("");
  const [table, setTable] = useState<FloorTable | null>(null);
  const [newOrder, setNewOrder] = useState<Channel | null>(null);
  const router = useRouter();
  const data = floor.data;
  const tables = (data?.tables ?? []).filter((t) => !area || t.area_id === area);
  const others = (data?.orders ?? []).filter((o) => !o.table_id);
  const s = summary.data;

  const onTable = (t: FloorTable) => (t.order ? router.push(`/hospitality/orders/${t.order.id}`) : setTable(t));

  return (
    <>
      <HospitalityHeader title="Floor & orders" description="Tap a free table to seat guests, or an occupied one to add to its order. It refreshes by itself.">
        <Button variant="outline" onClick={() => setNewOrder("bar_tab")}><Martini aria-hidden />Bar tab</Button>
        <Button variant="outline" onClick={() => setNewOrder("counter")}><ShoppingBag aria-hidden />Counter</Button>
        <Button onClick={() => setNewOrder("takeaway")}><Plus aria-hidden />Takeaway</Button>
      </HospitalityHeader>

      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-5">
        <StatCard label="Open orders" value={s?.open_orders ?? 0} icon={Table2} loading={summary.isLoading} />
        <StatCard label="Tables in use" value={s ? `${s.tables_in_use} / ${s.tables}` : "0"} icon={Users} loading={summary.isLoading} />
        <StatCard label="Waiting in the kitchen" value={s?.kitchen_waiting ?? 0} icon={ChefHat} loading={summary.isLoading} href="/hospitality/kitchen" />
        <StatCard label="Waiting at the bar" value={s?.bar_waiting ?? 0} icon={Wine} loading={summary.isLoading} href="/hospitality/kitchen" />
        <StatCard label="Ready to serve" value={s?.ready_to_serve ?? 0} icon={BellRing} tone={s?.ready_to_serve ? "warning" : "default"} loading={summary.isLoading} />
      </div>

      <TableState loading={floor.isLoading} error={floor.error} onRetry={() => void floor.refetch()}
        empty={!floor.isLoading && !!data && data.tables.length === 0 && others.length === 0}
        title="No tables yet" hint="Add your dining areas and tables in Setup. Takeaway, counter orders and bar tabs work without tables."
        action={hasPermission("hospitality:approve") ? <Link href="/hospitality/setup"><Button size="sm"><Plus aria-hidden />Add tables</Button></Link> : undefined} />

      {data && (data.tables.length > 0 || others.length > 0) && (
        <div className="grid gap-5 xl:grid-cols-[1fr_320px]">
          <section aria-label="Tables" className="min-w-0 space-y-3">
            {data.areas.length > 1 && (
              <div role="group" aria-label="Dining area" className="flex flex-wrap gap-1.5">
                {[{ id: "", name: "All areas" }, ...data.areas.filter((a) => a.is_active)].map((a) => (
                  <button key={a.id} type="button" aria-pressed={area === a.id} onClick={() => setArea(a.id)}
                    className={cn("min-h-9 rounded-full border px-3.5 text-[13px] font-semibold transition-colors",
                      area === a.id ? "border-transparent bg-[var(--primary)] text-white" : "border-border text-muted hover:text-foreground")}>{a.name}</button>
                ))}
              </div>
            )}
            <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-6">
              {tables.map((t) => <li key={t.id}><TableTile table={t} onClick={() => onTable(t)} /></li>)}
            </ul>
            <p className="flex flex-wrap gap-3 text-[12px] text-muted">
              {(["available", "occupied", "cleaning", "unavailable"] as const).map((k) => (
                <span key={k} className="inline-flex items-center gap-1.5"><span className={cn("h-3 w-3 rounded border", TILE[k])} aria-hidden />{STATUS_LABEL[k]}</span>
              ))}
            </p>
          </section>
          <section aria-labelledby="others-heading" className="rounded-xl border border-border bg-card">
            <h2 id="others-heading" className="border-b border-border px-4 py-3 text-[14px] font-bold">Tabs, takeaway & counter <span className="text-muted">({others.length})</span></h2>
            {others.length === 0 ? <p className="px-4 py-6 text-center text-[13px] text-muted">None open.</p> : (
              <ul className="divide-y divide-border">{others.map((o) => <OtherOrder key={o.id} order={o} />)}</ul>
            )}
          </section>
        </div>
      )}

      {table && <TableDialog table={table} onClose={() => setTable(null)} />}
      {newOrder && <NewOrderDialog channel={newOrder} onClose={() => setNewOrder(null)} />}
    </>
  );
}

function TableTile({ table: t, onClick }: { table: FloorTable; onClick: () => void }) {
  const o = t.order;
  const ready = o?.counts.ready ?? 0;
  return (
    <button type="button" onClick={onClick}
      aria-label={`Table ${t.name}, ${STATUS_LABEL[t.status]}${o ? `, order ${o.number}, ${money(o.due)} due` : ""}${!o && t.reservation ? `, booked at ${fmtTime(t.reservation.starts_at)} for ${t.reservation.name}` : ""}`}
      className={cn("flex min-h-[112px] w-full flex-col rounded-xl border-2 p-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--primary)]/40", TILE[t.status])}>
      <span className="flex w-full items-start justify-between gap-2">
        <span className="text-lg font-extrabold tracking-tight">{t.name}</span>
        <span className="inline-flex items-center gap-1 text-[12px] text-muted"><Users size={12} aria-hidden />{o?.guests ?? t.seats}</span>
      </span>
      {o ? (
        <span className="mt-auto space-y-1">
          <span className="block text-[13px] font-bold">{money(o.due)}</span>
          <span className="flex items-center justify-between gap-2 text-[11.5px] text-muted">
            <span className="inline-flex items-center gap-1"><Clock size={11} aria-hidden />{elapsed(minutesSince(o.opened_at))}</span>
            {ready > 0 && <Badge tone="success">{ready} ready</Badge>}
          </span>
        </span>
      ) : (
        <span className="mt-auto space-y-1">
          {t.reservation && <span className="block truncate text-[11.5px] font-semibold text-amber-700">Booked {fmtTime(t.reservation.starts_at)} · {t.reservation.name}</span>}
          <span className="block text-[12px] font-semibold text-muted">{STATUS_LABEL[t.status]}</span>
        </span>
      )}
    </button>
  );
}

function OtherOrder({ order: o }: { order: OrderSummary }) {
  return (
    <li>
      <Link href={`/hospitality/orders/${o.id}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-surface">
        <span className="min-w-0">
          <span className="block truncate text-[13.5px] font-semibold">#{o.number} · {o.name || o.channel_label}</span>
          <span className="block text-[12px] text-muted">{o.channel_label} · {elapsed(minutesSince(o.opened_at))}{o.counts.ready ? ` · ${o.counts.ready} ready` : ""}</span>
        </span>
        <span className="text-[13px] font-bold">{money(o.due)}</span>
      </Link>
    </li>
  );
}

/** A free (or held) table: seat guests, or mark it cleaning / unavailable / ready. */
function TableDialog({ table, onClose }: { table: FloorTable; onClose: () => void }) {
  const router = useRouter();
  const refresh = useHospitalityRefresh();
  const [guests, setGuests] = useState(String(Math.min(2, table.seats)));
  const [tried, setTried] = useState(false);
  const open = useSubmit((n: number) => hospitalityApi.open({ channel: "dine_in", table_id: table.id, guests: n }), {
    onSuccess: (order) => { refresh(); router.push(`/hospitality/orders/${order.id}`); },
  });
  const hold = useSubmit((h: FloorTable["hold"]) => hospitalityApi.hold(table.id, h), {
    success: (t) => `Table ${t.name} is ${t.hold ?? "ready"}.`, onSuccess: () => { refresh(); onClose(); },
  });
  const n = Number(guests);
  const problem = !(Number.isInteger(n) && n >= 1 && n <= 500) ? "Enter how many guests (1 or more)." : null;
  const busy = open.busy || hold.busy;
  return (
    <Drawer open side="center" size="md" onClose={() => !busy && onClose()} title={`Table ${table.name}`}
      description={table.status === "available" ? `Seats ${table.seats}. Seat guests to start their order.` : `This table is marked ${STATUS_LABEL[table.status].toLowerCase()}.`}>
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!problem && table.status !== "unavailable") void open.submit(n); }}>
        <FormErrorSummary errors={tried && problem ? [problem] : []} error={open.error ?? hold.error} />
        {table.status !== "unavailable" && (
          <FieldErrors errors={open.fieldErrors}>
            <Field label="Guests" name="guests" required error={tried ? problem : null}>
              <div className="flex flex-wrap gap-1.5">
                {[1, 2, 3, 4, 5, 6, 8].map((k) => (
                  <button key={k} type="button" aria-pressed={guests === String(k)} onClick={() => setGuests(String(k))}
                    className={cn("h-11 w-11 rounded-lg border text-[15px] font-bold", guests === String(k) ? "border-transparent bg-[var(--primary)] text-white" : "border-border hover:border-[var(--primary)]/60")}>{k}</button>
                ))}
                <Input aria-label="Other number of guests" inputMode="numeric" className="h-11 w-20" value={guests} onChange={(e) => setGuests(e.target.value)} />
              </div>
            </Field>
          </FieldErrors>
        )}
        <div className="flex flex-wrap gap-2 border-t border-border pt-3">
          {table.hold ? <Button type="button" variant="outline" disabled={busy} onClick={() => void hold.submit(null)}><Sparkles aria-hidden />Mark ready</Button> : (
            <Button type="button" variant="outline" disabled={busy} onClick={() => void hold.submit("cleaning")}>Mark cleaning</Button>
          )}
          {table.hold !== "unavailable" && <Button type="button" variant="ghost" disabled={busy} onClick={() => void hold.submit("unavailable")}>Mark unavailable</Button>}
        </div>
        {table.status !== "unavailable" && <FormActions onCancel={onClose} busy={open.busy} submitLabel="Seat guests" />}
      </form>
    </Drawer>
  );
}

/** Takeaway, counter, delivery or a bar tab: an order without a table. */
function NewOrderDialog({ channel: initial, onClose }: { channel: Channel; onClose: () => void }) {
  const router = useRouter();
  const refresh = useHospitalityRefresh();
  const [channel, setChannel] = useState<Channel>(initial);
  const [name, setName] = useState("");
  const [tried, setTried] = useState(false);
  const open = useSubmit(() => hospitalityApi.open({ channel, name: name.trim() || null }), {
    onSuccess: (order) => { refresh(); router.push(`/hospitality/orders/${order.id}`); },
  });
  const problem = channel === "bar_tab" && !name.trim() ? "Whose tab is it? Enter a name." : null;
  return (
    <Drawer open side="center" size="md" onClose={() => !open.busy && onClose()} title="New order" description="Orders without a table. A bar tab stays open until the guest pays.">
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!problem) void open.submit(); }}>
        <FormErrorSummary errors={tried && problem ? [problem] : []} error={open.error} />
        <FieldErrors errors={open.fieldErrors}>
          <fieldset disabled={open.busy} className="grid gap-3">
            <Field label="Kind of order" name="channel">
              <Select value={channel} onChange={(e) => setChannel(e.target.value as Channel)}>
                {CHANNELS.filter((c) => c.value !== "dine_in").map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
              </Select>
            </Field>
            <Field label={channel === "bar_tab" ? "Name on the tab" : "Customer's name"} name="name" required={channel === "bar_tab"} error={tried ? problem : null}
              hint={channel === "bar_tab" ? undefined : "Optional: called out when the order is ready."}>
              <Input autoFocus maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={open.busy} submitLabel="Start order" />
      </form>
    </Drawer>
  );
}
