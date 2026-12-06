"use client";

import { CashPageHeader } from "@/components/cash/PageHeader";
import { Suspense, useState } from "react";
import { CardList, DepositBadge, FilterBar, RecordCard, Segments, shortDate, useCashMoney, useRecordLinks, PeriodField } from "@/components/cash/shared";
import { Field, Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { useCashDeposits, useCashOptions } from "@/lib/api/cashControl";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";

export default function CashDepositsPage() {
  return <Suspense fallback={null}><Deposits /></Suspense>;
}

type Status = "" | "pending" | "confirmed" | "rejected" | "reversed";

function Deposits() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const options = useCashOptions();
  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const [status, setStatus] = useState<Status>("");
  const [branch, setBranch] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const range = periodRange(period);
  const q = useCashDeposits({ start: range.from, end: range.to, status: status || undefined, branch_id: branch || undefined, search: search.trim() || undefined }, page, pageSize);
  const filtered = !!status || !!branch || !!search || period.key !== "all";
  const reset = (fn: () => void) => { fn(); setPage(1); };
  return (
    <>
    <CashPageHeader title="Deposits" description="Till cash taken to the bank or mobile money, and where finance stands on each deposit." />
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segments label="Status" value={status} onChange={(v) => reset(() => setStatus(v))} items={[
          { value: "", label: "All" }, { value: "pending", label: "Waiting for finance" }, { value: "confirmed", label: "Confirmed" },
          { value: "rejected", label: "Rejected" }, { value: "reversed", label: "Reversed" }]} />
        {q.data?.summary && <p className="text-xs text-muted">{q.data.total} deposit{q.data.total === 1 ? "" : "s"} · <span className="font-semibold text-foreground tabular-nums">{money(q.data.summary.amount)}</span></p>}
      </div>
      <FilterBar active={filtered} onClear={() => reset(() => { setPeriod(ALL_TIME); setStatus(""); setBranch(""); setSearch(""); })}>
        <PeriodField label="Deposit date" value={period} onChange={(v) => reset(() => setPeriod(v))} className="w-full sm:w-auto" />
        {options.data?.can.sees_all && <Field label="Branch" className="w-full sm:w-40"><Select value={branch} onChange={(e) => reset(() => setBranch(e.target.value))}><option value="">All branches</option>{options.data.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>}
        <Field label="Search" className="w-full sm:w-56"><Input type="search" placeholder="Deposit or bank reference" value={search} onChange={(e) => reset(() => setSearch(e.target.value))} /></Field>
      </FilterBar>
      <TableState loading={q.isLoading} error={q.error} onRetry={() => q.refetch()} empty={!q.data?.items.length} filtered={filtered}
        onClearFilters={() => reset(() => { setPeriod(ALL_TIME); setStatus(""); setBranch(""); setSearch(""); })} title="No deposits yet" hint="Record a deposit when till cash is taken to the bank or mobile money." />
      {!!q.data?.items.length && <>
        <CardList>{q.data.items.map((d) => (
          <RecordCard key={d.id} onClick={() => links.openDeposit(d.id)} title={d.bank_account ?? "—"} subtitle={`${d.reference} · ${shortDate(d.deposit_date)} · ${d.branch ?? "No branch"}`}
            amount={<span className="tabular-nums font-semibold">{money(d.amount)}</span>} status={<DepositBadge status={d.status} />} />))}
        </CardList>
        <div className="sm:overflow-hidden sm:rounded-xl sm:border sm:border-border sm:bg-card">
<TableWrap className="hidden rounded-none border-0 sm:block">
          <table>
            <thead><tr><th>Deposit</th><th>Date</th><th>Branch</th><th>Into</th><th>Bank reference</th><th>Recorded by</th><th className="text-right">Amount</th><th>Status</th></tr></thead>
            <tbody>{q.data.items.map((d) => (
              <tr key={d.id} className="cursor-pointer" onClick={() => links.openDeposit(d.id)}>
                <td><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={(e) => { e.stopPropagation(); links.openDeposit(d.id); }}>{d.reference}</button></td>
                <td className="whitespace-nowrap">{shortDate(d.deposit_date)}</td><td>{d.branch ?? "—"}</td><td>{d.bank_account ?? "—"}</td>
                <td>{d.bank_reference ?? (d.slip ? <span className="text-muted">Slip attached</span> : "—")}</td><td>{d.created_by ?? "—"}</td>
                <td className="text-right tabular-nums font-semibold">{money(d.amount)}</td><td><DepositBadge status={d.status} /></td></tr>))}</tbody>
          </table>
        </TableWrap>
        <Pagination page={page} pageSize={pageSize} total={q.data.total} onPageChange={setPage} onPageSizeChange={(n) => reset(() => setPageSize(n))} itemLabel="deposits" className="rounded-xl border border-border bg-card sm:rounded-none sm:border-0 sm:border-t" />
</div>
      </>}
    </div>
    </>
  );
}
