"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlarmClock, CheckCircle2, Clock, XCircle } from "lucide-react";
import { RequestDrawer, RequestStatus } from "@/components/approvals/RequestDrawer";
import { PendingSales } from "@/components/sales/PendingSales";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { approvalsApi, type RequestRow, type RequestStatusFilter, type RequestTab } from "@/lib/api/approvals";
import { useMyBranches } from "@/lib/api/hooks";
import { fmtDateTime } from "@/lib/date";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { cn } from "@/lib/utils";

type View = "mine" | "submitted" | "all" | "history";
const VIEWS: [View, string][] = [["mine", "My Approvals"], ["submitted", "Submitted by Me"], ["all", "All Requests"], ["history", "Approval History"]];
const STATUSES: [RequestStatusFilter, string][] = [["", "Any status"], ["pending", "Pending"], ["approved", "Approved"], ["completed", "Completed"],
  ["failed", "Not carried out"], ["rejected", "Rejected"], ["cancelled", "Withdrawn"]];
const MODULES: [string, string][] = [["", "All modules"], ["approval", "POS, inventory and pricing"], ["expense", "Expenses"], ["requisition", "Purchasing"], ["leave", "HR leave"]];

/** Approval Management: what waits for me, what I asked for, everything I may see, and the history of decisions.
 *  Nothing is removed after a decision: approved, rejected, withdrawn and carried-out requests stay findable here. */
