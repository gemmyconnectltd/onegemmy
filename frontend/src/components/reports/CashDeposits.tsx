"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "@/components/charts/lazy";
import { Bars, DetailsLink, Kpi } from "@/components/reports/parts";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { TableWrap } from "@/components/ui/Table";
import { useOperationsReport } from "@/lib/api/hooks";
import type { DepositStats } from "@/lib/api/reports";
import { useAppConfig } from "@/lib/appConfig";
import { chartPalette } from "@/lib/chartColors";
import { axisAmount } from "@/lib/overview";
import type { ReactNode } from "react";

type Money = (n: number) => string;

function Panel({ title, sub, children, className }: { title: string; sub?: string; children: ReactNode; className?: string }) {
  return (
    <section aria-label={title} className={`flex min-w-0 flex-col rounded-xl border border-border bg-card ${className ?? ""}`}>
      <header className="px-4 pt-4"><h3 className="pesaa-card-title text-foreground">{title}</h3>{sub && <p className="text-xs text-muted">{sub}</p>}</header>
      <div className="flex-1 px-4 pb-4 pt-3">{children}</div>
    </section>
  );
}
const Empty = ({ children }: { children: ReactNode }) => <p className="py-8 text-center text-sm text-muted">{children}</p>;
const compact = axisAmount;

/** Cash deposits for the Daily report's dates and branch (the same Deposit rule and total as its Deposit column): how much
 *  was banked, how often, by whom and into which account, and the cash taken at the till next to it. Hidden without access. */
export function CashDeposits({ from, to, branch, money }: { from: string; to: string; branch?: string; money: Money }) {
  const ops = useOperationsReport({ from, to, branch });
  if (ops.isLoading) return <Skeleton className="h-64" label="Loading cash deposits" />;
  if (ops.isError) return <LoadError title="Could not load cash deposits" error={ops.error} onRetry={() => void ops.refetch()} />;
  const d = ops.data?.deposits;
  return d ? <Deposits d={d} money={money} /> : null;
}

const day = (iso: string, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" }) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, opts);

/** Cash deposits in the period: how much was banked, how often, by whom and into which account, and whether all the cash
 *  customers paid at the till has been banked. Same rule and total as the daily report's Deposit column. */
function Deposits({ d, money }: { d: DepositStats; money: Money }) {
  const { theme } = useAppConfig();
  const c = chartPalette(theme === "dark");
  const short = d.not_banked > 0;
  return (
    <section aria-label="Cash deposits" className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-bold text-foreground">Cash deposits</h2>
        <DetailsLink href="/accounting/cash-bank" label="Cash & bank" />
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Cash deposited" value={money(d.total)} note="Into bank or mobile money" />
        <Kpi label="Number of deposits" value={d.count.toLocaleString()} note={d.last_date ? `Last on ${day(d.last_date)}` : "None in this period"} />
        <Kpi label="Average deposit" value={d.average !== null ? money(d.average) : "—"} note="Per deposit" />
        <Kpi label="Largest deposit" value={d.largest !== null ? money(d.largest) : "—"} note="Single deposit" />
        <Kpi label="Cash taken at the till" value={money(d.cash_received)} note="Customers who paid in cash" />
        <Kpi label={short ? "Cash not yet banked" : "Banked from earlier cash"} value={money(Math.abs(d.not_banked))}
          note={short ? "Taken at the till, not deposited in the period" : d.not_banked < 0 ? "More banked than taken in the period" : "All cash taken was banked"} />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Deposits by day" sub="Cash banked each day" className="lg:col-span-2">
          {!d.by_day.length ? <Empty>No cash was deposited in this period.</Empty> : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={d.by_day.map((p) => ({ ...p, label: day(p.date) }))}>
                  <CartesianGrid strokeDasharray="3 3" stroke={c.grid} vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} interval="preserveStartEnd" minTickGap={12} />
                  <YAxis tick={{ fontSize: 11, fill: c.tick }} axisLine={false} tickLine={false} width={48} tickFormatter={compact} />
                  <Tooltip contentStyle={c.tooltip} formatter={(v) => [money(Number(v)), "Deposited"]} />
                  <Bar dataKey="amount" fill={c.blue} radius={[4, 4, 0, 0]} maxBarSize={28} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Panel>
        <Panel title="Into which account" sub="Where the cash was put">
          <Bars money={money} empty="No cash was deposited in this period." rows={d.by_account.map((x) => ({ key: x.name, label: x.name, value: x.amount, sub: `${x.deposits} deposit${x.deposits === 1 ? "" : "s"}` }))} />
        </Panel>
      </div>
      <Panel title="Deposits by employee" sub="Who banked the cash, how much and how often">
        {!d.by_employee.length ? <Empty>No cash was deposited in this period.</Empty> : (
          <TableWrap>
            <table className="w-full min-w-[480px] text-left text-[13px]">
              <thead><tr className="border-b border-border text-[11px] uppercase tracking-wide text-muted">
                <th scope="col" className="py-2 pr-3 font-semibold">Employee</th>
                <th scope="col" className="px-3 py-2 text-right font-semibold">Deposits</th>
                <th scope="col" className="px-3 py-2 text-right font-semibold">Average</th>
                <th scope="col" className="px-3 py-2 text-right font-semibold">Last deposit</th>
                <th scope="col" className="py-2 pl-3 text-right font-semibold">Total banked</th>
              </tr></thead>
              <tbody className="divide-y divide-border">
                {d.by_employee.map((x) => (
                  <tr key={x.name}>
                    <td className="py-2.5 pr-3 font-medium text-foreground">{x.name}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{x.deposits.toLocaleString()}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{money(x.amount / x.deposits)}</td>
                    <td className="px-3 py-2.5 text-right text-muted">{day(x.last_date, { day: "numeric", month: "short", year: "numeric" })}</td>
                    <td className="py-2.5 pl-3 text-right font-semibold tabular-nums text-foreground">{money(x.amount)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot><tr className="border-t-2 border-border font-semibold">
                <th scope="row" className="py-2.5 pr-3 text-left">All employees</th>
                <td className="px-3 py-2.5 text-right tabular-nums">{d.count.toLocaleString()}</td>
                <td className="px-3 py-2.5 text-right tabular-nums">{d.average !== null ? money(d.average) : "—"}</td>
                <td className="px-3 py-2.5 text-right text-muted">{d.last_date ? day(d.last_date, { day: "numeric", month: "short", year: "numeric" }) : "—"}</td>
                <td className="py-2.5 pl-3 text-right tabular-nums">{money(d.total)}</td>
              </tr></tfoot>
            </table>
          </TableWrap>
        )}
      </Panel>
    </section>
  );
}
