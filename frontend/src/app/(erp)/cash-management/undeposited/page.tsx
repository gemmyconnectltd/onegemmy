"use client";

import { CashPageHeader } from "@/components/cash/PageHeader";
import { tillManagementEnabled } from "@/lib/features";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Amount, Badge, CardList, CaseBadge, ProgressBadge, ReviewBadge, FilterBar, PersonPicker, RecordCard, Segments, daysLabel, shortDate, useCashMoney, useRecordLinks } from "@/components/cash/shared";
import { Field, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { useCashCases, useCashOptions } from "@/lib/api/cashControl";

export default function RetainedCashPage() {
  return <Suspense fallback={null}><Retained /></Suspense>;
}

// Review and deposit progress are separate filters; Overdue is worked out from the expected date and the balance.
const GROUPS = [
  { value: "open", label: "Open" }, { value: "review:pending_review", label: "Pending review", tone: "warning" },
  { value: "review:clarification", label: "Clarification required", tone: "warning" }, { value: "review:rejected", label: "Rejected", tone: "error" },
  { value: "review:approved", label: "Approved" }, { value: "progress:held", label: "Held" }, { value: "progress:partial", label: "Partially deposited", tone: "warning" },
  { value: "overdue", label: "Overdue", tone: "error" }, { value: "closed", label: "Fully deposited" }, { value: "", label: "All" },
] as const;

/** Every case of cash kept in the till: why, until when, who reviews it, and what is waiting next. */
function Retained() {
  const money = useCashMoney();
  const links = useRecordLinks();
  const params = useSearchParams();
  const options = useCashOptions();
  const [status, setStatus] = useState(params.get("status") ?? "open");
  const [branch, setBranch] = useState("");
  const [cashier, setCashier] = useState("");
  const [reason, setReason] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const q = useCashCases({ status: status || undefined, branch_id: branch || undefined, cashier_id: cashier || undefined, reason: reason || undefined }, page, pageSize);
  const counts = q.data?.summary?.counts ?? {};
  const filtered = !!branch || !!cashier || !!reason;  // status chips are not "filters" to clear
  const reset = (fn: () => void) => { fn(); setPage(1); };
  const rows = q.data?.items ?? [];
  const total = rows.reduce((s, c) => s + Number(c.outstanding), 0);
  return (
    <>
    <CashPageHeader title={tillManagementEnabled ? "Undeposited Funds" : "Retained Cash"} description="Cash kept in the till: why, until when, who reviews it and what happens next." />
    <div className="space-y-4">
      <Segments label="Status" value={status} onChange={(v) => reset(() => setStatus(v))}
        items={GROUPS.map((g) => ({ value: g.value, label: g.label, count: counts[g.value || "all"] ?? 0, tone: "tone" in g ? g.tone : undefined }))} />
      <FilterBar active={filtered} onClear={() => reset(() => { setBranch(""); setCashier(""); setReason(""); })}
        end={rows.length ? <p className="pb-2 text-xs text-muted">Still held on this page <span className="font-semibold text-(--warning) tabular-nums">{money(total)}</span></p> : undefined}>
        {options.data?.can.sees_all && <>
          <Field label="Branch" className="w-full sm:w-40"><Select value={branch} onChange={(e) => reset(() => setBranch(e.target.value))}><option value="">All branches</option>{options.data.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
          <div className="w-full sm:w-52"><PersonPicker label="Cashier" value={cashier} onChange={(id) => reset(() => setCashier(id))} people={options.data.cashiers} allLabel="All cashiers" /></div>
        </>}
        <Field label="Reason" className="w-full sm:w-52"><Select value={reason} onChange={(e) => reset(() => setReason(e.target.value))}><option value="">All reasons</option>{options.data?.reasons.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}</Select></Field>
      </FilterBar>
      <TableState loading={q.isLoading} error={q.error} onRetry={() => q.refetch()} empty={!rows.length} filtered={filtered || !!status} onClearFilters={() => reset(() => { setStatus(""); setBranch(""); setCashier(""); setReason(""); })}
        title="No retained cash" hint="When cash stays in the till after a deposit, or is explained without one, it is tracked here until it is deposited." />
      {!!rows.length && <>
        <CardList>{rows.map((c) => (
          <RecordCard key={c.id} onClick={() => links.openCase(c.id)} title={`${c.cashier ?? "Unassigned"} · ${c.branch ?? "No branch"}`}
            subtitle={`${c.reason_label} · expected ${shortDate(c.expected_date)}`} meta={c.next_action ? <span className="text-xs font-semibold text-accent">{c.next_action}</span> : undefined}
            amount={<Amount value={c.outstanding} tone={c.overdue ? "overdue" : "held"} />} status={<CaseBadge c={c} />} />))}
        </CardList>
        <div className="sm:overflow-hidden sm:rounded-xl sm:border sm:border-border sm:bg-card">
<TableWrap className="hidden rounded-none border-0 sm:block">
          <table>
            <thead><tr><th>Case</th><th>Branch</th><th>Cashier</th><th className="text-right">Retained</th><th className="text-right">Still held</th><th>Reason</th><th>Expected</th><th className="text-right">Age</th><th>Review</th><th>Deposit progress</th><th>Next action</th></tr></thead>
            <tbody>{rows.map((c) => (
              <tr key={c.id} className="cursor-pointer" onClick={() => links.openCase(c.id)}>
                <td><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={(e) => { e.stopPropagation(); links.openCase(c.id); }}>{c.reference}</button><span className="block text-[11px] text-muted">{shortDate(c.business_date)}</span></td>
                <td>{c.branch ?? "—"}</td><td>{c.cashier ?? "—"}</td><td className="text-right tabular-nums">{money(c.retained)}</td>
                <td className="text-right"><Amount value={c.outstanding} tone={c.overdue ? "overdue" : "held"} /></td>
                <td className="max-w-56"><span className="font-medium">{c.reason_label}</span><span className="block truncate text-xs text-muted" title={c.explanation}>{c.explanation}</span></td>
                <td className={`whitespace-nowrap ${c.overdue ? "font-semibold text-(--error)" : ""}`}>{shortDate(c.expected_date)}</td>
                <td className="text-right tabular-nums">{daysLabel(c.age_days)}</td>
                <td>{c.status === "open" ? <span className="inline-flex flex-wrap gap-1.5"><ReviewBadge status={c.review_status} />{c.escalated && <Badge tone="error">Escalated</Badge>}</span> : <CaseBadge c={c} />}</td>
                <td><span className="inline-flex flex-wrap gap-1.5"><ProgressBadge status={c.deposit_progress} />{c.overdue && <Badge tone="error">Overdue</Badge>}</span></td>
                <td className="text-xs">{c.next_action ? <span className="font-semibold text-accent">{c.next_action}</span> : <span className="text-muted">Nothing waiting</span>}</td></tr>))}</tbody>
          </table>
        </TableWrap>
        <Pagination page={page} pageSize={pageSize} total={q.data?.total ?? 0} onPageChange={setPage} onPageSizeChange={(n) => reset(() => setPageSize(n))} itemLabel="cases" className="rounded-xl border border-border bg-card sm:rounded-none sm:border-0 sm:border-t" />
</div>
      </>}
    </div>
    </>
  );
}
