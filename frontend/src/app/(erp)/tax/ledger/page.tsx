"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { ExportButton } from "@/components/ui/ExportButton";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { Pagination } from "@/components/ui/Pagination";
import { TableWrap } from "@/components/ui/Table";
import { Empty, ErrorNote, FilterBar, Panel, PeriodField, StatusBadge, TaxPageHeader, errorText, rateLabel, runAction, shortDate, todayISO, useTaxMoney, words, TAX_TABLE } from "@/components/tax/shared";
import { useAccounts } from "@/lib/api/hooks";
import { TAX_TYPES, fetchTaxLedgerPage, taxApi, useTaxAction, useTaxAdjustments, useTaxLedger, type TaxType } from "@/lib/api/taxManagement";
import { useAuth } from "@/lib/auth";
import { periodRange, type PeriodValue } from "@/lib/period";

export default function TaxLedgerPage() {
  return <Suspense fallback={null}><Ledger /></Suspense>;
}

function Ledger() {
  const money = useTaxMoney();
  const params = useSearchParams();
  const { hasPermission } = useAuth();
  const [period, setPeriod] = useState<PeriodValue>({ key: "month" });
  const [taxType, setTaxType] = useState("");
  const [direction, setDirection] = useState(params.get("direction") ?? "");
  const [source, setSource] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [adjusting, setAdjusting] = useState(false);
  const range = periodRange(period);
  const filters = { from: range.from, to: range.to, tax_type: taxType || undefined, direction: direction || undefined, source: source || undefined, search: search || undefined };
  const q = useTaxLedger(filters, page, pageSize);
  const showAdjustments = hasPermission("tax_adjustments:read");
  const active = !!(taxType || direction || source || search);
  if (q.isError) return <LoadError title="Could not load the tax ledger" error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;

  return (
    <>
      <TaxPageHeader title="Tax Ledger" description="Every tax line from posted journals: sales, returns, purchases, expenses, payroll and adjustments. It always matches the general ledger; nothing here is edited, corrections are adjustments.">
        {hasPermission("tax_ledger:export") && <ExportButton build={async () => {
          const all = await fetchTaxLedgerPage(filters, 1, 500);
          return { filename: "tax-ledger", headers: ["No", "Date", "Tax", "Direction", "Event", "Source", "Journal", "Treatment", "Code", "Rate", "Taxable", "Tax", "Claimable", "Description"],
            rows: all.items.map((e) => [e.entry_no, e.transaction_date, e.tax_type_label, e.direction, words(e.event_type), e.source_reference, e.journal_reference, e.treatment, e.tax_code,
              e.tax_rate, Number(e.taxable_amount), Number(e.tax_amount), e.recoverable === false ? "No" : e.direction === "input" ? "Yes" : "", e.description]) };
        }} />}
        {hasPermission("tax_adjustments:create") && <Button onClick={() => setAdjusting(true)}><Plus aria-hidden />Record adjustment</Button>}
      </TaxPageHeader>
      <FilterBar active={active} onClear={() => { setTaxType(""); setDirection(""); setSource(""); setSearch(""); setPage(1); }}>
        <PeriodField label="Dates" value={period} onChange={(v) => { setPeriod(v); setPage(1); }} clearable={false} />
        <Field label="Tax"><Select value={taxType} onChange={(e) => { setTaxType(e.target.value); setPage(1); }}><option value="">All</option>{TAX_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
        <Field label="Direction"><Select value={direction} onChange={(e) => { setDirection(e.target.value); setPage(1); }}><option value="">Both</option><option value="output">Charged (output)</option><option value="input">Claimable (input)</option></Select></Field>
        <Field label="Source"><Select value={source} onChange={(e) => { setSource(e.target.value); setPage(1); }}><option value="">All</option>
          {["sales", "procurement", "accounting", "hr", "tax"].map((s) => <option key={s} value={s}>{words(s)}</option>)}</Select></Field>
        <Field label="Search"><Input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Reference, code or text" /></Field>
      </FilterBar>
      {d && <p className="text-sm text-muted">Charged <strong className="tabular-nums text-foreground">{money(d.totals.output ?? 0)}</strong> · claimable <strong className="tabular-nums text-foreground">{money(d.totals.input ?? 0)}</strong> · {d.total} lines</p>}
      {!d ? <Skeleton className="h-64" /> : !d.items.length ? <Panel title="No tax lines"><Empty action={<span className="flex flex-wrap justify-center gap-2">
          {period.key !== "year" && <Button size="sm" variant="secondary" onClick={() => { setPeriod({ key: "year" }); setPage(1); }}>Show this year</Button>}
          {active && <Button size="sm" variant="ghost" onClick={() => { setTaxType(""); setDirection(""); setSource(""); setSearch(""); setPage(1); }}>Clear filters</Button>}
        </span>}>Nothing recorded for these filters.</Empty></Panel> : (
        <TableWrap className={TAX_TABLE}>
          <table>
            <thead><tr><th>No</th><th>Date</th><th>Source</th><th>Tax</th><th>Treatment</th><th>Rate</th><th className="text-right">Taxable</th><th className="text-right">Tax</th><th>Journal</th></tr></thead>
            <tbody>{d.items.map((e) => (
              <tr key={e.id}><td className="tabular-nums text-xs text-muted">{e.entry_no}</td><td className="whitespace-nowrap">{shortDate(e.transaction_date)}</td>
                <td><span className="font-mono text-xs">{e.source_reference ?? "—"}</span><span className="block text-xs text-muted">{words(e.event_type)}{e.description ? ` · ${e.description}` : ""}</span></td>
                <td>{e.tax_type_label}<span className="block text-xs text-muted">{e.direction === "output" ? "Charged" : e.recoverable === false ? "Not claimable" : "Claimable"}</span></td>
                <td>{words(e.treatment)}{e.tax_code ? <span className="block font-mono text-xs text-muted">{e.tax_code}</span> : null}</td><td>{rateLabel(e.tax_rate)}</td>
                <td className="text-right tabular-nums">{money(e.taxable_amount)}</td><td className="text-right font-semibold tabular-nums">{money(e.tax_amount)}</td>
                <td className="font-mono text-xs">{e.journal_reference}</td></tr>))}</tbody>
          </table>
          <Pagination page={page} pageSize={pageSize} total={d.total} onPageChange={setPage} onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} itemLabel="lines" />
        </TableWrap>)}
      {showAdjustments && <Adjustments />}
      {adjusting && <AdjustmentForm onClose={() => setAdjusting(false)} />}
    </>
  );
}

