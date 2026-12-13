"use client";

import Link from "next/link";
import { useState } from "react";
import { AlertTriangle, CheckCircle2, Info, Scale } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Input, Textarea } from "@/components/ui/Form";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { TableWrap } from "@/components/ui/Table";
import { Empty, Panel, StatusBadge, TaxPageHeader, dateTime, runAction, shortDate, todayISO, useTaxMoney } from "@/components/tax/shared";
import { taxApi, useTaxAction, useTaxReconciliations, type Finding, type Reconciliation } from "@/lib/api/taxManagement";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

const firstOfYear = () => `${new Date().getFullYear()}-01-01`;

export default function TaxReconciliationPage() {
  const money = useTaxMoney();
  const { hasPermission } = useAuth();
  const q = useTaxReconciliations();
  const run = useTaxAction(taxApi.reconcile);
  const [range, setRange] = useState({ start: firstOfYear(), end: todayISO() });
  const [selected, setSelected] = useState<string | null>(null);
  const [resolving, setResolving] = useState<{ run: Reconciliation; finding: Finding } | null>(null);
  if (q.isError) return <LoadError title="Could not load reconciliations" error={q.error} onRetry={() => q.refetch()} />;
  const current = q.data?.find((r) => r.id === selected) ?? q.data?.[0];

  return (
    <>
      <TaxPageHeader title="Reconciliation" description="The tax ledger against the general ledger, filed returns against the ledger, and payments against their journals. Every difference must be resolved before the periods it touches can close." />
      {hasPermission("tax_reconciliation:create") && (
        <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); void runAction(() => run.mutateAsync(range), "Reconciliation complete").then((r) => r && setSelected(r.id)); }}>
          <Field label="From"><Input type="date" value={range.start} onChange={(e) => setRange({ ...range, start: e.target.value })} /></Field>
          <Field label="To"><Input type="date" value={range.end} onChange={(e) => setRange({ ...range, end: e.target.value })} /></Field>
          <Button type="submit" loading={run.isPending} loadingLabel="Reconciling…"><Scale aria-hidden />Run reconciliation</Button>
        </form>)}
      {!q.data ? <Skeleton className="h-64" /> : !current ? <Panel title="No reconciliations yet"><Empty>Run one for the dates you want to check.</Empty></Panel> : (
        <div className="grid gap-4 xl:grid-cols-3">
          <Panel title={`${shortDate(current.start_date)} – ${shortDate(current.end_date)}`} description={`Run ${dateTime(current.created_at)} · ${current.summary.critical} critical, ${current.summary.warnings} warnings, ${current.open} unresolved`} className="xl:col-span-2" flush
            action={<StatusBadge status={current.status} />}>
            <TableWrap className="rounded-none border-0">
              <table>
                <thead><tr><th>Tax account</th><th className="text-right">General ledger</th><th className="text-right">Tax ledger</th><th className="text-right">Difference</th></tr></thead>
                <tbody>{current.summary.ledger_vs_gl.map((r) => (
                  <tr key={r.purpose}><td>{r.label}</td><td className="text-right tabular-nums">{money(r.general_ledger)}</td><td className="text-right tabular-nums">{money(r.tax_ledger)}</td>
                    <td className={cn("text-right font-semibold tabular-nums", Number(r.difference) !== 0 ? "text-(--error)" : "text-(--success)")}>{Number(r.difference) === 0 ? "Matched" : money(r.difference)}</td></tr>))}</tbody>
              </table>
            </TableWrap>
            <div className="border-t border-border">
              {!current.findings.length ? <div className="flex items-center gap-2 px-5 py-4 text-sm text-(--success)"><CheckCircle2 size={16} aria-hidden />No differences found.</div> : (
                <ul className="divide-y divide-border">{current.findings.map((f) => {
                  const Icon = f.severity === "info" ? Info : AlertTriangle;
                  return (
                    <li key={f.key} className="flex flex-wrap items-start gap-3 px-4 py-3 md:px-5">
                      <Icon size={16} aria-hidden className={cn("mt-0.5 shrink-0", f.resolution ? "text-(--success)" : f.severity === "critical" ? "text-(--error)" : f.severity === "warning" ? "text-(--warning)" : "text-muted")} />
                      <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{f.title}</span><span className="block text-xs text-muted">{f.detail}</span>
                        {f.resolution && <span className="block text-xs text-(--success)">Resolved by {f.resolution.by_name}, {dateTime(f.resolution.at)}: {f.resolution.note}</span>}</span>
                      {f.link && <Link href={f.link} className="text-xs font-semibold text-accent hover:underline">Open</Link>}
                      {!f.resolution && f.severity !== "info" && hasPermission("tax_reconciliation:update") && <Button size="sm" variant="secondary" onClick={() => setResolving({ run: current, finding: f })}>Resolve</Button>}
                    </li>);
                })}</ul>)}
            </div>
          </Panel>
          <Panel title="History" description="Every run is kept" flush>
            <ul className="divide-y divide-border">{q.data.map((r) => (
              <li key={r.id}><button type="button" onClick={() => setSelected(r.id)} className={cn("flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left hover:bg-surface md:px-5", r.id === current.id && "bg-surface")}>
                <span className="min-w-0"><span className="block text-sm font-medium">{shortDate(r.start_date)} – {shortDate(r.end_date)}</span><span className="block text-xs text-muted">{dateTime(r.created_at)} · {r.open} unresolved</span></span>
                <StatusBadge status={r.status} /></button></li>))}</ul>
          </Panel>
        </div>)}
      {resolving && <ResolveForm {...resolving} onClose={() => setResolving(null)} />}
    </>
  );
}

function ResolveForm({ run, finding, onClose }: { run: Reconciliation; finding: Finding; onClose: () => void }) {
  const [note, setNote] = useState("");
  const resolve = useTaxAction(taxApi.resolve);
  return (
    <Drawer open onClose={onClose} side="center" size="lg" title="Resolve difference" description={finding.title}
      footer={<form onSubmit={(e) => { e.preventDefault(); void runAction(() => resolve.mutateAsync({ id: run.id, key: finding.key, note }), "Difference resolved").then((r) => r && onClose()); }}>
        <FormFooter submitLabel="Resolve" busy={resolve.isPending} onCancel={onClose} disabled={note.trim().length < 5} /></form>}>
      <div className="space-y-3 p-5">
        <p className="text-sm text-muted">{finding.detail}</p>
        <Field label="How it was resolved" required hint="e.g. the adjustment recorded, or why the difference is correct"><Textarea rows={4} value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} /></Field>
      </div>
    </Drawer>
  );
}
