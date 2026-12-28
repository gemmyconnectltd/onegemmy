"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Ban, Banknote, CalendarDays, Clock, Coins, Receipt, RefreshCcw, Trash2, Users, Utensils, Wallet } from "lucide-react";
import { Badge, HospitalityHeader, money } from "@/components/hospitality/shared";
import { Field, Input, Select } from "@/components/ui/Form";
import { StatCard } from "@/components/ui/StatCard";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { fmtTime, toBusinessInput } from "@/lib/date";
import { addDays, dayRange, todayISO, useHospitalityDashboard, useHospitalityReport, type Report } from "@/lib/api/hospitality";
import { useAuth } from "@/lib/auth";

type Range = "today" | "yesterday" | "7" | "30" | "custom";

const daysAgo = (n: number) => addDays(todayISO(), -n);
const spanDays = (from: string, to: string) => Math.max(1, Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000) + 1);

/** Today at a glance (live orders, bookings, ingredients running low, open tills) and the restaurant's figures for any period. */
export default function HospitalityReportsPage() {
  const { hasPermission } = useAuth();
  const [range, setRange] = useState<Range>("today");
  const [from, setFrom] = useState(daysAgo(6));
  const [to, setTo] = useState(todayISO());
  const period = useMemo(() => {
    if (range === "today") return dayRange(todayISO());
    if (range === "yesterday") return dayRange(daysAgo(1));
    if (range === "custom") return dayRange(from, spanDays(from, to));
    const n = Number(range);
    return dayRange(daysAgo(n - 1), n);
  }, [range, from, to]);
  const customBad = range === "custom" && (!from || !to || to < from);
  const dash = useHospitalityDashboard(dayRange(todayISO()));
  const report = useHospitalityReport(period, range !== "today" && !customBad);
  const data: Report | undefined = range === "today" ? dash.data?.today : report.data;
  const loading = range === "today" ? dash.isLoading : report.isLoading;
  const error = range === "today" ? dash.error : report.error;
  if (!hasPermission("hospitality:approve")) {
    return <TableState empty title="For managers" hint="The restaurant's figures need the hospitality approve permission." />;
  }
  return (
    <>
      <HospitalityHeader title="Dashboard & reports" description="Sales, guests, the kitchen's pace, cancellations and waste. Figures come from paid bills.">
        <Select aria-label="Period" value={range} onChange={(e) => setRange(e.target.value as Range)} className="w-auto">
          <option value="today">Today</option><option value="yesterday">Yesterday</option><option value="7">Last 7 days</option>
          <option value="30">Last 30 days</option><option value="custom">Choose dates</option>
        </Select>
      </HospitalityHeader>
      {range === "custom" && (
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <Field label="From" name="from"><Input type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></Field>
          <Field label="To" name="to" error={customBad ? "The end can't be before the start." : null}><Input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} /></Field>
        </div>
      )}

      {range === "today" && dash.data && <Today data={dash.data} />}

      <TableState loading={loading} error={error} onRetry={() => void (range === "today" ? dash.refetch() : report.refetch())} empty={false} />
      {data && <Figures data={data} />}
    </>
  );
}

function Today({ data }: { data: NonNullable<ReturnType<typeof useHospitalityDashboard>["data"]> }) {
  const live = data.live;
  return (
    <div className="mb-6 space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatCard label="Open orders now" value={live.open_orders} icon={Receipt} href="/hospitality" />
        <StatCard label="Tables in use" value={`${live.tables_in_use} / ${live.tables}`} icon={Users} href="/hospitality" />
        <StatCard label="Waiting in kitchen & bar" value={live.kitchen_waiting + live.bar_waiting} icon={Utensils} href="/hospitality/kitchen" />
        <StatCard label="Bookings still to come" value={data.bookings.length} icon={CalendarDays} href="/hospitality/reservations" />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Next bookings">
          {data.bookings.length === 0 ? <Empty>No more bookings today.</Empty> : (
            <ul className="divide-y divide-border">{data.bookings.map((b) => (
              <li key={b.id} className="flex items-center justify-between gap-2 px-4 py-2 text-[13.5px]">
                <span className="min-w-0 truncate"><span className="font-semibold tabular-nums">{b.starts_at ? fmtTime(b.starts_at) : "Waiting"}</span> · {b.name} ({b.guests})</span>
                <span className="shrink-0 text-[12px] text-muted">{b.table ?? "Any table"}</span>
              </li>
            ))}</ul>
          )}
        </Panel>
        <Panel title="Ingredients running low" action={<Link className="text-[12.5px] font-semibold text-[var(--primary)] hover:underline" href="/procurement">Buy</Link>}>
          {data.low_stock.length === 0 ? <Empty>Every recipe ingredient is above its minimum.</Empty> : (
            <ul className="divide-y divide-border">{data.low_stock.map((p) => (
              <li key={p.id} className="flex items-center justify-between gap-2 px-4 py-2 text-[13.5px]">
                <span className="min-w-0 truncate font-medium">{p.name}</span>
                <span className="shrink-0 tabular-nums text-[12.5px]"><span className="font-semibold text-amber-700">{p.stock}</span><span className="text-muted"> / min {p.min_stock}</span></span>
              </li>
            ))}</ul>
          )}
        </Panel>
        <Panel title="Open tills">
          {data.tills === null ? <Empty>Tills are shown to people who manage cash.</Empty> : data.tills.length === 0 ? <Empty>No till is open. Open one in Cash & tills before taking cash.</Empty> : (
            <ul className="divide-y divide-border">{data.tills.map((t) => (
              <li key={t.id} className="flex items-center justify-between gap-2 px-4 py-2 text-[13.5px]">
                <span className="min-w-0 truncate font-medium">{t.cashier ?? "Till"}<span className="font-normal text-muted"> · since {fmtTime(t.opened_at)}</span></span>
                <span className="shrink-0 tabular-nums">{money(t.expected ?? 0)}</span>
              </li>
            ))}</ul>
          )}
        </Panel>
      </div>
    </div>
  );
}