function Adjustments() {
  const money = useTaxMoney();
  const { hasPermission } = useAuth();
  const q = useTaxAdjustments();
  const decide = useTaxAction(taxApi.decideAdjustment);
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [note, setNote] = useState("");
  return (
    <Panel title="Adjustments" description="Corrections and declarations. Each one posts its own journal once approved; the original transaction is never changed." flush>
      {!q.data ? <div className="p-4"><Skeleton className="h-24" /></div> : !q.data.length ? <Empty>No adjustments.</Empty> : (
        <TableWrap className={`rounded-none border-0 ${TAX_TABLE}`}>
          <table>
            <thead><tr><th>Reference</th><th>Date</th><th>Type</th><th>Tax</th><th>Reason</th><th className="text-right">Tax</th><th>Status</th><th><span className="sr-only">Decide</span></th></tr></thead>
            <tbody>{q.data.map((a) => (
              <tr key={a.id}><td className="font-mono text-xs">{a.reference}</td><td>{shortDate(a.adjustment_date)}</td><td>{words(a.adjustment_type)}</td>
                <td>{a.tax_type_label} · {a.direction === "output" ? "charged" : "claimable"}</td><td className="max-w-72 text-xs">{a.reason}{a.decision_note ? <span className="block text-muted">Decision: {a.decision_note}</span> : null}</td>
                <td className="text-right font-semibold tabular-nums">{money(a.amount)}</td><td><StatusBadge status={a.status} /></td>
                <td className="whitespace-nowrap text-right">{a.status === "pending" && hasPermission("tax_adjustments:approve") && <>
                  <Button size="sm" onClick={() => void runAction(() => decide.mutateAsync({ id: a.id, approve: true }), "Adjustment approved and posted")}>Approve</Button>
                  <Button size="sm" variant="ghost" onClick={() => { setRejecting(a.id); setNote(""); }}>Reject</Button></>}</td></tr>))}</tbody>
          </table>
        </TableWrap>)}
      {rejecting && <Drawer open onClose={() => setRejecting(null)} side="center" size="md" title="Reject adjustment"
        footer={<form onSubmit={(e) => { e.preventDefault(); void runAction(() => decide.mutateAsync({ id: rejecting, approve: false, note }), "Adjustment rejected").then((r) => r && setRejecting(null)); }}>
          <FormFooter submitLabel="Reject" busy={decide.isPending} onCancel={() => setRejecting(null)} disabled={note.trim().length < 3} /></form>}>
        <div className="p-5"><Field label="Why" required><Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} /></Field></div>
      </Drawer>}
    </Panel>
  );
}

