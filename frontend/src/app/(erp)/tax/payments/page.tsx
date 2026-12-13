"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { ExportButton } from "@/components/ui/ExportButton";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { Pagination } from "@/components/ui/Pagination";
import { TableWrap } from "@/components/ui/Table";
import { Empty, ErrorNote, FilterBar, Panel, StatusBadge, TaxPageHeader, errorText, newClientReference, runAction, shortDate, todayISO, useTaxMoney, words, TAX_TABLE } from "@/components/tax/shared";
import { useAccounts } from "@/lib/api/hooks";
import { TAX_TYPES, taxApi, useTaxAction, useTaxPayments, useTaxPeriods, type Payment, type TaxType } from "@/lib/api/taxManagement";
import { useAuth } from "@/lib/auth";

export default function TaxPaymentsPage() {
  return <Suspense fallback={null}><Payments /></Suspense>;
}

function Payments() {
  const money = useTaxMoney();
  const params = useSearchParams();
  const { hasPermission } = useAuth();
  const [taxType, setTaxType] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [recording, setRecording] = useState(params.get("new") === "1");
  const [reversing, setReversing] = useState<Payment | null>(null);
  const q = useTaxPayments({ tax_type: taxType || undefined, status: status || undefined }, page);
  const decide = useTaxAction(taxApi.decidePayment);
  if (q.isError) return <LoadError title="Could not load tax payments" error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data?.data;
  return (
    <>
      <TaxPageHeader title="Tax Payments" description="Money paid to the tax authority. Posting reduces the tax owed and the bank or cash account it left from; a mistake is reversed, never deleted.">
        {d && <ExportButton build={async () => ({ filename: "tax-payments", headers: ["Reference", "Date", "Tax", "Method", "Account", "Bank / authority reference", "Amount", "Allocated", "Status", "Journal"],
          rows: d.items.map((p) => [p.reference, p.payment_date, p.tax_type_label, words(p.payment_method), p.account ? `${p.account.code} ${p.account.name}` : "", p.payment_reference, Number(p.amount), Number(p.allocated), p.status, p.journal_reference]) })} />}
        {hasPermission("tax_payments:create") && <Button onClick={() => setRecording(true)}><Plus aria-hidden />Record payment</Button>}
      </TaxPageHeader>
      <FilterBar active={!!(taxType || status)} onClear={() => { setTaxType(""); setStatus(""); setPage(1); }}>
        <Field label="Tax"><Select value={taxType} onChange={(e) => { setTaxType(e.target.value); setPage(1); }}><option value="">All</option>{TAX_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
        <Field label="Status"><Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">All</option>
          {["pending", "posted", "reversed", "rejected", "legacy"].map((s) => <option key={s} value={s}>{words(s)}</option>)}</Select></Field>
      </FilterBar>
      {!d ? <Skeleton className="h-64" /> : !d.items.length ? <Panel title="No tax payments"><Empty action={hasPermission("tax_payments:create") ? <span className="flex justify-center"><Button size="sm" onClick={() => setRecording(true)}><Plus aria-hidden />Record payment</Button></span> : undefined}>No payments recorded for these filters. A payment to the tax authority reduces what is owed for its periods.</Empty></Panel> : (
        <TableWrap className={TAX_TABLE}>
          <table>
            <thead><tr><th>Reference</th><th>Date</th><th>Tax</th><th>Paid from</th><th>Bank / authority ref.</th><th>Settles</th><th className="text-right">Amount</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>{d.items.map((p) => (
              <tr key={p.id}><td className="font-mono text-xs font-semibold">{p.reference}{p.journal_reference && <span className="block font-normal text-muted">{p.journal_reference}</span>}</td>
                <td className="whitespace-nowrap">{shortDate(p.payment_date)}</td><td>{p.tax_type_label}</td><td>{p.account ? `${p.account.code} · ${p.account.name}` : words(p.payment_method)}</td>
                <td className="font-mono text-xs">{p.payment_reference ?? "—"}</td>
                <td className="text-xs">{p.allocations.length ? p.allocations.map((a) => `${a.label}: ${money(a.amount)}`).join(", ") : "—"}{Number(p.unallocated) > 0 && p.status === "posted" && <span className="block text-(--warning)">{money(p.unallocated)} not allocated</span>}</td>
                <td className="text-right font-semibold tabular-nums">{money(p.amount)}</td>
                <td><StatusBadge status={p.status} />{p.reversal_reason && <span className="block text-xs text-muted">{p.reversal_reason}</span>}</td>
                <td className="whitespace-nowrap text-right">
                  {p.status === "pending" && hasPermission("tax_payments:approve") && <>
                    <Button size="sm" onClick={() => void runAction(() => decide.mutateAsync({ id: p.id, approve: true }), "Payment approved and posted")}>Approve</Button>
                    <Button size="sm" variant="ghost" onClick={() => void runAction(() => decide.mutateAsync({ id: p.id, approve: false }), "Payment rejected")}>Reject</Button></>}
                  {p.status === "posted" && hasPermission("tax_payments:reverse") && <Button size="sm" variant="ghost" onClick={() => setReversing(p)}>Reverse</Button>}
                </td></tr>))}</tbody>
          </table>
          <Pagination page={page} pageSize={50} total={d.total} onPageChange={setPage} itemLabel="payments" />
        </TableWrap>)}
      {recording && <PaymentForm onClose={() => setRecording(false)} />}
      {reversing && <ReverseForm payment={reversing} onClose={() => setReversing(null)} />}
    </>
  );
}

function PaymentForm({ onClose }: { onClose: () => void }) {
  const money = useTaxMoney();
  const [clientReference] = useState(newClientReference);
  const [f, setF] = useState({ tax_type: "vat" as TaxType, amount: "", payment_date: todayISO(), payment_method: "bank_transfer", account_id: "", payment_reference: "", authority: "", document_url: "", notes: "" });
  const [alloc, setAlloc] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const accounts = useAccounts("Assets");
  const periods = useTaxPeriods({ tax_type: f.tax_type });
  const create = useTaxAction(taxApi.createPayment);
  const open = useMemo(() => (periods.data ?? []).filter((p) => p.status !== "closed" && Number(p.outstanding) > 0), [periods.data]);
  const allocated = Object.values(alloc).reduce((s, v) => s + (Number(v) || 0), 0);
  const money_accounts = (accounts.data?.items ?? []).filter((a) => a.is_active && /^10/.test(a.code));
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await create.mutateAsync({ ...f, client_reference: clientReference, payment_reference: f.payment_reference || null, authority: f.authority || null, document_url: f.document_url || null,
        notes: f.notes || null, allocations: Object.entries(alloc).filter(([, v]) => Number(v) > 0).map(([period_id, amount]) => ({ period_id, amount })) });
      onClose();
    } catch (err) { setError(errorText(err)); }
  };
  return (
    <Drawer open onClose={onClose} side="center" size="wide" title="Record tax payment" description="Allocate it to the periods it settles. Paying twice with the same form never records twice."
      footer={<form onSubmit={submit}><FormFooter submitLabel="Record payment" busy={create.isPending} onCancel={onClose} disabled={create.isPending || !f.amount || !f.account_id || allocated > Number(f.amount || 0)} /></form>}>
      <div className="grid gap-4 p-5 sm:grid-cols-2">
        <div className="sm:col-span-2"><ErrorNote error={error} /></div>
        <Field label="Tax" required><Select value={f.tax_type} onChange={(e) => { setF({ ...f, tax_type: e.target.value as TaxType }); setAlloc({}); }}>
          {TAX_TYPES.filter((t) => t.value !== "other").map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select></Field>
        <Field label="Amount paid" required><Input type="number" min={0} step="0.01" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
        <Field label="Payment date" required hint="The accounting period lock applies"><Input type="date" value={f.payment_date} onChange={(e) => setF({ ...f, payment_date: e.target.value })} /></Field>
        <Field label="Method" required><Select value={f.payment_method} onChange={(e) => setF({ ...f, payment_method: e.target.value })}>
          <option value="bank_transfer">Bank transfer</option><option value="mobile_money">Mobile money</option><option value="cash">Cash</option><option value="other">Other</option></Select></Field>
        <Field label="Paid from" required><Select value={f.account_id} onChange={(e) => setF({ ...f, account_id: e.target.value })}>
          <option value="">Choose the account…</option>{money_accounts.map((a) => <option key={a.id} value={a.id}>{a.code} · {a.name}</option>)}</Select></Field>
        <Field label="Bank or authority reference"><Input value={f.payment_reference} onChange={(e) => setF({ ...f, payment_reference: e.target.value })} maxLength={80} /></Field>
        <Field label="Authority"><Input value={f.authority} onChange={(e) => setF({ ...f, authority: e.target.value })} maxLength={160} /></Field>
        <Field label="Receipt link"><Input type="url" value={f.document_url} onChange={(e) => setF({ ...f, document_url: e.target.value })} maxLength={500} /></Field>
        <div className="space-y-2 sm:col-span-2">
          <p className="text-[13px] font-medium">Settles</p>
          {!periods.data ? <Skeleton className="h-16" /> : !open.length ? <p className="text-xs text-muted">No open {TAX_TYPES.find((t) => t.value === f.tax_type)?.label} periods owe money. The payment is recorded unallocated.</p> : open.map((p) => (
            <div key={p.id} className="flex flex-wrap items-end gap-3">
              <span className="min-w-40 text-sm">{p.label}<span className="block text-xs text-muted">Outstanding {money(p.outstanding)}</span></span>
              <Field label="Amount"><Input type="number" min={0} step="0.01" value={alloc[p.id] ?? ""} onChange={(e) => setAlloc({ ...alloc, [p.id]: e.target.value })} /></Field>
              <Button size="sm" variant="ghost" onClick={() => setAlloc({ ...alloc, [p.id]: p.outstanding })}>Full</Button>
            </div>))}
          {allocated > Number(f.amount || 0) && <p className="text-xs font-medium text-(--error)">More is allocated than paid.</p>}
        </div>
        <Field label="Notes" className="sm:col-span-2"><Textarea rows={2} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} maxLength={2000} /></Field>
      </div>
    </Drawer>
  );
}

function ReverseForm({ payment, onClose }: { payment: Payment; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const reverse = useTaxAction(taxApi.reversePayment);
  return (
    <Drawer open onClose={onClose} side="center" size="md" title={`Reverse ${payment.reference}`} description="Posts a reversing journal; the tax owed goes back up. Both journals stay in the books."
      footer={<form onSubmit={(e) => { e.preventDefault(); void runAction(() => reverse.mutateAsync({ id: payment.id, reason }), "Payment reversed").then((r) => r && onClose()); }}>
        <FormFooter submitLabel="Reverse payment" busy={reverse.isPending} onCancel={onClose} disabled={reason.trim().length < 3} /></form>}>
      <div className="p-5"><Field label="Why" required><Textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} /></Field></div>
    </Drawer>
  );
}
