"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlarmClock, CircleSlash, PackageCheck, ShieldAlert } from "lucide-react";
import { ExportButton } from "@/components/ui/ExportButton";
import { Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useWideScreen } from "@/components/ui/ListFilters";
import { LoadError, Refreshing } from "@/components/ui/LoadState";
import { lotsApi, useLotSummary, useLotSuppliers, useLots, type LotFilters, type LotStatus, type LotWindow } from "@/lib/api/lots";
import { fmtDate } from "@/lib/date";
import { fetchEvery } from "@/lib/exportTable";
import { isRefreshing } from "@/lib/loadState";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { StatePill, WithBatch } from "./BatchPanel";
import { BatchBranchPicker, Remaining, TimeLeft, timeLeft, useCostMoney } from "./batchParts";

const STATUS: [LotStatus, string][] = [["in_stock", "In stock or quarantined"], ["active", "Sellable"], ["near", "Near expiry"], ["expired", "Expired, not quarantined"],
  ["quarantined", "Quarantined"], ["disposal", "Disposal to approve"], ["finished", "Finished"], ["all", "All"]];
const EXPIRES: [LotWindow, string][] = [["30", "Within 30 days"], ["60", "In 31–60 days"], ["90", "In 61–90 days"], ["expired", "Already expired"]];
const PAGE = 25;

