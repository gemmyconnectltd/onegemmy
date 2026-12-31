"use client";

import { useState } from "react";
import { AlertTriangle, Banknote, FileClock, FileSpreadsheet, Search, Send, ShieldPlus, XCircle } from "lucide-react";
import { ClaimDrawer, DecisionForm, PaymentForm, SendForm } from "@/components/insurance/ClaimForms";
import { ClaimBadge, InsuranceHeader, day, money, percent, statusLabel } from "@/components/insurance/shared";
import { Button } from "@/components/ui/Button";
import { ExportButton } from "@/components/ui/ExportButton";
import { Field, Input, Select } from "@/components/ui/Form";
import { Pagination } from "@/components/ui/Pagination";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { StatCard } from "@/components/ui/StatCard";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import { insuranceApi, useClaims, useInsuranceSummary, useInsurers, type Claim, type ClaimFilters } from "@/lib/api/insurance";
import { fetchEvery } from "@/lib/exportTable";
import { ALL_TIME, periodRange, type PeriodValue } from "@/lib/period";
import { useSubmit } from "@/lib/useSubmit";
import { useDebouncedValue } from "@/lib/useDebouncedValue";

const VIEWS = [
  ["open", "Open"], ["Pending", "To send"], ["Submitted", "Sent"], ["to_collect", "To collect"], ["overdue", "Overdue"], ["Paid", "Paid"], ["Rejected", "Rejected"], ["", "All"],
] as const;

