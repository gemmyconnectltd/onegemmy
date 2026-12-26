"use client";
import { apiErrorMessage } from "@/lib/api/errors";
import { useState } from "react";
import { Archive, ClipboardCheck, Plus, RotateCcw, Wallet } from "lucide-react";
import { StatCard } from "@/components/ui/StatCard";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { Drawer } from "@/components/ui/Drawer";
import { Button } from "@/components/ui/Button";
import { Field, FormFooter, Input, Select, Textarea } from "@/components/ui/Form";
import { useAppConfig } from "@/lib/appConfig";
import {
  useContainerBalances, useContainerEntries, useContainerPool, useCustomers, useDecideContainerEntry, useInspectEmpties, useRecordContainerEntry,
} from "@/lib/api/hooks";
import type { ApiContainerEntry } from "@/lib/api/deliveries";

// outstanding = opening + full supplied − accepted empties ± approved adjustments. Empties count only once inspected.
const KIND_LABEL: Record<string, string> = {
  opening: "Opening balance", supplied: "Supplied", empty_returned: "Empties returned", adjustment: "Adjustment",
  deposit_received: "Deposit received", deposit_refunded: "Deposit refund",
};
const EMPTY_ENTRY = { kind: "empty_returned", customer_id: "", asset_type: "", quantity: "", amount: "", reason: "", payment_method: "cash" };
const detail = (err: unknown, fallback: string) => apiErrorMessage(err, fallback);
const th = "px-4 py-3 text-[11px] font-semibold text-muted uppercase tracking-wide";