/** Batch management (pharmacies): every lot with its supplier, its expiry and what is left. `?batch=` opens one. */
export function BatchManagement() {
  const params = useSearchParams();
  const router = useRouter();
  const money = useCostMoney();
  const [search, setSearch] = useState(params.get("q") ?? "");
  const [supplier, setSupplier] = useState("");
  const [window, setWindow] = useState<LotWindow | "">("");
  const [status, setStatus] = useState<LotStatus>(() => STATUS.find(([key]) => key === params.get("status"))?.[0] ?? "in_stock");
  const [page, setPage] = useState(1);
  const open = params.get("batch");
  const narrow = useWideScreen() && !!open;  // the batch stands beside the list: it already says these columns
  const setOpen = (id: string | null) => router.replace(id ? `/inventory/batches?batch=${id}` : "/inventory/batches", { scroll: false });
  const filters: LotFilters = { search: useDebouncedValue(search).trim() || undefined, supplier_id: supplier || undefined, window: window || undefined, status, sort: "expiry" };
  const query = useLots(page, PAGE, filters);
  const figures = useLotSummary();
  const suppliers = useLotSuppliers().data ?? [];
  const rows = query.data?.items ?? [];
  const f = figures.data;
  const filtered = !!(search.trim() || supplier || window || status !== "in_stock");
  const change = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(1); };
  const clear = () => { setSearch(""); setSupplier(""); setWindow(""); setStatus("in_stock"); setPage(1); };
  const pick = (next: LotStatus) => { clear(); setStatus(next); };
  const seeCost = money(0) !== null;
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3 pesaa-responsive-toolbar">
        <div><h1 className="pesaa-page-title">Batch management</h1><p className="text-sm text-muted">Every batch with its supplier, its expiry date and what is left.</p></div>
        <ExportButton build={async () => ({
          filename: "batches",
          headers: ["Medicine", "Batch", "Supplier", "Branch", "Received", "Manufactured", "Expiry date", "Time left", "Received quantity", "In stock", "In quarantine", ...(seeCost ? ["Value at cost"] : [])],
          rows: (await fetchEvery((p, s) => lotsApi.list(p, s, filters))).map((r) => [r.product_name, r.batch_number, r.supplier_name, r.branch_name, r.received_at && fmtDate(r.received_at),
            r.manufactured_date && fmtDate(r.manufactured_date), r.expiry_date && fmtDate(r.expiry_date), timeLeft(r.days_left), r.quantity, r.remaining, r.on_hold, ...(seeCost ? [r.cost_value] : [])]),
        })} />
      </header>

      {figures.error ? <LoadError compact error={figures.error} title="Could not load the figures" onRetry={() => void figures.refetch()} /> : (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatCard label="Sellable batches" value={f?.active.batches.toLocaleString() ?? "0"} icon={PackageCheck} loading={figures.isLoading} hint={f && `${f.medicines.toLocaleString()} ${f.medicines === 1 ? "medicine" : "medicines"}`} />
          <StatCard label="Near expiry · 90 days" value={f?.near.batches.toLocaleString() ?? "0"} icon={AlarmClock} tone={f?.near.batches ? "warning" : "default"} loading={figures.isLoading} hint={money(f?.near.cost_value) ?? undefined} />
          <StatCard label="Expired, not quarantined" value={f?.expired.batches.toLocaleString() ?? "0"} icon={CircleSlash} tone={f?.expired.batches ? "danger" : "default"} loading={figures.isLoading}
            hint={[money(f?.expired.cost_value), "the till blocks them"].filter(Boolean).join(" · ")} />
          <StatCard label="Quarantined" value={f?.quarantined.batches.toLocaleString() ?? "0"} icon={ShieldAlert} loading={figures.isLoading} hint={f && `${f.hold_expired.batches} expired · ${f.hold_damaged.batches} damaged`} />
        </div>
      )}
      {!!f?.disposal.batches && status !== "disposal" && (
        <button type="button" onClick={() => pick("disposal")} className="min-h-11 text-left text-sm font-semibold text-accent hover:underline">
          {f.disposal.batches === 1 ? "1 disposal is" : `${f.disposal.batches} disposals are`} waiting for a manager&apos;s approval
        </button>
      )}

      <WithBatch id={open} onClose={() => setOpen(null)} onOpen={setOpen}>
      <div className="flex flex-wrap items-center gap-2">
        <Input type="search" aria-label="Search batches" className="w-full sm:w-60" placeholder="Medicine or batch number" value={search} onChange={(e) => change(setSearch)(e.target.value)} />
        {suppliers.length > 0 && <Select aria-label="Supplier" className="w-auto" value={supplier} onChange={(e) => change(setSupplier)(e.target.value)}>
          <option value="">All suppliers</option>{suppliers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select>}
        <BatchBranchPicker />
        <Select aria-label="Expires in" className="w-auto" value={window} onChange={(e) => change(setWindow)(e.target.value as LotWindow | "")}>
          <option value="">Any expiry date</option>{EXPIRES.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</Select>
        <Select aria-label="Status" className="w-auto" value={status} onChange={(e) => change(setStatus)(e.target.value as LotStatus)}>{STATUS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</Select>
      </div>

      {query.isLoading || query.error || rows.length === 0 ? (
        <TableState loading={query.isLoading} error={query.error} onRetry={() => void query.refetch()} empty filtered={filtered} onClearFilters={clear}
          title="No batches yet" hint="Batches appear here when medicine is received with its batch number and expiry date." />
      ) : (
        <Refreshing busy={isRefreshing(query)} className="rounded-xl border border-border bg-card">
          <TableScroll mobileLayout="cards" label="Batches">
            <table className={`w-full text-left text-sm ${narrow ? "" : "min-w-[960px]"}`}>
              <thead className="text-xs text-muted"><tr>{["Medicine", "Batch", ...(narrow ? [] : ["Supplier", "Branch", "Received"]), "Expiry date", "Time left"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}
                <th className="px-4 py-2.5 text-right font-medium">Remaining</th>{!narrow && <th className="px-4 py-2.5 font-medium">Status</th>}</tr></thead>
              <tbody className="divide-y divide-border">{rows.map((r) => (
                <tr key={r.id} aria-selected={r.id === open} className={`cursor-pointer align-top ${r.id === open ? "bg-primary/10" : "hover:bg-surface/50"}`} onClick={() => setOpen(r.id)}>
                  <td className="px-4 py-3 font-medium">{r.product_name}</td>
                  <td className="px-4 py-3"><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={(e) => { e.stopPropagation(); setOpen(r.id); }}>{r.batch_number}</button></td>
                  {!narrow && <><td className="px-4 py-3">{r.supplier_name ?? "—"}</td>
                    <td className="px-4 py-3">{r.branch_name ?? "—"}</td>
                    <td className="whitespace-nowrap px-4 py-3">{r.received_at ? fmtDate(r.received_at) : "—"}</td></>}
                  <td className="whitespace-nowrap px-4 py-3">{fmtDate(r.expiry_date)}</td>
                  <td className="px-4 py-3"><TimeLeft days={r.days_left} /></td>
                  <td className="px-4 py-3 text-right font-semibold"><Remaining lot={r} /></td>
                  {!narrow && <td className="px-4 py-3"><StatePill lot={r} /></td>}
                </tr>))}</tbody>
            </table>
          </TableScroll>
          <Pagination page={page} pageSize={PAGE} total={query.data?.total ?? 0} onPageChange={setPage} itemLabel="batches" />
        </Refreshing>
      )}
      </WithBatch>
    </div>
  );
}
