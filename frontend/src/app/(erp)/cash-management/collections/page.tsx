"use client";

import { CashPageHeader } from "@/components/cash/PageHeader";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { DepositDrawer } from "@/components/cash/DepositDrawer";
import { ExplainDrawer } from "@/components/cash/ExplainDrawer";
import { Amount, CardList, CaseBadge, CollectionBadge, FilterBar, PersonPicker, RecordCard, Segments, dateTime, daysLabel, plural, shortDate, useCashMoney, useRecordLinks, PeriodField } from "@/components/cash/shared";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { useCashBatches, useCashCollections, useCashOptions, type Batch, type Filters } from "@/lib/api/cashControl";
import { periodRange, type PeriodValue } from "@/lib/period";

export default function CashCollectionsPage() {
  return <Suspense fallback={null}><Register /></Suspense>;
}

type View = "batches" | "receipts";
const SORTS = { "-paid_at": "Newest first", paid_at: "Oldest first", "-collected": "Largest amount", "-outstanding": "Most still held" } as const;

function Register() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const params = useSearchParams();
  const options = useCashOptions();
  const can = options.data?.can;
  const [view, setView] = useState<View>(params.get("batch") ? "receipts" : "batches");
  const [period, setPeriod] = useState<PeriodValue>({ key: params.get("open") || params.get("batch") ? "all" : "last30" });
  const [openOnly, setOpenOnly] = useState(!!params.get("open"));
  const [batch, setBatch] = useState(params.get("batch") ?? "");
  const [branch, setBranch] = useState("");
  const [cashier, setCashier] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [sort, setSort] = useState<keyof typeof SORTS>("-paid_at");
  const [explain, setExplain] = useState<Batch | null>(null);
  const [deposit, setDeposit] = useState<string[] | null>(null);
  const range = periodRange(period);
  const filters: Filters = { start: range.from, end: range.to, branch_id: branch || undefined, cashier_id: cashier || undefined, open_only: openOnly };
  const receipts = useCashCollections({ ...filters, batch: batch || undefined, search: search.trim() || undefined }, page, pageSize, sort);
  const batches = useCashBatches(filters, view === "batches");
  const filtered = openOnly || !!branch || !!cashier || !!search || !!batch || period.key !== "last30";
  const reset = (fn: () => void) => { fn(); setPage(1); };
  const clear = () => reset(() => { setOpenOnly(false); setBranch(""); setCashier(""); setSearch(""); setBatch(""); setPeriod({ key: "last30" }); });
  const s = receipts.data?.summary;
  const showBatch = (key: string) => reset(() => { setBatch(key); setView("receipts"); setPeriod({ key: "all" }); });

  return (
    <>
    <CashPageHeader title="Cash Collections" description="Every cash sale from the till, grouped per cashier and business day, until it is deposited." />
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segments label="Show" value={view} onChange={setView} items={[{ value: "batches", label: "By batch" }, { value: "receipts", label: "By receipt" }]} />
        {s && view === "receipts" && <p className="text-xs text-muted">Collected <span className="font-semibold text-foreground tabular-nums">{money(s.collected)}</span> · deposited <span className="font-semibold text-foreground tabular-nums">{money(s.banked)}</span> · still held <span className="font-semibold text-(--warning) tabular-nums">{money(s.outstanding)}</span></p>}
      </div>
      <FilterBar active={filtered} onClear={clear}>
        <PeriodField label="Business day" value={period} onChange={(v) => reset(() => setPeriod(v))} className="w-full sm:w-auto" />
        {can?.sees_all && <>
          <Field label="Branch" className="w-full sm:w-40"><Select value={branch} onChange={(e) => reset(() => setBranch(e.target.value))}><option value="">All branches</option>{options.data?.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
          <div className="w-full sm:w-52"><PersonPicker label="Cashier" value={cashier} onChange={(id) => reset(() => setCashier(id))} people={options.data?.cashiers ?? []} allLabel="All cashiers" /></div>
        </>}
        {view === "receipts" && <>
          <Field label="Search" className="w-full sm:w-52"><Input type="search" placeholder="Receipt or sale number" value={search} onChange={(e) => reset(() => setSearch(e.target.value))} /></Field>
          <Field label="Sort" className="w-full sm:w-40"><Select value={sort} onChange={(e) => setSort(e.target.value as keyof typeof SORTS)}>{Object.entries(SORTS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
        </>}
        <label className="flex h-10 items-center gap-2 text-sm"><input type="checkbox" checked={openOnly} onChange={(e) => reset(() => setOpenOnly(e.target.checked))} />Available to deposit only</label>
      </FilterBar>
      {batch && view === "receipts" && (
        <p className="flex flex-wrap items-center gap-2 rounded-lg bg-surface px-3 py-2 text-xs">Showing one batch: <span className="font-semibold">{shortDate(batch.slice(0, 10))}</span>
          <Button variant="ghost" size="sm" onClick={() => reset(() => setBatch(""))}>Show all receipts</Button></p>
      )}

      {view === "receipts" ? (
        <>
          <TableState loading={receipts.isLoading} error={receipts.error} onRetry={() => receipts.refetch()} empty={!receipts.data?.items.length} filtered={filtered} onClearFilters={clear}
            title="No cash collected yet" hint="Cash sales from the till appear here as soon as they are completed." />
          {!!receipts.data?.items.length && <>
            <CardList>{receipts.data.items.map((r) => (
              <RecordCard key={r.id} onClick={() => links.openCollection(r.id)} title={r.sale} subtitle={`${r.cashier ?? "—"} · ${dateTime(r.paid_at)}`}
                amount={<Amount value={r.available} tone="held" />} status={<CollectionBadge status={r.status} />} />))}
            </CardList>
            <div className="sm:overflow-hidden sm:rounded-xl sm:border sm:border-border sm:bg-card">
<TableWrap className="hidden rounded-none border-0 sm:block">
              <table>
                <thead><tr><th>Receipt</th><th>Sale</th><th>Collected at</th><th>Branch</th><th>Cashier</th><th className="text-right">Cash</th><th className="text-right">Deposited</th><th className="text-right">Available</th><th>Status</th></tr></thead>
                <tbody>{receipts.data.items.map((r) => (
                  <tr key={r.id} className="cursor-pointer" onClick={() => links.openCollection(r.id)}>
                    <td><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={(e) => { e.stopPropagation(); links.openCollection(r.id); }}>{r.receipt}</button></td>
                    <td className="font-mono text-xs">{r.sale}</td><td className="whitespace-nowrap">{dateTime(r.paid_at)}</td><td>{r.branch ?? "—"}</td><td>{r.cashier ?? "—"}</td>
                    <td className="text-right tabular-nums">{money(r.collected)}</td><td className="text-right tabular-nums">{money(r.banked)}</td>
                    <td className="text-right"><Amount value={r.available} tone="held" /></td><td><CollectionBadge status={r.status} /></td></tr>))}</tbody>
              </table>
            </TableWrap>
            <Pagination page={page} pageSize={pageSize} total={receipts.data.total} onPageChange={setPage} onPageSizeChange={(n) => reset(() => setPageSize(n))} itemLabel="cash receipts" className="rounded-xl border border-border bg-card sm:rounded-none sm:border-0 sm:border-t" />
</div>
          </>}
        </>
      ) : (
        <>
          <TableState loading={batches.isLoading} error={batches.error} onRetry={() => batches.refetch()} empty={!batches.data?.length} filtered={filtered} onClearFilters={clear}
            title="No cash collected yet" hint="Each cashier's cash for a business day forms one batch." />
          {!!batches.data?.length && <>
            <CardList>{batches.data.map((b) => (
              <RecordCard key={b.key} onClick={() => (b.case ? links.openCase(b.case.id) : showBatch(b.key))} title={`${b.cashier ?? "Unassigned"} · ${shortDate(b.business_date)}`}
                subtitle={`${b.branch ?? "No branch"} · ${plural(b.collections, "sale")} · ${money(b.collected)} collected`} amount={<Amount value={b.available} tone="held" />}
                status={b.needs_explanation ? <span className="text-xs font-semibold text-(--warning)">{money(b.unexplained)} not explained</span> : b.case ? <CaseBadge c={b.case} /> : Number(b.outstanding) <= 0 ? <CollectionBadge status="banked" /> : undefined} />))}
            </CardList>
            <TableWrap className="hidden sm:block">
              <table>
                <thead><tr><th>Business day</th><th>Branch</th><th>Cashier</th><th className="text-right">Sales</th><th className="text-right">Cash collected</th><th className="text-right">Deposited</th>
                  <th className="text-right">Available</th><th>Accountability</th><th className="text-right"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>{batches.data.map((b) => (
                  <tr key={b.key}>
                    <td className="whitespace-nowrap"><button type="button" className="font-semibold text-accent hover:underline" onClick={() => showBatch(b.key)}>{shortDate(b.business_date)}</button><span className="block text-[11px] text-muted">{daysLabel(b.age_days)}</span></td>
                    <td>{b.branch ?? "—"}</td><td>{b.cashier ?? "—"}</td><td className="text-right tabular-nums">{b.collections}</td>
                    <td className="text-right tabular-nums">{money(b.collected)}</td><td className="text-right tabular-nums">{money(Number(b.banked) + Number(b.pending))}</td>
                    <td className="text-right"><Amount value={b.available} tone="held" /></td>
                    <td><span className="flex flex-col items-start gap-1">
                      {b.case && <button type="button" onClick={() => links.openCase(b.case!.id)} className="inline-flex flex-wrap items-center gap-2"><span className="font-mono text-xs">{b.case.reference}{b.cases > 1 ? ` +${b.cases - 1}` : ""}</span><CaseBadge c={b.case} /></button>}
                      {Number(b.unexplained) > 0 ? (b.needs_explanation ? <span className="text-xs font-semibold text-(--warning)">{money(b.unexplained)} not explained</span> : <span className="text-xs text-muted">{money(b.unexplained)} today&apos;s cash</span>)
                        : Number(b.outstanding) <= 0 && !b.case ? <CollectionBadge status="banked" /> : null}
                    </span></td>
                    <td className="whitespace-nowrap text-right">{can?.deposit && Number(b.available) > 0 && <span className="inline-flex gap-1.5">
                      {Number(b.unexplained) > 0 && <Button size="sm" variant="secondary" onClick={() => setExplain(b)}>Explain</Button>}
                      <Button size="sm" onClick={() => setDeposit([b.key])}>Deposit</Button></span>}</td></tr>))}</tbody>
              </table>
            </TableWrap>
          </>}
        </>
      )}
      <ExplainDrawer batch={explain} onClose={() => setExplain(null)} onDone={(c) => links.openCase(c.id)} />
      <DepositDrawer open={deposit !== null} onClose={() => setDeposit(null)} initialBatches={deposit ?? []} onDone={(d) => links.openDeposit(d.id)} />
    </div>
    </>
  );
}