function Figures({ data }: { data: Report }) {
  const hours = useMemo(() => {
    const by = new Map<number, number>();
    for (const h of data.by_hour) {
      const local = Number(toBusinessInput(`${h.hour}:00:00Z`).slice(11, 13));
      by.set(local, (by.get(local) ?? 0) + h.total);
    }
    return [...by.entries()].sort((a, b) => a[0] - b[0]);
  }, [data.by_hour]);
  const best = hours.reduce((m, [, v]) => Math.max(m, v), 0);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatCard label="Sales" value={money(data.sales)} icon={Banknote} hint={`${data.bills} bill${data.bills === 1 ? "" : "s"}`} />
        <StatCard label="Average bill" value={money(data.average_bill)} icon={Wallet} />
        <StatCard label="Guests (covers)" value={data.covers} icon={Users} hint={data.per_cover !== null ? `${money(data.per_cover)} a guest` : "Table orders only"} />
        <StatCard label="Time at the table" value={data.average_seated_minutes !== null ? `${data.average_seated_minutes} min` : "—"} icon={Clock}
          hint={data.turns_per_table_per_day !== null ? `${data.turns_per_table_per_day} turns a table a day` : undefined} />
        <StatCard label="Cancelled after sending" value={data.cancelled.count} icon={Ban} tone={data.cancelled.count ? "warning" : "default"} hint={money(data.cancelled.value)} />
        <StatCard label="Waste at cost" value={money(data.wastage.value)} icon={Trash2} tone={data.wastage.value ? "warning" : "default"} hint={`${data.wastage.count} record${data.wastage.count === 1 ? "" : "s"}`} href="/hospitality/recipes" />
        <StatCard label="Orders closed" value={data.orders} icon={RefreshCcw} />
        <StatCard label="Busiest hour" value={best ? `${String(hours.find(([, v]) => v === best)![0]).padStart(2, "0")}:00` : "—"} icon={Coins} hint={best ? money(best) : undefined} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Best sellers">
          {data.best_sellers.length === 0 ? <Empty>No paid items in this period.</Empty> : (
            <Table head={["Item", "Sold", "Sales"]} rows={data.best_sellers.map((b) => [b.name, String(b.quantity), money(b.revenue)])} />
          )}
        </Panel>
        <Panel title="Sales by waiter">
          {data.by_waiter.length === 0 ? <Empty>No paid bills in this period.</Empty> : <Table head={["Waiter", "Sales"]} rows={data.by_waiter.map((w) => [w.name, money(w.total)])} />}
        </Panel>
        <Panel title="Sales by type of order">
          {data.by_channel.length === 0 ? <Empty>No paid bills in this period.</Empty> : <Table head={["Type", "Sales"]} rows={data.by_channel.map((c) => [c.name, money(c.total)])} />}
        </Panel>
        <Panel title="Sales by hour">
          {hours.length === 0 ? <Empty>No paid bills in this period.</Empty> : <Table head={["Hour", "Sales"]} rows={hours.map(([h, v]) => [`${String(h).padStart(2, "0")}:00`, money(v)])} />}
        </Panel>
        <Panel title="Kitchen and bar pace">
          {data.prep_times.length === 0 ? <Empty>Nothing was marked ready in this period.</Empty> : (
            <TableWrap>
              <table>
                <thead><tr><th>Station</th><th className="text-right">Items</th><th className="text-right">Average to ready</th><th className="text-right">Late</th></tr></thead>
                <tbody>{data.prep_times.map((p) => (
                  <tr key={p.station}><td className="font-semibold">{p.station}</td><td className="text-right tabular-nums">{p.items}</td>
                    <td className="text-right tabular-nums">{p.average_minutes} min</td>
                    <td className="text-right">{p.late ? <Badge tone="warning">{p.late}</Badge> : <span className="text-muted">0</span>}</td></tr>
                ))}</tbody>
              </table>
            </TableWrap>
          )}
        </Panel>
        <Panel title="Why items were cancelled">
          {data.cancelled.reasons.length === 0 ? <Empty>Nothing was cancelled after it was sent.</Empty> : <Table head={["Reason", "Items"]} rows={data.cancelled.reasons.map((r) => [r.reason, String(r.count)])} />}
        </Panel>
      </div>
    </div>
  );
}

function Panel({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="overflow-hidden rounded-xl border border-border bg-card" aria-label={title}>
      <div className="flex items-center justify-between border-b border-border px-4 py-2.5"><h2 className="text-[14px] font-bold">{title}</h2>{action}</div>
      {children}
    </section>
  );
}

const Empty = ({ children }: { children: React.ReactNode }) => <p className="px-4 py-5 text-center text-[13px] text-muted">{children}</p>;

function Table({ head, rows }: { head: string[]; rows: string[][] }) {
  return (
    <TableWrap>
      <table>
        <thead><tr>{head.map((h, i) => <th key={h} className={i ? "text-right" : undefined}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={j ? "text-right tabular-nums" : "font-semibold"}>{c}</td>)}</tr>)}</tbody>
      </table>
    </TableWrap>
  );
}