/** Claims: the insurer's share of each insured sale, from the till until the insurer pays it. */
export function ClaimsPage({ initialView = "open", initialProvider = "" }: { initialView?: string; initialProvider?: string }) {
  const { hasPermission } = useAuth();
  const canSend = hasPermission("insurance:update");
  const canDecide = hasPermission("insurance:approve");
  const summary = useInsuranceSummary();
  const insurers = useInsurers();
  const [view, setView] = useState<string>(VIEWS.some(([key]) => key === initialView) ? initialView : "open");
  const [provider, setProvider] = useState(initialProvider);
  const [period, setPeriod] = useState<PeriodValue>(ALL_TIME);
  const range = periodRange(period);
  const [q, setQ] = useState("");
  const search = useDebouncedValue(q);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const filters: ClaimFilters = { ...(view === "overdue" ? { overdue: true } : { status: view || undefined }), provider_id: provider || undefined, q: search || undefined, date_from: range.from, date_to: range.to };
  const claims = useClaims(filters, page, pageSize);
  const report = useSubmit(insuranceApi.generalReport, { errorToast: true });
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<string | null>(null);
  const [deciding, setDeciding] = useState<Claim | null>(null);
  const [sending, setSending] = useState(false);
  const [paying, setPaying] = useState(false);
  const rows = claims.data?.items ?? [];
  const sendable = rows.filter((c) => c.status === "Pending");
  const chosen = rows.filter((c) => selected.has(c.id) && c.status === "Pending");
  const s = summary.data;
  const toggle = (id: string) => setSelected((prev) => { const next = new Set(prev); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const allChosen = sendable.length > 0 && sendable.every((c) => selected.has(c.id));
  const filtered = !!(provider || search || range.from || range.to || view !== "open");
  const changeView = (v: string) => { setView(v); setPage(1); setSelected(new Set()); };
  const build = async () => {
    const all = await fetchEvery((p, size) => insuranceApi.claims(filters, p, size));
    return { filename: "insurance-claims", headers: ["Claim", "Sale", "Date", "Insurer", "Plan", "Member number", "Patient", "Sale total", "Claimed", "Co-pay", "Approved", "Rejected", "Returned", "Paid by insurer", "Still owed", "Due", "Status", "Insurer's number", "Why rejected"],
      rows: all.map((c) => [c.reference, c.order_number ?? "", c.claim_date, c.provider_name, c.plan_name ?? "", c.member_number, c.customer_name ?? "", c.sale_total, c.claimed_amount, c.copay_amount, c.approved_amount ?? "", c.rejected_amount,
        c.returned_amount, c.paid_amount, c.outstanding, c.due_date, statusLabel(c.status), c.insurer_reference ?? "", c.rejection_reason ?? ""]) };
  };
  return (
    <>
      <InsuranceHeader title="Insurance claims" description="What insurers owe you for patients' sales: send claims, record the insurer's decision and its payments.">
        <Button variant="secondary" disabled={!claims.data?.total || report.busy} onClick={() => void report.submit(filters)}><FileSpreadsheet aria-hidden />{report.busy ? "Preparing…" : "General report (Excel)"}</Button>
        <ExportButton build={build} disabled={!claims.data?.total} />
        {canDecide && <Button onClick={() => setPaying(true)}><Banknote aria-hidden />Record insurer payment</Button>}
      </InsuranceHeader>
      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-5">
        <StatCard label="Owed by insurers" icon={ShieldPlus} loading={!s} value={s ? money(s.outstanding) : "—"} hint={s ? `${s.open_claims} open claims` : undefined} />
        <StatCard label="Overdue" icon={AlertTriangle} tone={s?.overdue ? "danger" : "default"} loading={!s} value={s ? money(s.overdue) : "—"} hint="Past the insurer's payment days" />
        <StatCard label="Claims to send" icon={FileClock} tone={s?.to_send ? "warning" : "default"} loading={!s} value={s ? String(s.to_send) : "—"} hint="Not yet sent to the insurer" />
        <StatCard label="Received this month" icon={Banknote} loading={!s} value={s ? money(s.received_this_month) : "—"} />
        <StatCard label="Rejected by insurers" icon={XCircle} loading={!s} value={s ? money(s.rejected_total) : "—"} hint="Moved to patients' balances" />
      </div>

      <div className="mb-3 flex flex-wrap gap-1.5" role="tablist" aria-label="Claims to show">
        {VIEWS.map(([key, label]) => (
          <Button key={key || "all"} role="tab" aria-selected={view === key} size="sm" variant={view === key ? "default" : "outline"} onClick={() => changeView(key)}>{label}</Button>
        ))}
      </div>
      <div className="mb-4 grid gap-3 sm:grid-cols-[minmax(0,20rem)_minmax(0,14rem)_auto] sm:justify-start sm:items-end">
        <Field label="Search">
          <div className="relative"><Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
            <Input className="pl-8" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Claim, patient, member or sale number" maxLength={100} /></div>
        </Field>
        <Field label="Insurer">
          <Select value={provider} onChange={(e) => { setProvider(e.target.value); setPage(1); }}>
            <option value="">All insurers</option>
            {(insurers.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        <PeriodFilter label="Sale date" value={period} onChange={(value) => { setPeriod(value); setPage(1); }} />
      </div>

      {canSend && chosen.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-card px-4 py-2.5">
          <p className="text-sm"><span className="font-semibold">{chosen.length}</span> claim{chosen.length === 1 ? "" : "s"} selected · {money(chosen.reduce((t, c) => t + c.claimed_amount, 0))}</p>
          <div className="flex gap-2">
            <Button size="sm" variant="outline" onClick={() => setSelected(new Set())}>Clear</Button>
            <Button size="sm" onClick={() => setSending(true)}><Send aria-hidden />Mark as sent</Button>
          </div>
        </div>
      )}

      <TableState loading={claims.isLoading} error={claims.error} onRetry={() => void claims.refetch()} empty={!claims.isLoading && rows.length === 0}
        filtered={filtered} onClearFilters={() => { setProvider(""); setQ(""); setPeriod(ALL_TIME); changeView("open"); }}
        title="No open claims" hint="A claim opens when a sale is charged to a patient's insurance card at the till." />
      {rows.length > 0 && (
        <TableWrap>
          <table>
            <thead><tr className="text-left">
              {canSend && <th className="w-8"><input type="checkbox" className="h-4 w-4 rounded" aria-label="Select every claim to send" disabled={!sendable.length} checked={allChosen}
                onChange={() => setSelected(allChosen ? new Set() : new Set(sendable.map((c) => c.id)))} /></th>}
              <th>Claim</th><th>Patient</th><th>Insurer</th><th className="text-right">Claimed</th><th className="text-right">Co-pay</th>
              <th className="text-right">Still owed</th><th>Due</th><th>Status</th><th className="text-right"><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id}>
                  {canSend && <td>{c.status === "Pending" && <input type="checkbox" className="h-4 w-4 rounded" aria-label={`Select claim ${c.reference}`} checked={selected.has(c.id)} onChange={() => toggle(c.id)} />}</td>}
                  <td><button type="button" className="whitespace-nowrap text-left font-medium text-primary hover:underline" onClick={() => setOpen(c.id)}>{c.reference}</button>
                    <span className="block text-xs text-muted">{day(c.claim_date)} · {c.order_number ?? "—"}</span></td>
                  <td>{c.customer_name ?? "—"}<span className="block font-mono text-xs text-muted">{c.member_number}</span></td>
                  <td>{c.provider_name}{c.plan_name && <span className="block text-xs text-muted">{c.plan_name}</span>}</td>
                  <td className="text-right tabular-nums">{money(c.claimed_amount)}<span className="block text-xs text-muted">{percent(c.coverage_percent)}</span></td>
                  <td className="text-right tabular-nums">{money(c.copay_amount)}</td>
                  <td className="text-right tabular-nums font-medium">{money(c.outstanding)}</td>
                  <td className={`whitespace-nowrap ${c.overdue ? "text-(--danger)" : ""}`}>{day(c.due_date)}</td>
                  <td><ClaimBadge status={c.status} overdue={c.overdue} /></td>
                  <td className="text-right">
                    {canDecide && (c.status === "Pending" || c.status === "Submitted")
                      ? <Button size="sm" variant="outline" onClick={() => setDeciding(c)}>Record decision</Button>
                      : <Button size="sm" variant="ghost" onClick={() => setOpen(c.id)}>View</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}
      {claims.data && claims.data.total > 0 && (
        <Pagination className="mt-3" page={page} pageSize={pageSize} total={claims.data.total} onPageChange={setPage}
          onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} itemLabel="claims" />
      )}

      {open && <ClaimDrawer id={open} onClose={() => setOpen(null)} canDecide={canDecide}
        onDecide={(c) => { setOpen(null); setDeciding(c); }} />}
      {deciding && <DecisionForm claim={deciding} onClose={() => setDeciding(null)} />}
      {sending && <SendForm claims={chosen} onClose={() => setSending(false)} onSent={() => setSelected(new Set())} />}
      {paying && <PaymentForm initialProvider={provider} onClose={() => setPaying(false)} />}
    </>
  );
}
