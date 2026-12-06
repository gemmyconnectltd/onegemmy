"use client";

import { Suspense, useState } from "react";
import { DepositBadge, shortDate, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { Field, Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { useCashDeposits, useCashOptions } from "@/lib/api/cashControl";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";

export default function CashDepositsPage() {
  return <Suspense fallback={null}><Deposits /></Suspense>;
}

function Deposits() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const options = useCashOptions();
  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const [status, setStatus] = useState("");
  const [branch, setBranch] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const range = periodRange(period);
  const q = useCashDeposits({ start: range.from, end: range.to, status: status || undefined, branch_id: branch || undefined, search: search.trim() || undefined }, page, pageSize);
  const filtered = !!status || !!branch || !!search || period.key !== "all";
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <PeriodFilter value={period} onChange={(v) => { setPeriod(v); setPage(1); }} label="Deposit date" />
        <Field label="Status" className="w-44"><Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">All</option><option value="pending">Waiting for finance</option><option value="confirmed">Confirmed</option><option value="rejected">Rejected</option><option value="reversed">Reversed</option>
        </Select></Field>
        {options.data?.can.sees_all && <Field label="Branch" className="w-40"><Select value={branch} onChange={(e) => { setBranch(e.target.value); setPage(1); }}><option value="">All branches</option>{options.data.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>}
        <Field label="Search" className="w-48"><Input type="search" placeholder="Deposit or bank reference" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} /></Field>
        {q.data?.summary && <p className="ml-auto text-xs text-muted">Total <span className="font-semibold text-foreground">{money(q.data.summary.amount)}</span></p>}
      </div>
      <TableState loading={q.isLoading} error={q.error} onRetry={() => q.refetch()} empty={!q.data?.items.length} filtered={filtered}
        onClearFilters={() => { setPeriod(ALL_TIME); setStatus(""); setBranch(""); setSearch(""); }} title="No deposits yet" hint="Record a deposit when till cash is taken to the bank or mobile money." />
      {!!q.data?.items.length && (
        <TableWrap>
          <table>
            <thead><tr><th>Deposit</th><th>Date</th><th>Branch</th><th>Into</th><th>Bank reference</th><th>Recorded by</th><th className="text-right">Amount</th><th>Status</th></tr></thead>
            <tbody>{q.data.items.map((d) => (
              <tr key={d.id} className="cursor-pointer" onClick={() => links.openDeposit(d.id)}>
                <td><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={(e) => { e.stopPropagation(); links.openDeposit(d.id); }}>{d.reference}</button></td>
                <td>{shortDate(d.deposit_date)}</td><td>{d.branch ?? "—"}</td><td>{d.bank_account ?? "—"}</td><td>{d.bank_reference ?? (d.slip ? "Slip attached" : "—")}</td><td>{d.created_by ?? "—"}</td>
                <td className="text-right tabular-nums font-semibold">{money(d.amount)}</td><td><DepositBadge status={d.status} /></td></tr>))}</tbody>
          </table>
          <Pagination page={page} pageSize={pageSize} total={q.data.total} onPageChange={setPage} onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} itemLabel="deposits" />
        </TableWrap>
      )}
    </div>
  );
}
