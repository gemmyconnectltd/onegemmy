"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { DepositDrawer } from "@/components/cash/DepositDrawer";
import { ExplainDrawer } from "@/components/cash/ExplainDrawer";
import { Amount, CaseBadge, CollectionBadge, dateTime, shortDate, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { useCashBatches, useCashCollections, useCashOptions, type Batch, type Filters } from "@/lib/api/cashControl";
import { periodRange, type PeriodValue } from "@/lib/period";

export default function CashCollectionsPage() {
  return <Suspense fallback={null}><Register /></Suspense>;
}

function Register() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const params = useSearchParams();
  const options = useCashOptions();
  const can = options.data?.can;
  const [view, setView] = useState<"batches" | "receipts">("batches");
  const [period, setPeriod] = useState<PeriodValue>({ key: params.get("open") ? "all" : "last30" });
  const [openOnly, setOpenOnly] = useState(!!params.get("open"));
  const [branch, setBranch] = useState("");
  const [cashier, setCashier] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [sort, setSort] = useState("-paid_at");
  const [explain, setExplain] = useState<Batch | null>(null);
  const [deposit, setDeposit] = useState<string[] | null>(null);
  const range = periodRange(period);
  const filters: Filters = { start: range.from, end: range.to, branch_id: branch || undefined, cashier_id: cashier || undefined, open_only: openOnly };
  const receipts = useCashCollections({ ...filters, search: search.trim() || undefined }, page, pageSize, sort);
  const batches = useCashBatches(filters, view === "batches");
  const filtered = openOnly || !!branch || !!cashier || !!search || period.key !== "last30";
  const clear = () => { setOpenOnly(false); setBranch(""); setCashier(""); setSearch(""); setPeriod({ key: "last30" }); setPage(1); };
  const s = receipts.data?.summary;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div role="tablist" aria-label="Show" className="inline-flex rounded-lg border border-border bg-surface p-0.5">
          {(["batches", "receipts"] as const).map((v) => <button key={v} role="tab" aria-selected={view === v} type="button" onClick={() => setView(v)}
            className={`rounded-md px-3 py-1.5 text-xs font-semibold ${view === v ? "bg-card text-foreground shadow-sm" : "text-muted"}`}>{v === "batches" ? "Batches" : "Receipts"}</button>)}
        </div>
        <PeriodFilter value={period} onChange={(v) => { setPeriod(v); setPage(1); }} label="Business day" />
        {can?.sees_all && <>
          <Field label="Branch" className="w-40"><Select value={branch} onChange={(e) => { setBranch(e.target.value); setPage(1); }}><option value="">All branches</option>{options.data?.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
          <Field label="Cashier" className="w-44"><Select value={cashier} onChange={(e) => { setCashier(e.target.value); setPage(1); }}><option value="">All cashiers</option>{options.data?.cashiers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
        </>}
        {view === "receipts" && <Field label="Search" className="w-48"><Input type="search" placeholder="Receipt or sale number" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} /></Field>}
        <label className="flex h-10 items-center gap-2 text-sm"><input type="checkbox" checked={openOnly} onChange={(e) => { setOpenOnly(e.target.checked); setPage(1); }} />Only cash not yet deposited</label>
      </div>

      {view === "receipts" ? (
        <>
          {s && <p className="text-xs text-muted">Collected {money(s.collected)} · deposited {money(s.banked)} · waiting for finance {money(s.pending)} · <span className="font-semibold text-foreground">still held {money(s.outstanding)}</span></p>}
          <TableState loading={receipts.isLoading} error={receipts.error} onRetry={() => receipts.refetch()} empty={!receipts.data?.items.length} filtered={filtered} onClearFilters={clear}
            title="No cash collected yet" hint="Cash sales from the till appear here as soon as they are completed." />
          {!!receipts.data?.items.length && (
            <TableWrap>
              <table>
                <thead><tr>
                  <th><button type="button" onClick={() => setSort(sort === "-paid_at" ? "paid_at" : "-paid_at")}>Collected at</button></th><th>Receipt</th><th>Sale</th><th>Branch</th><th>Cashier</th><th>Business day</th>
                  <th className="text-right"><button type="button" onClick={() => setSort(sort === "-collected" ? "collected" : "-collected")}>Cash collected</button></th>
                  <th className="text-right">Deposited</th><th className="text-right"><button type="button" onClick={() => setSort(sort === "-outstanding" ? "outstanding" : "-outstanding")}>Available to deposit</button></th><th>Status</th>
                </tr></thead>
                <tbody>{receipts.data.items.map((r) => (
                  <tr key={r.id}><td className="whitespace-nowrap">{dateTime(r.paid_at)}</td><td className="font-mono text-xs">{r.receipt}</td><td className="font-mono text-xs">{r.sale}</td>
                    <td>{r.branch ?? "—"}</td><td>{r.cashier ?? "—"}</td><td>{shortDate(r.business_date)}</td><td className="text-right tabular-nums">{money(r.collected)}</td>
                    <td className="text-right tabular-nums">{money(r.banked)}</td><td className="text-right"><Amount value={r.available} tone="held" /></td><td><CollectionBadge status={r.status} /></td></tr>))}</tbody>
              </table>
              <Pagination page={page} pageSize={pageSize} total={receipts.data.total} onPageChange={setPage} onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} itemLabel="cash receipts" />
            </TableWrap>
          )}
        </>
      ) : (
        <>
          <TableState loading={batches.isLoading} error={batches.error} onRetry={() => batches.refetch()} empty={!batches.data?.length} filtered={filtered} onClearFilters={clear}
            title="No cash collected yet" hint="Each cashier's cash for a business day forms one batch." />
          {!!batches.data?.length && (
            <TableWrap>
              <table>
                <thead><tr><th>Business day</th><th>Branch</th><th>Cashier</th><th className="text-right">Sales</th><th className="text-right">Cash collected</th><th className="text-right">Deposited</th>
                  <th className="text-right">Available to deposit</th><th>Accountability</th><th className="text-right">Actions</th></tr></thead>
                <tbody>{batches.data.map((b) => (
                  <tr key={b.key}><td className="whitespace-nowrap">{shortDate(b.business_date)}</td><td>{b.branch ?? "—"}</td><td>{b.cashier ?? "—"}</td><td className="text-right tabular-nums">{b.collections}</td>
                    <td className="text-right tabular-nums">{money(b.collected)}</td><td className="text-right tabular-nums">{money(Number(b.banked) + Number(b.pending))}</td>
                    <td className="text-right"><Amount value={b.available} tone="held" /></td>
                    <td>{b.case ? <button type="button" onClick={() => links.openCase(b.case!.id)} className="inline-flex items-center gap-2"><span className="font-mono text-xs">{b.case.reference}</span><CaseBadge status={b.case.display_status} escalated={b.case.escalated} /></button>
                      : Number(b.outstanding) <= 0 ? <span className="text-xs text-(--success)">All deposited</span> : b.needs_explanation ? <span className="text-xs font-semibold text-(--warning)">Needs explanation</span> : <span className="text-xs text-muted">Today&apos;s cash</span>}</td>
                    <td className="text-right whitespace-nowrap">{can?.deposit && Number(b.available) > 0 && <span className="inline-flex gap-1.5">
                      {!b.case && <Button size="sm" variant="secondary" onClick={() => setExplain(b)}>Explain</Button>}
                      <Button size="sm" onClick={() => setDeposit([b.key])}>Deposit</Button></span>}</td></tr>))}</tbody>
              </table>
            </TableWrap>
          )}
        </>
      )}
      <ExplainDrawer batch={explain} onClose={() => setExplain(null)} onDone={(c) => links.openCase(c.id)} />
      <DepositDrawer open={deposit !== null} onClose={() => setDeposit(null)} initialBatches={deposit ?? []} onDone={(d) => links.openDeposit(d.id)} />
    </div>
  );
}
