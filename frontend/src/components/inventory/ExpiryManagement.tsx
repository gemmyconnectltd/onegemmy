"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AlarmClock, CalendarClock, CalendarDays, CircleSlash, Download, Settings } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/Button";
import { Pagination } from "@/components/ui/Pagination";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useWideScreen } from "@/components/ui/ListFilters";
import { LoadError, Refreshing } from "@/components/ui/LoadState";
import { lotsApi, useLotSummary, useLots, type Lot, type LotWindow } from "@/lib/api/lots";
import { useAuth } from "@/lib/auth";
import { useCan } from "@/lib/can";
import { fmtDate } from "@/lib/date";
import { isRefreshing } from "@/lib/loadState";
import { useSubmit } from "@/lib/useSubmit";
import { DisposalForm, QuarantineForm } from "./BatchActions";
import { StatePill, WithBatch } from "./BatchPanel";
import { BatchBranchPicker, Notice, Remaining, TimeLeft, batches, qty, timeLeft, useCostMoney } from "./batchParts";

const CHIPS: [LotWindow, string][] = [["watch", "All"], ["30", "≤ 30 days"], ["60", "31–60 days"], ["90", "61–90 days"], ["expired", "Expired"]];
const PAGE = 25;

/** Expiry management (pharmacies): act before stock expires, and get what did expire off the shelf. `?show=` picks the tab, `?batch=` opens one. */
export function ExpiryManagement() {
  const params = useSearchParams();
  const router = useRouter();
  const can = useCan();
  const { hasPermission, user } = useAuth();
  const money = useCostMoney();
  const show = CHIPS.find(([key]) => key === params.get("show"))?.[0] ?? "watch";
  const open = params.get("batch");
  const narrow = useWideScreen() && !!open;  // the batch stands beside the list: it already says these columns
  const [page, setPage] = useState(1);
  const [act, setAct] = useState<{ kind: "quarantine" | "dispose"; lot: Lot } | null>(null);
  const go = (next: LotWindow, batch: string | null = null) => {
    const q = new URLSearchParams({ ...(next !== "watch" ? { show: next } : {}), ...(batch ? { batch } : {}) }).toString();
    router.replace(`/inventory/expiry${q ? `?${q}` : ""}`, { scroll: false });
  };
  const choose = (next: LotWindow) => { setPage(1); go(next); };
  const query = useLots(page, PAGE, { window: show, sort: "expiry" });
  const figures = useLotSummary();
  const shelf = useLots(1, 1, { status: "expired" });  // the batch that expired longest ago and is still in stock
  const report = useSubmit(lotsApi.report, { errorToast: true });
  const rows = query.data?.items ?? [];
  const f = figures.data;
  const late = shelf.data?.items[0], lateCount = shelf.data?.total ?? 0;
  const approves = can("stock", "approve") || can("approvals", "approve");
  const works = can("stock", "update") || approves;
  const isAdmin = !!user?.isSuperuser || ["admin", "owner"].includes((user?.role ?? "").toLowerCase()) || hasPermission("tenants:update");
  const seeCost = money(0) !== null;
  const card = (label: string, key: "within_30" | "within_60" | "within_90", icon: typeof AlarmClock, tone: "danger" | "warning" | "default") => (
    <StatCard label={label} value={batches(f?.[key].batches ?? 0)} icon={icon} loading={figures.isLoading} tone={f?.[key].batches ? tone : "default"} hint={money(f?.[key].cost_value) ?? undefined} />
  );
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3 pesaa-responsive-toolbar">
        <div><h1 className="pesaa-page-title">Expiry management</h1><p className="text-sm text-muted">Act before stock expires: sell it first, move it, return it or quarantine it.</p></div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" disabled={report.busy} onClick={() => void report.submit(show)}><Download size={15} aria-hidden />{report.busy ? "Preparing…" : "Expiry report (PDF)"}</Button>
          {isAdmin && <Link href="/settings/notifications" className={buttonVariants({ variant: "outline" })}><Settings size={15} aria-hidden />Alert settings</Link>}
        </div>
      </header>

      {figures.error ? <LoadError compact error={figures.error} title="Could not load the figures" onRetry={() => void figures.refetch()} /> : (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {card("Within 30 days", "within_30", AlarmClock, "danger")}
          {card("In 31–60 days", "within_60", CalendarClock, "warning")}
          {card("In 61–90 days", "within_90", CalendarDays, "default")}
          <StatCard label="Already expired" value={batches(f?.past.batches ?? 0)} icon={CircleSlash} loading={figures.isLoading} tone={f?.past.batches ? "danger" : "default"}
            hint={[money(f?.past.cost_value), f && (f.expired.batches ? `${f.expired.batches} not quarantined` : "all quarantined")].filter(Boolean).join(" · ")} />
        </div>
      )}

      {late && (
        <Notice tone="error" action={works ? <Button variant="destructive" size="sm" onClick={() => setAct({ kind: "quarantine", lot: late })}>Quarantine</Button> : undefined}>
          <b>{late.product_name}, batch {late.batch_number}: {timeLeft(late.days_left).toLowerCase()}, {qty(late.remaining, late.unit)} still in stock{late.branch_name ? ` at ${late.branch_name}` : ""}.</b>{" "}
          The till already blocks it. Quarantine it to take it out of your stock.
          {lateCount > 1 && show !== "expired" && <> <button type="button" className="font-semibold text-accent hover:underline" onClick={() => choose("expired")}>See all {lateCount} expired batches</button></>}
        </Notice>
      )}

      <WithBatch id={open} onClose={() => go(show)} onOpen={(id) => go(show, id)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="tablist" aria-label="Expiry" className="flex flex-wrap gap-1">{CHIPS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={show === key} onClick={() => choose(key)}
            className={`h-9 rounded-lg px-3 text-xs font-semibold focus-visible:outline-2 focus-visible:outline-accent ${show === key ? "bg-accent text-white" : "bg-surface text-muted hover:text-foreground"}`}>{label}</button>))}</div>
        <BatchBranchPicker />
      </div>

      {query.isLoading || query.error || rows.length === 0 ? (
        <TableState loading={query.isLoading} error={query.error} onRetry={() => void query.refetch()} empty title={show === "expired" ? "Nothing has expired" : "Nothing expires soon"}
          hint="Only medicine received with a batch and expiry date is watched here." />
      ) : (
        <Refreshing busy={isRefreshing(query)} className="rounded-xl border border-border bg-card">
          <TableScroll mobileLayout="cards" label="Expiring and expired batches">
            <table className={`w-full text-left text-sm ${narrow ? "" : "min-w-[960px]"}`}>
              <thead className="text-xs text-muted"><tr>{["Medicine", "Batch", "Expiry date", "Time left"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}
                <th className="px-4 py-2.5 text-right font-medium">Quantity</th>{seeCost && !narrow && <th className="px-4 py-2.5 text-right font-medium">Value at cost</th>}
                {!narrow && <><th className="px-4 py-2.5 font-medium">Branch</th><th className="px-4 py-2.5 font-medium">Status</th></>}<th className="px-4 py-2.5 text-right font-medium">Action</th></tr></thead>
              <tbody className="divide-y divide-border">{rows.map((r) => {
                const action = works && r.state === "expired" ? "quarantine" : works && r.state === "quarantined" && !r.disposal_requested_at ? "dispose" : null;
                return (
                  <tr key={r.id} aria-selected={r.id === open} className={`cursor-pointer align-top ${r.id === open ? "bg-primary/10" : "hover:bg-surface/50"}`} onClick={() => go(show, r.id)}>
                    <td className="px-4 py-3 font-medium">{r.product_name}</td>
                    <td className="px-4 py-3"><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={(e) => { e.stopPropagation(); go(show, r.id); }}>{r.batch_number}</button></td>
                    <td className="whitespace-nowrap px-4 py-3">{fmtDate(r.expiry_date)}</td>
                    <td className="px-4 py-3"><TimeLeft days={r.days_left} /></td>
                    <td className="px-4 py-3 text-right font-semibold"><Remaining lot={r} /></td>
                    {seeCost && !narrow && <td className="whitespace-nowrap px-4 py-3 text-right tabular-nums">{money(r.cost_value)}</td>}
                    {!narrow && <><td className="px-4 py-3">{r.branch_name ?? "—"}</td>
                      <td className="px-4 py-3"><StatePill lot={r} /></td></>}
                    <td className="px-4 py-3 text-right">
                      <Button size="sm" variant={action === "quarantine" ? "destructive" : "outline"} onClick={(e) => { e.stopPropagation(); if (action) setAct({ kind: action, lot: r }); else go(show, r.id); }}>
                        {action === "quarantine" ? "Quarantine" : action === "dispose" ? "Record disposal" : "Review"}<span className="sr-only"> batch {r.batch_number}</span>
                      </Button>
                    </td>
                  </tr>);
              })}</tbody>
            </table>
          </TableScroll>
          <Pagination page={page} pageSize={PAGE} total={query.data?.total ?? 0} onPageChange={setPage} itemLabel="batches" />
        </Refreshing>
      )}
      </WithBatch>
      <p className="text-xs text-muted">A disposal needs a manager&apos;s approval and is recorded with who did it and when.</p>

      {act?.kind === "quarantine" && <QuarantineForm lot={act.lot} onClose={() => setAct(null)} />}
      {act?.kind === "dispose" && <DisposalForm lot={act.lot} approves={approves} onClose={() => setAct(null)} />}
    </div>
  );
}
