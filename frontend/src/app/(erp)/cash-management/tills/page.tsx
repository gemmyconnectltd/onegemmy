"use client";

import { CashPageHeader } from "@/components/cash/PageHeader";
import { Suspense, useState } from "react";
import { AlertTriangle, ArrowRightLeft, ClipboardCheck, Lock, Plus, ScanLine, Wallet } from "lucide-react";
import { AckBadge, AcknowledgeDrawer, OpenTillDrawer, TillBadge } from "@/components/cash/TillDrawers";
import { Amount, CardList, Empty, FilterBar, PeriodField, RecordCard, Segments, dateTime, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { Button } from "@/components/ui/Button";
import { Field, Select } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { Pagination } from "@/components/ui/Pagination";
import { StatCard } from "@/components/ui/StatCard";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { useCashOptions, useTillOverview, useTills, type CashMove, type TillFilters } from "@/lib/api/cashControl";
import { periodRange, type PeriodValue } from "@/lib/period";
import { cn } from "@/lib/utils";

export default function TillManagementPage() {
  return <Suspense fallback={null}><Tills /></Suspense>;
}

/** Cashier sessions: who holds which till, how much cash it should hold, closings and the cash changing hands. */
function Tills() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const options = useCashOptions();
  const overview = useTillOverview();
  const [opening, setOpening] = useState(false);
  const [ack, setAck] = useState<CashMove | null>(null);
  const [view, setView] = useState<"open" | "closed" | "">("open");
  const [period, setPeriod] = useState<PeriodValue>({ key: "last30" });
  const [branch, setBranch] = useState("");
  const [page, setPage] = useState(1);
  const range = periodRange(period);
  const filters: TillFilters = { status: view || undefined, branch_id: branch || undefined, ...(view === "open" ? {} : { start: range.from, end: range.to }) };
  const list = useTills(filters, page, 25);
  const o = overview.data;
  const k = o?.kpis;
  if (overview.isError) return <LoadError error={overview.error} onRetry={() => overview.refetch()} />;
  const rows = list.data?.items ?? [];
  return (
    <>
    <CashPageHeader title="Till Management" description="Open tills, cash in and out, handovers and closings." />
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-muted">A till session explains who held the cash: it posts nothing, the books stay as the sales, expenses and deposits recorded them.</p>
        {o?.can.deposit && <Button onClick={() => setOpening(true)}><Plus aria-hidden />Open a till</Button>}
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <StatCard label="Open tills" icon={ScanLine} loading={!k} value={k ? String(k.open_tills) : "—"} hint={k ? `${money(k.cash_sales_open)} cash sales so far` : undefined} />
        <StatCard label="Cash in open tills" icon={Wallet} loading={!k} value={k ? money(k.cash_in_tills) : "—"} hint="Expected, before the count" />
        <StatCard label="Closings to review" icon={ClipboardCheck} tone={k?.pending_closures ? "warning" : "default"} loading={!k} value={k ? String(k.pending_closures) : "—"} hint="Differences waiting for a manager" />
        <StatCard label="Differences this month" icon={AlertTriangle} tone={k?.variances ? "danger" : "default"} loading={!k} value={k ? money(k.variance_total) : "—"} hint={k ? `${k.variances} closings` : undefined} />
        <StatCard label="Cash to acknowledge" icon={ArrowRightLeft} tone={k?.pending_handovers ? "warning" : "default"} loading={!k} value={k ? money(k.pending_handover_amount) : "—"} hint={k ? `${k.pending_handovers} movements` : undefined} />
      </div>

      {o && o.handovers_pending.length > 0 && (
        <section className="rounded-xl border border-(--warning)/40 bg-(--warning)/5" aria-label="Cash waiting for acknowledgement">
          <header className="px-4 pt-3 pb-2"><h2 className="text-sm font-semibold">Cash waiting for acknowledgement</h2></header>
          <ul className="divide-y divide-(--warning)/20">{o.handovers_pending.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
              <span className="min-w-0"><span className="block text-sm font-medium">{m.kind_label} · {m.from ?? "—"} → {m.to ?? "—"}</span>
                <span className="block text-xs text-muted">{m.reference} · {m.till ?? ""} · {dateTime(m.created_at)}{m.waiting_for ? ` · waiting for ${m.waiting_for}` : ""}</span></span>
              <span className="flex items-center gap-2"><Amount value={m.amount} />{m.can_acknowledge ? <Button size="sm" onClick={() => setAck(m)}>Acknowledge</Button> : <AckBadge status={m.ack_status} />}</span>
            </li>))}</ul>
        </section>
      )}

      <div className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <Segments label="Sessions" value={view} onChange={(v) => { setView(v); setPage(1); }} items={[{ value: "open", label: "Active tills", count: k?.open_tills }, { value: "closed", label: "Closed" }, { value: "", label: "All" }]} />
          <FilterBar active={!!branch} onClear={() => setBranch("")}>
            {view !== "open" && <PeriodField label="Opened" value={period} onChange={(v) => { setPeriod(v); setPage(1); }} className="w-full sm:w-auto" />}
            {options.data?.can.sees_all && (options.data.branches.length > 1) && <Field label="Branch" className="w-full sm:w-40"><Select value={branch} onChange={(e) => { setBranch(e.target.value); setPage(1); }}>
              <option value="">All branches</option>{options.data.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>}
          </FilterBar>
        </div>
        {list.isLoading ? <Skeleton className="h-40" /> : <TableState error={list.error} onRetry={() => list.refetch()} empty={!rows.length} filtered={!!branch}
          onClearFilters={() => setBranch("")} title={view === "open" ? "No till is open" : "No till sessions"} hint="Open a till at the start of a shift; its cash is then tracked until it is closed and handed over."
          action={o?.can.deposit ? <Button size="sm" onClick={() => setOpening(true)}>Open a till</Button> : undefined} />}
        {!!rows.length && <>
          <CardList>{rows.map((t) => (
            <RecordCard key={t.id} onClick={() => links.openTill(t.id)} title={`${t.till} · ${t.cashier ?? "—"}`} subtitle={`${t.branch ?? "No branch"} · opened ${dateTime(t.opened_at)}`}
              amount={<Amount value={t.expected} />} status={<TillBadge status={t.status} review={t.review_status} variance={t.variance} />} />))}
          </CardList>
          <TableWrap className="hidden sm:block">
            <table>
              <thead><tr><th>Till</th><th>Branch</th><th>Cashier</th><th>Opened</th><th className="text-right">Opening cash</th><th className="text-right">Cash sales</th>
                <th className="text-right">Expected</th><th className="text-right">Counted</th><th className="text-right">Difference</th><th>Status</th><th className="text-right"><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>{rows.map((t) => (
                <tr key={t.id} className="cursor-pointer" onClick={() => links.openTill(t.id)}>
                  <td><span className="font-semibold">{t.till}</span><span className="block font-mono text-[11px] text-muted">{t.reference}</span></td>
                  <td>{t.branch ?? "—"}</td><td>{t.cashier ?? "—"}</td><td className="whitespace-nowrap">{dateTime(t.opened_at)}</td>
                  <td className="text-right tabular-nums">{money(t.opening_float)}</td><td className="text-right tabular-nums">{money(t.figures.cash_sales)}</td>
                  <td className="text-right tabular-nums font-semibold">{money(t.expected)}</td><td className="text-right tabular-nums">{t.counted != null ? money(t.counted) : "—"}</td>
                  <td className={cn("text-right tabular-nums font-semibold", Number(t.variance ?? 0) !== 0 && "text-(--error)")}>{t.variance == null ? "—" : Number(t.variance) === 0 ? "None" : money(t.variance)}</td>
                  <td><TillBadge status={t.status} review={t.review_status} variance={t.variance} /></td>
                  <td className="text-right"><Button size="sm" variant={t.status === "open" ? "default" : "secondary"} onClick={(e) => { e.stopPropagation(); links.openTill(t.id); }}>{t.status === "open" ? <><Lock aria-hidden />Manage</> : "Details"}</Button></td>
                </tr>))}</tbody>
            </table>
          </TableWrap>
          <Pagination page={page} pageSize={25} total={list.data?.total ?? 0} onPageChange={setPage} itemLabel="sessions" className="rounded-xl border border-border bg-card" />
        </>}
        {!rows.length && !list.isLoading && view === "open" && !o?.can.deposit && <Empty>Only cashiers and managers can open tills.</Empty>}
      </div>
      <OpenTillDrawer open={opening} onClose={() => setOpening(false)} onDone={(t) => links.openTill(t.id)} />
      <AcknowledgeDrawer move={ack} onClose={() => setAck(null)} />
    </div>
    </>
  );
}