export default function ApprovalsPage() {
  const [view, setView] = useState<View>("mine");
  const [status, setStatus] = useState<RequestStatusFilter>("");
  const [source, setSource] = useState("");
  const [branch, setBranch] = useState("");
  const [search, setSearch] = useState("");
  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<RequestRow | null>(null);
  const term = useDebouncedValue(search.trim());
  const range = periodRange(period);
  const branches = useMyBranches().data?.items ?? [];
  const branchName = (id: string | null) => (id ? branches.find((b) => b.id === id)?.name ?? "—" : "All branches");
  const cards = useQuery({ queryKey: ["approvals", "workspace-summary"], queryFn: () => approvalsApi.workspaceSummary().then((r) => r.data), refetchInterval: 60000 });
  const filters = { tab: view === "history" ? "all" : view as RequestTab, status: status || undefined, source: source || undefined, branch_id: branch || undefined,
    search: term || undefined, from_date: range.from, to_date: range.to };
  const q = useQuery({ queryKey: ["approvals", "workspace", page, filters], queryFn: () => approvalsApi.workspace(page, filters), enabled: view !== "history" });
  const history = useQuery({ queryKey: ["approvals", "history", page], queryFn: () => approvalsApi.history(page), enabled: view === "history" });
  const reset = (fn: () => void) => { fn(); setPage(1); };
  const go = (v: View, st: RequestStatusFilter = "") => reset(() => { setView(v); setStatus(st); });
  const rows = q.data?.data.items ?? [];
  const filtered = !!status || !!source || !!branch || !!term || period.key !== "all";
  const c = cards.data;

  return (
    <div className="min-w-0 space-y-4">
      <header className="pesaa-responsive-toolbar">
        <h1 className="pesaa-page-title text-foreground">Approval Management</h1>
        <p className="mt-0.5 text-sm text-muted">Requests from every module: decide what waits for you and follow each one until it is carried out.</p>
      </header>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <button type="button" className="min-w-0 rounded-xl text-left focus-visible:outline-2 focus-visible:outline-accent" onClick={() => go("all", "pending")}><StatCard label="Pending" icon={Clock} tone={c?.pending ? "warning" : "default"} loading={!c} value={c?.pending ?? 0} hint={c ? `${c.mine} waiting for you` : undefined} /></button>
        <button type="button" className="min-w-0 rounded-xl text-left focus-visible:outline-2 focus-visible:outline-accent" onClick={() => go("all", "approved")}><StatCard label="Approved" icon={CheckCircle2} loading={!c} value={c?.approved ?? 0} hint="Including carried out" /></button>
        <button type="button" className="min-w-0 rounded-xl text-left focus-visible:outline-2 focus-visible:outline-accent" onClick={() => go("all", "rejected")}><StatCard label="Rejected" icon={XCircle} loading={!c} value={c?.rejected ?? 0} hint="With the reason given" /></button>
        <button type="button" className="min-w-0 rounded-xl text-left focus-visible:outline-2 focus-visible:outline-accent" onClick={() => go("all", "pending")}><StatCard label="Overdue" icon={AlarmClock} tone={c?.overdue ? "danger" : "default"} loading={!c} value={c?.overdue ?? 0} hint="Pending over 2 days" /></button>
      </div>

      <PendingSales />

      <div className="min-w-0 rounded-xl border border-border bg-card [&>:first-child]:rounded-t-xl [&>:last-child]:rounded-b-xl">
        <div role="tablist" aria-label="Requests" className="no-scrollbar flex gap-1 overflow-x-auto border-b border-border px-3">
          {VIEWS.map(([v, l]) => <button key={v} type="button" role="tab" aria-selected={view === v} onClick={() => go(v, status)}
            className={cn("-mb-px min-h-11 shrink-0 border-b-2 px-3 text-sm font-semibold", view === v ? "border-(--primary) text-accent" : "border-transparent text-muted hover:text-foreground")}>
            {l}{v === "mine" && c?.mine ? <span className="ml-1.5 rounded-full bg-(--warning) px-1.5 text-[11px] text-white">{c.mine > 99 ? "99+" : c.mine}</span> : null}</button>)}
        </div>

        {view === "history" ? (
          history.isLoading || history.error || !(history.data?.data.items.length) ? <div className="p-4"><TableState loading={history.isLoading} error={history.error} empty title="No decisions yet" hint="Every request, decision and execution is listed here." /></div> : <>
            <ol className="divide-y divide-border">{history.data.data.items.map((h, i) => (
              <li key={i} className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 text-sm">
                <span className="min-w-0 text-foreground">{h.summary}</span><span className="shrink-0 text-xs text-muted">{h.by ?? "System"} · {fmtDateTime(h.at)}</span>
              </li>))}</ol>
            <Pagination page={page} pageSize={25} total={history.data.data.total} onPageChange={setPage} itemLabel="events" />
          </>
        ) : <>
          <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
            <Input aria-label="Search requests" placeholder="Reference, title or person" className="w-full sm:max-w-xs" value={search} onChange={(e) => reset(() => setSearch(e.target.value))} />
            <Select aria-label="Status" className="w-full sm:w-44" value={status} onChange={(e) => reset(() => setStatus(e.target.value as RequestStatusFilter))}>{STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
            <Select aria-label="Module" className="w-full sm:w-52" value={source} onChange={(e) => reset(() => setSource(e.target.value))}>{MODULES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
            {branches.length > 1 && <Select aria-label="Branch" className="w-full sm:w-44" value={branch} onChange={(e) => reset(() => setBranch(e.target.value))}>
              <option value="">All branches</option>{branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select>}
            <PeriodFilter value={period} onChange={(v) => reset(() => setPeriod(v))} label="Submitted" />
          </div>
          {q.isLoading || q.error || !rows.length ? <div className="p-4"><TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} empty filtered={filtered}
            onClearFilters={() => reset(() => { setStatus(""); setSource(""); setBranch(""); setSearch(""); setPeriod(ALL_TIME); })}
            title={view === "mine" ? "Nothing is waiting for you" : "No requests yet"} hint={view === "mine" ? "Requests you may decide appear here as soon as they are sent." : "Requests appear here once they are sent."} /></div> : <>
            <TableScroll label="Requests" mobileLayout="cards">
              <table className="w-full min-w-[960px] text-sm">
                <thead><tr><th className="text-left">Reference</th><th className="text-left">Request</th><th className="text-left">Requested by</th><th className="text-left">Branch</th>
                  <th className="text-left">Change</th><th className="text-left">Submitted</th><th className="text-left">Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>{rows.map((r) => (
                  <tr key={`${r.source}:${r.id}`} className="cursor-pointer" onClick={() => setOpen(r)}>
                    <td className="font-mono text-xs font-semibold">{r.reference ?? "—"}</td>
                    <td><p className="max-w-[260px] truncate font-medium text-foreground">{r.title}</p><p className="text-xs text-muted">{r.type}</p></td>
                    <td>{r.requested_by ?? "—"}</td>
                    <td className="text-muted">{branchName(r.branch_id)}</td>
                    <td className="whitespace-nowrap tabular-nums">{r.impact ?? "—"}</td>
                    <td className="whitespace-nowrap text-xs text-muted">{r.requested_at ? fmtDateTime(r.requested_at) : "—"}</td>
                    <td><RequestStatus status={r.status} execution={r.execution} /></td>
                    <td className="text-right"><Button size="sm" variant={r.can_decide ? "default" : "outline"} onClick={(e) => { e.stopPropagation(); setOpen(r); }}>{r.can_decide ? "Review" : "View"}</Button></td>
                  </tr>))}</tbody>
              </table>
            </TableScroll>
            <Pagination page={page} pageSize={25} total={q.data?.data.total ?? 0} onPageChange={setPage} itemLabel="requests" />
          </>}
        </>}
      </div>

      <RequestDrawer key={open ? `${open.source}:${open.id}` : "none"} row={open} branchName={branchName} onClose={() => setOpen(null)} />
    </div>
  );
}