function AdjustmentForm({ onClose }: { onClose: () => void }) {
  const accounts = useAccounts();
  const create = useTaxAction(taxApi.createAdjustment);
  const [error, setError] = useState<string | null>(null);
  const [f, setF] = useState({ adjustment_type: "correction", tax_type: "vat" as TaxType, direction: "output", adjustment_date: todayISO(), amount: "", taxable_amount: "",
    contra_account_id: "", original_reference: "", reason: "", evidence_url: "" });
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await create.mutateAsync({ ...f, taxable_amount: f.taxable_amount || "0", contra_account_id: f.contra_account_id || null, original_reference: f.original_reference || null, evidence_url: f.evidence_url || null });
      onClose();
    } catch (err) { setError(errorText(err)); }
  };
  return (
    <Drawer open onClose={onClose} side="center" size="wide" title="Record tax adjustment" description="A positive amount raises what is owed (charged) or claimed (claimable); a negative amount lowers it."
      footer={<form onSubmit={submit}><FormFooter submitLabel="Record adjustment" busy={create.isPending} onCancel={onClose} disabled={create.isPending || !f.amount || f.reason.trim().length < 5 || !f.contra_account_id} /></form>}>
      <div className="grid gap-4 p-5 sm:grid-cols-2">
        <div className="sm:col-span-2"><ErrorNote error={error} /></div>
        <Field label="Type" required><Select value={f.adjustment_type} onChange={(e) => setF({ ...f, adjustment_type: e.target.value })}>
          <option value="correction">Correction</option><option value="declaration">Declaration</option><option value="opening_balance">Opening balance</option><option value="bad_debt_relief">Bad debt relief</option><option value="other">Other</option></Select></Field>
        <Field label="Tax" required><Select value={f.tax_type} onChange={(e) => setF({ ...f, tax_type: e.target.value as TaxType })}>{TAX_TYPES.filter((t) => t.value !== "other").map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
        <Field label="Direction" required><Select value={f.direction} onChange={(e) => setF({ ...f, direction: e.target.value })}><option value="output">Charged / owed (output)</option><option value="input">Claimable (input)</option></Select></Field>
        <Field label="Date" required hint="The accounting period lock applies"><Input type="date" value={f.adjustment_date} onChange={(e) => setF({ ...f, adjustment_date: e.target.value })} /></Field>
        <Field label="Tax amount" required><Input type="number" step="0.01" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
        <Field label="Taxable amount"><Input type="number" step="0.01" value={f.taxable_amount} onChange={(e) => setF({ ...f, taxable_amount: e.target.value })} /></Field>
        <Field label="Booked against (contra account)" required className="sm:col-span-2"><Select value={f.contra_account_id} onChange={(e) => setF({ ...f, contra_account_id: e.target.value })}>
          <option value="">Choose an account…</option>{(accounts.data?.items ?? []).filter((a) => a.is_active).map((a) => <option key={a.id} value={a.id}>{a.code} · {a.name}</option>)}</Select></Field>
        <Field label="Original document reference"><Input value={f.original_reference} onChange={(e) => setF({ ...f, original_reference: e.target.value })} maxLength={80} /></Field>
        <Field label="Evidence link"><Input type="url" value={f.evidence_url} onChange={(e) => setF({ ...f, evidence_url: e.target.value })} maxLength={500} /></Field>
        <Field label="Reason" required className="sm:col-span-2"><Textarea rows={3} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} maxLength={2000} /></Field>
      </div>
    </Drawer>
  );
}
