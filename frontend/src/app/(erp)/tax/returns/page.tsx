"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { ExportButton } from "@/components/ui/ExportButton";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { TableWrap } from "@/components/ui/Table";
import { Empty, ErrorNote, Panel, StatusBadge, TaxPageHeader, dateTime, errorText, shortDate, todayISO, useTaxMoney, words, TAX_TABLE } from "@/components/tax/shared";
import { taxApi, useTaxAction, useTaxReturn, useTaxReturns, type TaxReturn } from "@/lib/api/taxManagement";
import { useAuth } from "@/lib/auth";

export default function TaxReturnsPage() {
  return <Suspense fallback={null}><Returns /></Suspense>;
}

function Returns() {
  const money = useTaxMoney();
  const router = useRouter();
  const params = useSearchParams();
  const openId = params.get("open");
  const [status, setStatus] = useState("");
  const q = useTaxReturns(status || undefined);
  if (q.isError) return <LoadError title="Could not load tax returns" error={q.error} onRetry={() => q.refetch()} />;
  const open = (id: string | null) => router.push(id ? `/tax/returns?open=${id}` : "/tax/returns", { scroll: false });
  return (
    <>
      <TaxPageHeader title="Returns & Filings" description="Returns are prepared from the tax ledger and filed by you with the authority; Pesaa records the submission reference. Figures freeze when sent for review." />
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Status"><Select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option>
          {["draft", "under_review", "approved", "filed", "paid", "closed"].map((s) => <option key={s} value={s}>{words(s)}</option>)}</Select></Field>
      </div>
      {!q.data ? <Skeleton className="h-64" /> : !q.data.length ? <Panel title="No returns yet"><Empty>A return is prepared from its period: open <Link href="/tax/periods" className="font-semibold text-accent hover:underline">Tax Periods</Link> and choose Prepare return.</Empty></Panel> : (
        <TableWrap className={TAX_TABLE}>
          <table>
            <thead><tr><th>Return</th><th>Period</th><th>Due</th><th>Filed</th><th>Submission ref.</th><th className="text-right">Net tax</th><th>Status</th></tr></thead>
            <tbody>{q.data.map((r) => (
              <tr key={r.id} className="cursor-pointer" onClick={() => open(r.id)}>
                <td><button type="button" className="font-mono text-xs font-semibold text-accent hover:underline" onClick={(e) => { e.stopPropagation(); open(r.id); }}>{r.reference}</button></td>
                <td>{words(r.tax_type)} {r.period_label}</td><td>{shortDate(r.filing_due)}</td><td>{shortDate(r.filed_at)}</td><td className="font-mono text-xs">{r.submission_reference ?? "—"}</td>
                <td className="text-right font-semibold tabular-nums">{money(r.net_tax)}</td><td><StatusBadge status={r.status} /></td></tr>))}</tbody>
          </table>
        </TableWrap>)}
      {openId && <ReturnDrawer id={openId} onClose={() => open(null)} />}
    </>
  );
}

const NEXT: Record<string, { to: string; label: string; perm: string; secondary?: boolean }[]> = {
  draft: [{ to: "under_review", label: "Send for review", perm: "tax_returns:update" }],
  under_review: [{ to: "approved", label: "Approve", perm: "tax_returns:approve" }, { to: "draft", label: "Send back to draft", perm: "tax_returns:update", secondary: true }],
  approved: [{ to: "filed", label: "Record as filed", perm: "tax_returns:file" }, { to: "draft", label: "Send back to draft", perm: "tax_returns:update", secondary: true }],
  filed: [{ to: "paid", label: "Mark paid", perm: "tax_returns:file" }],
  paid: [{ to: "closed", label: "Close", perm: "tax_returns:approve" }],
  closed: [],
};

function ReturnDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const money = useTaxMoney();
  const { hasPermission } = useAuth();
  const q = useTaxReturn(id);
  const prepare = useTaxAction(taxApi.prepareReturn);
  const move = useTaxAction(taxApi.moveReturn);
  const [filing, setFiling] = useState({ submission_reference: "", filed_at: todayISO(), document_url: "" });
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const r: TaxReturn | undefined = q.data;
  const act = async (to: string) => {
    setError(null);
    try {
      await move.mutateAsync({ id, to, note: note || undefined, ...(to === "filed" ? { ...filing, document_url: filing.document_url || undefined } : {}) });
      setNote("");
    } catch (e) { setError(errorText(e)); }
  };
  const steps = r ? NEXT[r.status].filter((s) => hasPermission(s.perm)) : [];
  return (
    <Drawer open onClose={onClose} side="center" size="document" title={r ? `Return ${r.reference}` : "Return"} description={r ? `${words(r.tax_type)} · ${r.period_label} · due ${shortDate(r.filing_due)}` : undefined}>
      {q.isError ? <div className="p-5"><LoadError error={q.error} onRetry={() => q.refetch()} compact /></div> : !r ? <div className="p-5"><Skeleton className="h-64" /></div> : (
        <div className="space-y-5 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2"><StatusBadge status={r.status} />
            <ExportButton build={async () => ({ filename: `tax-return-${r.reference}`, headers: ["Line", "Amount"], rows: r.lines.map((l) => [l.label, Number(l.amount)]) })} /></div>
          {r.variance && Number(r.variance) !== 0 && <div className="flex items-start gap-2 rounded-lg border border-(--warning)/40 bg-(--warning)/10 px-3 py-2.5 text-sm">
            <AlertTriangle size={16} className="mt-0.5 shrink-0 text-(--warning)" aria-hidden />
            <span>The ledger now shows a net of {money(r.ledger_net_now)} for this period, {money(r.variance)} different from the frozen return. {r.status === "draft" ? "Refresh the draft." : "Record an adjustment or explain it in the reconciliation."}</span></div>}
          <TableWrap className={TAX_TABLE}>
            <table><tbody>{r.lines.map((l) => (
              <tr key={l.box} className={l.box === "net" ? "font-semibold" : undefined}><td>{l.label}</td><td className="text-right tabular-nums">{money(l.amount)}</td></tr>))}</tbody></table>
          </TableWrap>
          {r.submission_reference && <p className="text-sm">Filed on {shortDate(r.filed_at)} · reference <span className="font-mono">{r.submission_reference}</span>{r.document_url && <> · <a className="text-accent hover:underline" href={r.document_url} target="_blank" rel="noreferrer">acknowledgement</a></>}</p>}
          <ErrorNote error={error} />
          {r.status === "approved" && hasPermission("tax_returns:file") && (
            <div className="grid gap-3 rounded-lg border border-border p-3 sm:grid-cols-3">
              <Field label="Authority's submission reference" required><Input value={filing.submission_reference} onChange={(e) => setFiling({ ...filing, submission_reference: e.target.value })} maxLength={100} /></Field>
              <Field label="Filed on" required><Input type="date" value={filing.filed_at} onChange={(e) => setFiling({ ...filing, filed_at: e.target.value })} /></Field>
              <Field label="Acknowledgement link"><Input type="url" value={filing.document_url} onChange={(e) => setFiling({ ...filing, document_url: e.target.value })} maxLength={500} /></Field>
            </div>)}
          {(steps.length > 0 || (r.status === "draft" && hasPermission("tax_returns:create"))) && (
            <div className="space-y-3">
              {steps.length > 0 && <Field label="Note (kept in the history)"><Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} /></Field>}
              <div className="flex flex-wrap justify-end gap-2">
                {r.status === "draft" && hasPermission("tax_returns:create") && <Button variant="secondary" loading={prepare.isPending} onClick={() => { setError(null); prepare.mutateAsync(r.period_id).catch((e) => setError(errorText(e))); }}>Refresh from the ledger</Button>}
                {steps.map((s) => <Button key={s.to} variant={s.secondary ? "ghost" : "primary"} loading={move.isPending && move.variables?.to === s.to}
                  disabled={s.to === "filed" && filing.submission_reference.trim().length < 3} onClick={() => void act(s.to)}>{s.label}</Button>)}
              </div>
            </div>)}
          <section>
            <h3 className="pesaa-card-title mb-2">History</h3>
            {!r.history.length ? <p className="text-xs text-muted">Prepared, not yet sent for review.</p> : (
              <ol className="space-y-1.5 text-sm">{r.history.map((h, i) => (
                <li key={i}><span className="font-medium">{words(h.from)} → {words(h.to)}</span> <span className="text-muted">· {h.by_name} · {dateTime(h.at)}</span>{h.note && <span className="block text-xs text-muted">{h.note}</span>}</li>))}</ol>)}
          </section>
        </div>)}
    </Drawer>
  );
}