export default function ContainersPage() {
  const { brandColor: COLOR } = useAppConfig();
  const poolQ = useContainerPool();
  const balancesQ = useContainerBalances();
  const pendingQ = useContainerEntries("pending");
  const customersQ = useCustomers(1, 500);
  const record = useRecordContainerEntry();
  const inspect = useInspectEmpties();
  const decide = useDecideContainerEntry();
  const [adding, setAdding] = useState(false);
  const [entry, setEntry] = useState(EMPTY_ENTRY);
  const [grading, setGrading] = useState<ApiContainerEntry | null>(null);
  const [grades, setGrades] = useState({ reusable: "0", damaged: "0", rejected: "0" });
  const [formError, setFormError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const pool = poolQ.data ?? [];
  const balances = (balancesQ.data ?? []).filter((b) => b.customer_id);
  const pending = pendingQ.data?.items ?? [];
  const customers = customersQ.data?.items ?? [];
  const nameOf = (id: string | null) => customers.find((c) => c.id === id)?.name ?? (id ? "Customer" : "Walk-in");
  const sum = (k: "awaiting_inspection" | "ready_for_filling" | "outstanding") => pool.reduce((n, p) => n + p[k], 0);
  const deposits = pool.reduce((n, p) => n + Number(p.deposits), 0);

  const openAdd = () => { record.reset(); setFormError(null); setEntry({ ...EMPTY_ENTRY, asset_type: pool[0]?.asset_type ?? "" }); setAdding(true); };
  const openGrade = (e: ApiContainerEntry) => { inspect.reset(); setFormError(null); setGrades({ reusable: String(e.quantity), damaged: "0", rejected: "0" }); setGrading(e); };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between pesaa-responsive-toolbar">
        <div>
          <h1 className="pesaa-page-title text-foreground">Returnable containers</h1>
          <p className="text-sm text-muted mt-0.5">What each customer holds, empties waiting for inspection, and deposits held (a liability, not revenue).</p>
        </div>
        <Button color={COLOR} onClick={openAdd}><Plus size={15} /> Record entry</Button>
      </div>
      {error && <p className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-4 py-3">{error}</p>}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard label="With customers" value={sum("outstanding")} icon={Archive} color={COLOR} />
        <StatCard label="Awaiting inspection" value={sum("awaiting_inspection")} icon={ClipboardCheck} color="#b45309" />
        <StatCard label="Ready for filling" value={sum("ready_for_filling")} icon={RotateCcw} color="#10b981" />
        <StatCard label="Deposits held" value={deposits.toLocaleString()} icon={Wallet} color="#0284c7" />
      </div>

      <section className="bg-card border border-border rounded-xl overflow-hidden">
        <h2 className="px-4 pt-4 text-sm font-semibold text-foreground">Waiting for a decision</h2>
        {pendingQ.isLoading ? <TableState loading /> : pending.length === 0 ? <p className="px-4 py-4 text-sm text-muted">Nothing waiting.</p> : (
          <TableScroll mobileLayout="cards"><table className="w-full min-w-[640px]">
            <thead><tr className="border-b border-border text-left">{["Entry", "Customer", "Container", "Quantity / amount", "Reason", ""].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-border">
              {pending.map((e) => (
                <tr key={e.id}>
                  <td className="px-4 py-3 text-sm text-foreground">{KIND_LABEL[e.kind] ?? e.kind}</td>
                  <td className="px-4 py-3 text-sm text-muted">{nameOf(e.customer_id)}</td>
                  <td className="px-4 py-3 text-sm text-muted">{e.asset_type}</td>
                  <td className="px-4 py-3 text-sm tabular-nums">{e.kind === "deposit_refunded" ? Number(e.amount).toLocaleString() : e.quantity}</td>
                  <td className="px-4 py-3 text-sm text-muted">{e.reason ?? "—"}</td>
                  <td className="px-4 py-3">
                    <div className="flex gap-1.5 justify-end">
                      {e.kind === "empty_returned" ? <Button size="sm" variant="secondary" onClick={() => openGrade(e)}>Inspect</Button> : (
                        <>
                          <Button size="sm" variant="secondary" disabled={decide.isPending}
                            onClick={() => decide.mutate({ id: e.id, approve: true }, { onError: (err) => setError(detail(err, "Couldn't approve")) })}>Approve</Button>
                          <Button size="sm" variant="ghost" disabled={decide.isPending}
                            onClick={() => decide.mutate({ id: e.id, approve: false, note: "Rejected" }, { onError: (err) => setError(detail(err, "Couldn't reject")) })}>Reject</Button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </section>

      <section className="bg-card border border-border rounded-xl overflow-hidden">
        <h2 className="px-4 pt-4 text-sm font-semibold text-foreground">Customer balances</h2>
        {balancesQ.isLoading || (balancesQ.isError && !balancesQ.data) ? (
          <TableState loading={balancesQ.isLoading} error={balancesQ.isError ? balancesQ.error : undefined} onRetry={() => void balancesQ.refetch()} />
        ) : balances.length === 0 ? <p className="px-4 py-4 text-sm text-muted">No containers with customers yet.</p> : (
          <TableScroll mobileLayout="cards"><table className="w-full min-w-[760px]">
            <thead><tr className="border-b border-border text-left">
              {["Customer", "Container", "Opening", "Supplied", "Empties accepted", "Empties pending", "Adjustments", "Outstanding", "Deposit"].map((h) => <th key={h} className={th}>{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-border">
              {balances.map((b) => (
                <tr key={`${b.customer_id}-${b.asset_type}`}>
                  <td className="px-4 py-3 text-sm text-foreground">{nameOf(b.customer_id)}</td>
                  <td className="px-4 py-3 text-sm text-muted">{b.asset_type}</td>
                  {[b.opening, b.supplied, b.empties_accepted, b.empties_pending, b.adjustments].map((v, i) => <td key={i} className="px-4 py-3 text-sm tabular-nums">{v}</td>)}
                  <td className="px-4 py-3 text-sm font-semibold tabular-nums">{b.outstanding}</td>
                  <td className="px-4 py-3 text-sm tabular-nums">{Number(b.deposits).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </section>

      <Drawer open={adding} onClose={() => setAdding(false)} side="center" size="wide" title="Record container entry"
        description="Empties wait for inspection; adjustments and deposit refunds wait for someone else's approval.">
        <form className="p-5 space-y-4" onSubmit={(e) => {
          e.preventDefault();
          setFormError(null);
          record.mutate({ kind: entry.kind, customer_id: entry.customer_id || null, asset_type: entry.asset_type.trim(), quantity: Number(entry.quantity) || 0,
            amount: Number(entry.amount) || 0, reason: entry.reason.trim() || null, payment_method: entry.payment_method },
          { onSuccess: () => setAdding(false), onError: (err) => setFormError(detail(err, "Couldn't record the entry")) });
        }}>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Entry" required>
              <Select value={entry.kind} onChange={(e) => setEntry((x) => ({ ...x, kind: e.target.value }))}>
                {["empty_returned", "opening", "adjustment", "deposit_received", "deposit_refunded"].map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
              </Select>
            </Field>
            <Field label="Customer">
              <Select value={entry.customer_id} onChange={(e) => setEntry((x) => ({ ...x, customer_id: e.target.value }))}>
                <option value="">Walk-in / none</option>
                {customers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </Select>
            </Field>
            <Field label="Container type" required><Input value={entry.asset_type} maxLength={60} placeholder="e.g. 20L jerrican" onChange={(e) => setEntry((x) => ({ ...x, asset_type: e.target.value }))} /></Field>
            {entry.kind.startsWith("deposit") ? (
              <Field label="Amount" required><Input type="number" min={0} value={entry.amount} onChange={(e) => setEntry((x) => ({ ...x, amount: e.target.value }))} /></Field>
            ) : (
              <Field label={entry.kind === "adjustment" ? "Quantity (+ / −)" : "Quantity"} required>
                <Input type="number" value={entry.quantity} onChange={(e) => setEntry((x) => ({ ...x, quantity: e.target.value }))} />
              </Field>
            )}
          </div>
          <Field label="Reason" required={entry.kind === "adjustment" || entry.kind === "deposit_refunded"}>
            <Textarea rows={2} value={entry.reason} onChange={(e) => setEntry((x) => ({ ...x, reason: e.target.value }))} />
          </Field>
          {formError && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formError}</p>}
          <FormFooter submitLabel="Record" busy={record.isPending} busyLabel="Saving…" onCancel={() => setAdding(false)} disabled={!entry.asset_type.trim()} color={COLOR} />
        </form>
      </Drawer>

      <Drawer open={!!grading} onClose={() => setGrading(null)} side="center" size="wide" title="Inspect empties"
        description="Grade every empty. Only reusable empties are ready for filling; rejected ones don't reduce what the customer holds.">
        {grading && (
          <form className="p-5 space-y-4" onSubmit={(e) => {
            e.preventDefault();
            inspect.mutate({ id: grading.id, grades: { reusable: Number(grades.reusable) || 0, damaged: Number(grades.damaged) || 0, rejected: Number(grades.rejected) || 0 } },
              { onSuccess: () => setGrading(null), onError: (err) => setFormError(detail(err, "Couldn't grade the empties")) });
          }}>
            <p className="text-sm text-muted">{grading.quantity} × {grading.asset_type} from {nameOf(grading.customer_id)}</p>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {(["reusable", "damaged", "rejected"] as const).map((g) => (
                <Field key={g} label={g[0].toUpperCase() + g.slice(1)}>
                  <Input type="number" min={0} value={grades[g]} onChange={(e) => setGrades((x) => ({ ...x, [g]: e.target.value }))} />
                </Field>
              ))}
            </div>
            {formError && <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{formError}</p>}
            <FormFooter submitLabel="Save grading" busy={inspect.isPending} busyLabel="Saving…" onCancel={() => setGrading(null)} color={COLOR} />
          </form>
        )}
      </Drawer>
    </div>
  );
}
